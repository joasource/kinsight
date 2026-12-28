"""A prova, lida ao vivo no caso. O índice só aponta candidatos: aqui se confere de novo a fonte ativa, a duplicata, o
descarte do identificador e a pessoa ativa. Item tem ``#N``, SHA-256 e origem; agenda, membro, PIX, aparelho e pessoa
apontam para a fonte e o registro."""

from __future__ import annotations

import re
import sqlite3

from kinsight.cruzamento import _ocorrencia_de_arquivo
from kinsight.entre_casos import indice, visuais
from kinsight.ingest.google.cruzar import imei14, imeis_ufdr, valores_contas
from kinsight.ingest.sobreposicao import chave_telefone, telefone_da_conta
from kinsight.mcp.formato import referencias, trecho, trecho_em
from kinsight.query import ativa, principal

TRECHO = 160
CAMPOS = ("texto", "transcricao", "midia")


def _prova(registro: str | None = None, fonte: dict | None = None, **item) -> dict:
    vazio = dict.fromkeys(
        ("item", "sha256", "tipo_item", "quando", "conversa_id", "conversa", "remetente", "trecho", "origem", "link")
    )
    return vazio | {"anexos": [], "visuais": [], "fonte": fonte, "registro": registro} | item


def _fonte(conn: sqlite3.Connection, fonte_id: int | None) -> dict | None:
    r = conn.execute("SELECT id, rotulo, sha256 FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
    return dict(r) if r else None


def _itens(
    conn: sqlite3.Connection,
    tz: str,
    onde: str,
    params: tuple,
    limite: int,
    registro: str | None = None,
    trechos: dict[int, str] | None = None,
) -> list[dict]:
    """Os primeiros itens (originais antes das cópias, depois no tempo) que satisfazem ``onde``, de fontes ativas."""
    if limite <= 0:
        return []
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT a.id FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id WHERE {ativa()} AND ({onde}) "
            f"ORDER BY NOT {principal()}, a.ts_epoch, a.id LIMIT ?",
            (*params, limite),
        )
    ]
    refs = referencias(conn, ids, tz)
    com_miniatura = visuais.dos_itens(conn, ids)
    saida = []
    for i in ids:
        r = conn.execute(
            "SELECT a.texto, a.transcricao, a.midia, a.remetente, a.remetente_nome, a.de_titular, a.fonte_id, "
            "coalesce(c.rotulo, c.nome, c.jid) AS conversa FROM audios a "
            "LEFT JOIN conversas c ON c.id = a.conversa_id WHERE a.id = ?",
            (i,),
        ).fetchone()
        ref = refs[i]
        saida.append(
            _prova(
                registro,
                _fonte(conn, r["fonte_id"]),
                item=i,
                sha256=ref["sha256"],
                tipo_item=ref["tipo"],
                quando=ref["quando"],
                conversa_id=ref["conversa_id"],
                conversa=r["conversa"],
                remetente="titular" if r["de_titular"] else r["remetente_nome"] or r["remetente"],
                trecho=(trechos or {}).get(i) or trecho(r["texto"] or r["transcricao"] or r["midia"], TRECHO),
                origem=ref["origem"],
                anexos=ref["anexos"],
                visuais=[x["id"] for x in com_miniatura.get(i, [])],
                link=ref["link"],
            )
        )
    return saida


def _titular(conn, tipo, chave, limite, tz) -> list[dict]:
    if tipo == "telefone":
        onde = "coalesce(app, 'whatsapp') IN ('whatsapp', 'telefone', 'sms') AND cruz_tel(cruz_conta(numero)) = ?"
    else:
        onde = "cruz_email(email) = ?"
    saida: list[dict] = []
    for k in conn.execute(f"SELECT id, numero FROM contas WHERE {onde} ORDER BY id", (chave,)).fetchall():
        registro = f"conta {telefone_da_conta(k['numero']) or k['numero']} do aparelho"
        saida += _itens(conn, tz, "a.conta_id = ?", (k["id"],), limite - len(saida), registro)
    return saida


def _aparelho(conn, tipo, chave, limite, tz) -> list[dict]:
    return [
        _prova(f"IMEI do aparelho {x['modelo'] or ''}".strip(), _fonte(conn, x["fonte_id"]))
        for x in imeis_ufdr(conn).get(chave, [])[:limite]
    ]


