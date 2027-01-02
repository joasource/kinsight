"""Seleção dos anexos, gravação das extrações (versões, texto em uso, busca), base da execução (estatísticas,
herança por SHA-256, falhas) e consulta, correção e escolha de versão."""

from __future__ import annotations

import json
import sqlite3
import subprocess
from dataclasses import dataclass, field

from kinsight.anexos_io import COLUNAS_ORIGEM, JUNCAO_ORIGEM, origem_da_linha, pasta_cache
from kinsight.db import now_iso
from kinsight.log import falha_item, logger
from kinsight.midia import motores
from kinsight.midia.itens import itens_validos, texto_limpo
from kinsight.query import SQL_ANEXO_LIVE, SQL_GOOGLE_FOTOS

log = logger(__name__)


TIPOS_ANEXO = ("imagem", "documento", "video")  # figurinhas ficam de fora
EXTRACAO_DO_ANEXO = {"imagem": "ocr", "documento": "documento", "video": "fala"}
TIPOS_EXTRACAO = ("ocr", "documento", "fala", "descricao")
ROTULOS = {
    "ocr": "Texto na imagem",
    "documento": "Texto do documento",
    "fala": "Fala do vídeo",
    "descricao": "Descrição (IA)",
}  # no vídeo, a descrição é a análise dos quadros + fala
VERSAO_ANALISTA = "analista"
LOTE_COMMIT = 10


# ─── Seleção ─────────────────────────────────────────────────────────────────


def selecionar(
    conn: sqlite3.Connection,
    tipos: list[str] | tuple[str, ...] = TIPOS_ANEXO,
    *,
    conversas: list[int] | None = None,
    anexos: list[int] | None = None,
    itens: list[int] | None = None,
    limite: int | None = None,
    google_fotos: bool = False,
) -> list[dict]:
    """Anexos dos tipos pedidos (dicionários, com a ``origem`` dos bytes); ``itens``: só os anexos destes itens
    (ids de ``audios``). Sem escolha explícita, o Google Fotos só entra com ``google_fotos``; o vídeo de Live Photo,
    só se for um dos ``anexos``."""
    tipos = [t for t in tipos if t in TIPOS_ANEXO]
    if not tipos:
        return []
    w, p = [f"x.tipo IN ({','.join('?' * len(tipos))})"], list(tipos)
    if itens:
        w.append(f"x.audio_id IN ({','.join('?' * len(itens))})")
        p += itens
    if conversas:
        w.append(f"a.conversa_id IN ({','.join('?' * len(conversas))})")
        p += conversas
    if anexos:
        w.append(f"x.id IN ({','.join('?' * len(anexos))})")
        p += anexos
    if not anexos:
        w.append(f"NOT {SQL_ANEXO_LIVE}")
        if not (google_fotos or itens or conversas):
            w.append(f"NOT {SQL_GOOGLE_FOTOS}")
    rows = conn.execute(
        f"""
        SELECT x.id, x.audio_id, x.tipo, x.nome, x.mime, x.tamanho, x.sha256, {COLUNAS_ORIGEM}
        FROM anexos x JOIN audios a ON a.id = x.audio_id {JUNCAO_ORIGEM}
        WHERE {" AND ".join(w)} ORDER BY a.ts_epoch, x.id""",
        p,
    ).fetchall()
    cache = pasta_cache(conn)
    # "origem": onde estão os bytes (solto ou dentro de um zip), resolvida aqui para as threads de trabalho
    linhas = [dict(r) | {"origem": origem_da_linha(r, cache)} for r in rows]
    return linhas[:limite] if limite else linhas


def feitos(conn: sqlite3.Connection, tipo_extracao: str) -> set[int]:
    """Anexos que já têm extração desse tipo, por algum motor ou pelo analista (o texto do analista resolve o
    anexo: não vai de novo ao motor, salvo em "refazer"); falhas são refeitas."""
    return {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT anexo_id FROM extracoes WHERE tipo = ? AND status != 'erro'", (tipo_extracao,)
        )
    }


