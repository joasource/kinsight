"""Análise por LLM com provedor simulado (dados sintéticos; nenhuma chamada de rede)."""

from __future__ import annotations

import json
import re

import httpx
import pytest

from kinsight.casos import ler_config
from kinsight.config import PerfilLLM
from kinsight.llm.provedores import (
    Azure,
    ErroCortado,
    ErroDefinitivo,
    ErroFiltro,
    ErroLLM,
    Provedor,
    Resposta,
    _json_da_resposta,
    criar_provedor,
    endpoint_remoto,
    verificar_envio,
)
from kinsight.pipeline.analise import Analisador, conferir_trecho, estimar, normalizar, trecho_confere
from kinsight.pipeline.blocos import planejar


class Falso(Provedor):
    """Relevância 3 para itens que citam pix/entregar; pula uma ref na primeira chamada se pedido."""

    def __init__(self, pular_primeira: int | None = None, erro: Exception | None = None, **kw):
        super().__init__("falso", PerfilLLM(tipo="openai_compat", base_url="http://127.0.0.1:1", modelo="falso", **kw))
        self.pular, self.erro, self.chamadas = pular_primeira, erro, []

    def _gerar(self, mensagens, schema, nome_schema, **_):
        if self.erro:
            raise self.erro
        user = mensagens[-1]["content"]
        self.chamadas.append(user)
        itens = []
        for ref, texto in re.findall(r"\[ref (\d+)\] (?:[^:\n]|:\d)*: (.*)", user):
            ref = int(ref)
            if self.pular == ref and len(self.chamadas) == 1:
                continue
            rel = 3 if re.search(r"pix|entregar", texto, re.I) else 0
            itens.append(
                {
                    "ref": ref,
                    "relevancia": rel,
                    "categorias": ["movimentacao_financeira"] if rel else [],
                    "resumo": "Fala de pagamento." if rel else "",
                    "trechos": [texto[:12], "frase inventada"] if rel else [],
                    "entidades": [{"tipo": "valor", "valor": "pix"}] if rel else [],
                }
            )
        dados = {
            "itens": itens,
            "memoria": {"resumo": f"{len(self.chamadas)} chamadas", "pessoas": [], "fios_abertos": ["acompanhar pix"]},
        }
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=100, tokens_saida=50, modelo="falso")


def test_citacao_confere():
    t = normalizar("Vou entregar a encomenda, amanhã!")
    assert trecho_confere("entregar a ENCOMENDA amanha", t)
    assert trecho_confere("Vou entregar… amanhã", t)
    assert not trecho_confere("entregar o dinheiro", t)


def test_citacao_quase_literal_vira_redacao_exata():
    texto = "Bom, eu tive que pegar a encomenda na loja pra poder levar pra festa. Beleza? Tô indo."
    r = conferir_trecho("Eu tive que pegar a encomenda na loja para poder levar", texto, normalizar(texto))
    assert r["confere"] == 1
    assert r["texto"] == "eu tive que pegar a encomenda na loja pra poder levar"
    assert r["texto_llm"].startswith("Eu tive que pegar")
    # literal: fica como está, sem texto_llm
    assert conferir_trecho("pegar a encomenda", texto, normalizar(texto)) == {
        "texto": "pegar a encomenda",
        "confere": 1,
    }


def test_citacao_aproximada_nao_aceita_mudanca_de_sentido():
    texto = "Eu vou te mandar as 20 caixas em março, pode ficar tranquilo que eu mando mesmo."
    n = normalizar(texto)
    assert conferir_trecho("Eu vou te mandar as 25 caixas em março, pode ficar tranquilo", texto, n)["confere"] == 0
    assert conferir_trecho("Eu não vou te mandar as 20 caixas em março, pode ficar", texto, n)["confere"] == 0
    assert conferir_trecho("caixas pra mim", texto, n)["confere"] == 0  # curta demais para aproximar


def test_citacao_com_formas_faladas_corrigidas():
    texto = "sabe? peguei a bicicleta emprestada pra poder levar o bolo pra sua mãe, agora tá certo"
    r = conferir_trecho(
        "eu peguei a bicicleta emprestada para poder levar o bolo para sua mãe", texto, normalizar(texto)
    )
    assert r["confere"] == 1 and r["texto"] == "peguei a bicicleta emprestada pra poder levar o bolo pra sua mãe"


