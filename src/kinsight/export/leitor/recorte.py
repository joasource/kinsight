"""Recorte do pacote do leitor: quais mensagens entram, quais camadas da análise e quais mídias.

O recorte é aplicado aqui, no servidor: o que fica de fora **não entra** no ``index.html`` (não basta esconder na
página — quem recebe o pacote pode abrir o código-fonte). Onde houve corte, cada mensagem guarda quantas ficaram de fora
antes dela (``omit_antes``) e a conversa, quantas depois da última (``omit_fim``), para a página mostrar a lacuna.

Os modelos são marcações prontas: o analista escolhe um e ajusta.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import asdict, dataclass, field

from kinsight import colecoes as col
from kinsight.pipeline.conteudo import Remetentes
from kinsight.query import APPS_ACERVO, ativa

# ─── Opções ──────────────────────────────────────────────────────────────────

# Camadas além do texto original (que sempre vai): chave → (rótulo, descrição).
CAMADAS: dict[str, tuple[str, str]] = {
    "transcricao_auto": (
        "Transcrição automática, OCR e fala",
        "Transcrição dos áudios, OCR das imagens, texto dos PDFs e fala dos vídeos — gerados por máquina. "
        "A descrição de imagens por IA não entra aqui: vai com a análise da IA.",
    ),
    "transcricao_manual": (
        "Transcrição manual do analista",
        "O texto que o analista escreveu ou corrigiu ouvindo o áudio ou o vídeo (e o OCR/PDF que corrigiu). "
        "Marque as duas transcrições para levar a manual e a automática lado a lado.",
    ),
    "ia": (
        "Análise da IA em cada mensagem",
        "Relevância, categorias, resumo, trechos citados, menções, voz, pessoas "
        "identificadas pelo rosto e a descrição de imagens por IA.",
    ),
    "triagem": ("Triagem do analista", "Confirmação, descarte ou ajuste da relevância da IA."),
    "comentarios": (
        "Comentários e notas do analista",
        "Comentário em cada mensagem, notas da conversa e a descrição do caso.",
    ),
    "marcadores": (
        "Marcadores do analista",
        "Os marcadores da página Análise em cada mensagem (nome e cor) e, na página inicial do pacote, a lista dos "
        "itens de cada marcador, com o comentário.",
    ),
    "fatos": ("Fatos", "Fatos extraídos pela IA e a decisão do analista sobre cada um."),
    "dossie": ("Dossiê", "Síntese, pessoas, cronologia e pontos de atenção redigidos pela IA."),
    "memoria": ("Memória da IA", "Contexto acumulado pela IA durante a análise da conversa."),
    "perguntas": (
        "Perguntas à IA",
        "Perguntas feitas à IA no leitor e as respostas salvas, com os itens citados.",
    ),
    "membros": (
        "Membros dos grupos",
        "Participantes de cada grupo segundo a extração: nome, telefone, administrador e titular do aparelho; "
        "ex-membros e datas de entrada e saída quando o banco do WhatsApp as traz.",
    ),
    "origem": ("Referência de origem", "msg_uid, id Cellebrite, decodificador, caminho e offset na extração."),
    "hashes": ("Hashes das mídias", "MD5 e SHA-256 de cada mídia, como registrados na extração."),
    "biometria_grupos": (
        "Grupos de rostos e de vozes (IA, não confirmados)",
        "Só no Caso portátil: as páginas Rostos e Vozes com todos os grupos, inclusive os sem identidade, as "
        "sugestões de quem é e os recortes de rosto dos arquivos copiados. Nunca leva o vetor biométrico.",
    ),
}
# Camadas que só o Caso portátil entende: nunca entram sozinhas ("tudo") nem aparecem no leitor.
CAMADAS_SO_PORTATIL = ("biometria_grupos",)
TODAS = [c for c in CAMADAS if c not in CAMADAS_SO_PORTATIL]

# Antes da etapa 3 havia uma camada só, "transcricao": quem a pede (modelo salvo, predefinição, linha de comando) leva
# as duas, como levava tudo.
CAMADAS_ANTIGAS = {"transcricao": ("transcricao_auto", "transcricao_manual")}


def expandir_camadas(camadas: list[str]) -> list[str]:
    """Troca as chaves antigas pelas novas, sem repetir e na ordem de ``CAMADAS``."""
    vistas = {n for c in camadas for n in CAMADAS_ANTIGAS.get(c, (c,))}
    return [c for c in CAMADAS if c in vistas] + sorted(vistas - set(CAMADAS))


TIPOS: dict[str, str] = {
    "texto": "Mensagens de texto",
    "audio": "Áudios",
    "imagem": "Fotos",
    "video": "Vídeos",
    "documento": "Documentos",
    "figurinha": "Figurinhas",
    "ligacao": "Ligações",
    "sistema": "Avisos do sistema",
}

TIPOS_MIDIA = ("audio", "imagem", "video", "documento", "figurinha")  # o que "só mídias" leva

REL = ["irrelevante", "baixa", "média", "alta"]

MODELOS: dict[str, dict] = {
    "integral": {
        "titulo": "Entrega integral (sem análise)",
        "descricao": "As conversas inteiras como estão na extração: texto, transcrição, mídias, referência de origem "
        "e hashes. Sem nada da IA e sem comentários do analista.",
        "valores": {
            "relevancia_min": 0,
            "contexto": 0,
            "camadas": ["transcricao_auto", "transcricao_manual", "membros", "origem", "hashes"],
            "copiar_arquivos": True,
        },
    },
    "analise": {
        "titulo": "Relatório de análise",
        "descricao": "Só as mensagens de relevância média ou alta, com 3 mensagens de contexto antes e depois, e toda "
        "a análise: IA, triagem, comentários, fatos e dossiê.",
        "valores": {"relevancia_min": 2, "contexto": 3, "camadas": TODAS, "copiar_arquivos": True},
    },
    "escolhidas": {
        "titulo": "Mensagens escolhidas",
        "descricao": "Só as mensagens que você marcou no leitor (Selecionar), com a análise da IA e os comentários.",
        "valores": {
            "relevancia_min": 0,
            "contexto": 0,
            "camadas": ["transcricao_auto", "transcricao_manual", "ia", "triagem", "comentarios", "origem", "hashes"],
            "copiar_arquivos": True,
        },
        "exige_itens": True,
    },
    "marcados": {
        "titulo": "Itens marcados",
        "descricao": "Só os itens com os marcadores escolhidos (página Análise), com 3 mensagens de contexto antes e "
        "depois, a análise da IA, a triagem, os comentários e os marcadores. Sem conversa escolhida, entram as "
        "conversas dos itens marcados.",
        "valores": {
            "relevancia_min": 0,
            "contexto": 3,
            "camadas": [
                "transcricao_auto",
                "transcricao_manual",
                "ia",
                "triagem",
                "comentarios",
                "marcadores",
                "origem",
                "hashes",
            ],
            "copiar_arquivos": True,
        },
        "exige_marcadores": True,
    },
}

_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class Recorte:
    """Sem nada escolhido, é o pacote inteiro (como era antes do recorte)."""

    modelo: str | None = None
    de: str | None = None  # AAAA-MM-DD, inclusive (data local da mensagem)
    ate: str | None = None
    relevancia_min: int = 0  # 0: todas (inclusive as não analisadas); 1–3: relevância que vale (a do analista
    #                                  quando ele ajustou ou descartou; senão, a da IA)
    tipos: list[str] = field(default_factory=list)  # vazio: todos
    remetentes: list[str] = field(default_factory=list)  # vazio: todos; "titular" = o dono do aparelho
    contexto: int = 0  # mensagens antes e depois de cada uma que passou nos filtros
    itens: list[int] = field(default_factory=list)  # seleção manual (vazio: sem seleção)
    marcadores: list[str] = field(default_factory=list)  # só itens com algum destes (vazio: sem esse filtro)
    fontes: list[int] = field(
        default_factory=list
    )  # só os itens destas fontes, ou seja, destes aparelhos (vazio: todas)
    camadas: list[str] = field(default_factory=lambda: list(TODAS))
    video_max_mb: int | None = None  # vídeos maiores ficam fora do pacote (aparecem como "não incluído")
    # Caso portátil sem o módulo Conversas: só os itens que são mídia (foto, vídeo, áudio, documento, figurinha), sem o
    # texto das mensagens (legenda, resposta) nem o que é da conversa (notas, dossiê, membros). Não é escolha do
    # analista: o gerador liga quando Conversas fica de fora, para o pacote "só mídias" não levar o chat escondido.
    so_midias: bool = False

    def filtra_mensagens(self) -> bool:
        return bool(
            self.de
            or self.ate
            or self.relevancia_min
            or self.tipos
            or self.remetentes
            or self.itens
            or self.marcadores
            or self.fontes
            or self.so_midias
        )

    def __post_init__(self) -> None:
        self.camadas = expandir_camadas(self.camadas)

    def tem(self, camada: str) -> bool:
        return camada in self.camadas

    @property
    def transcricao_inteira(self) -> bool:
        """As duas transcrições (a automática e a do analista) vão no pacote. Só então vale o que se achou "na
        transcrição" (identificadores, prévias): o item sozinho não diz de qual das duas veio."""
        return self.tem("transcricao_auto") and self.tem("transcricao_manual")

    def validar(self) -> None:
        for d in (self.de, self.ate):
            if d and not _DATA.match(d):
                raise ValueError(f"Data inválida: {d} (use AAAA-MM-DD).")
        if self.de and self.ate and self.de > self.ate:
            raise ValueError("O período começa depois de terminar.")
        if not 0 <= self.relevancia_min <= 3:
            raise ValueError("Relevância mínima: de 0 a 3.")
        if not 0 <= self.contexto <= 50:
            raise ValueError("Contexto: de 0 a 50 mensagens.")
        if faltam := [t for t in self.tipos if t not in TIPOS]:
            raise ValueError(f"Tipo de mensagem inválido: {', '.join(faltam)}.")
        if faltam := [c for c in self.camadas if c not in CAMADAS]:
            raise ValueError(f"Camada inválida: {', '.join(faltam)}.")
        if self.video_max_mb is not None and self.video_max_mb < 1:
            raise ValueError("Limite de vídeo: 1 MB ou mais.")
        if any(not isinstance(f, int) or f < 1 for f in self.fontes):
            raise ValueError("Fonte inválida.")
        if self.modelo and self.modelo not in MODELOS:
            raise ValueError(f"Modelo inválido: {self.modelo}.")
        if self.modelo and MODELOS[self.modelo].get("exige_itens") and not self.itens:
            raise ValueError("O modelo “Mensagens escolhidas” precisa das mensagens marcadas no leitor.")
        if self.modelo and MODELOS[self.modelo].get("exige_marcadores") and not self.marcadores:
            raise ValueError("O modelo “Itens marcados” precisa de ao menos um marcador.")

    def descrever(
        self, nomes_rem: dict[str, str] | None = None, nomes_fonte: dict[int, str] | None = None
    ) -> list[str]:
        """O recorte em frases curtas (faixa da página e manifesto). Vazio: pacote completo. ``nomes_fonte``: o rótulo
        de cada fonte escolhida (só as escolhidas: o nome das que ficaram de fora não vai para o pacote)."""
        out = []
        if self.fontes:
            nomes = [(nomes_fonte or {}).get(f, f"fonte #{f}") for f in self.fontes]
            out.append("só " + ("o aparelho " if len(nomes) == 1 else "os aparelhos ") + ", ".join(nomes))
        if self.itens:
            out.append(f"{len(self.itens)} mensagem(ns) escolhida(s) pelo analista")
        if self.marcadores:  # sem a camada, o nome dos marcadores não vai para o pacote
            out.append(
                "itens com "
                + ("o marcador " if len(self.marcadores) == 1 else "algum dos marcadores ")
                + ", ".join(self.marcadores)
                if self.tem("marcadores")
                else f"itens com {len(self.marcadores)} marcador(es) escolhido(s) pelo analista"
            )
        if self.de or self.ate:
            br = lambda d: f"{d[8:10]}/{d[5:7]}/{d[:4]}"  # noqa: E731
            out.append(
                f"de {br(self.de)} a {br(self.ate)}"
                if self.de and self.ate
                else f"a partir de {br(self.de)}"
                if self.de
                else f"até {br(self.ate)}"
            )
        if self.relevancia_min:
            out.append(f"relevância {REL[self.relevancia_min]}" + (" ou maior" if self.relevancia_min < 3 else ""))
        if self.tipos:
            out.append("só " + ", ".join(TIPOS[t].lower() for t in self.tipos))
        if self.so_midias:
            out.append("só as mídias, sem o texto das mensagens")
        if self.remetentes:
            nomes = [(nomes_rem or {}).get(r, "titular da conta" if r == "titular" else r) for r in self.remetentes]
            out.append("enviadas por " + ", ".join(nomes))
        if self.contexto and self.filtra_mensagens():
            out.append(f"com {self.contexto} mensagem(ns) de contexto antes e depois")
        fora = [CAMADAS[c][0][0].lower() + CAMADAS[c][0][1:] for c in TODAS if c not in self.camadas]
        if fora:
            out.append("sem " + ", ".join(fora))
        if self.video_max_mb:
            out.append(f"vídeos acima de {self.video_max_mb} MB fora do pacote")
        return out

    def como_dict(self) -> dict:
        return asdict(self)

    def para_pacote(self) -> dict:
        """O recorte como vai no manifesto do pacote: sem a camada dos marcadores, só quantos foram escolhidos (os
        nomes ficam na auditoria do caso)."""
        d = self.como_dict()
        if self.marcadores and not self.tem("marcadores"):
            d["marcadores"] = len(self.marcadores)
        return d


