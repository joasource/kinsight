"""Mesclar a síntese: fatos, temas, dossiês e fios."""

from __future__ import annotations

import json

from kinsight import resultados
from tests.resultados_apoio import _copia, _item_e_conversa


def test_fatos_chegam_sugeridos_com_chave_e_citacao_refeitas(banco, tmp_path):
    from kinsight.sintese.fatos import _chave

    conv = banco.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]
    banco.execute("UPDATE audios SET transcricao = 'combinei quinze mil na sexta' WHERE id = 1")
    chave = _chave(conv, 1, "transacao", "pagamento de quinze mil")
    banco.execute(
        "INSERT INTO fatos(chave, tipo, descricao, quando, valor, valor_num, partes, conversa_id, audio_id, trecho, "
        "trecho_confere, estado, nota, decidido_por, decidido_em, criado_em) VALUES "
        "(?, 'transacao', 'pagamento de quinze mil', 'sexta', '15 mil', 15000, '[\"Zé\"]', ?, 1, 'quinze mil', 1, "
        "'confirmado', 'conferido', 'ana', '2026-11-01T10:00:00Z', '2026-11-01T09:00:00Z')",
        (chave, conv),
    )
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    b.execute("DELETE FROM fatos")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["fatos"], caso="x")
    assert r["linhas"] == {"fatos": 1}
    res = resultados.mesclar(b, r["arquivo"], ["fatos"], gravar=False)
    assert res["por_dominio"]["fatos"]["novos"] == 1
    assert b.execute("SELECT count(*) FROM fatos").fetchone()[0] == 0  # prévia não grava
    resultados.mesclar(b, r["arquivo"], ["fatos"], gravar=True)
    b.commit()
    f = b.execute(
        "SELECT chave, estado, nota, decidido_por, sintese_ia_id, valor_num, trecho_confere FROM fatos"
    ).fetchone()
    assert tuple(f) == (chave, "sugerido", None, None, None, 15000, 1)  # decisão do analista não viaja
    # de novo: igual; valor diferente no local é conflito e o local fica
    assert resultados.mesclar(b, r["arquivo"], ["fatos"], gravar=True)["por_dominio"]["fatos"]["iguais"] == 1
    b.execute("UPDATE fatos SET valor = '20 mil'")
    b.commit()
    c = resultados.mesclar(b, r["arquivo"], ["fatos"], gravar=True)["por_dominio"]["fatos"]
    assert c["conflitos"] == 1 and b.execute("SELECT valor FROM fatos").fetchone()[0] == "20 mil"
    # texto do item daqui não tem a citação: a conferência é refeita
    b.execute("DELETE FROM fatos")
    b.execute("UPDATE audios SET transcricao = 'outra coisa' WHERE id = 1")
    b.commit()
    resultados.mesclar(b, r["arquivo"], ["fatos"], gravar=True)
    assert b.execute("SELECT trecho_confere FROM fatos").fetchone()[0] == 0


def test_temas_so_entram_em_caso_sem_temas(banco, tmp_path):
    ids = [r[0] for r in banco.execute("SELECT id FROM audios ORDER BY id LIMIT 2")]
    t = banco.execute(
        "INSERT INTO temas(nome, descricao, nome_origem, n_audios, coesao, criado_em) "
        "VALUES ('Pagamentos', 'dinheiro', 'analista', 99, 0.8, '2026-11-01T09:00:00Z')"
    ).lastrowid
    banco.executemany(
        "INSERT INTO tema_audios(tema_id, audio_id, similaridade) VALUES (?,?,0.9)", [(t, a) for a in ids]
    )
    banco.execute("INSERT INTO temas(nome, n_audios, criado_em) VALUES ('Sem membros', 0, '2026-11-01T09:00:00Z')")
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    b.execute("DELETE FROM temas")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["temas"], caso="x")
    assert r["linhas"] == {"temas": 1}  # o tema sem membros não sai
    assert resultados.mesclar(b, r["arquivo"], ["temas"], gravar=False)["por_dominio"]["temas"]["novos"] == 1
    assert b.execute("SELECT count(*) FROM temas").fetchone()[0] == 0  # prévia não grava
    resultados.mesclar(b, r["arquivo"], ["temas"], gravar=True)
    b.commit()
    assert tuple(b.execute("SELECT nome, nome_origem, n_audios, coesao FROM temas").fetchone()) == (
        "Pagamentos",
        "analista",
        len(ids),
        0.8,
    )  # n_audios recalculado
    assert b.execute("SELECT count(*) FROM tema_audios").fetchone()[0] == len(ids)
    # destino já com temas: nada entra; o mesmo tema (nome e itens) é igual, o que mudou é conflito
    c = resultados.mesclar(b, r["arquivo"], ["temas"], gravar=True)["por_dominio"]["temas"]
    assert (c["iguais"], c["conflitos"], c["novos"]) == (1, 0, 0)
    b.execute("DELETE FROM tema_audios WHERE audio_id = ?", (ids[0],))
    b.commit()
    res = resultados.mesclar(b, r["arquivo"], ["temas"], gravar=True)
    c = res["por_dominio"]["temas"]
    assert (c["iguais"], c["conflitos"], c["novos"]) == (0, 1, 0)
    assert {"dominio": "temas", "nome": "Pagamentos"} in res["conflitos_exemplos"]
    assert b.execute("SELECT count(*) FROM temas").fetchone()[0] == 1