def test_citacao_de_outro_audio_do_bloco():
    este = "Tô sem tempo pra conversar, entendeu?"
    outro = "Deu 9 menos 2, 7 quilos, o moço dividiu em sacos."
    r = conferir_trecho("9 menos 2, 7 quilos", este, normalizar(este), {77: normalizar(outro)})
    assert r == {"texto": "9 menos 2, 7 quilos", "confere": 0, "outro_audio": 77}


def test_endpoint_remoto_e_barreira():
    assert not endpoint_remoto("http://localhost:11434")
    assert not endpoint_remoto("http://192.168.0.10:8000/v1")
    assert not endpoint_remoto("http://100.100.0.20:8000/v1")  # Tailscale
    assert endpoint_remoto("https://8.8.8.8/v1")
    prov = Provedor("x", PerfilLLM(base_url="https://8.8.8.8/v1"))
    with pytest.raises(ValueError, match="allow_remote"):
        verificar_envio(prov, "autorizado")
    prov.perfil.allow_remote = True
    with pytest.raises(ValueError, match="autorização"):
        verificar_envio(prov, None)
    verificar_envio(prov, "Ofício 123/2026")


def test_plano_blocos_e_repetidos(banco):
    p = planejar(banco, tokens_por_bloco=5)
    # 10 itens: 1 sem transcrição, 1 repetido (espelho) → 8 analisados.
    assert p.sem_texto == 1 and p.repetidos == 1 and p.itens == 8
    assert sum(len(v) for v in p.duplicatas.values()) == 1
    assert all(len(b) >= 1 for c in p.conversas for b in c.blocos)
    lim = planejar(banco, limite_itens=2)
    assert lim.itens == 2


def test_analise_completa(banco):
    cc = ler_config(banco)
    prov = Falso(pular_primeira=1)
    an = Analisador(banco, prov, cc)
    s = an.executar(planejar(banco))
    assert s.blocos_falha == 0 and s.itens == 8 and s.itens_faltando == 0
    # A ref pulada foi pedida de novo.
    assert any("ATENÇÃO" in c for c in prov.chamadas)
    # Espelho herda o resultado da ocorrência analisada.
    herd = banco.execute("SELECT count(*) FROM llm_itens WHERE herdado_de IS NOT NULL").fetchone()[0]
    assert herd == 1
    r = banco.execute(
        "SELECT l.*, a.transcricao FROM llm_itens l JOIN audios a ON a.id = l.audio_id "
        "WHERE a.transcricao LIKE 'Pix feito%'"
    ).fetchone()
    assert r["relevancia"] == 3 and r["trechos_ok"] == 0  # "frase inventada" não confere
    trechos = json.loads(r["trechos"])
    assert [t["confere"] for t in trechos] == [1, 0]
    assert (
        banco.execute("SELECT count(*) FROM llm_item_categorias WHERE categoria='movimentacao_financeira'").fetchone()[
            0
        ]
        >= 2
    )
    assert banco.execute("SELECT count(*) FROM mencoes WHERE confere = 1").fetchone()[0] >= 1
    assert banco.execute("SELECT count(*) FROM memorias_conversa").fetchone()[0] >= 1
    a = banco.execute("SELECT * FROM analises WHERE id = ?", (an.analise_id,)).fetchone()
    assert a["estado"] == "concluida" and a["itens"] == 8 and a["tokens_entrada"] > 0

    # Segunda execução idêntica: tudo reaproveitado, nenhuma chamada nova.
    prov2 = Falso()
    s2 = Analisador(banco, prov2, cc).executar(planejar(banco))
    assert prov2.chamadas == [] and s2.blocos_cache == s2.blocos
    # Mudar o briefing muda o pedido: nada é reaproveitado.
    cc2 = cc.model_copy(update={"briefing": "Novo objetivo"})
    prov3 = Falso()
    s3 = Analisador(banco, prov3, cc2).executar(planejar(banco))
    assert s3.blocos_cache == 0 and prov3.chamadas


def test_triagem_mantida_se_relevancia_igual(banco):
    cc = ler_config(banco)
    Analisador(banco, Falso(), cc).executar(planejar(banco))
    banco.execute("UPDATE llm_itens SET triagem='confirmado', triagem_por='x'")
    banco.commit()
    Analisador(banco, Falso(), cc, reanalisar=True).executar(planejar(banco))
    assert banco.execute("SELECT count(*) FROM llm_itens WHERE triagem IS NULL").fetchone()[0] == 0


