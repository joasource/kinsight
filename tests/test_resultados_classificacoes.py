"""Mesclar as classificações da IA (triagem)."""

from __future__ import annotations

from kinsight import resultados
from tests.resultados_apoio import _alvo, _copia


def test_classificacoes_levam_categorias_mencoes_e_origem_sem_a_revisao(banco, tmp_path):
    banco.execute(
        "INSERT INTO analises(iniciado_em, estado, perfil, provedor, modelo, prompt_versao) "
        "VALUES ('2026-11-01T10:00:00Z','concluida','gpu','ollama','gemma4:e4b','1.2')"
    )
    n = banco.execute("SELECT max(id) FROM analises").fetchone()[0]
    banco.execute(
        "INSERT INTO llm_itens(audio_id, analise_id, relevancia, categorias, resumo, texto_hash, triagem, "
        "triagem_por, atualizado_em) VALUES (1, ?, 3, '[\"drogas\"]', 'combinou entrega', 'h1', 'confirmado', "
        "'ana', '2026-11-01T10:00:00Z')",
        (n,),
    )
    banco.execute("INSERT INTO llm_item_categorias(audio_id, categoria) VALUES (1, 'drogas')")
    banco.execute("INSERT INTO mencoes(audio_id, tipo, valor, valor_norm, confere) VALUES (1,'pessoa','Zé','ze',1)")
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    for t in ("mencoes", "llm_item_categorias", "llm_itens", "analises"):
        b.execute(f"DELETE FROM {t}")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["classificacoes"], caso="x")
    assert r["linhas"] == {"classificacoes": 1}
    res = resultados.mesclar(b, r["arquivo"], ["classificacoes"], gravar=False)
    assert res["por_dominio"]["classificacoes"]["novos"] == 1
    assert _alvo(b, "SELECT count(*) FROM llm_itens")[0][0] == 0  # prévia não grava
    res = resultados.mesclar(b, r["arquivo"], ["classificacoes"], gravar=True)
    b.commit()
    li = _alvo(b, "SELECT relevancia, resumo, texto_hash, triagem, bloco_id, analise_id FROM llm_itens")[0]
    assert tuple(li)[:5] == (3, "combinou entrega", "h1", None, None)  # revisão do analista não viaja
    an = _alvo(b, "SELECT modelo, prompt_versao, escopo FROM analises WHERE id = ?", li[5])[0]
    assert an[0] == "gemma4:e4b" and "importada_de" in an[2]
    assert _alvo(b, "SELECT categoria FROM llm_item_categorias")[0][0] == "drogas"
    assert _alvo(b, "SELECT valor FROM mencoes")[0][0] == "Zé"
    # de novo: nada muda; classificação local diferente é conflito e fica
    again = resultados.mesclar(b, r["arquivo"], ["classificacoes"], gravar=True)
    assert again["por_dominio"]["classificacoes"]["iguais"] == 1
    b.execute("UPDATE llm_itens SET relevancia = 1")
    b.commit()
    c = resultados.mesclar(b, r["arquivo"], ["classificacoes"], gravar=True)
    assert c["por_dominio"]["classificacoes"]["conflitos"] == 1
    assert _alvo(b, "SELECT relevancia FROM llm_itens")[0][0] == 1
