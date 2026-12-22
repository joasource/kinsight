"""Leitor: uma conversa ou coleção com os itens no formato do leitor."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable

from kinsight import colecoes as col
from kinsight import membros as mb
from kinsight import perguntas as pg
from kinsight import vozes as vozes_mod
from kinsight.anexos_io import referencia_da_linha
from kinsight.formatos import sondar
from kinsight.ingest import fotos_perfil
from kinsight.ingest.google.citacao import Citador, comparacao_pdf, posicao_legivel
from kinsight.midia.corte import cortar
from kinsight.pipeline.conteudo import ROTULO_EXTRACAO, Remetentes
from kinsight.query import ativa
from kinsight.transcricao.manual import automaticas_substituidas, ids_com_manual_em_uso

from .compartilhado import compartilhar
from .consulta import _nome_conversa, _por_ids, _privadas, lista, lista_colecoes


def _json(texto: str | None, padrao):
    """``json.loads`` que pula o vazio (``[]``, ``{}``, nulo): a maioria dos itens não tem detalhes, categorias nem
    trechos, e numa conversa grande eram centenas de milhares de chamadas."""
    return padrao() if not texto or texto in ("[]", "{}") else json.loads(texto)


class _Presenca:
    """Se o arquivo de um item ainda está acessível, sem abrir item por item: cada zip (existe e tem o tamanho da
    importação) e cada pasta de arquivos soltos é conferido uma vez por conversa. Disco desligado ou zip trocado: o
    leitor ao vivo mostra "arquivo não disponível" em vez de milhares de imagens quebradas. ``por_arquivo`` (pacote e
    portátil) confere cada arquivo solto, que custa só um ``stat``."""

    def __init__(self, conn: sqlite3.Connection, por_arquivo: bool = False):
        self.conn = conn
        self.por_arquivo = por_arquivo
        self._zips: dict[int, bool] = {}
        self._pastas: dict[str, bool] = {}

    def __call__(self, r: sqlite3.Row) -> bool:
        if r["arquivo_local"]:
            if self.por_arquivo:
                return os.path.isfile(r["arquivo_local"])
            pasta = os.path.dirname(r["arquivo_local"]) or "."
            if pasta not in self._pastas:
                self._pastas[pasta] = os.path.isdir(pasta)
            return self._pastas[pasta]
        cid = r["contentor_id"]
        if cid is None:
            return False
        if cid not in self._zips:
            z = self.conn.execute(
                # No disco está o zip sem pai: o próprio, ou o externo de um interno (membro do Drive, Fotos e
                # backup do Google) ou do mbox (zip dentro de zip dentro de zip). O tamanho a conferir é o dele.
                "WITH RECURSIVE sobe(id, pai, tamanho) AS ("
                "SELECT id, contentor_pai_id, tamanho FROM fonte_arquivos WHERE id = :id UNION ALL "
                "SELECT f.id, f.contentor_pai_id, f.tamanho FROM fonte_arquivos f JOIN sobe s ON f.id = s.pai) "
                "SELECT fa.zip_caminho, (SELECT tamanho FROM sobe WHERE pai IS NULL) "
                "FROM fonte_arquivos fa WHERE fa.id = :id",
                {"id": cid},
            ).fetchone()
            try:
                self._zips[cid] = z is not None and (z[1] is None or os.stat(z[0]).st_size == z[1])
            except OSError:
                self._zips[cid] = False
        return self._zips[cid]


def _arquivo(conn: sqlite3.Connection, r: sqlite3.Row, tabela: str, presenca: _Presenca) -> tuple[bool, str | None]:
    """(``tem_arquivo``, formato). Vale o ``fmt`` gravado, conferindo só a presença; o arquivo só é aberto se o formato
    nunca foi lido. Sondar também nos pacotes custava uma abertura de zip por anexo antes da primeira cópia: horas sem
    gravar nada numa conversa com dezenas de milhares de anexos. O que não abrir é percebido na cópia."""
    if r["fmt"] is not None:
        return (True, r["fmt"] or None) if presenca(r) else (False, None)
    return sondar(referencia_da_linha(conn, r, tabela))


# Os blocos de detalhes que a tela ao vivo mostra (``web/src/components/Bloco*.tsx``): só eles vão ao pacote.
_BLOCOS = ("gmail", "tambem_nas_contas", "drive", "backup_google", "atividade", "google_fotos")


def _blocos(det: dict) -> dict:
    out = {k: det[k] for k in _BLOCOS if det.get(k)}
    if "google_fotos" in out:  # o lugar "reconhecido na imagem" é palpite do Google: fica só na tela do analista
        out["google_fotos"] = {k: v for k, v in out["google_fotos"].items() if k != "ponto_sugerido"}
    return out


class _Google:
    """A origem dos itens do Google para o pacote: no item vai só o que é dele, e cada zip (com os hashes) entra uma
    vez em ``zips``, em vez de se repetir nas dezenas de milhares de itens de uma conversa do Google Fotos."""

    def __init__(self, conn: sqlite3.Connection, zips: dict[int, dict]):
        self.fontes = compartilhar(
            conn,
            "fontes_google",
            lambda: {r[0] for r in conn.execute("SELECT id FROM fontes WHERE tipo = 'google_telematico'")},
        )
        self.citador = compartilhar(conn, "citador_google", lambda: Citador(conn))
        self.zips = zips
        self.conn = conn

    def __call__(self, r: sqlite3.Row) -> dict | None:
        if r["fonte_id"] not in self.fontes:
            return None
        o = self.citador.origem(dict(r))
        out = {"conta": o["conta"], "produto": o["produto"], "membro": o["membro"]}
        if o["posicao"]:
            out["pos"] = posicao_legivel(str(o["posicao"]))
        for nome in ("externo", "interno", "mbox"):
            if z := o[nome]:
                out[nome] = z["id"]
                self.zips[z["id"]] = _zip(z, nome == "interno")
        return {k: v for k, v in out.items() if v is not None}

    def do_video_live(self, x: sqlite3.Row) -> dict | None:
        """O vídeo da Live Photo pode estar em outra parte da entrega que a foto: o zip dele é citado no anexo."""
        z = self.conn.execute(
            "SELECT f.id, f.fonte_id, f.zip_nome, f.sha256, f.sha512, f.sha512_google, f.contentor_pai_id, "
            "p.zip_nome AS pai_nome, p.sha256 AS pai_sha256 FROM fonte_arquivos f "
            "LEFT JOIN fonte_arquivos p ON p.id = f.contentor_pai_id WHERE f.id = ?",
            (x["contentor_id"],),
        ).fetchone()
        if z is None or z["fonte_id"] not in self.fontes:
            return None
        self.zips[z["id"]] = _zip(dict(z), True)
        out = {"interno": z["id"], "membro": x["membro"]}
        if z["contentor_pai_id"]:
            out["externo"] = z["contentor_pai_id"]
            self.zips[out["externo"]] = _zip({"zip_nome": z["pai_nome"], "sha256": z["pai_sha256"]}, False)
        return {k: v for k, v in out.items() if v is not None}


def _zip(z: dict, interno: bool) -> dict:
    out = {"nome": z["zip_nome"], "sha256": z["sha256"]}
    if interno:  # o PDF "Valores de Hash" do Google é sobre os zips internos
        out |= {"sha512": z["sha512"], "sha512_google": z["sha512_google"]}
        out["confere"] = comparacao_pdf(z["sha512"], z["sha512_google"])
    return {k: v for k, v in out.items() if v is not None}


def _tabela_zips(zips: dict[int, dict]) -> dict:
    return {"zips_google": {str(k): zips[k] for k in sorted(zips)}} if zips else {}


_CAMPOS_ITEM = """a.*, l.relevancia AS ia_rel, l.categorias, l.resumo, l.trechos, l.herdado_de, l.triagem,
    l.triagem_por, l.triagem_em, an.modelo, an.prompt_versao, r.relevancia AS rev_rel, r.verificado,
    r.nota AS rev_nota, r.usuario AS rev_por, r.atualizado_em AS rev_em"""
_FROM_ITEM = """FROM audios a LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN analises an ON an.id = l.analise_id
    LEFT JOIN revisoes r ON r.audio_id = a.id LEFT JOIN conversas c ON c.id = a.conversa_id"""


def _itens(
    conn: sqlite3.Connection,
    itens_rows: list[sqlite3.Row],
    fotos: dict,
    usadas: dict[str, int],
    abrir: bool = True,
    corte: int | None = None,
    zips: dict[int, dict] | None = None,
    manter: set[int] | None = None,
    progresso: Callable[[int, int], None] | None = None,
) -> list[dict]:
    """Os itens no formato do leitor (análise, menções, voz, rostos confirmados, anexos com os textos extraídos).
    ``usadas`` recebe as fotos de perfil dos remetentes; ``zips``, os zips citados por itens do Google.

    A origem do Google, os blocos de detalhes e o vínculo do anexo só vão com ``abrir`` (pacote e portátil): a tela ao
    vivo já os mostra, e na conversa do Google Fotos seriam dezenas de MB a mais.

    ``manter`` são os itens que o recorte do pacote vai deixar: os arquivos dos outros não são abertos (saem como sem
    arquivo), porque o recorte os descarta em seguida. Num recorte de poucos itens de uma conversa do
    Google Fotos (dezenas de milhares de anexos em zips), abrir todos levava horas."""
    google = _Google(conn, zips) if abrir and zips is not None else None
    presenca = _Presenca(conn, por_arquivo=abrir)
    ids = [r["id"] for r in itens_rows]
    mencoes: dict[int, list] = {}
    for m in _por_ids(
        conn,
        """SELECT m.audio_id, m.tipo, m.valor, m.confere, e.nome AS entidade
        FROM mencoes m JOIN audios a ON a.id = m.audio_id
        LEFT JOIN resolucoes rs ON rs.mencao_tipo = m.tipo AND rs.mencao_norm = m.valor_norm
             AND rs.estado = 'confirmado' AND (rs.conversa_id = 0 OR rs.conversa_id = a.conversa_id)
        LEFT JOIN entidades e ON e.id = rs.entidade_id AND e.estado = 'ativa'""",
        ids,
        "m.audio_id",
    ):
        lst = mencoes.setdefault(m["audio_id"], [])
        if not any(x["tipo"] == m["tipo"] and x["valor"] == m["valor"] for x in lst):
            lst.append({"tipo": m["tipo"], "valor": m["valor"], "confere": m["confere"], "entidade": m["entidade"]})
    vozes = {
        r["audio_id"]: {
            "id": r["voz_id"],
            "voz": r["rotulo"],
            "pessoa": r["nome"],
            "sim": r["similaridade"],
            "confere": r["confere_remetente"],
        }
        for r in _por_ids(
            conn,
            """SELECT va.audio_id, va.voz_id, v.rotulo, e.nome, va.similaridade, va.confere_remetente
                FROM voz_audios va JOIN vozes v ON v.id = va.voz_id LEFT JOIN entidades e ON e.id = v.entidade_id""",
            ids,
            "va.audio_id",
        )
    }
    # Fonte sem remetente (nuvem: sem banco do WhatsApp): o lado do balão vem da voz (locutor = titular da conta,
    # interlocutor = as demais); sem voz, "neutro". Só vale na conversa em que nenhum item diz quem enviou.
    lado_voz: dict[int, str] = {}
    conv_ids = sorted({r["conversa_id"] for r in itens_rows if r["conversa_id"] is not None})
    sem_rem: set[int] = set()
    for i in range(0, len(conv_ids), 500):
        lote = conv_ids[i : i + 500]
        sem_rem |= {
            r[0]
            for r in conn.execute(
                f"""SELECT conversa_id FROM audios WHERE conversa_id IN ({",".join("?" * len(lote))})
                    GROUP BY conversa_id
                    HAVING SUM(COALESCE(remetente, '') <> '' OR de_titular IS NOT NULL) = 0""",
                lote,
            )
        }
    for cid in sem_rem:
        por_audio = vozes_mod.na_conversa(conn, cid)["por_audio"]
        for r in itens_rows:
            if r["conversa_id"] == cid and r["tipo"] != "sistema":
                lado_voz[r["id"]] = por_audio[r["id"]]["lado"] if r["id"] in por_audio else "neutro"
    # O que a IA de visão viu em cada item (categorias de `midia_itens`, já sem as marcações negadas): o pacote portátil
    # filtra por aqui ("na imagem"); vai no item para não depender de abrir o anexo.
    na_imagem: dict[int, list[str]] = {}
    for m in _por_ids(conn, "SELECT DISTINCT audio_id, categoria FROM midia_itens", ids, "audio_id"):
        na_imagem.setdefault(m["audio_id"], []).append(m["categoria"])
    from kinsight.rostos.saidas import por_item as rostos_por_item

    rostos = rostos_por_item(conn, ids)  # só pessoas confirmadas pelo analista
    marcas: dict[int, list[str]] = {}
    for t in _por_ids(conn, "SELECT audio_id, tag FROM audio_tags", ids, "audio_id"):
        marcas.setdefault(t["audio_id"], []).append(t["tag"])
    anexos: dict[int, list] = {}
    anexo_rows = _por_ids(conn, "SELECT * FROM anexos", ids, "audio_id")
    extr: dict[int, list] = {}
    for e in _por_ids(
        conn,
        """SELECT anexo_id, tipo, versao, texto, confianca, dados FROM extracoes
                               WHERE em_uso = 1 AND status = 'ok' AND trim(coalesce(texto, '')) != ''""",
        [x["id"] for x in anexo_rows],
        "anexo_id",
    ):
        extr.setdefault(e["anexo_id"], []).append(
            {
                "tipo": e["tipo"],
                "rotulo": ROTULO_EXTRACAO.get(e["tipo"], "Descrição por IA"),
                "motor": e["versao"],
                "texto": _texto_extracao(e),
                "conf": e["confianca"],
                # texto do analista (fala do vídeo transcrita à mão, OCR/PDF corrigido): camada "transcricao_manual"
                **({"manual": 1} if e["versao"] == "analista" and e["tipo"] != "descricao" else {}),
            }
        )
        if e["versao"] == "analista" and e["tipo"] == "fala":  # a fala automática que ela substituiu, outra camada
            auto = conn.execute(
                "SELECT versao, texto, confianca FROM extracoes WHERE anexo_id = ? AND tipo = 'fala' "
                "AND versao != 'analista' AND status = 'ok' AND trim(coalesce(texto, '')) != '' "
                "ORDER BY criado_em DESC, id DESC LIMIT 1",
                (e["anexo_id"],),
            ).fetchone()
            if auto:
                extr[e["anexo_id"]].append(
                    {
                        "tipo": "fala",
                        "rotulo": ROTULO_EXTRACAO.get("fala", "Fala"),
                        "motor": auto["versao"],
                        "texto": auto["texto"],
                        "conf": auto["confianca"],
                    }
                )
    passos = len(anexo_rows) + len(itens_rows)
    for k, x in enumerate(sorted(anexo_rows, key=lambda x: (x["audio_id"], x["seq"]))):
        if progresso:
            progresso(k, passos)
        fora = manter is not None and x["audio_id"] not in manter
        tem_arquivo, fmt = (False, None) if fora else _arquivo(conn, x, "anexos", presenca)
        ex = sorted(extr.get(x["id"], []), key=lambda e: e["tipo"] == "descricao")
        if corte:  # só o leitor ao vivo; pacote e portátil levam o texto inteiro
            for e in ex:
                e["texto"], total = cortar(e["texto"], corte)
                if total:
                    e["total"] = total
        anexos.setdefault(x["audio_id"], []).append(
            {
                "id": x["id"],
                "seq": x["seq"],
                "tipo": x["tipo"],
                "nome": x["nome"],
                "mime": x["mime"],
                "tamanho": x["tamanho"],
                "sha256": x["sha256"],
                "md5": x["md5"],
                "caminho": x["caminho_origem"],
                "url": x["url"],
                "tem_arquivo": tem_arquivo,
                "fmt": fmt,
                "extr": ex,
                **({"vinculo": x["vinculo"]} if abrir and x["vinculo"] else {}),
                **({"google": o} if google and x["vinculo"] == "live" and (o := google.do_video_live(x)) else {}),
            }
        )

    audio_ids = [r["id"] for r in itens_rows if (r["tipo"] or "audio") == "audio"]
    manuais = ids_com_manual_em_uso(conn, audio_ids)  # transcrição em uso escrita pelo analista (etapa 3)
    autos = automaticas_substituidas(conn, audio_ids)

    rem = compartilhar(conn, "remetentes", lambda: Remetentes(conn))
    itens = []
    for k, r in enumerate(itens_rows, len(anexo_rows)):
        if progresso:
            progresso(k, passos)
        tipo = r["tipo"] or "audio"
        # solto ou no zip
        abre = tipo == "audio" and (manter is None or r["id"] in manter)
        audio_tem, audio_fmt = _arquivo(conn, r, "audios", presenca) if abre else (False, None)
        det = _json(r["detalhes"], dict)
        if r["remetente"] and (f := fotos.get(r["remetente"])):
            usadas[r["remetente"]] = f
        it = {
            "id": r["id"],
            "tipo": tipo,
            "fonte": r["fonte_id"],
            "ts": r["ts_local"],
            "de_titular": r["de_titular"],
            "rem": r["remetente"],
            "de": rem.rotulo(r["remetente"], r["remetente_nome"], r["de_titular"]) if tipo != "sistema" else None,
            "texto": r["texto"],
            "transcricao": r["transcricao"],
            **_camada_manual(r["id"], manuais, autos),
            "conf": r["confianca"],
            "st_transc": r["status_transcricao"],
            "duracao": r["duracao"],
            "status": r["status_msg"],
            "estado": r["estado_origem"],
            "apagado": 1 if (r["deleted"] or r["estado_origem"] == "Deleted") else None,
            "encaminhada": r["encaminhada"],
            "resposta": r["resposta_id"],
            "resposta_sem_alvo": (
                1 if (det.get("resposta_sem_alvo") or r["resposta_uid"]) and not r["resposta_id"] else None
            ),
            "msg_uid": r["msg_uid"],
            "origem_id": r["origem_id"],
            "origem": det.get("origem"),
            "decodificador": r["decodificador"],
            "iped_id": r["iped_id"],
            "caminho": r["path"] if not r["msg_uid"] else None,
            "sha256": r["sha256"],
            "md5": r["md5"],
            "repetido": r["n_ocorrencias"] if (r["n_ocorrencias"] or 0) > 1 else None,
            "tem_arquivo": audio_tem,
            "fmt": audio_fmt,
            "mencoes": mencoes.get(r["id"]),
            "voz": vozes.get(r["id"]),
            "lado": lado_voz.get(r["id"]),
            "rostos": rostos.get(r["id"]),
            "na_imagem": sorted(na_imagem[r["id"]]) if r["id"] in na_imagem else None,
            "marcadores": sorted(marcas.get(r["id"], [])),
            "anexos": anexos.get(r["id"]),
        }
        if google and (origem := google(r)):
            it["google"] = origem
        if abrir and (blocos := _blocos(det)):
            it["det"] = blocos
        if r["ia_rel"] is not None:
            it["ia"] = {
                "rel": r["ia_rel"],
                "cats": _json(r["categorias"], list),
                "resumo": r["resumo"],
                "trechos": _json(r["trechos"], list),
                "modelo": r["modelo"],
                "prompt": r["prompt_versao"],
                "herdado": r["herdado_de"],
                "triagem": r["triagem"],
                "triagem_por": r["triagem_por"],
                "triagem_em": r["triagem_em"],
            }
        if (r["rev_nota"] or "").strip():
            it["coment"] = {"texto": r["rev_nota"].strip(), "por": r["rev_por"], "em": r["rev_em"]}
        if r["rev_rel"] is not None or r["verificado"]:
            it["rev"] = {"rel": r["rev_rel"], "verificado": bool(r["verificado"])}
        itens.append({k: v for k, v in it.items() if v not in (None, [], "", False)})
    return itens


def _cabecalho_vazio(conn: sqlite3.Connection, c: sqlite3.Row, fatos: list, dossie: sqlite3.Row | None) -> dict:
    """Cabeçalho de conversa sem itens ativos (fonte fora do caso): os campos da lista, com as contagens zeradas."""
    nome, sub = _nome_conversa(
        c, compartilhar(conn, "nomes_fonte", lambda: dict(conn.execute("SELECT chave, nome_fonte FROM nomes_fonte")))
    )
    return {
        "id": c["id"],
        "nome": nome,
        "sub": sub,
        "tipo": c["tipo"],
        "app": c["app"],
        "jid": c["jid"],
        "conta": None,
        "foto": None,
        "n": 0,
        "analisados": 0,
        "altas": 0,
        "medias": 0,
        "a_triar": 0,
        "fatos": len(fatos),
        "dossie": dossie is not None,
        "ultimo": None,
    }


def conversa(
    conn: sqlite3.Connection,
    conversa_id: int | str,
    abrir: bool = True,
    corte: int | None = None,
    manter: set[int] | None = None,
    *,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    """Todos os itens da conversa com a análise de cada um, e o dossiê, os fatos e a memória da IA. Uma chave de
    coleção (``todos-video``…) devolve a coleção (``colecao``). ``manter``: ver ``_itens``."""
    if col.eh_chave(conversa_id):
        return colecao(conn, conversa_id, abrir, corte, manter, progresso=progresso)
    c = conn.execute("SELECT * FROM conversas WHERE id = ?", (conversa_id,)).fetchone()
    if c is None:
        raise KeyError("Conversa não encontrada.")
    cab = lista(conn, [conversa_id])
    itens_rows = conn.execute(
        f"""SELECT {_CAMPOS_ITEM} {_FROM_ITEM}
        WHERE a.conversa_id = ? AND {ativa()} ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id""",
        (conversa_id,),
    ).fetchall()
    fotos = compartilhar(conn, "fotos", lambda: fotos_perfil.mapa(conn))
    usadas: dict[str, int] = {}
    if f := fotos.get(c["jid"]) or fotos.get(c["numero"] or ""):
        usadas[c["jid"]] = f
    zips: dict[int, dict] = {}
    itens = _itens(conn, itens_rows, fotos, usadas, abrir, corte, zips, manter, progresso)

    dossie = conn.execute("SELECT * FROM dossies WHERE conversa_id = ?", (conversa_id,)).fetchone()
    memoria = conn.execute(
        "SELECT memoria, atualizado_em FROM memorias_conversa WHERE conversa_id = ?", (conversa_id,)
    ).fetchone()
    fatos = [
        {
            "id": f["id"],
            "tipo": f["tipo"],
            "descricao": f["descricao"],
            "quando": f["quando"],
            "valor": f["valor"],
            "partes": json.loads(f["partes"] or "[]"),
            "item": f["audio_id"],
            "trecho": f["trecho"],
            "confere": f["trecho_confere"],
            "estado": f["estado"],
            "nota": f["nota"],
            "decidido_por": f["decidido_por"],
            "decidido_em": f["decidido_em"],
        }
        for f in conn.execute("SELECT * FROM fatos WHERE conversa_id = ? ORDER BY id", (conversa_id,))
    ]
    privadas = (
        _privadas(conn, c, {r["remetente"] for r in itens_rows if r["remetente"] and r["de_titular"] != 1})
        if c["tipo"] == "grupo"
        else {}
    )
    datas = {
        r["id"]: r["modificado_em"]
        for r in _por_ids(conn, "SELECT id, modificado_em FROM fotos_perfil", list(set(usadas.values())))
    }
    return {
        **(cab[0] if cab else _cabecalho_vazio(conn, c, fatos, dossie)),
        "notas": c["notas"],
        "itens": itens,
        **_tabela_zips(zips),
        "fatos": fatos,
        "fotos": usadas,
        "fotos_data": datas,
        "privadas": privadas,
        "membros": _membros(conn, conversa_id) if c["tipo"] == "grupo" else [],
        "dossie": {
            **json.loads(dossie["conteudo"]),
            "modelo": dossie["modelo"],
            "gerado": dossie["gerado_em"],
            "revisado_por": dossie["revisado_por"],
            "revisado_em": dossie["revisado_em"],
        }
        if dossie
        else None,
        "memoria": {**json.loads(memoria["memoria"]), "atualizado": memoria["atualizado_em"]} if memoria else None,
        "perguntas": pg.para_leitor(conn, conversa_id),
    }


def _membros(conn: sqlite3.Connection, conversa_id: int) -> list[dict]:
    """Participantes do grupo segundo a fonte, com os ex-membros do banco do WhatsApp (``ex``); a página conta as
    mensagens de cada um pelos remetentes (``rem``). Datas em ISO UTC."""
    return [
        {
            "nome": m["rotulo"] or m["nome_fonte"] or m["nome_relatorio"] or m["telefone"] or m["identificador"],
            "telefone": m["telefone"],
            "nome_relatorio": m["nome_relatorio"],
            "admin": m["admin"],
            "titular": m["titular"],
            "dono": m["dono"],
            "ex": m["ex"],
            "como_saiu": m["como_saiu"],
            "saiu_em": m["saiu_em"],
            "entrou_em": m["entrou_em"],
            "rem": m["remetentes"],
        }
        for m in mb.da_conversa(conn, [conversa_id])
    ]


def colecao(
    conn: sqlite3.Connection,
    chave: str,
    abrir: bool = True,
    corte: int | None = None,
    manter: set[int] | None = None,
    *,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    """Coleção (todos os vídeos, fotos ou documentos do aparelho): os itens de todas as conversas e dos arquivos do
    aparelho, cada um com a conversa de onde veio (``conv``), a origem e as cópias (mesmo SHA-256)."""
    cab = lista_colecoes(conn, [chave])
    if not cab:
        raise KeyError("Coleção não encontrada.")
    rows = col.itens(conn, chave, _CAMPOS_ITEM, _FROM_ITEM)
    usadas: dict[str, int] = {}
    zips: dict[int, dict] = {}
    fotos = compartilhar(conn, "fotos", lambda: fotos_perfil.mapa(conn))
    itens = _itens(conn, rows, fotos, usadas, abrir, corte, zips, manter, progresso)
    nomes = dict(conn.execute("SELECT chave, nome_fonte FROM nomes_fonte"))
    convs = {r["id"]: r for r in _por_ids(conn, "SELECT * FROM conversas", list({r["conversa_id"] for r in rows}))}
    marcas = [{"id": r["id"], "sha": r["colecao_sha"]} for r in rows]
    col.copias(marcas, "sha")
    for it, r, m in zip(itens, rows, marcas, strict=True):
        cv = convs.get(r["conversa_id"])
        it["conv"] = {"id": cv["id"], "nome": _nome_conversa(cv, nomes)[0], "tipo": cv["tipo"]} if cv else None
        it["orig"] = r["colecao_origem"]
        if m["copias"] > 1:
            it["copias"] = m["copias"]
        if m["copia_de"]:
            it["copia_de"] = m["copia_de"]
    datas = {
        r["id"]: r["modificado_em"]
        for r in _por_ids(conn, "SELECT id, modificado_em FROM fotos_perfil", list(set(usadas.values())))
    }
    return {
        **cab[0],
        "notas": None,
        "itens": itens,
        **_tabela_zips(zips),
        "fatos": [],
        "fotos": usadas,
        "fotos_data": datas,
        "privadas": {},
        "membros": [],
        "dossie": None,
        "memoria": None,
        "perguntas": pg.para_leitor(conn, chave),
    }


def _camada_manual(audio_id: int, manuais: set[int], autos: dict[int, dict]) -> dict:
    """Os campos que separam, no item, a transcrição do analista da automática: ``transc_manual`` marca que o
    ``transcricao`` do item é a do analista; ``transc_auto`` leva a automática que ela substituiu (se houver). O recorte
    (``Recorte``) decide quais camadas saem; sem elas, estes campos não chegam ao pacote."""
    if audio_id not in manuais:
        return {}
    auto = autos.get(audio_id)
    return {"transc_manual": 1, **({"transc_auto": {"t": auto["texto"], "conf": auto["conf"]}} if auto else {})}


def _texto_extracao(e) -> str:
    """Texto em uso da extração; na descrição por IA, sem os itens que ela mesma nega ("arma: não visível")."""
    from kinsight.midia import texto_limpo

    dados = json.loads(e["dados"]) if e["tipo"] == "descricao" and e["dados"] else None
    return (texto_limpo(e["texto"], dados) or "").strip()
