"""Mesclar as decisões do analista: ajustes, triagem, revisão, marcadores, fatos e fios."""

from __future__ import annotations

import json

from kinsight import resultados
from tests.resultados_apoio import _alvo, _copia, _item_e_conversa


def _decisoes_de_ana(conn) -> None:
    """Dois itens classificados e o que a analista decidiu: tirou uma categoria, trocou o resumo, descartou o 2."""
    from kinsight import llm_ajustes

    for aid, cats in ((1, ["drogas", "armas"]), (2, ["drogas"])):
        conn.execute(
            "INSERT INTO llm_itens(audio_id, relevancia, categorias, resumo, texto_hash, atualizado_em) "
            "VALUES (?, 3, ?, 'resumo da IA', 'h', '2026-11-01T10:00:00Z')",
            (aid, json.dumps(cats)),
        )
        conn.executemany("INSERT INTO llm_item_categorias(audio_id, categoria) VALUES (?,?)", [(aid, c) for c in cats])
        conn.execute(
            "INSERT INTO mencoes(audio_id, tipo, valor, valor_norm, confere) VALUES (?,'pessoa','Zé','ze',1)", (aid,)
        )
    llm_ajustes.ajustar(conn, 1, "categoria", "remover", "drogas", "ana")
    llm_ajustes.ajustar(conn, 1, "resumo", "substituir", "resumo da analista", "ana")
    conn.execute(
        "UPDATE llm_itens SET triagem='descartado', triagem_por='ana', triagem_em='2026-11-02T10:00:00Z' "
        "WHERE audio_id=2"
    )
    llm_ajustes.esconder_do_descarte(conn, 2, "ana")
    conn.execute(
        "INSERT INTO revisoes(audio_id, relevancia, verificado, nota, usuario, atualizado_em) "
        "VALUES (2, 0, 1, 'falso positivo', 'ana', '2026-11-02T10:00:00Z')"
    )
    conn.commit()


def test_decisoes_do_analista_so_entram_onde_o_destino_nao_decidiu(banco, tmp_path):
    _decisoes_de_ana(banco)
    b = _copia(banco, tmp_path / "b" / "caso.db")
    for t in ("llm_ajustes", "revisoes", "mencoes", "llm_item_categorias", "llm_itens"):
        b.execute(f"DELETE FROM {t}")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["classificacoes", "decisoes"], caso="x")
    assert r["linhas"]["decisoes"] == 4 and r["fora_do_pacote"]["decisoes"] == 0  # ajustes de descarte não vão
    sem = resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=False)  # sem a IA no destino: nada casa
    assert sem["por_dominio"]["decisoes"]["sem_correspondencia"] == 3  # 2 ajustes + triagem; a revisão não precisa
    assert sem["por_dominio"]["decisoes"]["novos"] == 1
    previa = resultados.mesclar(b, r["arquivo"], ["classificacoes", "decisoes"], gravar=False)
    assert previa["por_dominio"]["decisoes"]["novos"] == 4
    assert _alvo(b, "SELECT count(*) FROM llm_ajustes")[0][0] == 0  # prévia não grava
    resultados.mesclar(b, r["arquivo"], ["classificacoes", "decisoes"], gravar=True)
    b.commit()
    assert json.loads(_alvo(b, "SELECT categorias FROM llm_itens WHERE audio_id = 1")[0][0]) == ["armas"]
    assert _alvo(b, "SELECT resumo FROM llm_itens WHERE audio_id = 1")[0][0] == "resumo da analista"
    aj = _alvo(b, "SELECT por, em FROM llm_ajustes WHERE audio_id = 1 AND campo = 'categoria'")[0]
    origem = _alvo(banco, "SELECT em FROM llm_ajustes WHERE audio_id = 1 AND campo = 'categoria'")[0][0]
    assert (aj[0], aj[1]) == ("ana", origem)  # autoria e data de origem preservadas
    t = _alvo(b, "SELECT triagem, triagem_por FROM llm_itens WHERE audio_id = 2")[0]
    assert tuple(t) == ("descartado", "ana")
    assert _alvo(b, "SELECT categorias FROM llm_itens WHERE audio_id = 2")[0][0] == "[]"  # o descarte esconde aqui
    assert _alvo(b, "SELECT count(*) FROM mencoes WHERE audio_id = 2")[0][0] == 0
    assert _alvo(b, "SELECT nota FROM revisoes WHERE audio_id = 2")[0][0] == "falso positivo"
    # uma reanálise aqui devolve a categoria da IA, e o ajuste trazido a tira de novo (a remoção foi gravada mesmo
    # com o resultado do pacote já sem ela)
    from kinsight import llm_ajustes

    b.execute("UPDATE llm_itens SET categorias = '[\"drogas\",\"armas\"]', resumo = 'resumo da IA' WHERE audio_id = 1")
    llm_ajustes.aplicar(b, 1)
    assert json.loads(_alvo(b, "SELECT categorias FROM llm_itens WHERE audio_id = 1")[0][0]) == ["armas"]
    assert _alvo(b, "SELECT resumo FROM llm_itens WHERE audio_id = 1")[0][0] == "resumo da analista"
    assert llm_ajustes.desfazer(b, 1) == 2  # e "desfazer" devolve o que a IA tinha dito
    assert _alvo(b, "SELECT resumo FROM llm_itens WHERE audio_id = 1")[0][0] == "resumo da IA"
    resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)  # volta a trazer os ajustes desfeitos
    de_novo = resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)
    assert de_novo["por_dominio"]["decisoes"]["iguais"] == 4 and de_novo["por_dominio"]["decisoes"]["novos"] == 0
    # o que o destino já decidiu de outro jeito fica
    b.execute("UPDATE llm_itens SET triagem='confirmado', triagem_por='bia' WHERE audio_id = 2")
    b.execute("UPDATE revisoes SET relevancia = 2 WHERE audio_id = 2")
    b.commit()
    c = resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)
    assert c["por_dominio"]["decisoes"]["conflitos"] == 2
    assert _alvo(b, "SELECT triagem_por FROM llm_itens WHERE audio_id = 2")[0][0] == "bia"


