"""Central de processamento: situação das etapas, itens desatualizados (v17) e lançamento das tarefas."""

from __future__ import annotations

import pytest

from kinsight.casos import ler_config
from kinsight.config import get_config
from kinsight.db import init_db
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import planejar, planejar_itens
from kinsight.processamento import itens_da_etapa, pendentes, preencher_impressoes, situacao
from tests.test_api import client, login  # noqa: F401 — fixture
from tests.test_llm import Falso
from tests.test_multifonte import api_dois, caso_um, dois_aparelhos  # noqa: F401 — fixtures


def _id(conn, iped_id: int) -> int:
    return conn.execute("SELECT id FROM audios WHERE iped_id = ?", (iped_id,)).fetchone()[0]


def test_situacao_e_desatualizados(cfg, banco):
    s = situacao(banco, get_config())
    assert s["classificacao"]["nunca"] and s["classificacao"]["pendentes"] == 9
    # Áudio 3 (sem texto, com arquivo, sem Whisper) falta transcrever.
    assert s["transcricao"]["pendentes"] == 1
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco))
    s = situacao(banco, get_config())
    assert s["classificacao"]["pendentes"] == 0 and s["classificacao"]["desatualizados"] == 0
    # O texto muda depois da classificação: desatualizado; reclassificado, volta a valer.
    alvo = _id(banco, 5)
    banco.execute("UPDATE audios SET transcricao = 'Outro texto' WHERE id = ?", (alvo,))
    s = situacao(banco, get_config(), ids=True)
    assert s["classificacao"]["desatualizados"] == 1 and s["classificacao"]["ids"] == [alvo]
    assert itens_da_etapa(banco, get_config(), ["classificacao"]) == ([alvo], ["classificar"], None)
    assert pendentes(banco, "classificacao") == [alvo]
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar_itens(banco, [alvo]))
    assert situacao(banco, get_config())["classificacao"]["desatualizados"] == 0


def test_situacao_guardada_acompanha_o_banco(cfg, banco):
    """As contas caras ficam em cache enquanto o banco não muda; uma gravação confirmada as refaz."""
    from kinsight import processamento as pr

    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco))
    banco.commit()
    pr._cache.clear()
    a = situacao(banco, get_config(), ids=True)
    assert pr._cache  # guardou
    assert situacao(banco, get_config(), ids=True) == a  # do cache, mesma resposta
    alvo = _id(banco, 5)
    banco.execute("UPDATE audios SET transcricao = 'Texto novo depois' WHERE id = ?", (alvo,))
    banco.commit()
    s = situacao(banco, get_config(), ids=True)
    assert s["classificacao"]["desatualizados"] == 1 and s["classificacao"]["ids"] == [alvo]
    assert s["busca"]["pendentes"] >= 1  # o texto indexado mudou: a busca não usou o valor velho


def test_migracao_v17_usa_as_datas(cfg, banco):
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco))
    a, b = _id(banco, 1), _id(banco, 5)
    # Simula um caso v16: sem impressão; o áudio 1 ganhou depois uma transcrição nova, adotada.
    banco.execute("UPDATE llm_itens SET texto_hash = NULL, atualizado_em = '2026-01-01T00:00:00Z'")
    banco.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, criado_em) "
        "VALUES (?, 'whisper:x', 'novo', '2026-02-01T00:00:00Z')",
        (a,),
    )
    banco.execute("UPDATE audios SET transcricao = 'novo', transcricao_versao = 'whisper:x' WHERE id = ?", (a,))
    assert preencher_impressoes(banco) >= 7
    hashes = dict(banco.execute("SELECT audio_id, texto_hash FROM llm_itens"))
    assert hashes[a] is None and hashes[b] is not None
    assert situacao(banco, get_config(), ids=True)["classificacao"]["ids"] == [a]


def test_migracao_de_caso_v16(cfg, banco):
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco))
    banco.execute("UPDATE llm_itens SET texto_hash = NULL")
    banco.execute("PRAGMA user_version = 16")
    banco.commit()
    init_db(banco)
    assert banco.execute("SELECT count(*) FROM llm_itens WHERE texto_hash IS NULL").fetchone()[0] == 0