def test_erro_definitivo_interrompe(banco):
    an = Analisador(banco, Falso(erro=ErroDefinitivo("HTTP 401")), ler_config(banco))
    with pytest.raises(ErroDefinitivo):
        an.executar(planejar(banco))
    assert banco.execute("SELECT estado FROM analises WHERE id = ?", (an.analise_id,)).fetchone()[0] == "falhou"


def test_estimativa(banco):
    e = estimar(planejar(banco), Falso(preco_entrada=1.0, preco_saida=2.0), ler_config(banco))
    assert e["itens"] == 8 and e["tokens_entrada"] > 0 and e["custo_usd"] > 0


def test_env_carregado(tmp_path, monkeypatch):
    from kinsight.config import load_config

    (tmp_path / "config.yaml").write_text("{}", encoding="utf-8")
    (tmp_path / ".env").write_text("# segredo\nKINSIGHT_TESTE_CHAVE='abc'\n", encoding="utf-8")
    monkeypatch.delenv("KINSIGHT_TESTE_CHAVE", raising=False)
    load_config(tmp_path / "config.yaml")
    import os

    assert os.environ["KINSIGHT_TESTE_CHAVE"] == "abc"
    monkeypatch.delenv("KINSIGHT_TESTE_CHAVE")


def test_json_da_resposta_troca_surrogate_solto():
    # Modelo cortou o emoji ao meio: o json aceita "\ud83d" sozinho, mas o SQLite não grava.
    d = _json_da_resposta(r'{"descricao": "a \ud83d b 😀", "itens": [{"detalhe": "\udc00"}]}')
    assert d == {"descricao": "a � b 😀", "itens": [{"detalhe": "�"}]}
    d["descricao"].encode("utf-8")


class Cortado(Provedor):
    """Ollama falso: corta a resposta até receber o ajuste anti-repetição (ou sempre, se teimoso)."""

    def __init__(self, teimoso: bool = False):
        super().__init__("cortado", PerfilLLM(tipo="ollama", base_url="http://127.0.0.1:1", modelo="x"))
        self.teimoso, self.ajustes = teimoso, []

    def _gerar(self, mensagens, schema, nome_schema, *, ajuste=False):
        self.ajustes.append(ajuste)
        if self.teimoso or not ajuste:
            raise ErroCortado(6000, 0, '{"descricao": "carne carne carne carne')
        return Resposta(texto="{}", dados={})


def test_resposta_cortada_tenta_uma_vez_com_ajuste():
    p = Cortado()
    assert p.gerar([], {}).dados == {}
    assert p.ajustes == [False, True]


def test_resposta_cortada_de_novo_desiste_sem_gastar_as_4_tentativas():
    p = Cortado(teimoso=True)
    with pytest.raises(ErroLLM, match=r"6000 tokens.*carne carne.*ajuste anti-repetição"):
        p.gerar([], {})
    assert p.ajustes == [False, True]


def test_laco_detecta_repeticao_mas_nao_risada_nem_tracejado():
    from kinsight.llm.provedores import _laco

    assert _laco({"texto_visivel": "45 CUBANGO, " + "110, " * 40})
    assert _laco({"itens": [{"detalhe": "ok"}, {"detalhe": "100g, " * 20}]})
    assert not _laco({"t": "kkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkkk " + "-" * 60 + " R$ 110, 110 e 120"})


class Repetidor(Provedor):
    """Devolve JSON válido mas em laço até receber o ajuste."""

    def __init__(self):
        super().__init__("rep", PerfilLLM(tipo="ollama", base_url="http://127.0.0.1:1", modelo="x"))
        self.ajustes = []

    def _gerar(self, mensagens, schema, nome_schema, *, ajuste=False):
        self.ajustes.append(ajuste)
        d = {"texto_visivel": "OK" if ajuste else "110, " * 30}
        return Resposta(texto=json.dumps(d), dados=d, tokens_saida=500)


def test_repeticao_vigiada_refaz_com_ajuste():
    p = Repetidor()
    assert p.gerar([], {}, vigiar_repeticao=True).dados == {"texto_visivel": "OK"}
    assert p.ajustes == [False, True]
    assert Repetidor().gerar([], {}).dados["texto_visivel"].startswith("110")  # sem vigiar: não interfere