def test_dossie_remapeia_itens_e_so_entra_em_conversa_sem_dossie(banco, tmp_path):
    aid, conv, _jid, _conta = _item_e_conversa(banco)
    cont = {
        "sintese": [{"texto": "resumo", "audios": [aid, 999999]}],
        "pessoas": [{"nome": "Zé", "papel": "x", "audios": [999999], "sem_fonte": True}],
        "cronologia": [],
        "pontos_atencao": [],
    }
    banco.execute(
        "INSERT INTO dossies(conversa_id, conteudo, entrada_hash, modelo, itens, gerado_em, revisado_por, nota) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (conv, json.dumps(cont), "h1", "m", 3, "2026-11-01T09:00:00Z", "ana", "ok"),
    )
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    b.execute("DELETE FROM dossies")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["dossies"], caso="x")
    assert r["linhas"] == {"dossies": 1}
    resultados.mesclar(b, r["arquivo"], ["dossies"], gravar=True)
    b.commit()
    d = b.execute("SELECT conteudo, entrada_hash, revisado_por, nota FROM dossies").fetchone()
    c = json.loads(d[0])
    assert c["sintese"][0]["audios"] == [aid] and not c["sintese"][0].get("sem_fonte")
    assert c["pessoas"][0]["audios"] == [] and c["pessoas"][0]["sem_fonte"] is True
    assert (d[1], d[2], d[3]) == ("h1", None, None)  # hash segue, revisão não
    # de novo: o mesmo dossiê é igual (mesmo com a revisão feita aqui); outro material ou conteúdo é conflito
    b.execute("UPDATE dossies SET revisado_por = 'bia', nota = 'visto'")
    b.commit()
    again = resultados.mesclar(b, r["arquivo"], ["dossies"], gravar=True)["por_dominio"]["dossies"]
    assert (again["iguais"], again["conflitos"], again["novos"]) == (1, 0, 0)
    b.execute("UPDATE dossies SET entrada_hash = 'h2'")
    b.commit()
    again = resultados.mesclar(b, r["arquivo"], ["dossies"], gravar=True)["por_dominio"]["dossies"]
    assert (again["iguais"], again["conflitos"], again["novos"]) == (0, 1, 0)
    assert tuple(b.execute("SELECT entrada_hash, revisado_por FROM dossies").fetchone()) == ("h2", "bia")


def test_fios_chegam_pendentes_e_a_decisao_vai_na_caixa_decisoes(banco, tmp_path):
    aid, conv, _jid, _conta = _item_e_conversa(banco)
    banco.execute(
        "INSERT INTO fios(conversa_id, texto, texto_norm, situacao, audio_inicio, audio_fim, audios, estado, nota, "
        "decidido_por, decidido_em, atualizado_em) VALUES (?, 'cobrar o Zé', 'cobrar o ze', 'aberto', ?, ?, ?, "
        "'resolvido', 'feito', 'ana', '2026-11-01T10:00:00Z', '2026-11-01T09:00:00Z')",
        (conv, aid, aid, json.dumps([aid])),
    )
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    b.execute("DELETE FROM fios")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["fios", "decisoes"], caso="x")
    assert r["linhas"]["fios"] == 1 and r["linhas"]["decisoes"] == 1
    resultados.mesclar(b, r["arquivo"], ["fios"], gravar=True)
    b.commit()
    f = b.execute("SELECT estado, nota, audio_inicio, audios FROM fios").fetchone()
    assert (f[0], f[1], f[2], json.loads(f[3])) == ("pendente", None, aid, [aid])
    assert resultados.mesclar(b, r["arquivo"], ["fios"], gravar=True)["por_dominio"]["fios"]["iguais"] == 1
    res = resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)["por_dominio"]["decisoes"]
    b.commit()
    assert res["novos"] == 1
    assert tuple(b.execute("SELECT estado, nota, decidido_por FROM fios").fetchone()) == ("resolvido", "feito", "ana")
    b.execute("UPDATE fios SET estado = 'descartado'")
    b.commit()
    c = resultados.mesclar(b, r["arquivo"], ["decisoes"], gravar=True)["por_dominio"]["decisoes"]
    assert c["conflitos"] == 1 and b.execute("SELECT estado FROM fios").fetchone()[0] == "descartado"