def test_api_situacao_e_lancar(client, banco):  # noqa: F811
    login(client)
    s = client.get("/api/processamento").json()
    assert s["classificacao"]["pendentes"] == 9 and "ids" not in s["classificacao"]
    r = client.post(
        "/api/processamento/lancar", json={"etapas": ["transcricao", "classificacao"]}, headers={"X-Kinsight": "1"}
    )
    assert r.status_code == 200, r.text
    t = r.json()
    assert len(t) == 1 and t[0]["operacao"] == "processar_itens"
    assert t[0]["parametros"]["passos"] == ["texto", "classificar"] and not t[0]["parametros"]["refazer"]
    assert len(t[0]["parametros"]["itens"]) == 10  # 9 com texto + o áudio 3, que será transcrito
    r = client.post("/api/processamento/lancar", json={"etapas": ["sintese"]}, headers={"X-Kinsight": "1"})
    assert r.status_code == 400  # nada classificado ainda: nenhum dossiê a fazer


def test_explorador_filtra_os_pendentes_da_etapa(client, banco):  # noqa: F811
    login(client)
    r = client.get("/api/audios", params={"pendente": "classificacao", "limit": 100})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 9
    r = client.get("/api/audios", params={"pendente": "transcricao"}).json()
    assert [i["id"] for i in r["itens"]] == situacao(banco, get_config(), ids=True)["transcricao"]["ids"]
    assert client.get("/api/audios", params={"pendente": "xyz"}).status_code == 422


def test_situacao_por_fonte(api_dois):  # noqa: F811
    from kinsight import fontes_ativas as fa

    c, conn = api_dois
    s = c.get("/api/processamento").json()
    pf = {f["fonte_id"]: f for f in s["por_fonte"]}
    assert set(pf) == {1, 2} and pf[2]["rotulo"] == "Celular do contato"
    # Etapas de itens: as fontes somam o caso.
    for etapa, campo in (
        ("classificacao", "classificaveis"),
        ("texto_imagens", "com_arquivo"),
        ("texto_documentos", "com_arquivo"),
        ("fala_videos", "com_arquivo"),
        ("transcricao", "total"),
    ):
        assert pf[1][etapa][campo] + pf[2][etapa][campo] == s[etapa][campo], etapa
    assert s["texto_imagens"]["com_arquivo"] > 0 and s["classificacao"]["classificaveis"] > 0
    assert pf[1]["vozes"]["com_arquivo"] + pf[2]["vozes"]["com_arquivo"] == s["vozes"]["com_arquivo"]
    # Identificadores citados: rodam no caso todo; por fonte, só as contagens (sem o total de ocorrências).
    ic = s["identificadores"]
    assert ic["com_texto"] > 0 and ic["ocorrencias"] is not None
    for campo in ("com_texto", "lidos", "pendentes"):
        assert pf[1]["identificadores"][campo] + pf[2]["identificadores"][campo] == ic[campo]
    assert pf[1]["identificadores"]["ocorrencias"] is None
    # Filtrar pela fonte dá a mesma situação da linha dela, sem a lista das fontes.
    s1 = c.get("/api/processamento", params={"fontes": "1"}).json()
    assert "por_fonte" not in s1
    assert s1["classificacao"] == pf[1]["classificacao"] and s1["texto_imagens"] == pf[1]["texto_imagens"]
    # Várias marcadas: somam as delas e mantêm a lista por fonte (aqui, as duas = o caso).
    s2 = c.get("/api/processamento", params={"fontes": "1,2"}).json()
    assert [f["fonte_id"] for f in s2["por_fonte"]] == [1, 2]
    for etapa in (
        "transcricao",
        "texto_imagens",
        "texto_documentos",
        "fala_videos",
        "descricao",
        "classificacao",
        "vozes",
        "miniaturas",
    ):
        assert s2[etapa]["pendentes"] == sum(pf[f][etapa]["pendentes"] for f in (1, 2)), etapa
    # As tarefas lançadas numa fonte só levam os itens dela.
    r = c.post("/api/processamento/lancar", json={"etapas": ["classificacao"], "fontes": [2]})
    assert r.status_code == 200, r.text
    itens = r.json()[0]["parametros"]["itens"]
    assert len(itens) == pf[2]["classificacao"]["pendentes"]
    assert {
        f for (f,) in conn.execute(f"SELECT DISTINCT fonte_id FROM audios WHERE id IN ({','.join(map(str, itens))})")
    } == {2}
    # Refazer a classificação numa fonte: análise completa só das conversas dela.
    r = c.post("/api/processamento/lancar", json={"etapas": ["classificacao"], "fontes": [2], "refazer": True})
    convs = next(t for t in r.json() if t["operacao"] == "analise_llm")["parametros"]["conversas"]
    assert convs and {
        f
        for (f,) in conn.execute(
            f"SELECT DISTINCT fonte_id FROM audios WHERE conversa_id IN ({','.join(map(str, convs))})"
        )
    } == {2}
    # Pedido de uma aba antiga (campo ``fonte``) é recusado, em vez de valer para o caso todo.
    r = c.post("/api/processamento/lancar", json={"etapas": ["classificacao"], "fonte": 2, "refazer": True})
    assert r.status_code == 422, r.text
    # Uma fonte só no caso: sem a lista.
    fa.definir(conn, 1, False, usuario="ana")
    conn.commit()
    assert "por_fonte" not in c.get("/api/processamento").json()


