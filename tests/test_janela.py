"""Janela de contexto: lotes da síntese acompanham o perfil e detecção do que o modelo aceita (Ollama simulado)."""

from __future__ import annotations

import httpx
from pydantic import TypeAdapter

from kinsight.api.respostas.llm import DeteccaoJanela
from kinsight.config import PerfilLLM
from kinsight.llm.provedores import OpenAICompat, aviso_janela, criar_provedor, detectar
from kinsight.sintese import dossie, fatos
from kinsight.sintese.base import limite_pedido

GEMMA = PerfilLLM(modelo="gemma4:12b", context_window=16384, max_tokens_saida=6000)


def test_lotes_iguais_na_janela_de_referencia():
    # o perfil de hoje (gemma 12b, 16384) mantém os lotes de sempre: nada já feito é refeito
    assert dossie.tokens_lote(GEMMA) == dossie.TOKENS_LOTE == dossie.tokens_lote(None)
    assert fatos.tokens_lote(GEMMA) == fatos.TOKENS_LOTE == fatos.tokens_lote(None)
    pequeno = PerfilLLM(context_window=8192, max_tokens_saida=2048)
    assert dossie.tokens_lote(pequeno) == dossie.TOKENS_LOTE and fatos.tokens_lote(pequeno) == fatos.TOKENS_LOTE


def test_lotes_crescem_com_a_janela_e_cabem():
    grande = PerfilLLM(context_window=65536, max_tokens_saida=16384)
    d, f = dossie.tokens_lote(grande), fatos.tokens_lote(grande)
    assert dossie.TOKENS_LOTE < d <= dossie.TOKENS_LOTE * 4
    assert fatos.TOKENS_LOTE < f <= grande.max_tokens_saida // 2
    assert d * 3.2 / 2.7 < limite_pedido(grande)  # o lote, na conta conservadora, cabe no pedido
    # acima de 4× a janela de referência os lotes não crescem mais
    enorme = PerfilLLM(context_window=262144, max_tokens_saida=16384)
    assert dossie.tokens_lote(enorme) == dossie.TOKENS_LOTE * 4 and fatos.tokens_lote(enorme) == f
    # janela grande com resposta curta: os fatos não crescem (a resposta cresce com o lote)
    assert fatos.tokens_lote(PerfilLLM(context_window=65536, max_tokens_saida=6000)) == fatos.TOKENS_LOTE


def _ollama(perfil: PerfilLLM, janela: int | None, ps: list[dict]):
    def resp(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/show":
            info = {"general.architecture": "gemma4"} | ({"gemma4.context_length": janela} if janela else {})
            return httpx.Response(200, json={"model_info": info})
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": ps})
        return httpx.Response(404)

    prov = criar_provedor("local", perfil)
    prov._http = httpx.Client(transport=httpx.MockTransport(resp))
    return prov


def test_detectar_mostra_janela_e_gpu_sem_sugerir_dobrar():
    prov = _ollama(GEMMA, 262144, [{"name": "gemma4:12b", "size": 10, "size_vram": 10, "context_length": 16384}])
    d = detectar(prov)
    TypeAdapter(DeteccaoJanela).validate_python(d)
    assert d["janela_modelo"] == 262144 and d["carregado"]["fracao_gpu"] == 1 and "sugestao" not in d
    assert any("inteiro na GPU" in a for a in d["avisos"])


def test_detectar_acusa_modelo_na_cpu():
    prov = _ollama(GEMMA, 262144, [{"name": "gemma4:12b", "size": 100, "size_vram": 70, "context_length": 16384}])
    assert any("30% do modelo" in a for a in detectar(prov)["avisos"])


def test_detectar_perfil_maior_que_o_modelo_e_sem_aviso_na_tarefa():
    perfil = PerfilLLM(modelo="m", context_window=32768, max_tokens_saida=6000)
    prov = _ollama(perfil, 8192, [])
    d = detectar(prov)
    assert d["carregado"] is None and any("reduza" in a for a in d["avisos"])
    assert aviso_janela(prov) is None
    assert aviso_janela(_ollama(GEMMA, 16384, [])) is None  # o perfil já usa a janela toda


def test_detectar_ollama_fora_do_ar_e_openai():
    prov = _ollama(GEMMA, None, [])
    prov._http = httpx.Client(
        transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("recusada", request=r)))
    )
    assert any("não respondeu" in a for a in detectar(prov)["avisos"]) and aviso_janela(prov) is None
    api = OpenAICompat("api", PerfilLLM(tipo="openai_compat", base_url="https://api.exemplo.com/v1", modelo="x"))
    assert detectar(api)["janela_modelo"] is None and aviso_janela(api) is None


def _calibracao(inst, caso, resultado: dict) -> None:
    import json as _json
    import uuid

    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, resultado, origem, "
        "criado_em, finalizado_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            uuid.uuid4().hex,
            caso.id,
            "calibrar_janela",
            "Calibrar",
            "{}",
            "concluida",
            _json.dumps(resultado),
            "cli",
            "2026-10-02T10:00:00Z",
            "2026-10-02T10:20:00Z",
        ),
    )
    inst.commit()