# ─── Quais mensagens ─────────────────────────────────────────────────────────

# Relevância que vale, como no leitor (relEfetiva): -1 sem análise; descartado = 0; ajustado = a do analista.
REL_SQL = """CASE WHEN l.audio_id IS NULL THEN -1 WHEN l.triagem = 'descartado' THEN 0
    WHEN l.triagem = 'ajustado' AND r.relevancia IS NOT NULL THEN r.relevancia ELSE l.relevancia END"""
_CAMPOS = (
    f"a.id, a.conversa_id, a.fonte_id, a.ts_local, coalesce(a.tipo, 'audio') AS tipo, a.de_titular, a.remetente, "
    f"{REL_SQL} AS rel"
)
_FROM = """FROM audios a LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes r ON r.audio_id = a.id
    LEFT JOIN conversas c ON c.id = a.conversa_id"""


def _passa(row: sqlite3.Row, r: Recorte, itens: set[int], marcados: set[int]) -> bool:
    if itens and row["id"] not in itens:
        return False
    if r.marcadores and row["id"] not in marcados:
        return False
    if r.fontes and row["fonte_id"] not in r.fontes:
        return False
    dia = (row["ts_local"] or "")[:10]
    if (r.de or r.ate) and not dia:
        return False
    if (r.de and dia < r.de) or (r.ate and dia > r.ate):
        return False
    if r.tipos and row["tipo"] not in r.tipos:
        return False
    if r.so_midias and row["tipo"] not in TIPOS_MIDIA:
        return False
    if r.remetentes:
        quem = "titular" if row["de_titular"] == 1 else row["remetente"]
        if quem not in r.remetentes:
            return False
    return not (r.relevancia_min and (row["rel"] if row["rel"] is not None else -1) < r.relevancia_min)