def _azure(responder, monkeypatch, **kw) -> Provedor:
    monkeypatch.setenv("KINSIGHT_TESTE_AZURE", "chave-azure")
    perfil = PerfilLLM(
        tipo="azure",
        base_url="https://recurso.cognitiveservices.azure.com/",
        modelo="gpt-deploy",
        api_key_env="KINSIGHT_TESTE_AZURE",
        allow_remote=True,
        temperature=None,
        tentativas=2,
        **kw,
    )
    prov = criar_provedor("azure", perfil)
    prov._http = httpx.Client(transport=httpx.MockTransport(responder))
    return prov


def _completion(conteudo: str, fim: str = "stop") -> dict:
    return {
        "model": "gpt-6-luna",
        "choices": [{"message": {"content": conteudo}, "finish_reason": fim}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3},
    }


def test_azure_rota_de_deployments_e_chave_no_cabecalho(monkeypatch):
    pedidos = []

    def responder(req: httpx.Request) -> httpx.Response:
        pedidos.append(req)
        return httpx.Response(200, json=_completion('{"ok": true}'))

    prov = _azure(responder, monkeypatch, api_version="2024-12-01-preview")
    assert isinstance(prov, Azure) and prov.remoto
    r = prov.gerar([{"role": "user", "content": "oi"}], {"type": "object"})
    assert r.dados == {"ok": True} and r.tokens_entrada == 12 and r.modelo == "gpt-6-luna"
    req = pedidos[0]
    assert str(req.url) == (
        "https://recurso.cognitiveservices.azure.com/openai/deployments/gpt-deploy/chat/completions"
        "?api-version=2024-12-01-preview"
    )
    assert req.headers["api-key"] == "chave-azure" and "authorization" not in req.headers
    corpo = json.loads(req.content)
    assert corpo["model"] == "gpt-deploy" and "temperature" not in corpo
    assert prov.modelos() == ["gpt-deploy"]  # a rota de deployments não lista


def test_azure_rota_v1_sem_versao(monkeypatch):
    urls = []

    def responder(req: httpx.Request) -> httpx.Response:
        urls.append(str(req.url))
        return httpx.Response(200, json=_completion("{}"))

    _azure(responder, monkeypatch).gerar([], {})
    assert urls == ["https://recurso.cognitiveservices.azure.com/openai/v1/chat/completions"]


def test_azure_sem_chave_e_definitivo(monkeypatch):
    prov = _azure(
        lambda req: httpx.Response(200, json=_completion("{}")), monkeypatch, api_version="2024-12-01-preview"
    )
    monkeypatch.delenv("KINSIGHT_TESTE_AZURE")
    with pytest.raises(ErroDefinitivo, match="KINSIGHT_TESTE_AZURE"):
        prov.gerar([], {})


def test_azure_filtro_de_conteudo_falha_so_o_pedido_sem_repetir(monkeypatch):
    chamadas = []

    def barrado_na_entrada(req: httpx.Request) -> httpx.Response:
        chamadas.append(1)
        return httpx.Response(400, json={"error": {"code": "content_filter", "message": "filtered"}})

    prov = _azure(barrado_na_entrada, monkeypatch, api_version="2024-12-01-preview")
    with pytest.raises(ErroFiltro) as e:
        prov.gerar([], {})
    assert not isinstance(e.value, ErroDefinitivo) and len(chamadas) == 1  # não para a tarefa e não repete

    chamadas.clear()

    def barrado_na_saida(req: httpx.Request) -> httpx.Response:
        chamadas.append(1)
        return httpx.Response(200, json=_completion("", "content_filter"))

    with pytest.raises(ErroFiltro):
        _azure(barrado_na_saida, monkeypatch, api_version="2024-12-01-preview").gerar([], {})
    assert len(chamadas) == 1

    def outro_400(req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": "DeploymentNotFound"}})

    with pytest.raises(ErroDefinitivo, match="DeploymentNotFound"):
        _azure(outro_400, monkeypatch, api_version="2024-12-01-preview").gerar([], {})


def test_paralelo_sobrepoe_o_do_perfil(banco):
    plano = planejar(banco)
    base = estimar(plano, Falso(max_concorrencia=1), ler_config(banco))
    assert base["concorrencia"] == 1
    assert estimar(plano, Falso(max_concorrencia=1), ler_config(banco), paralelo=2)["concorrencia"] == min(
        2, len(plano.conversas)
    )


def test_bloco_falho_conta_itens_sem_classificacao(banco):
    an = Analisador(banco, Falso(erro=ErroLLM("HTTP 429")), ler_config(banco))
    s = an.executar(planejar(banco))
    assert s.blocos_falha > 0 and s.itens_faltando > 0