@pytest.fixture
def parado(dois_aparelhos, cfg, inst, caso):  # noqa: F811
    """As duas fontes pela API, sem o despachante: as tarefas ficam na fila (vozes e busca carregariam modelos)."""
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario

    conn = dois_aparelhos[0]
    conn.commit()
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        yield c, conn


def test_etapas_5_a_8_por_fonte(parado, inst):
    """Busca, vozes, rostos e identificadores viram tarefas próprias, na ordem da fila, e rodam só nas fontes."""
    from kinsight import identificadores
    from kinsight.rostos.deteccao import fila
    from kinsight.semantica import situacao as sit_busca
    from kinsight.vozes.extracao import pendentes as voz_pendentes

    c, conn = parado
    quatro = ["busca", "identificadores", "vozes", "rostos"]
    r = c.post("/api/processamento/lancar", json={"etapas": quatro, "fontes": [1]})
    assert r.status_code == 200, r.text
    ts = r.json()
    # rostos e vozes leem o arquivo; identificadores e busca, o texto que as etapas 1 a 3 produzem
    assert [t["operacao"] for t in ts] == [
        "detectar_rostos",
        "agrupar_vozes",
        "extrair_identificadores",
        "indexar_busca",
    ]
    assert all(t["parametros"]["fontes"] == [1] and "fonte #1" in t["titulo"] for t in ts)
    # Na fonte 2 não há áudio com arquivo: a tarefa das vozes não entra (seria vazia).
    r = c.post("/api/processamento/lancar", json={"etapas": ["vozes", "rostos"], "fontes": [2]})
    assert [t["operacao"] for t in r.json()] == ["detectar_rostos"]
    # Sequência: itens, depois as quatro, a síntese por último (aqui sem dossiê a fazer).
    r = c.post("/api/processamento/lancar", json={"etapas": ["sintese", "identificadores", "transcricao"]})
    assert [t["operacao"] for t in r.json()] == ["processar_itens", "extrair_identificadores"]
    assert r.json()[1]["parametros"]["fontes"] == []  # caso todo
    # Numa conversa, não (rodariam no caso todo).
    conv = conn.execute("SELECT conversa_id FROM audios WHERE conversa_id IS NOT NULL LIMIT 1").fetchone()[0]
    r = c.post("/api/processamento/lancar", json={"etapas": ["identificadores"], "conversa": conv})
    assert r.status_code == 400

    # As funções que as tarefas usam respeitam as fontes.
    de = dict(conn.execute("SELECT id, fonte_id FROM audios"))
    assert {de[i] for i in voz_pendentes(conn, "m", fontes=[1])} == {1}
    assert {de[i.audio_id] for i in fila(conn, fontes=[2]) if i.audio_id} == {2}
    assert not [i for i in fila(conn, fontes=[2]) if i.tipo == "perfil"]  # as fotos de perfil são da fonte 1
    emb = get_config().llm.embeddings
    assert sit_busca(conn, emb, fontes=[2])["com_transcricao"] == 6 < sit_busca(conn, emb)["com_transcricao"]

    # Identificadores: ler (e refazer) uma fonte não mexe na outra.
    r1 = identificadores.atualizar(conn, fontes=[1])
    assert r1["lidos_agora"] == 11 and identificadores.situacao(conn, [2])["pendentes"] == 7
    identificadores.atualizar(conn, fontes=[2])
    lidos = "SELECT count(*) FROM identificadores_lidos l JOIN audios a ON a.id = l.audio_id WHERE a.fonte_id = ?"
    assert conn.execute(lidos, (1,)).fetchone()[0] == 11
    r2 = identificadores.atualizar(conn, refazer=True, fontes=[2])
    assert r2["lidos_agora"] == 7 and conn.execute(lidos, (1,)).fetchone()[0] == 11
    assert identificadores.situacao(conn)["pendentes"] == 0
    conn.commit()
    r = c.post("/api/processamento/lancar", json={"etapas": ["identificadores"], "fontes": [2]})
    assert r.status_code == 400  # nada falta
    r = c.post("/api/processamento/lancar", json={"etapas": ["identificadores"], "fontes": [2], "refazer": True})
    assert {k: r.json()[0]["parametros"][k] for k in ("fontes", "refazer")} == {"fontes": [2], "refazer": True}

    # Rostos: o exame com erro aparece na Central e é o que o Refazer examina de novo.
    anexo = conn.execute(
        "SELECT x.id FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE a.fonte_id = 2 AND x.tipo = 'imagem'"
    ).fetchone()[0]
    arq = conn.execute(
        "INSERT INTO rosto_arquivos(sha256, motor, tipo, status, erro, criado_em) "
        "VALUES ('ab', 'm', 'imagem', 'erro', 'falhou', '2026-01-01T00:00:00Z')"
    ).lastrowid
    conn.execute("INSERT INTO rosto_origens(arquivo_id, anexo_id) VALUES (?, ?)", (arq, anexo))
    conn.commit()
    s = c.get("/api/processamento").json()
    pf = {f["fonte_id"]: f for f in s["por_fonte"]}
    assert s["rostos"]["erros"] == pf[2]["rostos"]["erros"] == 1 and pf[1]["rostos"]["erros"] == 0
    assert pf[2]["rostos"]["pendentes"] == 0
    assert c.post("/api/processamento/lancar", json={"etapas": ["rostos"], "fontes": [2]}).status_code == 400
    r = c.post("/api/processamento/lancar", json={"etapas": ["rostos"], "fontes": [2], "refazer": True})
    params = r.json()[0]["parametros"]
    assert {k: params[k] for k in ("fontes", "refazer", "so_erros")} == {
        "fontes": [2],
        "refazer": True,
        "so_erros": True,
    }
    # A tarefa percorre só o que deu erro e o que falta, não os já examinados com sucesso.
    from kinsight.tarefas.operacoes.rostos import DetectarRostos, ParamsRostos

    ok = conn.execute(
        "INSERT INTO rosto_arquivos(sha256, motor, tipo, status, criado_em) "
        "VALUES ('cd', 'm', 'imagem', 'ok', '2026-01-01T00:00:00Z')"
    ).lastrowid
    outro = conn.execute(
        "SELECT x.id FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE a.fonte_id = 1 AND x.tipo = 'imagem'"
    ).fetchone()[0]
    conn.execute("INSERT INTO rosto_origens(arquivo_id, anexo_id) VALUES (?, ?)", (ok, outro))
    fila_refazer = DetectarRostos()._fila(ParamsRostos(**params), conn)
    assert [i.anexo_id for i in fila_refazer] == [anexo]
    todos = DetectarRostos()._fila(ParamsRostos(refazer=True), conn)  # o --refazer da linha de comando: tudo
    assert outro in {i.anexo_id for i in todos} and anexo in {i.anexo_id for i in todos}
    conn.rollback()

    # Busca: com o índice a refazer (parâmetros mudaram), por fonte não; no caso todo, sim.
    from kinsight.db import set_meta

    set_meta(conn, "emb_assinatura", "outra")
    conn.commit()
    antes = inst.execute("SELECT count(*) FROM tarefas").fetchone()[0]
    r = c.post("/api/processamento/lancar", json={"etapas": ["identificadores", "busca"], "fontes": [1]})
    assert r.status_code == 400 and "caso todo" in r.json()["detail"]
    assert inst.execute("SELECT count(*) FROM tarefas").fetchone()[0] == antes  # nem a dos identificadores
    assert c.post("/api/processamento/lancar", json={"etapas": ["busca"]}).status_code == 200


