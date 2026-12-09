"""Mesclar transcrições, texto das mídias e embeddings."""

from __future__ import annotations

from kinsight import resultados
from kinsight.db import now_iso
from tests.resultados_apoio import _alvo, _copia, _preparar


def test_conflito_mantem_o_local(banco, tmp_path):
    _a, b, r = _preparar(banco, tmp_path)
    b.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, criado_em) VALUES (1, 'whisper:large-v3', 'meu texto', ?)",
        (now_iso(),),
    )
    b.commit()
    res = resultados.mesclar(b, r["arquivo"], ["transcricoes"], gravar=True)
    b.commit()
    st = res["por_dominio"]["transcricoes"]
    assert (st["novos"], st["conflitos"]) == (1, 1)
    assert res["conflitos_exemplos"][0]["item"] == 1
    assert (
        _alvo(b, "SELECT texto FROM transcricoes WHERE audio_id = 1 AND versao = 'whisper:large-v3'")[0][0]
        == "meu texto"
    )


def test_extracao_nova_nao_toma_o_lugar_da_em_uso(banco, tmp_path):
    _a, b, r = _preparar(banco, tmp_path)
    b.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, em_uso, criado_em) "
        "SELECT id, 'ocr', 'analista', 'ok', 'revisado por mim', 1, ? FROM anexos WHERE audio_id = 3",
        (now_iso(),),
    )
    b.commit()
    resultados.mesclar(b, r["arquivo"], ["extracoes"], gravar=True)
    b.commit()
    linhas = dict(_alvo(b, "SELECT versao, em_uso FROM extracoes WHERE tipo = 'ocr'"))
    assert linhas == {"analista": 1, "tesseract:5": 0}


def test_embeddings_opcionais(banco, tmp_path):
    banco.execute(
        "INSERT INTO emb_trechos(audio_id, modelo, seq, inicio, fim, texto_hash, vetor) "
        "VALUES (1,'bge-m3',0,0,5,'h',?)",
        (bytes(range(16)),),
    )
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    b.execute("DELETE FROM emb_trechos")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["embeddings"], caso="x")
    res = resultados.mesclar(b, r["arquivo"], ["embeddings"], gravar=True)
    b.commit()
    assert res["por_dominio"]["embeddings"]["novos"] == 1
    assert _alvo(b, "SELECT vetor FROM emb_trechos")[0][0] == bytes(range(16))
