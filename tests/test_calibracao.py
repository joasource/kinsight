"""Calibração da janela: Ollama e placa simulados (o modelo ocupa 6 GiB + 64 KiB por token de janela)."""

from __future__ import annotations

import json
from itertools import pairwise
from pathlib import Path

import httpx
import pytest
import yaml

from kinsight.config import PerfilLLM
from kinsight.llm import calibracao as cal
from kinsight.llm.provedores import OpenAICompat, Provedor, Resposta, criar_provedor

MIB = 1024 * 1024


class Placa:
    """GPU de ``vram`` MiB; o que não cabe vai para a CPU, como no Ollama."""

    def __init__(
        self,
        vram: int = 12288,
        outros: int = 300,
        janela_modelo: int = 262144,
        limita: int | None = None,
        extra_cheia: int = 0,
    ):
        self.vram, self.outros, self.janela_modelo, self.limita = vram, outros, janela_modelo, limita
        self.extra_cheia = extra_cheia  # MiB a mais quando o contexto está ocupado (pedido grande)
        self.ctx: int | None = None
        self.cheio = False
        self.cargas: list[int] = []
        self.provas: list[int] = []

    def tamanho(self) -> int:
        return 6144 + self.ctx * 64 // 1024 + (self.extra_cheia if self.cheio else 0)  # MiB

    def na_gpu(self) -> int:
        return min(self.tamanho(), self.vram - self.outros)

    def livre(self) -> dict:
        usado = self.outros + (self.na_gpu() if self.ctx else 0)
        return {"total": self.vram, "usado": usado, "livre": self.vram - usado}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/show":
            return httpx.Response(
                200,
                json={
                    "model_info": {"gemma4.context_length": self.janela_modelo},
                    "details": {"parameter_size": "11.9B", "quantization_level": "Q4_K_M"},
                },
            )
        if req.url.path == "/api/ps":
            ms = (
                []
                if self.ctx is None
                else [
                    {
                        "name": "gemma4:12b",
                        "size": self.tamanho() * MIB,
                        "size_vram": self.na_gpu() * MIB,
                        "context_length": self.ctx,
                    }
                ]
            )
            return httpx.Response(200, json={"models": ms})
        corpo = json.loads(req.content)
        if corpo.get("keep_alive") == 0:
            self.ctx = None
            return httpx.Response(200, json={})
        self.ctx = min(corpo["options"]["num_ctx"], self.limita or 10**9)
        self.cheio = len(corpo["prompt"]) > 5000
        if self.cheio:
            self.provas.append(self.ctx)
            n = len(corpo["prompt"]) // 3
            return httpx.Response(
                200,
                json={
                    "prompt_eval_count": n,
                    "prompt_eval_duration": n / 1000 * 1e9,
                    "eval_count": 2,
                    "eval_duration": 1e8,
                },
            )
        self.cargas.append(corpo["options"]["num_ctx"])
        return httpx.Response(200, json={"load_duration": 3e9, "eval_count": 32, "eval_duration": 1e9})


def _prov(placa: Placa, ctx: int = 16384):
    prov = criar_provedor("local-gemma", PerfilLLM(modelo="gemma4:12b", context_window=ctx, max_tokens_saida=6000))
    prov._http = httpx.Client(transport=httpx.MockTransport(placa))
    return prov


def test_sobe_ate_nao_caber_refina_e_recomenda_com_folga():
    placa = Placa()  # cabe até ~ (12288-300-6144)*16 = 93.5 mil tokens; com folga de 512 MiB, ~85 mil
    log: list[str] = []
    r = cal.calibrar(_prov(placa), log=log.append, gpu=placa.livre, qualidade=False)
    janelas = [m["janela"] for m in r["medidas"]]
    assert placa.cargas[:3] == [16384, 32768, 65536] and 131072 in placa.cargas
    assert max(placa.cargas) == 131072  # parou no primeiro que não coube
    assert any(65536 < j < 131072 for j in janelas)  # refinou entre os dois
    mx = r["maximo"]
    assert mx["context_window"] % cal.PASSO == 0 and 65536 <= mx["context_window"] < 93_000
    m_mx = next(m for m in r["medidas"] if m["janela"] == mx["context_window"])
    assert m_mx["com_folga"] and m_mx["livre_mib"] >= cal.FOLGA_MIB and m_mx["tokens_s"] == 32.0
    assert placa.provas == [mx["context_window"]] and m_mx["prova_tokens"] > mx["context_window"] // 3
    # sem prova de qualidade: modelo de 11,9 bilhões fica no teto prudente de 32768, não no máximo que cabe
    assert r["recomendacao"] == {"context_window": 32768, "max_tokens_saida": 8192}
    assert r["assinatura"]["bilhoes"] == 11.9 and "teto prudente" in r["motivo"]
    assert placa.ctx is None  # descarregou no fim
    assert any("Prova ok" in x for x in log) and any("Recomendado" in x for x in log)


