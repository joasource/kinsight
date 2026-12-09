"""Fuso de exibição: o da instalação (editável pelo administrador) e as datas da auditoria nele."""

from kinsight.casos import abrir_caso, criar_caso, fuso_instancia, ler_config
from kinsight.controle import registros
from kinsight.db import audit


def test_fuso_da_instalacao_padrao_api_e_casos_novos(api, cfg, inst):
    assert api.get("/api/instancia/fuso").json() == {"fuso": "America/Sao_Paulo"}
    assert api.put("/api/instancia/fuso", json={"fuso": "Marte/Olympus"}).status_code == 400
    assert api.put("/api/instancia/fuso", json={"fuso": "America/Manaus"}).json() == {"fuso": "America/Manaus"}
    assert fuso_instancia(cfg, inst) == "America/Manaus"
    a = inst.execute("SELECT * FROM auditoria WHERE acao='fuso_instancia'").fetchone()
    assert a["usuario"] == "admin" and "America/Sao_Paulo" in a["detalhes"]
    # Casos novos nascem no fuso da instalação.
    novo = criar_caso(cfg, inst, "Caso do fuso")
    c = abrir_caso(novo)
    assert ler_config(c, novo.nome).timezone == "America/Manaus"
    c.close()
    # Usuário comum lê, não altera.
    api.post("/api/auth/logout")
    api.post("/api/auth/login", json={"login": "analista", "senha": "senha-forte-123"})
    assert api.get("/api/instancia/fuso").json() == {"fuso": "America/Manaus"}
    assert api.put("/api/instancia/fuso", json={"fuso": "UTC"}).status_code == 403


def test_auditoria_de_ate_no_fuso(rico):
    c = rico
    c.execute("DELETE FROM auditoria")
    for ts in ("2026-10-03T02:30:00Z", "2026-10-03T03:30:00Z", "2026-10-04T02:59:59Z", "2026-10-04T03:00:00Z"):
        audit(c, "ana", "ouvir")
        c.execute("UPDATE auditoria SET ts=? WHERE id=(SELECT max(id) FROM auditoria)", (ts,))

    def contar(**kw):
        return registros.apagar_auditoria(c, simular=True, de="2026-10-03", ate="2026-10-03", **kw)["registros"]

    # Dia 03/10 em America/Sao_Paulo = 03:00Z de 03/10 até 03:00Z de 04/10 (exclusive).
    assert contar(fuso="America/Sao_Paulo") == 2
    # Sem fuso, o dia é em UTC (como antes).
    assert contar() == 2 and contar(fuso="UTC") == 2
    assert registros.apagar_auditoria(c, simular=True, de="2026-10-04", fuso="America/Sao_Paulo")["registros"] == 1