def test_marcadores_e_etiquetas_viajam_como_decisao(banco, tmp_path):
    banco.execute(
        "INSERT INTO marcadores(nome, cor, comentario, tecla, criado_por, criado_em) "
        "VALUES ('importante', '#ff0000', 'olhar', '1', 'ana', '2026-11-01T10:00:00Z')"
    )
    banco.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (1, 'importante')")
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    b.execute("DELETE FROM audio_tags")
    b.execute("DELETE FROM marcadores")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["decisoes"], caso="x")
    # o destino já usa a tecla 1 em outro marcador e tem outro 'cor' num marcador homônimo
    b.execute("INSERT INTO marcadores(nome, cor, tecla) VALUES ('outro', '#00ff00', '1')")
    b.commit()
    resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)
    m = b.execute("SELECT cor, tecla FROM marcadores WHERE nome='importante'").fetchone()
    assert (m[0], m[1]) == ("#ff0000", None)
    assert b.execute("SELECT count(*) FROM audio_tags WHERE tag='importante'").fetchone()[0] == 1
    de_novo = resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)["por_dominio"]["decisoes"]
    assert de_novo["novos"] == 0 and de_novo["iguais"] == 2


def test_decisao_sobre_fato_so_onde_o_local_esta_sugerido(banco, tmp_path):
    from kinsight.sintese.fatos import _chave

    conv = banco.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]
    chave = _chave(conv, 1, "transacao", "pagamento de quinze mil")
    banco.execute(
        "INSERT INTO fatos(chave, tipo, descricao, conversa_id, audio_id, estado, nota, decidido_por, decidido_em, "
        "criado_em) VALUES (?, 'transacao', 'pagamento de quinze mil', ?, 1, 'confirmado', 'conferido', 'ana', "
        "'2026-11-01T10:00:00Z', '2026-11-01T09:00:00Z')",
        (chave, conv),
    )
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    b.execute("DELETE FROM fatos")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["fatos", "decisoes"], caso="x")
    assert r["linhas"]["decisoes"] == 1
    res = resultados.mesclar(b, r["arquivo"], ["fatos", "decisoes"], gravar=True)
    b.commit()
    assert res["por_dominio"]["decisoes"]["novos"] == 1
    assert tuple(b.execute("SELECT estado, nota, decidido_por, decidido_em FROM fatos").fetchone()) == (
        "confirmado",
        "conferido",
        "ana",
        "2026-11-01T10:00:00Z",
    )
    assert resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)["por_dominio"]["decisoes"]["iguais"] == 1
    b.execute("UPDATE fatos SET estado = 'descartado'")
    b.commit()
    c = resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)["por_dominio"]["decisoes"]
    assert c["conflitos"] == 1 and b.execute("SELECT estado FROM fatos").fetchone()[0] == "descartado"


def test_nota_diferente_em_fato_e_fio_e_conflito(banco, tmp_path):
    """O mesmo estado com outra nota contava como "igual" e a nota do pacote sumia sem aviso; e a nota escrita aqui num
    fato ainda sugerido (ou num fio ainda pendente) era sobrescrita pela decisão que chegava."""
    from kinsight.sintese.fatos import _chave

    aid, conv, _jid, _conta = _item_e_conversa(banco)
    banco.execute(
        "INSERT INTO fatos(chave, tipo, descricao, conversa_id, audio_id, estado, nota, decidido_por, decidido_em, "
        "criado_em) VALUES (?, 'transacao', 'pagamento', ?, ?, 'confirmado', 'nota de lá', 'ana', ?, ?)",
        (_chave(conv, aid, "transacao", "pagamento"), conv, aid, "2026-11-01T10:00:00Z", "2026-11-01T09:00:00Z"),
    )
    banco.execute(
        "INSERT INTO fios(conversa_id, texto, texto_norm, situacao, estado, nota, decidido_por, decidido_em, "
        "atualizado_em) VALUES (?, 'cobrar o Zé', 'cobrar o ze', 'aberto', 'resolvido', 'nota de lá', 'ana', ?, ?)",
        (conv, "2026-11-01T10:00:00Z", "2026-11-01T09:00:00Z"),
    )
    banco.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["decisoes"], caso="x")

    def mesclar(nome, estado_fato, estado_fio):
        b = _copia(banco, tmp_path / nome / "caso.db")
        b.execute("UPDATE fatos SET estado = ?, nota = 'nota daqui'", (estado_fato,))
        b.execute("UPDATE fios SET estado = ?, nota = 'nota daqui'", (estado_fio,))
        b.commit()
        st = resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)["por_dominio"]["decisoes"]
        notas = [x[0] for x in b.execute("SELECT nota FROM fatos UNION ALL SELECT nota FROM fios")]
        return st, notas

    # mesmo estado, outra nota: conflito, e a nota daqui fica
    st, notas = mesclar("b1", "confirmado", "resolvido")
    assert (st["conflitos"], st["iguais"], st["novos"]) == (2, 0, 0) and notas == ["nota daqui"] * 2
    # ainda sem decisão aqui, mas com nota do analista: também não é sobrescrita
    st, notas = mesclar("b2", "sugerido", "pendente")
    assert (st["conflitos"], st["novos"]) == (2, 0) and notas == ["nota daqui"] * 2