def test_prova_com_pedido_grande_que_nao_cabe_desce_um_degrau():
    placa = Placa(extra_cheia=3000)  # vazio cabe até ~93 mil; com o contexto ocupado, bem menos
    r = cal.calibrar(_prov(placa), gpu=placa.livre, qualidade=False)
    assert len(placa.provas) >= 2 and placa.provas[0] > placa.provas[-1]
    assert r["maximo"]["context_window"] == placa.provas[-1]
    reprovada = next(m for m in r["medidas"] if m["janela"] == placa.provas[0])
    assert not reprovada["com_folga"] and reprovada["erro"]


def test_folga_insuficiente_nao_e_recomendada():
    placa = Placa(vram=12288, outros=300)
    # 90112 cabe na GPU (fração 1) mas sobram menos de 512 MiB
    placa.ctx = 90112
    assert placa.na_gpu() == placa.tamanho() and placa.livre()["livre"] < cal.FOLGA_MIB
    placa.ctx = None
    m = cal.medir(_prov(placa), 90112, gpu=placa.livre)
    assert m.coube and not m.com_folga
    assert cal.maximo([m]) is None


def test_janela_atual_que_nao_cabe_desce_ate_caber():
    placa = Placa(vram=8192, outros=300)  # cabe só ~ (8192-300-6144)*16 = 27 mil
    r = cal.calibrar(_prov(placa, ctx=65536), teto=65536, gpu=placa.livre, qualidade=False)
    assert placa.cargas[:2] == [65536, 32768] and r["recomendacao"]["context_window"] < 27_000
    assert r["recomendacao"]["max_tokens_saida"] <= r["recomendacao"]["context_window"] // 2


def test_teto_e_janela_do_modelo_limitam_e_ollama_que_limita_e_acusado():
    placa = Placa(vram=48000, janela_modelo=40960)
    r = cal.calibrar(_prov(placa), teto=131072, gpu=placa.livre, qualidade=False)
    assert max(placa.cargas) == 40960 and r["maximo"]["context_window"] == 40960
    assert r["recomendacao"]["context_window"] == 32768
    limitada = Placa(vram=48000, limita=16384)
    r = cal.calibrar(_prov(limitada), gpu=limitada.livre, qualidade=False)
    assert any("OLLAMA_CONTEXT_LENGTH" in (m["erro"] or "") for m in r["medidas"])
    assert r["recomendacao"]["context_window"] == 16384


def test_so_perfil_ollama():
    api = OpenAICompat("api", PerfilLLM(tipo="openai_compat", base_url="https://api.exemplo.com/v1", modelo="x"))
    with pytest.raises(ValueError, match="só vale para perfis Ollama"):
        cal.calibrar(api)


CONFIG = """\
# Configuração de teste
llm:
  perfil_ativo: "local-gemma"
  perfis:
    local-gemma:
      tipo: "ollama"
      modelo: "gemma4:12b"
      context_window: 16384      # cabe na RTX 3060
      temperature: 0.2
      max_tokens_saida: 6000
    outro:
      tipo: "ollama"
      context_window: 8192
    sem-valores:
      tipo: "ollama"
      modelo: "x"

  embeddings:
    modelo: "nomic"
"""