def _escolher(rows: list[sqlite3.Row], r: Recorte, itens: set[int], marcados: set[int]) -> list[int]:
    """Ids que entram, na ordem da conversa: os que passam nos filtros e o contexto ao redor deles."""
    if not r.filtra_mensagens():
        return [x["id"] for x in rows]
    passa = [_passa(x, r, itens, marcados) for x in rows]
    if r.contexto:
        n, ctx = len(rows), r.contexto
        marcas = [False] * n
        for i, ok in enumerate(passa):
            if ok:
                for j in range(max(0, i - ctx), min(n, i + ctx + 1)):
                    marcas[j] = True
        passa = marcas
    return [x["id"] for x, ok in zip(rows, passa, strict=True) if ok]


def itens_marcados(conn: sqlite3.Connection, nomes: list[str]) -> set[int]:
    """Itens (das fontes ativas) com algum dos marcadores."""
    if not nomes:
        return set()
    return {
        r[0]
        for r in conn.execute(
            f"SELECT DISTINCT t.audio_id FROM audio_tags t JOIN audios a ON a.id = t.audio_id "
            f"WHERE t.tag IN ({','.join('?' * len(nomes))}) AND {ativa()}",
            nomes,
        )
    }


def validar_marcadores(conn: sqlite3.Connection, nomes: list[str]) -> None:
    from kinsight import marcadores as mk

    existentes = {m["nome"] for m in mk.listar(conn)}
    if faltam := [n for n in nomes if n not in existentes]:
        raise ValueError(f"Marcador não encontrado: {', '.join(faltam)}.")


