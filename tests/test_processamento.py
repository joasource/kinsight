"""Central de processamento: situação das etapas, itens desatualizados (v17) e lançamento das tarefas."""

from __future__ import annotations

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
    assert itens_da_etapa(banco, get_config(), ["classificacao"]) == ([alvo], ["classificar"])
    assert pendentes(banco, "classificacao") == [alvo]
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar_itens(banco, [alvo]))
    assert situacao(banco, get_config())["classificacao"]["desatualizados"] == 0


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
    for etapa, campo in (("classificacao", "classificaveis"), ("midia", "com_arquivo"), ("transcricao", "total")):
        assert pf[1][etapa][campo] + pf[2][etapa][campo] == s[etapa][campo] > 0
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
    assert s1["classificacao"] == pf[1]["classificacao"] and s1["midia"] == pf[1]["midia"]
    # Várias marcadas: somam as delas e mantêm a lista por fonte (aqui, as duas = o caso).
    s2 = c.get("/api/processamento", params={"fontes": "1,2"}).json()
    assert [f["fonte_id"] for f in s2["por_fonte"]] == [1, 2]
    for etapa in ("transcricao", "midia", "descricao", "classificacao", "vozes", "miniaturas"):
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
