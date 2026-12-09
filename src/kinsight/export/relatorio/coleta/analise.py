"""O que o analista e a IA produziram: marcados, síntese, pessoas, contas, rostos e ajustes."""

from __future__ import annotations

import sqlite3

from kinsight import sintese as st
from kinsight.entidades import listar as listar_entidades
from kinsight.query import (
    ativa,
)

from .base import Dados, _no_filtro, _valor_id, nome_conta


def _marcados(conn: sqlite3.Connection, d: Dados, nomes: list[str]) -> dict[str, set[int]]:
    """Itens (das fontes ativas e no escopo) com cada marcador escolhido; marcador sem item no escopo fica."""
    from kinsight import marcadores as mk

    if not nomes:
        return {}
    todos = {m["nome"]: m for m in mk.listar(conn)}
    if faltam := [n for n in nomes if n not in todos]:
        raise ValueError(f"Marcador não encontrado: {', '.join(faltam)}")
    out: dict[str, set[int]] = {}
    for nome in dict.fromkeys(nomes):
        m = todos[nome]
        d.marcadores.append({"nome": nome, "cor": m["cor"], "comentario": m["comentario"], "itens": []})
        out[nome] = {
            r[0]
            for r in conn.execute(
                f"SELECT a.id, a.conversa_id FROM audio_tags t JOIN audios a ON a.id = t.audio_id "
                f"WHERE t.tag = ? AND {ativa()}",
                (nome,),
            )
            if _no_filtro(d, r[1])
        }
    return out


def _ordem_marcados(d: Dados, marcados: dict[str, set[int]]) -> None:
    """Os itens de cada marcador na ordem do Anexo I (cronológica), e os marcadores de cada item."""
    for m in d.marcadores:
        m["itens"] = [i for i in d.audios if i in marcados[m["nome"]]]
    for a in d.audios.values():
        a["marcadores"] = [m["nome"] for m in d.marcadores if a["id"] in marcados[m["nome"]]]


def _sintese(conn: sqlite3.Connection, d: Dados, citados: set[int]) -> None:
    """Dossiês, fatos, linha do tempo, fios e temas (a síntese da IA), juntando os itens que eles citam."""
    so_revisado = d.so_revisado

    # Dossiês (só das conversas com itens das fontes ativas)
    for r in conn.execute(f"""SELECT conversa_id, revisado_por FROM dossies d WHERE EXISTS
                              (SELECT 1 FROM audios a WHERE a.conversa_id = d.conversa_id AND {ativa()})
                              ORDER BY conversa_id"""):
        if not _no_filtro(d, r["conversa_id"]) or (so_revisado and not r["revisado_por"]):
            continue
        ds = st.ver_dossie(conn, r["conversa_id"])
        ds.pop("fatos", None)
        conteudo = ds["dossie"]
        fora = set(ds.pop("refs_fora", None) or [])  # dossiê gerado antes de a fonte sair: some a referência
        for s in ("sintese", "pessoas", "cronologia", "pontos_atencao"):
            for e in conteudo.get(s) or []:
                if fora and e.get("audios"):
                    e["audios"] = [a for a in e["audios"] if a not in fora]
                citados.update(e.get("audios") or [])
        d.dossies.append(ds)
    # os dossiês mais relevantes primeiro (mesma ordem da interface)
    ordem = {x["conversa_id"]: i for i, x in enumerate(st.listar_dossies(conn, verificar=False))}
    d.dossies.sort(key=lambda x: ordem.get(x["conversa"]["id"], 1 << 30))

    # Fatos
    todos = st.listar_fatos(conn, estado="confirmado" if so_revisado else None, limite=1_000_000)["itens"]
    d.fatos = [f for f in todos if _no_filtro(d, f["conversa_id"])]
    citados.update(f["audio_id"] for f in d.fatos)

    # Linha do tempo
    lt = st.linha_do_tempo(conn, so_confirmados=so_revisado, incluir_audios=True, limite=1_000_000)["itens"]
    d.linha_do_tempo = [e for e in lt if _no_filtro(d, e["conversa_id"])]
    citados.update(e["audio_id"] for e in d.linha_do_tempo)

    # Fios que continuam pendentes
    fios = st.listar_fios(conn, situacao="aberto")
    d.fios = [
        f
        for f in fios
        if _no_filtro(d, f["conversa_id"])
        and (f["estado"] == "acompanhar" if so_revisado else f["estado"] in ("pendente", "acompanhar"))
    ]
    citados.update(f["audio_inicio"] for f in d.fios if f["audio_inicio"])

    # Temas (só no relatório do caso inteiro)
    if not d.conversas_filtro:
        d.temas = st.listar_temas(conn)