def conversas_dos_itens(conn: sqlite3.Connection, itens: list[int]) -> list[int]:
    out: set[int] = set()
    for i in range(0, len(itens), 500):
        lote = itens[i : i + 500]
        out.update(
            x[0]
            for x in conn.execute(
                f"SELECT DISTINCT conversa_id FROM audios WHERE conversa_id IS NOT NULL AND id IN "
                f"({','.join('?' * len(lote))})",
                lote,
            )
        )
    return sorted(out)


def conversas_de_email(conn: sqlite3.Connection, conversas: list[int]) -> list[int]:
    """Das conversas dadas, as de e-mail (``app = 'email'``): têm página própria e módulo próprio no Caso portátil."""
    if not conversas:
        return []
    return sorted(
        r[0]
        for r in conn.execute(
            "SELECT id FROM conversas WHERE coalesce(app, '') = 'email' AND id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(conversas)),),
        )
    )


def conversas_de_acervo(conn: sqlite3.Connection, conversas: list[int]) -> list[int]:
    """Das conversas dadas, as de acervo (Drive, Fotos, Atividade, Notas, Calendário: ``query.APPS_ACERVO``): não são
    diálogo, ficam fora do leitor; os itens seguem na Análise e no Explorador (também os do Caso portátil)."""
    if not conversas:
        return []
    return sorted(
        r[0]
        for r in conn.execute(
            f"SELECT id FROM conversas WHERE coalesce(app, '') IN ({','.join('?' * len(APPS_ACERVO))}) "
            "AND id IN (SELECT value FROM json_each(?))",
            [*APPS_ACERVO, json.dumps(sorted(conversas))],
        )
    )