def test_historico_da_calibracao_e_avisos(cfg, inst, caso, monkeypatch):
    from kinsight.llm import calibracao as cal

    monkeypatch.setattr(cal, "memoria_gpu", lambda: {"nome": "RTX 3060", "total": 12288, "usado": 0, "livre": 12288})
    prov = _ollama(GEMMA, 262144, [])
    prov.nome = "local-gemma"
    assert "nunca foi calibrado" in aviso_janela(prov, inst)
    assert any("nunca foi calibrado" in a for a in detectar(prov, inst)["avisos"])

    assinatura = {"modelo": "gemma4:12b", "bilhoes": None, "quantizacao": None, "gpu": "RTX 3060", "vram_total": 12288}
    _calibracao(
        inst,
        caso,
        {
            "perfil": "local-gemma",
            "assinatura": assinatura,
            "maximo": {"context_window": 131072, "max_tokens_saida": 16384},
            "recomendacao": {"context_window": 65536, "max_tokens_saida": 16384},
            "qualidade": [{"janela": 16384, "taxa": 1.0, "erros": []}, {"janela": 65536, "taxa": 0.8, "erros": []}],
            "sintese_versao": cal.versao_sintese(),
        },
    )
    ult = cal.ultima_calibracao(inst, "local-gemma", cal.assinatura_atual(prov))
    # a recomendação guardada (65536) é refeita pela regra atual a partir das provas: 16384
    assert ult["recomendacao"]["context_window"] == 16384 and not ult["desatualizada"] and ult["com_qualidade"]
    assert aviso_janela(prov, inst) is None  # perfil = recomendação: nada a dizer
    d = detectar(prov, inst)
    assert d["calibracao"]["tarefa"] == ult["tarefa"]
    TypeAdapter(DeteccaoJanela).validate_python(d)  # contrato da rota (modo estrito: campo a mais é erro)

    prov.perfil = prov.perfil.model_copy(update={"context_window": 131072})
    assert "recomendou 16384" in aviso_janela(prov, inst)
    assert "comparação" not in aviso_janela(prov, inst)  # recomendação menor: não pede comparação

    monkeypatch.setattr(cal, "memoria_gpu", lambda: {"nome": "RTX 5090", "total": 32768, "usado": 0, "livre": 32768})
    aviso = aviso_janela(prov, inst)
    assert "desatualizada" in aviso and "RTX 3060 → RTX 5090" in aviso
    assert cal.ultima_calibracao(inst, "outro-perfil") is None


def test_calibracao_de_antes_da_mudanca_na_sintese_e_aviso_da_comparacao(cfg, inst, caso, monkeypatch):
    from kinsight.llm import calibracao as cal
    from tests.test_calibracao import _comparacao

    monkeypatch.setattr(cal, "memoria_gpu", lambda: {"nome": "RTX 3060", "total": 12288, "usado": 0, "livre": 12288})
    prov = _ollama(GEMMA, 262144, [])
    prov.nome = "local-gemma"
    assinatura = {"modelo": "gemma4:12b", "bilhoes": None, "quantizacao": None, "gpu": "RTX 3060", "vram_total": 12288}
    resultado = {
        "perfil": "local-gemma",
        "assinatura": assinatura,
        "maximo": {"context_window": 131072},
        "recomendacao": {"context_window": 65536, "max_tokens_saida": 16384},
        "qualidade": [{"janela": 16384, "taxa": 0.875, "erros": []}, {"janela": 32768, "taxa": 1.0, "erros": []}],
    }
    # prova feita com os prompts antigos (sem versão gravada)
    _calibracao(inst, caso, resultado)
    ult = cal.ultima_calibracao(inst, "local-gemma", cal.assinatura_atual(prov))
    assert ult["desatualizada"] and cal.MUDOU_SINTESE in ult["motivos"]
    assert cal.MUDOU_SINTESE in aviso_janela(prov, inst)
    assert any("desatualizada" in a and cal.MUDOU_SINTESE in a for a in detectar(prov, inst)["avisos"])

    # calibração atual recomendando 32768: o aviso diz o que a comparação real concluiu
    _calibracao(inst, caso, resultado | {"sintese_versao": cal.versao_sintese()})
    assert "ainda não foi comparada" in aviso_janela(prov, inst)
    _comparacao(inst, caso, 32768, aprovada=False, versao=None)
    assert "antes da mudança na síntese" in aviso_janela(prov, inst)
    _comparacao(inst, caso, 32768, aprovada=False)
    aviso = aviso_janela(prov, inst)
    assert "recomendou 32768" in aviso and "reprovou (" in aviso and "referências a itens inexistentes" in aviso
    d = detectar(prov, inst)
    assert d["comparacao"]["aprovada"] is False and any("reprovou" in a for a in d["avisos"])
    _comparacao(inst, caso, 32768, aprovada=True)
    assert "aprovou" in aviso_janela(prov, inst)


def test_vigia_avisa_uma_vez_quando_o_modelo_vai_para_a_cpu():
    prov = _ollama(GEMMA, 262144, [{"name": "gemma4:12b", "size": 100, "size_vram": 60, "context_length": 16384}])
    avisos: list[str] = []
    prov._vigiar()  # sem ninguém ouvindo: não faz nada
    prov.ao_avisar = avisos.append
    prov._vigiar()
    prov._vigiar()
    assert len(avisos) == 1 and "40% do modelo" in avisos[0]
    ok = _ollama(GEMMA, 262144, [{"name": "gemma4:12b", "size": 100, "size_vram": 100, "context_length": 16384}])
    ok.ao_avisar = avisos.append
    ok._vigiar()
    assert len(avisos) == 1
