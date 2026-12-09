"""Exportar: as linhas de cada domínio, pela chave natural, e a gravação do .zip com o manifesto."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

from kinsight.db import SCHEMA_VERSION, now_iso
from kinsight.resultados.base import _CHAVE_ITEM, _NOME_RECORTE, BLOCO, DOMINIOS, FORMATO, Etapa, _colunas, _nada
from kinsight.versao import VERSAO_COMPLETA


def _linhas_transcricoes(conn: sqlite3.Connection) -> Iterator[dict]:
    cols = _colunas(conn, "transcricoes", ("id", "audio_id", "herdado_de"))
    sel = ", ".join(f"t.{c}" for c in cols)
    for r in conn.execute(
        f"""SELECT f.sha256 AS fonte, {_CHAVE_ITEM} AS item, {sel}, hf.sha256 AS h_fonte,
                   COALESCE(h.origem_id, CASE WHEN h.iped_id IS NOT NULL THEN 'iped:' || h.iped_id END) AS h_item
            FROM transcricoes t
            JOIN audios a ON a.id = t.audio_id JOIN fontes f ON f.id = a.fonte_id
            LEFT JOIN audios h ON h.id = t.herdado_de LEFT JOIN fontes hf ON hf.id = h.fonte_id
            WHERE t.versao != 'iped' AND f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL
            ORDER BY f.sha256, {_CHAVE_ITEM}, t.versao"""
    ):
        d = dict(r)
        h = (d.pop("h_fonte"), d.pop("h_item"))
        d["herdado"] = list(h) if h[0] and h[1] else None
        yield d


def _linhas_extracoes(conn: sqlite3.Connection) -> Iterator[dict]:
    cols = _colunas(conn, "extracoes", ("id", "anexo_id", "herdado_de"))
    sel = ", ".join(f"e.{c}" for c in cols)
    # "sem_arquivo" e "erro" são o estado daquele computador (disco desmontado, falha), não um resultado: ficam fora.
    for r in conn.execute(
        f"""SELECT f.sha256 AS fonte, {_CHAVE_ITEM} AS item, x.seq AS seq, x.sha256 AS anexo_sha256, {sel},
                   hf.sha256 AS h_fonte,
                   COALESCE(ha.origem_id, CASE WHEN ha.iped_id IS NOT NULL THEN 'iped:' || ha.iped_id END) AS h_item,
                   hx.seq AS h_seq
            FROM extracoes e
            JOIN anexos x ON x.id = e.anexo_id JOIN audios a ON a.id = x.audio_id JOIN fontes f ON f.id = a.fonte_id
            LEFT JOIN anexos hx ON hx.id = e.herdado_de LEFT JOIN audios ha ON ha.id = hx.audio_id
            LEFT JOIN fontes hf ON hf.id = ha.fonte_id
            WHERE e.status NOT IN ('sem_arquivo', 'erro') AND f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL
            ORDER BY f.sha256, {_CHAVE_ITEM}, x.seq, e.tipo, e.versao"""
    ):
        d = dict(r)
        h = (d.pop("h_fonte"), d.pop("h_item"), d.pop("h_seq"))
        d["herdado"] = list(h) if h[0] and h[1] and h[2] is not None else None
        yield d


def _linhas_classificacoes(conn: sqlite3.Connection) -> Iterator[dict]:
    """Uma linha por item classificado, com categorias, menções e a descrição da análise que o classificou (perfil,
    modelo, versão do prompt): a origem do resultado viaja junto. Sem ``triagem*`` (revisão do analista) e sem blocos
    (pedidos e respostas brutos; ids que só valem no banco de origem)."""
    mencoes: dict[int, list[dict]] = {}
    for r in conn.execute("SELECT audio_id, tipo, valor, valor_norm, confere FROM mencoes ORDER BY audio_id, id"):
        mencoes.setdefault(r[0], []).append({"tipo": r[1], "valor": r[2], "valor_norm": r[3], "confere": r[4]})
    cats: dict[int, list[str]] = {}
    for r in conn.execute("SELECT audio_id, categoria FROM llm_item_categorias ORDER BY audio_id, categoria"):
        cats.setdefault(r[0], []).append(r[1])
    for r in conn.execute(
        f"""SELECT a.id AS aid, f.sha256 AS fonte, {_CHAVE_ITEM} AS item, l.relevancia, l.categorias, l.resumo,
                   l.trechos, l.trechos_ok, l.texto_hash, l.atualizado_em,
                   hf.sha256 AS h_fonte,
                   COALESCE(h.origem_id, CASE WHEN h.iped_id IS NOT NULL THEN 'iped:' || h.iped_id END) AS h_item,
                   n.iniciado_em AS n_iniciado_em, n.perfil AS n_perfil, n.provedor AS n_provedor,
                   n.modelo AS n_modelo, n.remoto AS n_remoto, n.prompt_versao AS n_prompt_versao,
                   n.contexto_hash AS n_contexto_hash
            FROM llm_itens l
            JOIN audios a ON a.id = l.audio_id JOIN fontes f ON f.id = a.fonte_id
            LEFT JOIN analises n ON n.id = l.analise_id
            LEFT JOIN audios h ON h.id = l.herdado_de LEFT JOIN fontes hf ON hf.id = h.fonte_id
            WHERE f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL
            ORDER BY f.sha256, {_CHAVE_ITEM}"""
    ):
        d = dict(r)
        aid = d.pop("aid")
        h = (d.pop("h_fonte"), d.pop("h_item"))
        d["herdado"] = list(h) if h[0] and h[1] else None
        n = {k[2:]: d.pop(k) for k in [k for k in d if k.startswith("n_")]}
        d["analise"] = n if n.get("iniciado_em") else None
        d["categorias_itens"] = cats.get(aid, [])
        d["mencoes"] = mencoes.get(aid, [])
        yield d


_DECISOES_SQL = {
    "ajuste": "SELECT audio_id, campo, acao, tipo, valor, valor_norm, original, origem, por, em "
    "FROM llm_ajustes ORDER BY id",
    "triagem": "SELECT audio_id, triagem AS estado, triagem_por AS por, triagem_em AS em FROM llm_itens "
    "WHERE triagem IS NOT NULL",
    "revisao": "SELECT audio_id, relevancia, verificado, nota, usuario, atualizado_em FROM revisoes",
    "tag": "SELECT audio_id, tag FROM audio_tags",
    # fato que o analista confirmou/descartou; o fato em si viaja no domínio ``fatos`` (sempre como sugerido)
    "fato": "SELECT audio_id, tipo AS fato_tipo, descricao, estado, nota, decidido_por, decidido_em FROM fatos "
    "WHERE estado != 'sugerido'",
}
# definição dos marcadores (cor, comentário, tecla): não pertence a nenhum item, viaja com fonte/item vazios
_MARCADORES_SQL = "SELECT nome, cor, comentario, tecla, criado_por, criado_em FROM marcadores ORDER BY nome"


def _total_decisoes(conn: sqlite3.Connection) -> int:
    # ajustes de descarte não contam: não viajam, são recalculados no destino
    return (
        sum(
            conn.execute(
                f"SELECT count(*) FROM ({sql}) WHERE COALESCE(origem, '') != 'descarte'"
                if "origem" in sql
                else f"SELECT count(*) FROM ({sql})"
            ).fetchone()[0]
            for sql in _DECISOES_SQL.values()
        )
        + conn.execute("SELECT count(*) FROM marcadores").fetchone()[0]
        + conn.execute("SELECT count(*) FROM fios WHERE estado != 'pendente'").fetchone()[0]
    )


def _linhas_decisoes(conn: sqlite3.Connection) -> Iterator[dict]:
    """Uma linha por decisão do analista: ``ajuste`` (llm_ajustes), ``triagem`` (confirmou/ajustou/descartou o
    resultado da IA) e ``revisao`` (relevância e nota). Os ajustes com ``origem='descarte'`` não vão: são o efeito de
    descartar e o destino os recalcula a partir da triagem."""
    chave = {
        r[0]: (r[1], r[2])
        for r in conn.execute(
            f"""SELECT a.id, f.sha256, {_CHAVE_ITEM} FROM audios a JOIN fontes f ON f.id = a.fonte_id
                WHERE f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL"""
        )
    }
    saida: list[dict] = []
    for tipo, sql in _DECISOES_SQL.items():
        for r in conn.execute(sql):
            d = dict(r)
            k = chave.get(d.pop("audio_id"))
            if k is None or d.get("origem") == "descarte":
                continue
            saida.append({"fonte": k[0], "item": k[1], "tipo": tipo, "dados": d})
    for r in conn.execute(_MARCADORES_SQL):
        saida.append({"fonte": "", "item": "", "tipo": "marcador", "dados": dict(r)})
    # decisão sobre fio: sem item, presa à conversa (conta + JID) e ao texto_norm
    for r in conn.execute(
        f"""SELECT {_CONVERSA_SQL}, x.texto_norm, x.estado, x.nota, x.decidido_por, x.decidido_em
            FROM fios x {_CONVERSA_JOIN.format(t="x")} WHERE x.estado != 'pendente'"""
    ):
        saida.append({"fonte": "", "item": "", "tipo": "fio", "dados": dict(r)})
    saida.sort(key=lambda x: (x["fonte"], x["item"], x["tipo"], json.dumps(x["dados"], sort_keys=True)))
    yield from saida


def _linhas_fatos(conn: sqlite3.Connection) -> Iterator[dict]:
    """Um fato por linha, preso ao item em que a citação aparece. Sem estado, nota nem decisão (isso é do domínio
    ``decisoes``), sem ``chave`` (recalculada no destino com os ids de lá) e sem ``sintese_ia_id`` (o pedido guarda as
    mensagens da conversa e não viaja)."""
    for r in conn.execute(
        f"""SELECT f.sha256 AS fonte, {_CHAVE_ITEM} AS item, x.tipo, x.descricao, x.quando, x.valor, x.valor_num,
                   x.partes, x.trecho, x.trecho_llm, x.criado_em
            FROM fatos x JOIN audios a ON a.id = x.audio_id JOIN fontes f ON f.id = a.fonte_id
            WHERE f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL
            ORDER BY f.sha256, {_CHAVE_ITEM}, x.tipo, x.descricao"""
    ):
        yield dict(r)


def _linhas_temas(conn: sqlite3.Connection) -> Iterator[dict]:
    """Um tema por linha, com os itens-membro pela chave natural (fonte + item) e a similaridade de cada um. Tema sem
    nenhum membro com chave não sai: não teria a que se prender no destino."""
    for t in conn.execute(
        "SELECT id, nome, descricao, nome_origem, coesao, criado_em FROM temas ORDER BY id"
    ).fetchall():
        membros = [
            {"fonte": r["fonte"], "item": r["item"], "similaridade": r["similaridade"]}
            for r in conn.execute(
                f"""SELECT f.sha256 AS fonte, {_CHAVE_ITEM} AS item, ta.similaridade
                    FROM tema_audios ta JOIN audios a ON a.id = ta.audio_id JOIN fontes f ON f.id = a.fonte_id
                    WHERE ta.tema_id = ? AND f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL
                    ORDER BY f.sha256, {_CHAVE_ITEM}""",
                (t["id"],),
            )
        ]
        if membros:
            yield {
                "nome": t["nome"],
                "descricao": t["descricao"],
                "nome_origem": t["nome_origem"],
                "coesao": t["coesao"],
                "criado_em": t["criado_em"],
                "membros": membros,
            }


_CONVERSA_SQL = "ct.numero AS conta, c.jid AS jid"
_CONVERSA_JOIN = "JOIN conversas c ON c.id = {t}.conversa_id JOIN contas ct ON ct.id = c.conta_id"


def _chaves_itens(conn: sqlite3.Connection) -> dict[int, list[str]]:
    """id local do item → [sha256 da fonte, item], para trocar ids por chaves naturais dentro de JSON."""
    return {
        r[0]: [r[1], r[2]]
        for r in conn.execute(
            f"""SELECT a.id, f.sha256, {_CHAVE_ITEM} FROM audios a JOIN fontes f ON f.id = a.fonte_id
                WHERE f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL"""
        )
    }


def _ids_para_chaves(ids, chaves: dict[int, list[str]]) -> list[list[str]]:
    return [chaves[i] for i in ids or [] if i in chaves]


def _linhas_dossies(conn: sqlite3.Connection) -> Iterator[dict]:
    """Um dossiê por conversa (conta + JID). Os ``audios`` de cada entrada viram chaves (fonte, item); a revisão e a
    nota do analista não vão. O ``entrada_hash`` segue junto: se o material daqui for outro, o dossiê aparece como
    desatualizado, como qualquer resultado de outro computador."""
    chaves = _chaves_itens(conn)
    for r in conn.execute(
        f"""SELECT {_CONVERSA_SQL}, d.conteudo, d.entrada_hash, d.modelo, d.itens, d.refs_invalidas, d.gerado_em
            FROM dossies d {_CONVERSA_JOIN.format(t="d")} ORDER BY ct.numero, c.jid"""
    ):
        d = dict(r)
        try:
            cont = json.loads(d["conteudo"])
        except (TypeError, ValueError):
            continue
        for lista in cont.values():
            if isinstance(lista, list):
                for e in lista:
                    if isinstance(e, dict):
                        e["audios"] = _ids_para_chaves(e.get("audios"), chaves)
        d["conteudo"] = cont
        yield d


def _linhas_fios(conn: sqlite3.Connection) -> Iterator[dict]:
    """Um fio por linha (conversa + ``texto_norm``). Chega ``pendente``: o estado e a nota são decisão do analista e
    viajam na caixa ``decisoes``."""
    chaves = _chaves_itens(conn)
    for r in conn.execute(
        f"""SELECT {_CONVERSA_SQL}, x.texto, x.texto_norm, x.situacao, x.audio_inicio, x.audio_fim, x.audios,
                   x.atualizado_em
            FROM fios x {_CONVERSA_JOIN.format(t="x")} ORDER BY ct.numero, c.jid, x.texto_norm"""
    ):
        d = dict(r)
        d["audio_inicio"] = chaves.get(d["audio_inicio"])
        d["audio_fim"] = chaves.get(d["audio_fim"])
        try:
            d["audios"] = _ids_para_chaves(json.loads(d["audios"] or "[]"), chaves)
        except (TypeError, ValueError):
            d["audios"] = []
        yield d


def _linhas_vozes(conn: sqlite3.Connection) -> Iterator[dict]:
    for r in conn.execute(
        f"""SELECT f.sha256 AS fonte, {_CHAVE_ITEM} AS item, v.modelo, v.vetor, v.fala_s, v.situacao, v.criado_em
            FROM voz_vetores v JOIN audios a ON a.id = v.audio_id JOIN fontes f ON f.id = a.fonte_id
            WHERE f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL
            ORDER BY f.sha256, {_CHAVE_ITEM}"""
    ):
        d = dict(r)
        d["vetor"] = base64.b64encode(d["vetor"]).decode("ascii") if d["vetor"] else None
        yield d


def _linhas_rostos(conn: sqlite3.Connection, anexar: dict[str, Path] | None = None) -> Iterator[dict]:
    """Uma linha por arquivo examinado (SHA-256 + motor), com os rostos, de onde veio (anexos e fotos de perfil, pela
    chave natural) e o nome dos recortes. Fora: grupos, sugestões, buscas e as marcas do analista (``marca*``). Os
    arquivos de recorte/quadro são anotados em ``anexar`` (sha → caminho) para o pacote levá-los, só se o SHA-256 do
    arquivo no disco confere com o registrado."""
    from kinsight.midia import pasta_do_caso
    from kinsight.rostos.deteccao import PASTA_ROSTOS

    pasta = pasta_do_caso(conn)
    base = (pasta / PASTA_ROSTOS).resolve()

    def arquivo(rel: str | None, sha: str | None) -> tuple[str | None, str | None]:
        if not rel or not sha or anexar is None:
            return None, None
        p = (pasta / rel).resolve()
        if not (p.is_relative_to(base) and p.is_file()):
            return None, None
        if sha.lower() not in anexar:
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            if h != sha.lower():
                return None, None
            anexar[h] = p
        return rel, sha.lower()

    cols_a = _colunas(conn, "rosto_arquivos", ("id",))
    cols_r = _colunas(conn, "rostos", ("id", "arquivo_id", "marca", "marcado_por", "marcado_em"))
    for ra in conn.execute("SELECT * FROM rosto_arquivos WHERE status != 'erro' ORDER BY sha256, motor"):
        origens = []
        for o in conn.execute(
            f"""SELECT f.sha256 AS fonte, {_CHAVE_ITEM} AS item, x.seq AS seq, x.sha256 AS anexo_sha256
                FROM rosto_origens o JOIN anexos x ON x.id = o.anexo_id JOIN audios a ON a.id = x.audio_id
                JOIN fontes f ON f.id = a.fonte_id
                WHERE o.arquivo_id = ? AND f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL
                ORDER BY f.sha256, {_CHAVE_ITEM}, x.seq""",
            (ra["id"],),
        ):
            origens.append(dict(o))
        fotos = [
            dict(o)
            for o in conn.execute(
                """SELECT f.sha256 AS fonte, p.app, p.chave FROM rosto_origens o
                   JOIN fotos_perfil p ON p.id = o.foto_id JOIN fontes f ON f.id = p.fonte_id
                   WHERE o.arquivo_id = ? AND f.sha256 IS NOT NULL ORDER BY f.sha256, p.app, p.chave""",
                (ra["id"],),
            )
        ]
        rostos = []
        for r in conn.execute(f"SELECT {', '.join(cols_r)} FROM rostos WHERE arquivo_id = ? ORDER BY seq", (ra["id"],)):
            d = dict(r)
            d["vetor"] = base64.b64encode(d["vetor"]).decode("ascii")
            d["recorte"], d["recorte_sha256"] = arquivo(d["recorte"], d["recorte_sha256"])
            d["quadro"], d["quadro_sha256"] = arquivo(d["quadro"], d["quadro_sha256"])
            rostos.append(d)
        yield {c: ra[c] for c in cols_a} | {"origens": origens, "fotos": fotos, "rostos": rostos}


def _linhas_embeddings(conn: sqlite3.Connection) -> Iterator[dict]:
    for r in conn.execute(
        f"""SELECT f.sha256 AS fonte, {_CHAVE_ITEM} AS item, t.modelo, t.seq, t.inicio, t.fim, t.texto_hash, t.vetor
            FROM emb_trechos t JOIN audios a ON a.id = t.audio_id JOIN fontes f ON f.id = a.fonte_id
            WHERE f.sha256 IS NOT NULL AND {_CHAVE_ITEM} IS NOT NULL
            ORDER BY f.sha256, {_CHAVE_ITEM}, t.modelo, t.seq"""
    ):
        d = dict(r)
        d["vetor"] = base64.b64encode(d["vetor"]).decode("ascii")
        yield d


_EXPORTADORES: dict[str, Callable[[sqlite3.Connection], Iterator[dict]]] = {
    "transcricoes": _linhas_transcricoes,
    "extracoes": _linhas_extracoes,
    "classificacoes": _linhas_classificacoes,
    "fatos": _linhas_fatos,
    "temas": _linhas_temas,
    "dossies": _linhas_dossies,
    "fios": _linhas_fios,
    "decisoes": _linhas_decisoes,
    "vozes": _linhas_vozes,
    "rostos": _linhas_rostos,
    "embeddings": _linhas_embeddings,
}


# O que nunca viaja por regra não é "registro que ficou de fora": a transcrição do IPED vem da fonte, não da análise.
# Sem isto, todo caso do IPED avisava "N registros de transcricoes ficaram de fora" (um por áudio) a cada exportação.
_SO_O_QUE_VIAJA = {"transcricoes": "WHERE versao != 'iped'"}

_SEM_CHAVE = "fonte sem SHA-256 ou item sem id na fonte"
# Por que um registro pode ficar de fora, domínio a domínio (o aviso da exportação dizia a de OCR para todos).
_CAUSA_FORA = {
    "transcricoes": _SEM_CHAVE,
    "extracoes": f"resultado 'sem arquivo' ou 'erro', {_SEM_CHAVE}",
    "classificacoes": _SEM_CHAVE,
    "fatos": _SEM_CHAVE,
    "temas": f"tema sem nenhum item com chave natural ({_SEM_CHAVE})",
    "dossies": "conteúdo do dossiê ilegível",
    "fios": "fio que não pôde ser lido",
    "decisoes": f"decisão sobre item sem chave natural ({_SEM_CHAVE})",
    "vozes": _SEM_CHAVE,
    "rostos": "arquivo examinado com resultado 'erro'",
    "embeddings": _SEM_CHAVE,
}


def aviso_fora_do_pacote(dominio: str, n: int) -> str:
    return f"{n} registro(s) de {dominio} ficaram de fora ({_CAUSA_FORA[dominio]})."


def _fontes_do_caso(conn: sqlite3.Connection) -> list[dict]:
    return [
        {
            "sha256": r["sha256"],
            "tipo": r["tipo"],
            "rotulo": r["rotulo"],
            "arquivo": Path(r["caminho"]).name if r["caminho"] else None,
            "itens": r["itens"],
        }
        for r in conn.execute(
            "SELECT sha256, tipo, rotulo, caminho, itens FROM fontes WHERE sha256 IS NOT NULL ORDER BY id"
        )
    ]


def _gravar_jsonl(zf: zipfile.ZipFile, nome: str, linhas: Iterator[dict]) -> tuple[int, str]:
    zi = zipfile.ZipInfo(nome, date_time=time.localtime()[:6])  # type: ignore[arg-type]
    zi.compress_type = zipfile.ZIP_DEFLATED
    h = hashlib.sha256()
    n = 0
    with zf.open(zi, "w", force_zip64=True) as z:
        for d in linhas:
            b = (json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            h.update(b)
            z.write(b)
            n += 1
    return n, h.hexdigest()


def exportar(
    conn: sqlite3.Connection,
    destino: Path,
    dominios: list[str],
    *,
    caso: str,
    usuario: str | None = None,
    etapa: Etapa = _nada,
) -> dict:
    """Grava ``resultados-<caso>-<data>.zip`` em ``destino`` com os domínios pedidos. Devolve o resumo."""
    dominios = [d for d in DOMINIOS if d in dominios]
    if not dominios:
        raise ValueError("Escolha ao menos um tipo de resultado para levar.")
    destino.mkdir(parents=True, exist_ok=True)
    stamp = now_iso().replace(":", "").replace("-", "")[:15]
    nome = f"resultados-{_slug(caso)}-{stamp}.zip"
    final = destino / nome
    tmp = destino / (nome + ".parcial")
    contagens: dict[str, int] = {}
    arquivos: dict[str, dict] = {}
    sem_chave: dict[str, int] = {}
    with zipfile.ZipFile(tmp, "w") as zf:
        for d in dominios:
            etapa(f"Gravando {DOMINIOS[d].titulo.lower()}")
            anexar: dict[str, Path] = {}
            fonte = _linhas_rostos(conn, anexar) if d == "rostos" else _EXPORTADORES[d](conn)
            n, sha = _gravar_jsonl(zf, f"{d}.jsonl", fonte)
            for h, caminho in sorted(anexar.items()):  # recortes e quadros, nomeados pelo próprio SHA-256
                zf.write(caminho, _NOME_RECORTE + h, compress_type=zipfile.ZIP_STORED)
                arquivos[_NOME_RECORTE + h] = {"sha256": h, "linhas": None}
            total = (
                _total_decisoes(conn)
                if d == "decisoes"
                else conn.execute(f"SELECT count(*) FROM {DOMINIOS[d].tabela} {_SO_O_QUE_VIAJA.get(d, '')}").fetchone()[
                    0
                ]
            )
            contagens[d] = n
            arquivos[f"{d}.jsonl"] = {"sha256": sha, "linhas": n}
            sem_chave[d] = max(total - n, 0)
        manifesto = {
            "formato": FORMATO,
            "gerado_em": now_iso(),
            "gerado_por": usuario,
            "kinsight": VERSAO_COMPLETA,
            "schema": SCHEMA_VERSION,
            "caso": caso,
            "computador": os.uname().nodename,
            "dominios": dominios,
            "fontes": _fontes_do_caso(conn),
            "arquivos": arquivos,
        }
        zf.writestr("manifesto.json", json.dumps(manifesto, ensure_ascii=False, indent=2))
    os.replace(tmp, final)
    h = hashlib.sha256()
    with open(final, "rb") as f:
        while b := f.read(BLOCO):
            h.update(b)
    return {
        "arquivo": str(final),
        "nome": nome,
        "tamanho": final.stat().st_size,
        "sha256": h.hexdigest(),
        "linhas": contagens,
        "fora_do_pacote": sem_chave,
    }


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-") or "caso"