def _requisitos(monkeypatch, tags, *, whisper=True, gpu=True, avisos=()):
    """Pré-requisitos com o Ollama, o faster-whisper, a GPU e os avisos dos rostos simulados (nada é consultado)."""
    import importlib.util

    from kinsight.llm import provedores
    from kinsight.rostos import instalacao

    pedidos: list[str] = []

    def falso_tags(url):
        pedidos.append(url)
        if isinstance(tags, Exception):
            raise tags
        return [{"name": n} for n in tags]

    real = importlib.util.find_spec
    monkeypatch.setattr(provedores, "_tags", falso_tags)
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda n, *a: (object() if whisper else None) if n == "faster_whisper" else real(n, *a),
    )
    monkeypatch.setattr(instalacao, "ha_gpu_nvidia", lambda: gpu)
    monkeypatch.setattr(instalacao, "avisos", lambda cfg: list(avisos))
    return pedidos


def test_requisitos_tudo_ok_numa_consulta_so(cfg, monkeypatch):
    from kinsight.requisitos import requisitos

    pedidos = _requisitos(monkeypatch, ["gemma4:e4b", "bge-m3"])
    r = {i["chave"]: i for i in requisitos(get_config())}
    assert list(r) == ["ollama", "busca", "whisper", "rostos", "gpu"]
    assert all(i["ok"] for i in r.values()), r
    assert len(pedidos) == 1  # o perfil e a busca no mesmo Ollama: uma lista de modelos só