def test_aplicar_no_config_preserva_o_resto_e_faz_copia(tmp_path):
    arq = tmp_path / "config.yaml"
    arq.write_text(CONFIG, encoding="utf-8")
    r = cal.aplicar_no_config("local-gemma", 32768, 8192, arq)
    novo = arq.read_text(encoding="utf-8")
    assert "context_window: 32768      # cabe na RTX 3060" in novo and "max_tokens_saida: 8192" in novo
    mudou = [(a, b) for a, b in zip(CONFIG.splitlines(), novo.splitlines(), strict=True) if a != b]
    comentario = "      # cabe na RTX 3060"
    assert mudou == [
        ("      context_window: 16384" + comentario, "      context_window: 32768" + comentario),
        ("      max_tokens_saida: 6000", "      max_tokens_saida: 8192"),
    ]
    assert r["antes"] == {"context_window": 16384, "max_tokens_saida": 6000}
    assert Path(r["copia"]).parent == tmp_path / "backups"
    assert Path(r["copia"]).read_text(encoding="utf-8") == CONFIG

    cal.aplicar_no_config("sem-valores", 65536, 16384, arq)
    d = yaml.safe_load(arq.read_text(encoding="utf-8"))
    assert d["llm"]["perfis"]["sem-valores"] == {
        "tipo": "ollama",
        "modelo": "x",
        "context_window": 65536,
        "max_tokens_saida": 16384,
    }
    assert d["llm"]["perfis"]["outro"] == {"tipo": "ollama", "context_window": 8192}
    assert d["llm"]["embeddings"] == {"modelo": "nomic"}

    with pytest.raises(ValueError, match="não está"):
        cal.aplicar_no_config("inexistente", 32768, 8192, arq)
    with pytest.raises(ValueError, match="intervalo"):
        cal.aplicar_no_config("local-gemma", 32768, 40000, arq)


def test_api_aplica_janela_audita_e_recarrega(cfg, inst, caso):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario
    from kinsight.config import get_config

    arq = cfg.base_dir / "config.yaml"
    arq.write_text("caminhos:\n  dados: data\n" + CONFIG.split("\n", 1)[1], encoding="utf-8")
    get_config.cache_clear()
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"})
        c.headers.update({"X-Kinsight": "1"})
        assert get_config().llm.perfis["local-gemma"].context_window == 16384
        # janela maior sem comparação em conversas reais aprovando: recusa (409), a não ser com forcar
        r = c.post("/api/llm/perfis/local-gemma/janela", json={"context_window": 32768, "max_tokens_saida": 8192})
        assert r.status_code == 409 and "kinsight llm comparar --janela 32768" in r.json()["detail"]
        _comparacao(inst, caso, 32768, aprovada=False)
        r = c.post("/api/llm/perfis/local-gemma/janela", json={"context_window": 32768, "max_tokens_saida": 8192})
        assert r.status_code == 409 and "REPROVOU" in r.json()["detail"]
        _comparacao(inst, caso, 32768, aprovada=True)
        r = c.post("/api/llm/perfis/local-gemma/janela", json={"context_window": 32768, "max_tokens_saida": 8192})
        assert r.status_code == 200, r.text
        assert get_config().llm.perfis["local-gemma"].context_window == 32768  # sem reiniciar
        assert (
            c.post("/api/llm/perfis/nada/janela", json={"context_window": 32768, "max_tokens_saida": 8192}).status_code
            == 404
        )
        # perfil desconhecido: a tarefa é recusada já na criação
        t = c.post("/api/tarefas", json={"operacao": "calibrar_janela", "parametros": {"perfil": "nada"}})
        assert t.status_code == 400
        # forcar grava sem comparação, e a auditoria registra
        r = c.post(
            "/api/llm/perfis/local-gemma/janela",
            json={"context_window": 65536, "max_tokens_saida": 16384, "forcar": True},
        )
        assert r.status_code == 200, r.text
        # reduzir a janela não pede comparação
        r = c.post("/api/llm/perfis/local-gemma/janela", json={"context_window": 16384, "max_tokens_saida": 6000})
        assert r.status_code == 200, r.text
    aud = inst.execute("SELECT * FROM auditoria WHERE acao = 'llm_janela_aplicar' ORDER BY id").fetchall()
    assert aud[0]["alvo"] == "local-gemma" and "16384 → 32768" in aud[0]["detalhes"]
    assert "SEM COMPARAÇÃO" not in aud[0]["detalhes"] and "SEM COMPARAÇÃO APROVANDO" in aud[1]["detalhes"]
    assert "SEM COMPARAÇÃO" not in aud[2]["detalhes"]


