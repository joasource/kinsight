"""Reapontar caminhos: banco levado de outro computador (pasta do caso e UFDR em outro lugar)."""

from __future__ import annotations

from pathlib import Path

from kinsight import caminhos, tarefas
from kinsight.casos import abrir_caso
from kinsight.db import set_meta

ANTIGA = "/media/analista/DiscoA/kinsight/op-teste"


def _banco_de_outro_pc(conn, caso, tmp_path) -> tuple[Path, Path]:
    """Mídia de verdade na pasta do caso, mas o banco a lembra no disco de outro computador."""
    arq = caso.pasta / "midia" / "f1" / "files" / "Image" / "a.jpg"
    arq.parent.mkdir(parents=True)
    arq.write_bytes(b"jpeg")
    conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, arquivo_local) VALUES (1, 0, 'imagem', 'a.jpg', ?)",
        (f"{ANTIGA}/midia/f1/files/Image/a.jpg",),
    )
    ufdr = tmp_path / "ufdrs" / "sub" / "Relatorio.ufdr"
    ufdr.parent.mkdir(parents=True)
    ufdr.write_bytes(b"u" * 10)
    conn.execute(
        "INSERT INTO fontes(tipo, caminho, tamanho, importado_em) VALUES "
        "('ufdr', '/media/analista/DiscoB/UFDR/Relatorio.ufdr', 10, '2026-11-01T00:00:00Z')"
    )
    set_meta(conn, "pasta_caso", ANTIGA)
    conn.commit()
    return arq, ufdr


def test_raiz_do_caminho():
    assert caminhos.raiz_do_caminho("/a/b/c/d/midia/f1/x.jpg") == "/a/b/c/d"
    assert caminhos.raiz_do_caminho("/a/b/c/d/e/f/g.opus") == "/a/b/c/d"


def test_diagnostico_mostra_que_nada_abre(caso, banco, tmp_path):
    _banco_de_outro_pc(banco, caso, tmp_path)
    d = caminhos.diagnostico(banco, caso.pasta)
    assert d["pasta_caso"]["mudou"] is True
    r = next(x for x in d["raizes"] if x["tabela"] == "anexos")
    assert (r["raiz"], r["arquivos"], r["amostra_abre"]) == (ANTIGA, 1, 0)
    assert not any(f["existe"] for f in d["fontes"] if f["caminho"].endswith("Relatorio.ufdr"))


def test_plano_acha_ufdr_por_nome_e_tamanho_sem_gravar(caso, banco, tmp_path):
    _, ufdr = _banco_de_outro_pc(banco, caso, tmp_path)
    p = caminhos.plano(banco, caso.pasta, pasta_origens=tmp_path / "ufdrs")
    assert p["prefixos"][0]["antigo"] == ANTIGA and p["prefixos"][0]["novo"] == str(caso.pasta)
    assert [x["novo"] for x in p["exatos"]] == [str(ufdr)]
    assert (p["amostrados"], p["abririam"]) == (1, 1)
    # a prévia não gravou nada
    assert banco.execute("SELECT arquivo_local FROM anexos WHERE nome='a.jpg'").fetchone()[0].startswith(ANTIGA)


def test_plano_ignora_ufdr_de_outro_tamanho(caso, banco, tmp_path):
    _, ufdr = _banco_de_outro_pc(banco, caso, tmp_path)
    ufdr.write_bytes(b"outro arquivo")
    assert caminhos.plano(banco, caso.pasta, pasta_origens=tmp_path / "ufdrs")["exatos"] == []


def test_operacao_reaponta_confere_e_audita(cfg, inst, caso, banco, tmp_path):
    arq, ufdr = _banco_de_outro_pc(banco, caso, tmp_path)
    banco.close()
    c = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst,
            caso,
            c,
            "reapontar_caminhos",
            {"pasta_origens": str(tmp_path / "ufdrs")},
            usuario="admin",
            origem="cli",
        )
        final = tarefas.executar(cfg, t["id"])
    finally:
        c.close()
    assert final["estado"] == "concluida", final["erro"]
    assert Path(final["resultado"]["backup"]).is_file()
    c = abrir_caso(caso)
    try:
        assert c.execute("SELECT arquivo_local FROM anexos WHERE nome='a.jpg'").fetchone()[0] == str(arq)
        assert c.execute("SELECT caminho FROM fontes WHERE tipo='ufdr'").fetchone()[0] == str(ufdr)
        assert c.execute("SELECT count(*) FROM auditoria WHERE acao='caminhos_reapontar'").fetchone()[0] == 1
        assert caminhos.diagnostico(c, caso.pasta)["pasta_caso"]["mudou"] is False
    finally:
        c.close()


def test_troca_informada_pelo_analista(caso, banco, tmp_path):
    _banco_de_outro_pc(banco, caso, tmp_path)
    p = caminhos.plano(banco, caso.pasta, antigo="/media/analista/DiscoB/UFDR", novo=str(tmp_path / "ufdrs/sub"))
    assert {x["motivo"] for x in p["prefixos"]} == {"pasta do caso", "troca informada"}
    caminhos.aplicar(banco, caso.pasta, p)
    assert banco.execute("SELECT caminho FROM fontes WHERE tipo='ufdr'").fetchone()[0].endswith("sub/Relatorio.ufdr")


def test_nada_a_trocar_falha_com_mensagem(cfg, inst, caso, banco):
    banco.close()
    c = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, c, "reapontar_caminhos", {}, usuario="admin", origem="cli")
        final = tarefas.executar(cfg, t["id"])
    finally:
        c.close()
    assert final["estado"] == "falhou" and "Nada a trocar" in final["erro"]


def test_aviso_so_quando_a_maioria_nao_abre():
    assert caminhos.aviso_sem_arquivo(100, 95, "mídias") is None
    assert "80 de 100 mídias" in caminhos.aviso_sem_arquivo(100, 20, "mídias")
    assert caminhos.aviso_sem_arquivo(0, 0, "mídias") is None


def test_previa_da_operacao_cumpre_o_contrato(caso, banco, tmp_path):
    from kinsight.api.respostas import conferir
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import REGISTRO

    _banco_de_outro_pc(banco, caso, tmp_path)
    op = REGISTRO["reapontar_caminhos"]
    previa = op.prever(op.Params(pasta_origens=str(tmp_path / "ufdrs")), banco, ler_config(banco, "x"))
    conferir(op.Previa, previa)
    assert previa["abririam"] == 1 and previa["fontes_sem_arquivo"] >= 1