def resumo(
    conn: sqlite3.Connection,
    tipos: list[str] | tuple[str, ...] = TIPOS_ANEXO,
    *,
    conversas: list[int] | None = None,
    anexos: list[int] | None = None,
    refazer: bool = False,
    visao: bool = False,
) -> dict:
    """Prévia: quantos anexos, com arquivo, prováveis miniaturas (arquivo < 12 KB) e pendentes por tipo."""
    rows = selecionar(conn, tipos, conversas=conversas, anexos=anexos)
    ja = {t: feitos(conn, t) for t in TIPOS_EXTRACAO}
    out: dict = {}
    for tipo in TIPOS_ANEXO:
        rs = [r for r in rows if r["tipo"] == tipo]
        if not rs:
            continue
        ext = EXTRACAO_DO_ANEXO[tipo]
        com = [r for r in rs if r["origem"]]
        pend = [r for r in com if refazer or r["id"] not in ja[ext]]
        d = {
            "anexos": len(rs),
            "com_arquivo": len(com),
            "pendentes": len(pend),
            "provaveis_miniaturas": sum(1 for r in pend if (r["tamanho"] or 0) < 12_000),
            "conteudos_distintos": len({r["sha256"] or r["id"] for r in pend}),
        }
        if visao and tipo == "imagem":
            d["descricao_pendentes"] = sum(1 for r in com if refazer or r["id"] not in ja["descricao"])
        elif visao and tipo == "video":  # miniaturas (< 12 KB) e repetidos não vão ao modelo
            d["descricao_pendentes"] = len(
                {
                    r["sha256"] or r["id"]
                    for r in com
                    if (r["tamanho"] or 0) >= 12_000 and (refazer or r["id"] not in ja["descricao"])
                }
            )
        out[tipo] = d
    return out


# ─── Gravação ────────────────────────────────────────────────────────────────


@dataclass
class Registro:
    tipo: str
    versao: str
    status: str
    texto: str | None = None
    confianca: float | None = None
    dados: dict | None = None
    parametros: dict | None = None
    arquivo_sha256: str | None = None
    duracao_proc: float | None = None
    herdado_de: int | None = None


def gravar(conn: sqlite3.Connection, anexo_id: int, r: Registro, usuario: str | None = None) -> None:
    """Grava (ou refaz) a extração de um motor. Fica em uso, salvo se o analista já corrigiu esse texto."""
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, confianca, dados, parametros, arquivo_sha256, "
        "duracao_proc, herdado_de, em_uso, criado_em, criado_por) VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?) "
        "ON CONFLICT(anexo_id, tipo, versao) DO UPDATE SET status=excluded.status, texto=excluded.texto, "
        "confianca=excluded.confianca, dados=excluded.dados, parametros=excluded.parametros, "
        "arquivo_sha256=excluded.arquivo_sha256, duracao_proc=excluded.duracao_proc, herdado_de=excluded.herdado_de, "
        "criado_em=excluded.criado_em, criado_por=excluded.criado_por",
        (
            anexo_id,
            r.tipo,
            r.versao,
            r.status,
            r.texto,
            r.confianca,
            json.dumps(r.dados, ensure_ascii=False) if r.dados else None,
            json.dumps(r.parametros, ensure_ascii=False) if r.parametros else None,
            r.arquivo_sha256,
            r.duracao_proc,
            r.herdado_de,
            now_iso(),
            usuario,
        ),
    )
    if not conn.execute(
        "SELECT 1 FROM extracoes WHERE anexo_id = ? AND tipo = ? AND versao = ?", (anexo_id, r.tipo, VERSAO_ANALISTA)
    ).fetchone():
        _usar(conn, anexo_id, r.tipo, r.versao)


def _usar(conn: sqlite3.Connection, anexo_id: int, tipo: str, versao: str) -> None:
    conn.execute("UPDATE extracoes SET em_uso = (versao = ?) WHERE anexo_id = ? AND tipo = ?", (versao, anexo_id, tipo))