def _comparacao(
    inst,
    caso,
    janela: int,
    aprovada: bool,
    perfil: str = "local-gemma",
    modelo: str = "gemma4:12b",
    versao: str | None = "atual",
) -> None:
    import uuid

    base = {
        "fatos": 10,
        "fatos_refs_invalidas": 0,
        "trechos_divergentes": 1,
        "dossie_refs_invalidas": 0,
        "sem_fonte": 0,
        "pessoas": 3,
        "cronologia": 8,
        "chamadas": 4,
        "segundos": 100,
        "erros": 0,
    }
    cand = base | ({} if aprovada else {"fatos_refs_invalidas": 17, "fatos": 4})
    res = {
        "perfil": perfil,
        "modelo": modelo,
        "atual": {"context_window": 16384, "max_tokens_saida": 6000},
        "candidata": {"context_window": janela, "max_tokens_saida": 8192},
        "conversas": [{"id": 1}],
        "totais": {"atual": base, "candidata": cand},
    }
    if versao:
        res["sintese_versao"] = cal.versao_sintese() if versao == "atual" else versao
    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, resultado, origem, "
        "criado_em, finalizado_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            uuid.uuid4().hex,
            caso.id,
            "comparar_janela",
            "Comparar",
            "{}",
            "concluida",
            json.dumps(res),
            "cli",
            "2026-10-02T10:00:00Z",
            "2026-10-02T10:20:00Z",
        ),
    )
    inst.commit()


def test_veredito_da_comparacao():
    from kinsight.sintese.comparacao import veredito

    base = {
        "fatos": 20,
        "fatos_refs_invalidas": 0,
        "trechos_divergentes": 2,
        "dossie_refs_invalidas": 1,
        "sem_fonte": 0,
        "erros": 0,
    }
    assert veredito({"atual": base, "candidata": base | {"fatos": 22}})["aprovada"]
    # janela maior que descarta fatos por número de item errado não é aprovada
    v = veredito({"atual": base, "candidata": base | {"fatos_refs_invalidas": 17}})
    assert not v["aprovada"] and "18 referências a itens inexistentes (atual: 1)" in v["motivos"][0]
    assert v["refs_invalidas"] == {"atual": 1, "candidata": 18}
    assert not veredito({"atual": base, "candidata": base | {"fatos": 15}})["aprovada"]
    assert not veredito({"atual": base, "candidata": base | {"erros": 1}})["aprovada"]
    assert veredito({"atual": base, "candidata": base | {"trechos_divergentes": 3}})["aprovada"]  # tolerância


def test_ultima_comparacao_por_perfil_modelo_e_janela(inst, caso):
    assert cal.ultima_comparacao(inst, "local-gemma", "gemma4:12b", 32768) is None
    _comparacao(inst, caso, 32768, aprovada=True)
    _comparacao(inst, caso, 32768, aprovada=False, modelo="outro:7b")
    _comparacao(inst, caso, 65536, aprovada=False)
    c = cal.ultima_comparacao(inst, "local-gemma", "gemma4:12b", 32768)
    assert c["aprovada"] and c["conversas"] == 1
    assert not cal.ultima_comparacao(inst, "local-gemma", "gemma4:12b", 65536)["aprovada"]
    assert cal.exige_comparacao(inst, "local-gemma", "gemma4:12b", 16384, 32768) is None
    assert "REPROVOU" in cal.exige_comparacao(inst, "local-gemma", "gemma4:12b", 16384, 65536)
    assert "Nenhuma comparação" in cal.exige_comparacao(inst, "local-gemma", "gemma4:12b", 16384, 131072)
    assert cal.exige_comparacao(inst, "local-gemma", "gemma4:12b", 32768, 16384) is None
    assert cal.situacao_comparacao(None, 32768).startswith("ainda não foi comparada")
    assert "aprovou" in cal.situacao_comparacao(cal.ultima_comparacao(inst, "local-gemma", "gemma4:12b", 32768), 32768)