def _pessoas(conn: sqlite3.Connection, d: Dados) -> None:
    """Pessoas cadastradas (ativas) e identificadores confirmados."""
    for e in listar_entidades(conn):
        ids = [
            dict(x)
            for x in conn.execute(
                "SELECT tipo, valor, valor_norm FROM entidade_ids WHERE entidade_id = ? AND estado = 'confirmado' "
                "ORDER BY tipo, valor",
                (e["id"],),
            )
        ]
        d.pessoas.append(
            {
                "id": e["id"],
                "tipo": e["tipo"],
                "nome": e["nome"],
                "alvo": e["alvo"],
                "descricao": e["descricao"],
                "origem": e["origem"],
                "identificadores": [f"{i['tipo']}: {_valor_id(i)}" for i in ids if i["tipo"] != "nome"],
                "citacoes": e["n_citacoes"],
                "conversas": e["n_conversas"],
            }
        )


def _contas(conn: sqlite3.Connection, d: Dados) -> None:
    """Contas dos aparelhos nas fontes ativas, com quem as usa segundo a pessoa confirmada ou o próprio material."""
    if not d.mensagens:
        return
    donos = {
        r["valor_norm"]: r["nome"]
        for r in conn.execute(
            "SELECT i.valor_norm, e.nome FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id "
            "WHERE i.tipo = 'telefone' AND i.estado = 'confirmado' ORDER BY e.id"
        )
    }
    for r in conn.execute(
        f"""SELECT DISTINCT a.app, ct.numero, ct.rotulo, ct.nome, ct.email
            FROM audios a JOIN contas ct ON ct.id = a.conta_id
            WHERE a.conversa_id IS NOT NULL AND {ativa()} ORDER BY a.app, ct.numero"""
    ):
        dono = donos.get(r["numero"])
        d.contas.append(
            {
                "app": r["app"] or "—",
                "identificador": nome_conta(r["numero"], None, r["nome"], r["email"]) or "—",
                "usuario": dono or r["rotulo"] or "não identificado",
                "motivo": "Conta do aparelho; telefone confirmado em Pessoas"
                if dono
                else "Conta registrada no material extraído",
            }
        )


def _rostos(conn: sqlite3.Connection, d: Dados) -> None:
    """Pessoas reconhecidas pelo rosto (só confirmadas) nos itens citados e no escopo; buscas registradas."""
    from kinsight.rostos import saidas

    d.rostos_numeros = saidas.numeros(conn)
    if not d.rostos_numeros["arquivos"] and not d.rostos_numeros["buscas"]:
        return
    for aid, ps in saidas.por_item(conn, list(d.audios)).items():
        d.audios[aid]["rostos"] = ps
    d.rostos_linhas = saidas.linhas(conn, d.conversas_filtro)
    d.rostos = saidas.confirmadas(conn, d.conversas_filtro, d.rostos_linhas)
    d.rostos_buscas = saidas.buscas(conn)


def _ajustes(conn: sqlite3.Connection, d: Dados) -> None:
    """Operações do administrador que continuam valendo (nem desfeitas, nem um "desfazer") e o que tocaram."""
    from kinsight.controle import anexar

    anexar(conn)
    d.ajustes = [
        dict(r)
        for r in conn.execute(
            "SELECT id, ts, usuario, motivo, tipo, descricao, n_linhas, forcada FROM adm.operacoes "
            "WHERE desfeita_em IS NULL AND tipo <> 'desfazer' ORDER BY id"
        )
    ]
    por_id = {o["id"]: o for o in d.ajustes}
    for r in conn.execute("SELECT tipo, ref, op_id FROM adm.ajustes ORDER BY op_id"):
        if r["op_id"] not in por_id:
            continue
        destino = d.audios_ajustados if r["tipo"] == "audio" else d.conversas_ajustadas
        destino.setdefault(r["ref"], []).append(por_id[r["op_id"]])