def apagar_anteriores(conn: sqlite3.Connection, anexos: list[int], tipos: set[str], desde: str) -> int:
    """Refazer sobrescreve: apaga as extrações (``tipos``) gravadas antes de ``desde`` nos ``anexos`` que ganharam
    uma nova do mesmo tipo a partir de ``desde`` (ex.: a descrição de um modelo de visão anterior). A correção do
    analista e a extração em uso ficam; uma nova que deu erro não apaga nada."""
    if not tipos:
        return 0
    n = 0
    marcas_t = ",".join("?" * len(tipos))
    for i in range(0, len(anexos), 900):
        lote = anexos[i : i + 900]
        n += conn.execute(
            f"""
            DELETE FROM extracoes WHERE anexo_id IN ({",".join("?" * len(lote))}) AND tipo IN ({marcas_t})
              AND versao != ? AND em_uso = 0 AND criado_em < ?
              AND EXISTS (SELECT 1 FROM extracoes n WHERE n.anexo_id = extracoes.anexo_id AND n.tipo = extracoes.tipo
                            AND n.criado_em >= ? AND n.status != 'erro')""",
            [*lote, *sorted(tipos), VERSAO_ANALISTA, desde, desde],
        ).rowcount
    conn.commit()
    return n


def busca_calculada(conn: sqlite3.Connection, audio_ids: list[int]) -> tuple[dict[int, str | None], list[tuple]]:
    """O que ``audios.midia`` e ``midia_itens`` devem ter para estes itens, pelo texto em uso dos anexos (só lê)."""
    textos: dict[int, str | None] = {}
    itens: list[tuple] = []
    for i in range(0, len(audio_ids), 500):
        lote = audio_ids[i : i + 500]
        marcas = ",".join("?" * len(lote))
        partes: dict[int, list[str]] = {a: [] for a in lote}
        for r in conn.execute(
            f"""
                SELECT x.audio_id, e.anexo_id, e.tipo, e.texto, e.dados FROM extracoes e
                JOIN anexos x ON x.id = e.anexo_id
                WHERE x.audio_id IN ({marcas}) AND e.em_uso = 1 AND e.status = 'ok'
                  AND coalesce(e.texto, '') != ''
                ORDER BY x.audio_id, x.seq, CASE e.tipo WHEN 'descricao' THEN 1 ELSE 0 END""",
            lote,
        ):
            dados = json.loads(r[4]) if r[2] == "descricao" and r[4] else None
            partes[r[0]].append(texto_limpo(r[3], dados))
            for it in itens_validos((dados or {}).get("itens")):
                instantes = it.get("instantes")
                itens.append(
                    (r[0], r[1], it["categoria"], it["detalhe"].strip(), json.dumps(instantes) if instantes else None)
                )
        textos.update({a: "\n\n".join(p) or None for a, p in partes.items()})
    return textos, itens


def atualizar_busca(conn: sqlite3.Connection, audio_ids: list[int] | set[int] | None = None) -> int:
    """Copia para ``audios.midia`` o texto em uso dos anexos de cada item (None: todos os que têm anexos) e refaz
    ``midia_itens`` (o que a IA de visão viu, sem as marcações negadas)."""
    if audio_ids is None:
        audio_ids = [r[0] for r in conn.execute("SELECT DISTINCT audio_id FROM anexos")]
    audio_ids = list(audio_ids)
    n = 0
    for i in range(0, len(audio_ids), 500):
        lote = audio_ids[i : i + 500]
        textos, itens = busca_calculada(conn, lote)
        conn.execute(f"DELETE FROM midia_itens WHERE audio_id IN ({','.join('?' * len(lote))})", lote)
        conn.executemany(
            "INSERT INTO midia_itens(audio_id, anexo_id, categoria, detalhe, instantes) VALUES (?,?,?,?,?)", itens
        )
        for aid, novo in textos.items():
            n += conn.execute("UPDATE audios SET midia = ? WHERE id = ? AND midia IS NOT ?", (novo, aid, novo)).rowcount
    return n