def test_comparacao_de_antes_da_mudanca_na_sintese_nao_vale(inst, caso):
    # comparação feita com os prompts antigos (sem versão gravada), aprovando ou não
    _comparacao(inst, caso, 32768, aprovada=True, versao=None)
    c = cal.ultima_comparacao(inst, "local-gemma", "gemma4:12b", 32768)
    assert c["desatualizada"] and c["aprovada"]
    aviso = cal.exige_comparacao(inst, "local-gemma", "gemma4:12b", 16384, 32768)
    assert "Nenhuma comparação" in aviso and f"tarefa #{c['tarefa']} é de antes" in aviso
    assert "antes da mudança na síntese" in cal.situacao_comparacao(c, 32768)
    _comparacao(inst, caso, 32768, aprovada=True, versao="1.0/2.0")
    assert cal.ultima_comparacao(inst, "local-gemma", "gemma4:12b", 32768)["desatualizada"]


# ─── prova de qualidade ──────────────────────────────────────────────────────


class Esquecido(Provedor):
    """Acha os fatos plantados, mas acima de ``limite`` caracteres de pedido esquece o que está no meio."""

    def __init__(self, nome, perfil, limite: int = 10**9):
        super().__init__(nome, perfil)
        self.limite = limite

    def _gerar(self, mensagens, schema, nome_schema, **_):
        from kinsight.sintese.qualidade import PLANTADOS

        user = mensagens[-1]["content"]
        linhas = [ln for ln in user.splitlines() if ln.startswith("[ref ")]
        achados = []
        for pos, ln in enumerate(linhas):
            frase = next((f for f, _, _ in PLANTADOS if f in ln), None)
            if frase is None:
                continue
            if len(user) > self.limite and 0.2 < pos / len(linhas) < 0.8:
                continue
            achados.append((int(ln[5 : ln.index("]")]), frase))
        if nome_schema == "fatos":
            dados = {
                "fatos": [
                    {
                        "tipo": "transacao",
                        "descricao": f,
                        "quando": "",
                        "valor": "",
                        "partes": [],
                        "ref": a,
                        "trecho": f[:50],
                    }
                    for a, f in achados
                ]
            }
        else:
            dados = {
                "sintese": [],
                "pessoas": [],
                "pontos_atencao": [],
                "cronologia": [{"texto": f, "refs": [a]} for a, f in achados],
            }
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=len(user) // 3, tokens_saida=50)


def test_material_sintetico_tem_o_tamanho_do_lote_e_os_fatos_no_lugar():
    from kinsight.sintese import fatos
    from kinsight.sintese.qualidade import PLANTADOS, material_sintetico

    mat, plant = material_sintetico(6000, fatos._custo, semente=1)
    total = sum(fatos._custo(i) for i in mat.itens)
    assert 0.9 * 6000 <= total <= 1.1 * 6000 and len(plant) == len(PLANTADOS)
    ids = [i.audio_id for i in mat.itens]
    posicoes = sorted(ids.index(a) / len(ids) for a in plant)
    assert posicoes[0] < 0.1 and posicoes[-1] > 0.9 and any(0.4 < p < 0.6 for p in posicoes)
    assert material_sintetico(6000, fatos._custo, semente=1)[1] == plant  # reproduzível


def test_material_sintetico_tem_numeros_de_item_realistas():
    from kinsight.sintese import fatos
    from kinsight.sintese.qualidade import material_sintetico

    mat, _ = material_sintetico(12000, fatos._custo, semente=7)
    ids = [i.audio_id for i in mat.itens]
    assert ids == sorted(set(ids)) and ids[0] >= 1000  # crescentes, sem repetição, 4+ dígitos
    saltos = [b - a for a, b in pairwise(ids)]
    assert max(saltos) >= 40 and saltos.count(1) > len(saltos) // 4  # seguidos, com saltos de itens irrelevantes


class Desatento(Esquecido):
    """Acha tudo, mas cita o item vizinho (o erro de número que aparece com lote maior)."""

    def _gerar(self, mensagens, schema, nome_schema, **kw):
        r = super()._gerar(mensagens, schema, nome_schema, **kw)
        for f in r.dados.get("fatos") or []:
            f["ref"] += 1
        for e in r.dados.get("cronologia") or []:
            e["refs"] = [a + 1 for a in e["refs"]]
        return r


def test_qualidade_conta_fato_achado_com_item_errado():
    from kinsight.sintese import qualidade as q

    perfil = PerfilLLM(modelo="gemma4:12b")
    r = q.provar_janela("p", perfil, 16384, 6000, 1, log=lambda _: None, fabrica=Desatento)
    assert r["achados"] == 0 and r["item_errado"] == r["total"] == 12 and r["taxa"] == 0.0


