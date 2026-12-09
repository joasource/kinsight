"""Rascunho da conclusão pela IA e gravação dos campos do relatório (dados sintéticos)."""

from __future__ import annotations

import pytest

from kinsight import marcadores as mk
from kinsight import tarefas
from kinsight.casos import ler_config
from kinsight.config import PerfilLLM
from kinsight.export.relatorio import conclusao
from kinsight.llm.provedores import Provedor, Resposta
from kinsight.tarefas.operacoes.analise import base as analise_base


class IAConclusao(Provedor):
    def __init__(self, item: int):
        super().__init__("falso", PerfilLLM(tipo="openai_compat", base_url="http://127.0.0.1:1", modelo="falso"))
        self.item, self.pedidos = item, []

    def _gerar(self, mensagens, schema, nome_schema, **_):
        self.pedidos.append(mensagens[-1]["content"])
        return Resposta(
            texto="",
            dados={"paragrafos": [f"Há conversa sobre pagamento (#{self.item}).", "Outro ponto (#999999)."]},
            modelo="falso",
            tokens_entrada=10,
            tokens_saida=10,
        )


def _marcar(conn) -> int:
    item = conn.execute("SELECT id FROM audios WHERE transcricao > '' ORDER BY id LIMIT 1").fetchone()[0]
    mk.criar(conn, "prova", "t", cor="#ff0000", comentario="Pagamentos combinados")
    mk.aplicar(conn, [item], ["prova"], False, "t")
    return item


def test_rascunho_como_tarefa_nao_grava_a_conclusao(cfg, inst, caso, banco, monkeypatch):
    item = _marcar(banco)
    ia = IAConclusao(item)
    monkeypatch.setattr(analise_base, "provedor_da_analise", lambda p, c: ia)
    t = tarefas.criar(inst, caso, banco, "rascunhar_conclusao", {"marcadores": ["prova"]}, usuario="t", origem="cli")
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    res = r["resultado"]
    assert f"#{item}" in res["texto"] and "#999999" not in res["texto"] and res["refs_invalidas"] == 1
    assert "Pagamentos combinados" in ia.pedidos[0] and f"#{item} ·" in ia.pedidos[0]
    assert ler_config(banco).conclusao is None
    assert banco.execute("SELECT 1 FROM auditoria WHERE acao = 'relatorio_conclusao_ia'").fetchone()


def test_sem_achado_revisado_nao_chama_a_ia(inst, caso, banco):
    with pytest.raises(ValueError, match="achado revisado"):
        tarefas.criar(inst, caso, banco, "rascunhar_conclusao", {}, usuario="t", origem="cli")


def test_material_respeita_a_janela(banco):
    _marcar(banco)
    perfil = PerfilLLM(modelo="m", context_window=8192, max_tokens_saida=7080)
    mat = conclusao.material(banco, ler_config(banco), marcadores=["prova"], perfil=perfil)
    assert not mat.achados and mat.omitidos >= 2


def test_campos_do_relatorio_sao_gravados(api):
    campos = {
        "numero_relatorio": "1/2026",
        "operacao": "Op",
        "autos": "123",
        "destinatario": "Delegado",
        "cabecalho_relatorio": "Rua",
        "introducao": "Intro",
        "conclusao": "Fim",
    }
    r = api.put("/api/caso/config", json=campos)
    assert r.status_code == 200, r.text
    assert {k: r.json()["config"][k] for k in campos} == campos
    login = {"login": "analista", "senha": "senha-forte-123"}
    assert api.post("/api/auth/login", json=login).status_code == 200
    assert api.put("/api/sintese/relatorios/conclusao", json={"conclusao": "Nova"}).status_code == 200
    assert api.get("/api/caso").json()["config"]["conclusao"] == "Nova"