# ─── Execução ────────────────────────────────────────────────────────────────


@dataclass
class Estatisticas:
    processados: int = 0
    com_texto: int = 0
    vazias: int = 0
    miniaturas: int = 0
    herdados: int = 0
    sem_arquivo: int = 0
    nao_suportados: int = 0
    ilegiveis: int = 0
    protegidas: int = 0
    falhas: int = 0
    segundos_video: float = 0.0
    segundos_proc: float = 0.0
    erros: list[str] = field(default_factory=list)

    def contar(self, reg: Registro) -> None:
        if reg.herdado_de is not None:
            self.herdados += 1
            return
        self.processados += reg.status in ("ok", "vazia")
        self.com_texto += reg.status == "ok"
        self.vazias += reg.status == "vazia"
        self.miniaturas += reg.status == "miniatura"
        self.sem_arquivo += reg.status == "sem_arquivo"
        self.nao_suportados += reg.status == "nao_suportado"
        self.ilegiveis += reg.status == "ilegivel"
        self.protegidas += reg.status == "protegido"
        self.falhas += reg.status == "erro"
        self.segundos_proc += reg.duracao_proc or 0
        if reg.status == "erro" and len(self.erros) < 20:
            self.erros.append((reg.dados or {}).get("erro", "erro"))


class Heranca:
    """sha256 → anexo já processado neste tipo de extração (conteúdo repetido é lido uma vez)."""

    def __init__(self, conn: sqlite3.Connection, tipo: str, *, refazer: bool = False):
        self.conn, self.tipo, self.mapa = conn, tipo, {}
        if refazer:  # só herda do que for processado nesta execução
            return
        for r in conn.execute(
            "SELECT e.arquivo_sha256, e.anexo_id FROM extracoes e WHERE e.tipo = ? AND "
            "e.versao != ? AND e.herdado_de IS NULL AND e.arquivo_sha256 IS NOT NULL AND "
            "e.status IN ('ok', 'vazia', 'miniatura', 'ilegivel', 'protegido')",
            (tipo, VERSAO_ANALISTA),
        ):
            self.mapa.setdefault(r[0], r[1])

    def copia(self, sha: str | None, anexo_id: int) -> Registro | None:
        origem = self.mapa.get(sha) if sha else None
        if origem is None or origem == anexo_id:
            return None
        e = self.conn.execute(
            "SELECT * FROM extracoes WHERE anexo_id = ? AND tipo = ? AND versao != ? AND "
            "herdado_de IS NULL ORDER BY criado_em DESC, id DESC LIMIT 1",
            (origem, self.tipo, VERSAO_ANALISTA),
        ).fetchone()
        if e is None:
            return None
        return Registro(
            self.tipo,
            e["versao"],
            e["status"],
            e["texto"],
            e["confianca"],
            json.loads(e["dados"] or "null"),
            json.loads(e["parametros"] or "null"),
            sha,
            0.0,
            origem,
        )

    def registrar(self, sha: str | None, anexo_id: int) -> None:
        if sha:
            self.mapa.setdefault(sha, anexo_id)


def _sha(r: sqlite3.Row) -> str | None:
    if r["sha256"]:
        return r["sha256"].lower()
    o = r["origem"]
    return o.sha256() if o and o.disponivel() else None


def _decodifica(origem) -> bool | None:
    """True: decodifica; False: corrompido ou truncado; None: ffmpeg estourou o tempo (não dá para afirmar)."""
    with origem.caminho_real(legivel=True) as caminho:
        try:
            return motores.decodifica(str(caminho))
        except subprocess.TimeoutExpired:
            return None