def test_qualidade_escolhe_a_maior_janela_que_nao_perde_fatos():
    from kinsight.sintese import qualidade as q

    perfil = PerfilLLM(modelo="gemma4:12b")
    boa = q.provar_janela(
        "p", perfil, 16384, 6000, 1, log=lambda _: None, fabrica=lambda n, pf: Esquecido(n, pf, limite=50_000)
    )
    assert boa["taxa"] == 1.0 and boa["lote_dossie"] == 6000 and not boa["erros"] and boa["item_errado"] == 0
    media = q.provar_janela(
        "p", perfil, 32768, 8192, 1, log=lambda _: None, fabrica=lambda n, pf: Esquecido(n, pf, limite=50_000)
    )
    ruim = q.provar_janela(
        "p", perfil, 65536, 16384, 1, log=lambda _: None, fabrica=lambda n, pf: Esquecido(n, pf, limite=50_000)
    )
    assert ruim["taxa"] < 0.95 and "meio" in ruim["perdidos_em"]
    janela, motivo = q.escolher([boa, media, ruim])
    assert media["taxa"] == 1.0 and janela == 32768 and "32768: 100%" in motivo


def test_escolher_nao_premia_janela_maior_que_empata_com_a_pior():
    from kinsight.sintese.qualidade import escolher

    def p(j, taxa, erros=()):
        return {"janela": j, "taxa": taxa, "erros": list(erros)}

    # acerto 88% / 100% / 88% → fica a janela do meio
    assert escolher([p(16384, 0.875), p(32768, 1.0), p(65536, 0.875)])[0] == 32768
    assert escolher([p(16384, 1.0), p(32768, 1.0), p(65536, 0.96)])[0] == 65536  # dentro da tolerância
    assert escolher([p(16384, 1.0), p(32768, 0.9)])[0] == 16384
    assert escolher([p(16384, 0.8), p(32768, 1.0, ["dossie: cortada"])])[0] == 16384  # com erro não vale
    assert escolher([p(16384, 0.0), p(32768, 0.0)])[0] == 16384


def test_calibrar_com_qualidade_recomenda_pela_prova_e_nao_pelo_maximo():
    placa = Placa(vram=48000)  # tudo cabe até 131072
    r = cal.calibrar(_prov(placa), gpu=placa.livre, repeticoes=1, fabrica=lambda n, pf: Esquecido(n, pf, limite=60_000))
    assert r["maximo"]["context_window"] == 131072
    assert [p["janela"] for p in r["qualidade"]] == [16384, 32768, 65536]  # acima disso os lotes não mudam
    assert r["recomendacao"]["context_window"] < 65536 and "acha tanto quanto a melhor" in r["motivo"]


def test_aplicar_pela_comparacao_exige_aprovacao_e_gpu(inst, caso):
    from tests.test_janela import _calibracao

    gpu = {"modelo": "gemma4:12b", "bilhoes": None, "quantizacao": None, "gpu": "RTX 3060", "vram_total": 12288}
    impede = cal.impede_aplicar_comparada
    assert "já usa" in impede(inst, "local-gemma", "gemma4:12b", 16384, 16384)
    assert "Nenhuma comparação" in impede(inst, "local-gemma", "gemma4:12b", 16384, 32768)
    _comparacao(inst, caso, 32768, aprovada=True, versao=None)
    assert "antes da mudança" in impede(inst, "local-gemma", "gemma4:12b", 16384, 32768)
    _comparacao(inst, caso, 32768, aprovada=False)
    assert "REPROVOU" in impede(inst, "local-gemma", "gemma4:12b", 16384, 32768)
    _comparacao(inst, caso, 32768, aprovada=True)
    # aprovada, mas janela maior sem calibração que mostre que cabe na GPU
    assert "Nenhuma calibração" in impede(inst, "local-gemma", "gemma4:12b", 16384, 32768)
    # janela menor não precisa da GPU
    assert impede(inst, "local-gemma", "gemma4:12b", 65536, 32768) is None
    # provedor de API (Azure): a janela não ocupa a placa, basta a comparação aprovar
    assert impede(inst, "local-gemma", "gemma4:12b", 16384, 32768, gpu=False) is None
    base = {"perfil": "local-gemma", "assinatura": gpu, "recomendacao": None}
    _calibracao(inst, caso, base | {"maximo": {"context_window": 16384, "max_tokens_saida": 6000}})
    assert "cabe na GPU com folga até 16384" in impede(inst, "local-gemma", "gemma4:12b", 16384, 32768, gpu)
    _calibracao(inst, caso, base | {"maximo": {"context_window": 65536, "max_tokens_saida": 16384}})
    assert impede(inst, "local-gemma", "gemma4:12b", 16384, 32768, gpu) is None
    outra = gpu | {"gpu": "RTX 5090", "vram_total": 32768}
    assert "desatualizada" in impede(inst, "local-gemma", "gemma4:12b", 16384, 32768, outra)