def selecionar(
    conn: sqlite3.Connection, conversas: list[int], colecoes: list[str], r: Recorte
) -> dict[int | str, list[int]]:
    """Alvo (conversa ou chave de coleção) → ids que entram, na ordem. Alvos sem nenhuma mensagem no recorte ficam de
    fora do resultado."""
    itens = set(r.itens)
    marcados = itens_marcados(conn, r.marcadores)
    out: dict[int | str, list[int]] = {}
    for chave in colecoes:
        if ids := _escolher(col.itens(conn, chave, _CAMPOS, _FROM), r, itens, marcados):
            out[chave] = ids
    por_conv: dict[int, list[sqlite3.Row]] = {}
    for i in range(0, len(conversas), 500):
        lote = conversas[i : i + 500]
        for row in conn.execute(
            f"SELECT {_CAMPOS} {_FROM} WHERE a.conversa_id IN ({','.join('?' * len(lote))}) "
            f"AND {ativa()} ORDER BY a.conversa_id, a.ts_epoch IS NULL, a.ts_epoch, a.id",
            lote,
        ):
            por_conv.setdefault(row["conversa_id"], []).append(row)
    for cid in conversas:
        if ids := _escolher(por_conv.get(cid, []), r, itens, marcados):
            out[cid] = ids
    return out


def remetentes(conn: sqlite3.Connection, conversas: list[int]) -> list[dict]:
    """Quem enviou mensagens nas conversas (para o filtro por remetente), com a contagem."""
    if not conversas:
        return []
    rem = Remetentes(conn)
    cont: dict[str, dict] = {}
    for row in conn.execute(
        f"""SELECT a.de_titular, a.remetente, max(a.remetente_nome) AS nome, count(*) AS n
            FROM audios a WHERE a.conversa_id IN ({",".join("?" * len(conversas))}) AND {ativa()}
            AND coalesce(a.tipo, '') != 'sistema' AND (a.de_titular = 1 OR a.remetente IS NOT NULL)
            GROUP BY a.de_titular = 1, a.remetente""",
        conversas,
    ):
        chave = "titular" if row["de_titular"] == 1 else row["remetente"]
        x = cont.setdefault(
            chave, {"id": chave, "nome": rem.rotulo(row["remetente"], row["nome"], row["de_titular"]) or chave, "n": 0}
        )
        x["n"] += row["n"]
    return sorted(cont.values(), key=lambda x: (x["id"] != "titular", -x["n"]))


# ─── Quais camadas ───────────────────────────────────────────────────────────

_ORIGEM = ("msg_uid", "origem_id", "origem", "decodificador", "iped_id", "caminho", "google", "det")


