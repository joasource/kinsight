"""As operações exportar_resultados e importar_resultados, a API e a linha de comando."""

from __future__ import annotations

from pathlib import Path

import pytest

from kinsight import resultados, tarefas
from kinsight.casos import abrir_caso
from kinsight.db import now_iso
from tests.resultados_apoio import MANIFESTOS_INVALIDOS, _pacote_com_manifesto, _preparar, _resultados_de_gpu


def test_operacoes_exportar_e_importar_restauram_o_que_faltava(cfg, inst, caso, banco, tmp_path):
    _resultados_de_gpu(banco)
    banco.close()
    c = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst, caso, c, "exportar_resultados", {"destino": str(tmp_path)}, usuario="admin", origem="cli"
        )
        exp = tarefas.executar(cfg, t["id"])
    finally:
        c.close()
    assert exp["estado"] == "concluida", exp["erro"]
    arquivo = exp["resultado"]["arquivo"]

    c = abrir_caso(caso)
    try:
        c.execute("DELETE FROM transcricoes WHERE versao LIKE 'whisper%'")
        c.execute("DELETE FROM extracoes")
        c.commit()
        t = tarefas.criar(inst, caso, c, "importar_resultados", {"arquivo": arquivo}, usuario="admin", origem="cli")
        imp = tarefas.executar(cfg, t["id"])
    finally:
        c.close()
    assert imp["estado"] == "concluida", imp["erro"]
    assert Path(imp["resultado"]["backup"]).is_file()
    c = abrir_caso(caso)
    try:
        assert c.execute("SELECT count(*) FROM transcricoes WHERE versao = 'whisper:large-v3'").fetchone()[0] == 2
        assert c.execute("SELECT count(*) FROM extracoes WHERE tipo = 'ocr'").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM auditoria WHERE acao = 'resultados_importar'").fetchone()[0] == 1
        assert c.execute("SELECT count(*) FROM auditoria WHERE acao = 'resultados_exportar'").fetchone()[0] == 1
    finally:
        c.close()


def test_previa_da_operacao_cumpre_o_contrato(banco, tmp_path):
    from kinsight.api.respostas import conferir
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    _a, b, r = _preparar(banco, tmp_path)
    op = operacao("importar_resultados")
    previa = op.prever(op.Params(arquivo=r["arquivo"]), b, ler_config(b, "x"))
    conferir(op.Previa, previa)
    assert previa["por_dominio"]["transcricoes"]["novos"] == 2


def test_descricao_da_operacao_e_o_modulo_citam_todos_os_dominios():
    """A descrição aparece na tela de Fontes e o docstring é o que o dev lê: ambos ficaram só com os cinco primeiros
    domínios, sem fatos, temas, dossiês, fios e decisões."""
    from kinsight.tarefas.base import operacao
    from kinsight.tarefas.operacoes import resultados as op

    descricao = operacao("exportar_resultados").descricao.lower()
    doc = (op.__doc__ or "").lower()
    for termo in ("fatos", "temas", "dossiês", "fios", "decisões"):
        assert termo in descricao, f"descrição sem {termo}"
        assert termo in doc, f"docstring sem {termo}"


@pytest.mark.parametrize("caso_ruim", MANIFESTOS_INVALIDOS)
def test_api_devolve_400_para_manifesto_malformado(api, banco, tmp_path, caso_ruim):
    r = resultados.exportar(banco, tmp_path / "saida", ["transcricoes"], caso="Caso Teste")
    ruim = _pacote_com_manifesto(Path(r["arquivo"]), tmp_path / "ruim.zip", MANIFESTOS_INVALIDOS[caso_ruim])
    pedido = {"operacao": "importar_resultados", "parametros": {"arquivo": str(ruim)}}
    for rota in ("/api/operacoes/previa", "/api/tarefas"):
        resp = api.post(rota, json=pedido)
        assert resp.status_code == 400, (rota, resp.text)
        assert "inválido" in resp.json()["detail"]


def test_cli_importar_resultados_previa_usa_a_operacao_e_mostra_exemplos_e_pendencias(banco, caso, tmp_path):
    """A --previa da CLI chamava mesclar() à mão: não mostrava o alvo dos conflitos nem o que falta rodar depois
    (agrupar vozes), que a prévia da tela já mostra."""
    from typer.testing import CliRunner

    from kinsight.cli import app

    banco.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, criado_em) VALUES (1, 'whisper:large-v3', 'texto um', ?)",
        (now_iso(),),
    )
    banco.execute(
        "INSERT INTO voz_vetores(audio_id, modelo, vetor, fala_s, situacao, criado_em) VALUES (2,'m',?,1,'ok',?)",
        (bytes(range(16)), now_iso()),
    )
    banco.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["transcricoes", "vozes"], caso="x")
    banco.execute("UPDATE transcricoes SET texto = 'texto daqui' WHERE versao = 'whisper:large-v3'")
    banco.execute("DELETE FROM voz_vetores")
    banco.commit()

    saida = CliRunner().invoke(app, ["caso", "importar-resultados", r["arquivo"], "--previa"], env={"COLUMNS": "250"})
    assert saida.exit_code == 0, f"{saida.output}\n{saida.exception!r}"
    assert "transcricoes: item 1 (versão whisper:large-v3)" in saida.output  # exemplo de conflito, com o alvo
    assert "Agrupar vozes" in saida.output  # pendência que a importação deixaria
    assert banco.execute("SELECT count(*) FROM voz_vetores").fetchone()[0] == 0  # prévia não grava


def test_operacao_avisa_com_a_causa_certa_quando_a_fonte_nao_tem_sha256(banco, caso, inst, cfg, tmp_path):
    from kinsight.casos import abrir_caso

    banco.execute(
        "INSERT INTO voz_vetores(audio_id, modelo, vetor, fala_s, situacao, criado_em) VALUES (1,'m',?,1,'ok',?)",
        (bytes(range(16)), now_iso()),
    )
    banco.execute("UPDATE fontes SET sha256 = NULL")
    banco.commit()
    c = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst,
            caso,
            c,
            "exportar_resultados",
            {"destino": str(tmp_path), "vozes": True},
            usuario="admin",
            origem="cli",
        )
        exp = tarefas.executar(cfg, t["id"])
    finally:
        c.close()
    assert exp["estado"] == "concluida", exp["erro"]
    avisos = [
        r[0]
        for r in inst.execute("SELECT mensagem FROM tarefa_eventos WHERE tarefa_id = ? AND nivel = 'aviso'", (t["id"],))
    ]
    aviso = next(a for a in avisos if "vozes" in a)
    assert "SHA-256" in aviso and "sem arquivo" not in aviso, aviso