def test_api_aplica_janela_comparada(cfg, inst, caso, monkeypatch):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario
    from kinsight.config import get_config
    from tests.test_janela import _calibracao

    monkeypatch.setattr(cal, "assinatura_atual", lambda prov: None)  # sem consultar o Ollama da máquina
    arq = cfg.base_dir / "config.yaml"
    arq.write_text("caminhos:\n  dados: data\n" + CONFIG.split("\n", 1)[1], encoding="utf-8")
    get_config.cache_clear()
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"})
        c.headers.update({"X-Kinsight": "1"})
        url = "/api/llm/perfis/local-gemma/janela-comparada"
        r = c.post(url, json={"janela": 32768})
        assert r.status_code == 409 and "Nenhuma comparação" in r.json()["detail"]
        _comparacao(inst, caso, 32768, aprovada=True)
        r = c.post(url, json={"janela": 32768})
        assert r.status_code == 409 and "Nenhuma calibração" in r.json()["detail"]
        _calibracao(inst, caso, {"perfil": "local-gemma", "maximo": {"context_window": 65536}, "recomendacao": None})
        r = c.post(url, json={"janela": 32768})
        assert r.status_code == 200, r.text
        assert get_config().llm.perfis["local-gemma"].context_window == 32768
        assert get_config().llm.perfis["local-gemma"].max_tokens_saida == cal.saida_para(32768)
        assert c.post(url, json={"janela": 2048}).status_code == 422
    aud = inst.execute("SELECT detalhes FROM auditoria WHERE acao = 'llm_janela_aplicar'").fetchall()
    assert len(aud) == 1 and "pela comparação da tarefa #" in aud[0]["detalhes"]


def test_api_aplica_janela_comparada_na_azure_sem_calibracao(cfg, inst, caso, monkeypatch):
    """Na Azure o modelo roda fora da máquina: a janela maior aprovada na comparação grava sem calibração da GPU
    (que nem roda para perfil de API)."""
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario
    from kinsight.config import get_config

    monkeypatch.setattr(cal, "assinatura_atual", lambda prov: None)
    azure = (
        '    azure-gpt:\n      tipo: "azure"\n      base_url: "https://exemplo.openai.azure.com"\n'
        '      modelo: "gpt-teste"\n      context_window: 16384\n      max_tokens_saida: 6000\n'
    )
    arq = cfg.base_dir / "config.yaml"
    texto = "caminhos:\n  dados: data\n" + CONFIG.split("\n", 1)[1]
    arq.write_text(texto.replace("  perfis:\n", "  perfis:\n" + azure, 1), encoding="utf-8")
    get_config.cache_clear()
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"})
        c.headers.update({"X-Kinsight": "1"})
        url = "/api/llm/perfis/azure-gpt/janela-comparada"
        r = c.post(url, json={"janela": 65536})
        assert r.status_code == 409 and "Nenhuma comparação" in r.json()["detail"]
        _comparacao(inst, caso, 65536, aprovada=False, perfil="azure-gpt", modelo="gpt-teste")
        r = c.post(url, json={"janela": 65536})
        assert r.status_code == 409 and "REPROVOU" in r.json()["detail"]
        _comparacao(inst, caso, 65536, aprovada=True, perfil="azure-gpt", modelo="gpt-teste")
        r = c.post(url, json={"janela": 65536})
        assert r.status_code == 200, r.text
        assert get_config().llm.perfis["azure-gpt"].context_window == 65536
        assert get_config().llm.perfis["azure-gpt"].max_tokens_saida == cal.saida_para(65536)