# O que, num item de mídia, é texto de conversa (legenda, resposta e o que a IA tirou do texto).
_TEXTO_DE_CONVERSA = ("texto", "resposta", "resposta_sem_alvo", "encaminhada")


def camadas_ao_vivo(itens: list[dict]) -> None:
    """Leitor ao vivo: sem recorte, as duas transcrições saem, com os mesmos nomes do pacote."""
    for it in itens:
        manual = bool(it.pop("transc_manual", None))
        auto = it.pop("transc_auto", None)
        if not manual:
            continue
        it["transcricao_manual"] = 1
        it["conf"] = None
        if auto:
            it["transcricao_auto"] = auto["t"]
            it["conf_auto"] = auto["conf"]


def _camadas_da_transcricao(it: dict, r: Recorte) -> None:
    """Separa a transcrição do analista da automática (etapa 3). O ``transcricao`` do item é a que está em uso; se
    ``transc_manual``, é a do analista e ``transc_auto`` guarda a automática que ela substituiu. Só o que a camada
    escolhida permite sai: as duas juntas levam ``transcricao`` (manual) e ``transcricao_auto``; sem nenhuma, nada."""
    manual = bool(it.pop("transc_manual", None))
    auto = it.pop("transc_auto", None)
    auto_ok, manual_ok = r.tem("transcricao_auto"), r.tem("transcricao_manual")
    if not manual:  # a em uso é a da máquina
        if not auto_ok:
            for k in ("transcricao", "conf", "st_transc"):
                it.pop(k, None)
        return
    if manual_ok:
        it["transcricao_manual"] = 1
        it["conf"] = None
        if auto_ok and auto:
            it["transcricao_auto"] = auto["t"]
            it["conf_auto"] = auto["conf"]
        return
    # só a automática: o texto do analista não vai; entra no lugar a que ele substituiu (ou nada)
    for k in ("transcricao", "conf", "st_transc"):
        it.pop(k, None)
    if auto_ok and auto:
        it["transcricao"] = auto["t"]
        it["conf"] = auto["conf"]


def _fica_extracao(e: dict, r: Recorte) -> bool:
    if e["tipo"] == "descricao":
        return r.tem("ia")
    return r.tem("transcricao_manual" if e.get("manual") else "transcricao_auto")


def _limpar_item(it: dict, r: Recorte) -> dict:
    it = dict(it)
    if r.so_midias:
        for k in (*_TEXTO_DE_CONVERSA, "mencoes"):
            it.pop(k, None)
        if it.get("ia"):  # o resumo e os trechos citados são do texto da mensagem; relevância e categorias ficam
            it["ia"] = {k: v for k, v in it["ia"].items() if k not in ("resumo", "trechos")}
    if not r.tem("ia"):
        for k in ("ia", "mencoes", "voz", "rostos", "na_imagem"):
            it.pop(k, None)
    elif not r.tem("triagem") and "ia" in it:
        it["ia"] = {k: v for k, v in it["ia"].items() if not k.startswith("triagem")}
    if not r.tem("triagem"):
        it.pop("rev", None)
    if not r.tem("comentarios"):
        it.pop("coment", None)
    if not r.tem("marcadores"):
        it.pop("marcadores", None)
    _camadas_da_transcricao(it, r)
    if not r.tem("origem"):
        for k in _ORIGEM:
            it.pop(k, None)
    if not r.tem("hashes"):
        it.pop("md5", None)
        it.pop("sha256", None)
    if it.get("anexos"):
        anexos = []
        for a in it["anexos"]:
            a = dict(a)
            a["extr"] = [e for e in a.get("extr") or [] if _fica_extracao(e, r)]
            if not r.tem("origem"):
                a.pop("caminho", None)
                a.pop("google", None)
            if not r.tem("hashes"):
                a.pop("md5", None)
                a.pop("sha256", None)
            anexos.append(a)
        it["anexos"] = anexos
    return it


def _zips_do_recorte(zips: dict, itens: list[dict], r: Recorte) -> dict:
    """Só os zips citados pelos itens que ficaram (sem "Referência de origem", nenhum); sem "Hashes", só o nome."""
    citados = [x for it in itens for x in (it, *it.get("anexos", []))]
    usados = {str(g[k]) for x in citados if (g := x.get("google")) for k in ("externo", "interno", "mbox") if k in g}
    return {k: v if r.tem("hashes") else {"nome": v["nome"]} for k, v in zips.items() if k in usados}