def _grupo(conn, tipo, chave, limite, tz) -> list[dict]:
    do_grupo = "c.tipo = 'grupo' AND c.jid = ?"
    if itens := _itens(conn, tz, do_grupo, (chave,), limite):
        return itens
    # grupo sem mensagem: a lista de participantes é o registro
    return [
        _prova(
            f"lista de participantes do grupo {r['conversa']} ({r['n']})",
            _fonte(conn, r["fonte_id"]),
            conversa_id=r["id"],
            conversa=r["conversa"],
        )
        for r in conn.execute(
            "SELECT c.id, coalesce(c.rotulo, c.nome, c.jid) AS conversa, m.fonte_id, count(*) AS n "
            f"FROM conversa_membros m JOIN conversas c ON c.id = m.conversa_id WHERE {do_grupo} "
            f"AND {indice._membro_ativo()} GROUP BY c.id, m.fonte_id ORDER BY c.id, m.fonte_id LIMIT ?",
            (chave, limite),
        )
    ]


def _conversa(conn, tipo, chave, limite, tz) -> list[dict]:
    onde = f"c.tipo = 'individual' AND cruz_tel(c.numero) = ? AND {principal()}"
    return _itens(conn, tz, onde, (chave,), limite)


def _pessoa(conn, tipo, chave, limite, tz, sugerida: bool = False) -> list[dict]:
    do_tipo = {"telefone": "telefone", "cpf": "documento", "cnpj": "documento", "email": "email", "placa": "placa"}
    saida = []
    for r in conn.execute(
        "SELECT i.valor_norm, i.estado, e.estado AS entidade, e.nome, e.id FROM entidade_ids i "
        "JOIN entidades e ON e.id = i.entidade_id WHERE e.estado IN ('ativa', 'sugerida') "
        "AND i.estado IN ('confirmado', 'sugerido') AND i.tipo = ? ORDER BY e.id, i.id",
        (do_tipo.get(tipo),),
    ):
        v = r["valor_norm"]
        v = chave_telefone(v) if tipo == "telefone" else v.upper() if tipo == "placa" else v
        confirmado = r["estado"] == "confirmado"
        if v != chave or confirmado == sugerida or (confirmado and r["entidade"] != "ativa"):
            continue
        # sugestão da IA ou da regra não leva nome
        saida.append(_prova("pessoa sugerida, não confirmada" if sugerida else f"pessoa confirmada: {r['nome']}"))
    return saida[:limite]


def _pessoa_sugerida(conn, tipo, chave, limite, tz) -> list[dict]:
    return _pessoa(conn, tipo, chave, limite, tz, sugerida=True)


def _pix(conn, tipo, chave, limite, tz) -> list[dict]:
    saida = []
    for r in conn.execute(
        "SELECT p.chave, p.tipo_chave, p.numero, p.cpf_cnpj, p.nome, i.arquivo, i.sha256 FROM pix_chaves p "
        "JOIN pix_importacoes i ON i.id = p.importacao_id ORDER BY p.id"
    ):
        if (tipo, chave) in indice.chaves_do_pix(r):
            quem = f"chave PIX consultada de {r['nome']}" if r["nome"] else "chave PIX consultada"
            saida.append(_prova(quem, {"id": None, "rotulo": r["arquivo"], "sha256": r["sha256"]}))
            if len(saida) >= limite:
                break
    return saida


def _conta_google(conn, tipo, chave, limite, tz) -> list[dict]:
    achados = [v for v in valores_contas(conn) if (v.tipo, v.chave) == (tipo, chave)]
    return [_prova(v.rotulo, _fonte(conn, v.fonte_id)) for v in achados[:limite]]


def _arquivo(conn, tipo, chave, limite, tz) -> list[dict]:
    regra = _ocorrencia_de_arquivo(False)
    email = "coalesce(a.app, '') = 'email'"
    hashes = (chave, chave.lower())  # gravado como a fonte trouxe; assim o índice do hash é usado
    onde = (
        f"{regra} AND ((a.sha256 IN (?, ?) AND NOT ({email} AND a.tipo = 'imagem')) OR a.id IN ("
        "SELECT x.audio_id FROM anexos x WHERE x.sha256 IN (?, ?) AND x.tipo != 'figurinha' "
        f"AND coalesce(x.tamanho, 1) > 0 AND NOT ({email} AND x.tipo = 'imagem')))"
    )
    saida = _itens(conn, tz, onde, hashes * 2, limite)
    da_chave = {x["id"] for p in saida for x in p["anexos"] if (x["sha256"] or "").upper() == chave}
    for p in saida:
        p["visuais"].sort(key=lambda i: i not in da_chave)  # estável: os demais seguem na ordem do item
    return saida