def _falha(
    log_msg: str, tipo_ext: str, versao: str, a: sqlite3.Row, sonda: motores.Sonda | None, sha: str | None, e: Exception
) -> Registro:
    """Registro da falha num anexo. Imagem ou vídeo que o ffmpeg não decodifica fica ``ilegivel`` (arquivo
    corrompido ou truncado: não é tentado de novo); o resto (inclusive timeout ao testar a decodificação) fica
    ``erro`` (refeito na próxima rodada)."""
    dados = {"erro": f"anexo {a['id']}: {type(e).__name__}: {e}"[:500]}
    if sonda is not None and sonda.tipo in ("imagem", "video") and _decodifica(a["origem"]) is False:
        log.info(log_msg + ": arquivo ilegível (corrompido ou truncado)", a["id"])
        return Registro(tipo_ext, versao, "ilegivel", dados=dados | sonda.publico(), arquivo_sha256=sha)
    falha_item(log, e, log_msg, a["id"])
    return Registro(tipo_ext, versao, "erro", arquivo_sha256=sha, dados=dados)


def _versao_do_tipo(tipo_ext: str, sonda: motores.Sonda | None = None) -> str:
    if tipo_ext == "documento" and (sonda is None or sonda.tipo == "pdf"):
        return motores.versao_pdftotext()
    return motores.versao_tesseract()


# ─── Consulta, correção e escolha de versão ──────────────────────────────────


def extracoes_de(conn: sqlite3.Connection, anexo_ids: list[int], *, todas: bool = False) -> dict[int, list[dict]]:
    """Extrações por anexo (só as em uso, ou todas as versões)."""
    out: dict[int, list[dict]] = {i: [] for i in anexo_ids}
    for i in range(0, len(anexo_ids), 500):
        lote = anexo_ids[i : i + 500]
        filtro = "" if todas else " AND em_uso = 1"
        for r in conn.execute(
            f"""
                SELECT id, anexo_id, tipo, versao, status, texto, confianca, dados, parametros, arquivo_sha256,
                       duracao_proc, herdado_de, em_uso, criado_em, criado_por
                FROM extracoes WHERE anexo_id IN ({",".join("?" * len(lote))}){filtro}
                ORDER BY anexo_id, CASE tipo WHEN 'ocr' THEN 0 WHEN 'documento' THEN 1 WHEN 'fala' THEN 2 ELSE 3 END,
                         em_uso DESC, criado_em DESC""",
            lote,
        ):
            d = dict(r)
            d["dados"] = json.loads(d["dados"] or "null")
            d["parametros"] = json.loads(d["parametros"] or "null")
            d["em_uso"] = bool(d["em_uso"])
            if d["tipo"] == "descricao" and d["dados"] and "itens" in d["dados"]:
                d["texto"] = texto_limpo(d["texto"], d["dados"])
                d["dados"]["itens"] = itens_validos(d["dados"]["itens"])
            if not todas and d["dados"]:
                d["dados"].pop("segmentos", None)
                d["dados"].pop("texto_bruto", None)
            out[r["anexo_id"]].append(d)
    if not todas:  # corrigido pelo analista: os quadros do vídeo e o tipo da imagem continuam vindo do modelo
        faltam = [d for lst in out.values() for d in lst if d["tipo"] == "descricao" and d["versao"] == VERSAO_ANALISTA]
        for d in faltam:
            r = conn.execute(
                "SELECT dados FROM extracoes WHERE anexo_id = ? AND tipo = 'descricao' AND versao != ? "
                "AND status = 'ok' ORDER BY em_uso DESC, criado_em DESC, id DESC LIMIT 1",  # como SQL_TIPO_IMAGEM
                (d["anexo_id"], VERSAO_ANALISTA),
            ).fetchone()
            dm = json.loads(r[0] or "null") if r else None
            if dm and dm.get("video"):
                d["dados"] = {"video": True, "quadros": dm.get("quadros") or [], "do_modelo": True}
            elif dm and dm.get("tipo_imagem"):
                d["dados"] = {k: dm[k] for k in ("tipo_imagem", "captura_de_tela") if k in dm} | {"do_modelo": True}
    return out