def _previa(it: dict) -> str:
    tipo = it.get("tipo") or "audio"
    texto = " ".join((it.get("texto") or it.get("transcricao") or "").split())
    rotulo = {"audio": "🎤 ", "imagem": "📷 ", "video": "🎥 ", "documento": "📄 ", "ligacao": "📞 "}.get(tipo, "")
    padrao = {
        "audio": "Áudio",
        "imagem": "Foto",
        "video": "Vídeo",
        "documento": "Documento",
        "figurinha": "Figurinha",
        "texto": "Mensagem sem texto",
    }.get(tipo, "")
    return (rotulo + (texto or padrao))[:160]


def _rel(it: dict) -> int:
    ia = it.get("ia")
    if not ia:
        return -1
    if ia.get("triagem") == "descartado":
        return 0
    if ia.get("triagem") == "ajustado" and (it.get("rev") or {}).get("rel") is not None:
        return it["rev"]["rel"]
    return ia["rel"]


def aplicar(c: dict, ids: list[int], r: Recorte) -> tuple[dict, int]:
    """A conversa (formato de ``conversa()``) só com os itens ``ids`` e as camadas escolhidas, e quantos fatos ficaram
    de fora por citar mensagem fora do recorte. Cada item guarda quantos ficaram de fora antes dele (``omit_antes``) e
    a conversa, quantos depois do último (``omit_fim``); contagens e prévia da lista refeitas a partir do que ficou."""
    manter = set(ids)
    itens, pulados = [], 0
    for it in c["itens"]:
        if it["id"] not in manter:
            pulados += 1
            continue
        novo = _limpar_item(it, r)
        if pulados:
            novo["omit_antes"] = pulados
            pulados = 0
        itens.append(novo)
    total = len(c["itens"])
    c = {**c, "itens": itens, "omit_fim": pulados or None, "omitidos": total - len(itens)}
    if "zips_google" in c:
        c["zips_google"] = _zips_do_recorte(c["zips_google"], itens, r)
    no_pacote = {it["id"] for it in itens}
    fatos = c.get("fatos") or []
    c["fatos"] = [f for f in fatos if not f.get("item") or f["item"] in no_pacote] if r.tem("fatos") else []
    fora = len(fatos) - len(c["fatos"]) if r.tem("fatos") else 0
    if not r.tem("dossie"):
        c["dossie"] = None
    if not r.tem("memoria"):
        c["memoria"] = None
    if not r.tem("perguntas"):
        c["perguntas"] = []
    if not r.tem("comentarios"):
        c["notas"] = None
    if not r.tem("membros") or r.so_midias:
        c["membros"] = []
    if r.so_midias:  # o que é da conversa, não da mídia
        c["fatos"], c["dossie"], c["memoria"], c["perguntas"], c["notas"] = [], None, None, [], None
        fora = len(fatos)
    # Lista: contagens do que está no pacote (sem a análise, sem contagens de relevância).
    rels = [_rel(it) for it in itens] if r.tem("ia") else []
    ultimo = next((it for it in reversed(itens) if it.get("tipo") != "sistema"), None)
    if c.get("por_fonte") is not None:  # o filtro por fonte da lista soma estas
        por: dict[str, dict] = {}
        for it, rel in zip(itens, rels or [-1] * len(itens), strict=True):
            x = por.setdefault(str(it.get("fonte")), {"n": 0, "analisados": 0, "altas": 0, "medias": 0, "a_triar": 0})
            x["n"] += 1
            x["analisados"] += rel >= 0
            x["altas"] += rel == 3
            x["medias"] += rel == 2
        c["por_fonte"] = por
    c.update(
        {
            "n": len(itens),
            "analisados": sum(1 for x in rels if x >= 0),
            "altas": sum(1 for x in rels if x == 3),
            "medias": sum(1 for x in rels if x == 2),
            "a_triar": 0,
            "ultimo": {
                "ts": ultimo.get("ts"),
                "previa": _previa(ultimo),
                "de_titular": ultimo.get("de_titular"),
                "de": ultimo.get("de"),
            }
            if ultimo
            else None,
        }
    )
    if c.get("fotos"):  # fotos de perfil só de quem aparece no que ficou
        quem = {it.get("rem") for it in itens} | {c.get("jid")}
        c["fotos"] = {k: v for k, v in c["fotos"].items() if k in quem}
    return c, fora