def test_requisitos_o_que_falta_vem_com_o_comando(cfg, monkeypatch):
    from kinsight.requisitos import requisitos

    gpu_lenta = {"tipo": "gpu", "mensagem": "onnxruntime da CPU.", "comando": "kinsight rostos preparar --gpu"}
    modelos = {
        "tipo": "modelos",
        "mensagem": "Modelos de rosto não baixados.",
        "comando": "kinsight rostos preparar --gpu",
    }
    _requisitos(monkeypatch, ["bge-m3:latest"], whisper=False, avisos=[modelos, gpu_lenta])
    r = {i["chave"]: i for i in requisitos(get_config())}
    assert not r["ollama"]["ok"] and r["ollama"]["comando"] == "ollama pull gemma4:e4b"
    assert r["busca"]["ok"]  # bge-m3 e bge-m3:latest são o mesmo
    assert not r["whisper"]["ok"] and "whisper" in r["whisper"]["comando"]
    assert not r["rostos"]["ok"] and r["rostos"]["mensagem"] == "Modelos de rosto não baixados."
    assert not r["gpu"]["ok"] and r["gpu"]["mensagem"] == "onnxruntime da CPU."
    # sem placa: as etapas configuradas para a GPU aparecem
    _requisitos(monkeypatch, ["gemma4:e4b", "bge-m3"], gpu=False)
    r = {i["chave"]: i for i in requisitos(get_config())}
    assert not r["gpu"]["ok"] and "transcrição, vozes, rostos" in r["gpu"]["mensagem"]


def test_requisitos_perfil_remoto_nao_e_consultado(cfg, monkeypatch):
    from kinsight.config import PerfilLLM
    from kinsight.requisitos import requisitos

    c = get_config()
    c.llm.perfis["externo"] = PerfilLLM(tipo="openai_compat", base_url="https://exemplo.invalid/v1", modelo="m")
    pedidos = _requisitos(monkeypatch, ["bge-m3"])
    r = {i["chave"]: i for i in requisitos(c, "externo")}
    assert r["ollama"]["ok"] and "externo" in r["ollama"]["mensagem"]
    assert pedidos == [c.llm.embeddings.base_url.rstrip("/")]  # só o Ollama local da busca


def test_api_requisitos_com_o_ollama_fora_do_ar(client, monkeypatch):  # noqa: F811
    import httpx

    login(client)
    _requisitos(monkeypatch, httpx.ConnectError("recusada"))
    r = client.get("/api/processamento/requisitos")
    assert r.status_code == 200, r.text  # fora do ar é pendência, não erro
    falta = {i["chave"]: i for i in r.json() if not i["ok"]}
    assert set(falta) == {"ollama", "busca"} and falta["ollama"]["comando"] == "ollama serve"


def test_tipos_do_texto_e_alias_midia(client, banco):  # noqa: F811
    from kinsight.processamento import _tipos_do_texto, lancar_etapas

    assert _tipos_do_texto(["texto_imagens"], ["texto"]) == ["imagem"]
    assert _tipos_do_texto(["transcricao", "texto_imagens"], ["texto"]) == ["audio", "imagem"]
    todas = ["transcricao", "texto_imagens", "texto_documentos", "fala_videos"]
    assert _tipos_do_texto(todas, ["texto"]) is None
    assert _tipos_do_texto(["descricao"], ["descricao"]) is None
    for _, p in lancar_etapas(banco, get_config(), todas, refazer=True):
        assert "tipos" not in p
    # a etapa antiga ainda é aceita (abas abertas antes da atualização): nada de 422
    login(client)
    r = client.post("/api/processamento/lancar", json={"etapas": ["midia"]}, headers={"X-Kinsight": "1"})
    assert r.status_code in (200, 400), r.text


def test_lancar_divide_em_lotes(banco, monkeypatch):
    # Mais itens do que uma tarefa aceita: várias tarefas seguidas, cada uma dentro do limite e sem perder item.
    from kinsight import processamento

    monkeypatch.setattr(processamento, "LOTE_ITENS", 2)
    todas = ["transcricao", "texto_imagens", "texto_documentos", "fala_videos"]
    itens, _, _ = processamento.itens_da_etapa(banco, get_config(), todas, refazer=True)
    assert len(itens) > 2
    lotes = [p["itens"] for op, p in processamento.lancar_etapas(banco, get_config(), todas, refazer=True)]
    assert all(0 < len(x) <= 2 for x in lotes)
    assert [i for x in lotes for i in x] == itens