def quadros_do_anexo(conn: sqlite3.Connection, anexo_id: int) -> list[dict]:
    """Quadros da análise de vídeo mais recente do modelo (a versão do analista não tem quadros próprios)."""
    r = conn.execute(
        "SELECT dados FROM extracoes WHERE anexo_id = ? AND tipo = 'descricao' AND versao != ? "
        "ORDER BY em_uso DESC, criado_em DESC LIMIT 1",
        (anexo_id, VERSAO_ANALISTA),
    ).fetchone()
    d = json.loads(r[0] or "null") if r else None
    return (d or {}).get("quadros") or [] if (d or {}).get("video") else []


def corrigir(
    conn: sqlite3.Connection, anexo_id: int, tipo: str, texto: str, usuario: str | None, dados: dict | None = None
) -> dict:
    """Texto corrigido pelo analista: vira a versão em uso; as dos motores continuam guardadas. ``dados`` leva os
    segmentos da fala quando a correção é uma transcrição manual (``transcricao.manual``)."""
    if tipo not in TIPOS_EXTRACAO:
        raise ValueError(f"Tipo de extração inválido: {tipo}")
    x = conn.execute("SELECT audio_id FROM anexos WHERE id = ?", (anexo_id,)).fetchone()
    if x is None:
        raise KeyError("Anexo não encontrado.")
    texto = texto.strip()
    antes = conn.execute(
        "SELECT versao, texto FROM extracoes WHERE anexo_id = ? AND tipo = ? AND em_uso = 1", (anexo_id, tipo)
    ).fetchone()
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, dados, em_uso, criado_em, criado_por) "
        "VALUES (?,?,?,?,?,?,1,?,?) ON CONFLICT(anexo_id, tipo, versao) DO UPDATE SET status=excluded.status, "
        "texto=excluded.texto, dados=excluded.dados, criado_em=excluded.criado_em, criado_por=excluded.criado_por",
        (
            anexo_id,
            tipo,
            VERSAO_ANALISTA,
            "ok" if texto else "vazia",
            texto or None,
            json.dumps(dados, ensure_ascii=False) if dados else None,
            now_iso(),
            usuario,
        ),
    )
    _usar(conn, anexo_id, tipo, VERSAO_ANALISTA)
    atualizar_busca(conn, [x[0]])
    conn.commit()
    return {"audio_id": x[0], "antes": dict(antes) if antes else None}


def usar_versao(conn: sqlite3.Connection, anexo_id: int, tipo: str, versao: str) -> dict:
    """Escolhe qual versão fica em uso (a do analista é mantida, só deixa de ser usada)."""
    r = conn.execute(
        "SELECT x.audio_id FROM extracoes e JOIN anexos x ON x.id = e.anexo_id "
        "WHERE e.anexo_id = ? AND e.tipo = ? AND e.versao = ?",
        (anexo_id, tipo, versao),
    ).fetchone()
    if r is None:
        raise KeyError("Versão não encontrada.")
    _usar(conn, anexo_id, tipo, versao)
    atualizar_busca(conn, [r[0]])
    conn.commit()
    return {"audio_id": r[0]}


def situacao(conn: sqlite3.Connection) -> dict:
    """Totais por tipo de extração e status (para a página Fontes)."""
    out: dict = {}
    for r in conn.execute("SELECT tipo, status, count(*) FROM extracoes WHERE em_uso = 1 GROUP BY tipo, status"):
        out.setdefault(r[0], {})[r[1]] = r[2]
    anexos = {
        r[0]: r[1]
        for r in conn.execute(
            f"SELECT tipo, count(*) FROM anexos WHERE tipo IN ({','.join('?' * len(TIPOS_ANEXO))}) GROUP BY tipo",
            TIPOS_ANEXO,
        )
    }
    return {
        "anexos": anexos,
        "extracoes": out,
        "corrigidas": conn.execute(
            "SELECT count(*) FROM extracoes WHERE versao = ? AND em_uso = 1", (VERSAO_ANALISTA,)
        ).fetchone()[0],
        "atualizado_em": conn.execute("SELECT max(criado_em) FROM extracoes").fetchone()[0],
    }
