"""Pacote de resultados: o que a exportação leva, a conferência do pacote e o aviso do que ficou de fora."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from kinsight import resultados
from kinsight.db import now_iso
from tests.resultados_apoio import MANIFESTOS_INVALIDOS, _pacote_com_manifesto, _preparar


def test_exportar_leva_so_resultados_e_deixa_estado_de_fora(banco, tmp_path):
    _a, _b, r = _preparar(banco, tmp_path)
    assert r["linhas"] == {"transcricoes": 2, "extracoes": 1}  # a descrição "sem_arquivo" não vai
    with zipfile.ZipFile(r["arquivo"]) as zf:
        assert sorted(zf.namelist()) == ["extracoes.jsonl", "manifesto.json", "transcricoes.jsonl"]
        m = json.loads(zf.read("manifesto.json"))
    assert m["fontes"][0]["sha256"] and m["schema"]
    assert resultados.ler_manifesto(r["arquivo"])["dominios"] == ["transcricoes", "extracoes"]


def test_so_os_dominios_pedidos(banco, tmp_path):
    _a, b, r = _preparar(banco, tmp_path)
    res = resultados.mesclar(b, r["arquivo"], ["transcricoes"], gravar=False)
    assert list(res["por_dominio"]) == ["transcricoes"]


def test_pacote_adulterado_ou_de_esquema_novo_e_recusado(banco, tmp_path):
    _a, _b, r = _preparar(banco, tmp_path)
    ruim = tmp_path / "ruim.zip"
    with zipfile.ZipFile(r["arquivo"]) as z, zipfile.ZipFile(ruim, "w") as o:
        for n in z.namelist():
            dados = z.read(n)
            o.writestr(n, dados + b"x" if n == "transcricoes.jsonl" else dados)
    with pytest.raises(ValueError, match="SHA-256 não confere"):
        resultados.ler_manifesto(ruim)
    novo = tmp_path / "novo.zip"
    with zipfile.ZipFile(r["arquivo"]) as z, zipfile.ZipFile(novo, "w") as o:
        for n in z.namelist():
            dados = z.read(n)
            if n == "manifesto.json":
                m = json.loads(dados)
                m["schema"] = 9999
                dados = json.dumps(m).encode()
            o.writestr(n, dados)
    with pytest.raises(ValueError, match="mais novo"):
        resultados.ler_manifesto(novo)
    with pytest.raises(ValueError, match="manifesto"):
        outro = tmp_path / "x.zip"
        with zipfile.ZipFile(outro, "w") as o:
            o.writestr("a.txt", "x")
        resultados.ler_manifesto(outro)


def test_transcricao_do_iped_nao_conta_como_fora_do_pacote(banco, tmp_path):
    banco.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, criado_em) VALUES (1, 'iped', 'da fonte', ?)", (now_iso(),)
    )
    banco.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, criado_em) VALUES (1, 'whisper:large-v3', 'da análise', ?)",
        (now_iso(),),
    )
    banco.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["transcricoes"], caso="x")
    assert r["linhas"] == {"transcricoes": 1} and r["fora_do_pacote"] == {"transcricoes": 0}


def test_aviso_de_fora_do_pacote_diz_a_causa_do_dominio():
    """O aviso listava para todo domínio "resultado 'sem arquivo'/'erro', fonte sem SHA-256 ou item sem id": um vetor
    de voz ou um dossiê que ficou de fora vinha com a causa de OCR."""
    causas = {d: resultados.aviso_fora_do_pacote(d, 3) for d in resultados.DOMINIOS}
    for d, aviso in causas.items():
        assert aviso.startswith("3 registro(s)") and "ficaram de fora" in aviso, (d, aviso)
    assert "sem arquivo" in causas["extracoes"] and "erro" in causas["extracoes"]
    assert "erro" in causas["rostos"] and "SHA-256" not in causas["rostos"]
    assert "ilegível" in causas["dossies"]
    assert "nenhum item" in causas["temas"]
    for d in ("transcricoes", "classificacoes", "fatos", "vozes", "embeddings", "decisoes"):
        assert "SHA-256" in causas[d] and "sem arquivo" not in causas[d], (d, causas[d])
    for d in set(resultados.DOMINIOS) - {"extracoes"}:
        assert "sem arquivo" not in causas[d], d


@pytest.mark.parametrize("caso_ruim", MANIFESTOS_INVALIDOS)
def test_manifesto_malformado_e_recusado_como_pacote_invalido(banco, tmp_path, caso_ruim):
    """Pacote vindo de fora com manifesto torto dava KeyError/AttributeError (500 na API, traceback na CLI); tem de ser
    ValueError com mensagem de pacote inválido, na leitura (com e sem conferir o SHA-256) e na mescla."""
    _a, b, r = _preparar(banco, tmp_path)
    ruim = _pacote_com_manifesto(Path(r["arquivo"]), tmp_path / "ruim.zip", MANIFESTOS_INVALIDOS[caso_ruim])
    for conferir in (True, False):
        with pytest.raises(ValueError, match="inválido"):
            resultados.ler_manifesto(ruim, conferir=conferir)
    with pytest.raises(ValueError, match="inválido"):
        resultados.mesclar(b, ruim, ["transcricoes", "extracoes"], gravar=False)