def _citado(conn, tipo, chave, limite, tz) -> list[dict]:
    if tipo == "imei":  # citado com 14 ou 15 dígitos: a chave são os 14 primeiros
        valor, params = "i.valor_norm >= ? AND i.valor_norm < ?", (chave, chave + ":")
    else:
        valor, params = "i.valor_norm = ?", (chave,)
    filtro = (
        f"i.tipo = ? AND {valor} AND (i.tipo, i.valor_norm) NOT IN "
        "(SELECT tipo, valor_norm FROM identificadores_decisoes WHERE decisao = 'descartado')"
    )
    ocorrencias = conn.execute(
        "SELECT i.audio_id, i.valor_norm, i.campo, i.inicio, i.fim FROM identificadores i "
        f"JOIN audios a ON a.id = i.audio_id WHERE {filtro} AND {ativa()} AND {principal()} "
        "ORDER BY a.ts_epoch, a.id, i.campo, i.inicio LIMIT ?",
        (tipo, *params, limite * 4),
    ).fetchall()
    trechos: dict[int, str] = {}
    for o in ocorrencias:
        if (
            o["audio_id"] in trechos
            or o["campo"] not in CAMPOS
            or (tipo == "imei" and imei14(o["valor_norm"]) != chave)
        ):
            continue
        texto = conn.execute(f"SELECT {o['campo']} FROM audios WHERE id = ?", (o["audio_id"],)).fetchone()[0]
        trechos[o["audio_id"]] = trecho_em(texto, o["inicio"], o["fim"], TRECHO)
        if len(trechos) >= limite:
            break
    if not trechos:
        return []
    marcas = ",".join("?" * len(trechos))
    return _itens(conn, tz, f"a.id IN ({marcas})", tuple(trechos), limite, trechos=trechos)


def _membro(conn, tipo, chave, limite, tz) -> list[dict]:
    return [
        _prova(
            f"membro do grupo {r['conversa']} ({r['identificador']})",
            _fonte(conn, r["fonte_id"]),
            conversa_id=r["conversa_id"],
            conversa=r["conversa"],
        )
        for r in conn.execute(
            "SELECT m.conversa_id, m.identificador, m.fonte_id, coalesce(c.rotulo, c.nome, c.jid) AS conversa "
            "FROM conversa_membros m JOIN conversas c ON c.id = m.conversa_id "
            f"WHERE cruz_tel(m.telefone) = ? AND {indice._membro_ativo()} ORDER BY m.conversa_id, m.identificador "
            "LIMIT ?",
            (chave, limite),
        )
    ]


def _agenda(conn, tipo, chave, limite, tz) -> list[dict]:
    f = {"telefone": "cruz_tel", "email": "cruz_email"}.get(tipo)
    if not f:
        return []
    return [
        _prova(f"contato “{r['nome'] or 'sem nome'}” ({r['valor']})", _fonte(conn, r["fonte_id"]))
        for r in conn.execute(
            "SELECT c.nome, c.fonte_id, i.valor FROM contato_ids i JOIN contatos c ON c.id = i.contato_id "
            f"WHERE i.tipo = ? AND {f}(i.valor_norm) = ? AND {ativa('c.fonte_id')} ORDER BY c.id, i.valor_norm LIMIT ?",
            (tipo, chave, limite),
        )
    ]


_POR_PAPEL = {
    "titular": _titular,
    "aparelho": _aparelho,
    "grupo": _grupo,
    "conversa": _conversa,
    "pessoa": _pessoa,
    "pessoa_sugerida": _pessoa_sugerida,
    "pix": _pix,
    "conta_google": _conta_google,
    "arquivo": _arquivo,
    "citado": _citado,
    "membro": _membro,
    "agenda": _agenda,
}


def provas(conn: sqlite3.Connection, tipo: str, chave: str, papel: str, *, tz: str, limite: int = 3) -> list[dict]:
    """Até ``limite`` provas vivas de que a chave tem esse papel no caso. Lista vazia: o índice está velho.

    ``conn`` precisa das funções do índice (vem assim de ``elegiveis.examinar``)."""
    if tipo == "imei" and not re.fullmatch(r"\d{14}", chave):
        return []
    return _POR_PAPEL[papel](conn, tipo, chave, limite, tz)
