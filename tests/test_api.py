import time

import pytest
from fastapi.testclient import TestClient

from kinsight.auth import criar_usuario
from tests.usuarios import usuario

H = {"X-Kinsight": "1"}


@pytest.fixture
def client(banco, cfg, inst, caso):
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "leitor", caso, "leitura")
    usuario(inst, "analista", caso, "escrita")
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        yield c


def login(c, user="admin"):
    r = c.post("/api/auth/login", json={"login": user, "senha": "senha-forte-123"}, headers=H)
    assert r.status_code == 200, r.text


def test_exige_login(client):
    assert client.get("/api/audios").status_code == 401


def test_csrf(client):
    r = client.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"})
    assert r.status_code == 403


def test_login_errado(client):
    r = client.post("/api/auth/login", json={"login": "admin", "senha": "x"}, headers=H)
    assert r.status_code == 401


def test_limite_de_login_esquece_ips_vencidos(monkeypatch):
    from collections import deque

    from kinsight.api.routes import auth as rota

    monkeypatch.setattr(rota, "_FALHAS", {"10.0.0.1": deque([time.monotonic() - rota._JANELA - 1])})
    assert not rota._bloqueado("10.0.0.2")
    assert rota._FALHAS == {}  # o IP que errou e não voltou não fica na memória
    for _ in range(rota._MAX):
        rota._falhou("10.0.0.3")
    assert rota._bloqueado("10.0.0.3") and not rota._bloqueado("10.0.0.4")


def test_alterar_senha_com_espacos_no_login(inst):
    from kinsight.auth import alterar_senha, autenticar

    criar_usuario(inst, "Maria", "senha-forte-123")
    alterar_senha(inst, " Maria ", "outra-senha-456")  # como criar_usuario e autenticar: strip() + lower()
    assert autenticar(inst, "maria", "outra-senha-456") is not None


def test_fluxo_principal(client):
    login(client)
    r = client.get("/api/audios", params={"q": "pix", "ordem": "ts", "direcao": "desc"})
    assert r.status_code == 200 and r.json()["total"] == 2
    aid = r.json()["itens"][0]["id"]

    d = client.get(f"/api/audios/{aid}").json()
    assert d["sha256"] and "contexto_antes" in d

    arq = client.get(f"/api/audios/{aid}/arquivo")
    assert arq.status_code == 200 and arq.headers["content-type"].startswith("audio/ogg")

    assert (
        client.put(f"/api/audios/{aid}/revisao", json={"relevancia": 3, "verificado": True}, headers=H).status_code
        == 200
    )
    assert client.put(f"/api/audios/{aid}/tags", json={"tags": ["Pix", "financeiro"]}, headers=H).json() == {
        "tags": ["financeiro", "pix"]
    }
    r = client.get("/api/audios", params={"relevancia_min": 3})
    assert r.json()["total"] == 1
    client.put("/api/audios/2/tags", json={"tags": ["obra"]}, headers=H)
    assert client.get("/api/audios", params={"tag": "pix"}).json()["total"] == 1
    assert client.get("/api/audios", params={"tag": "pix,obra"}).json()["total"] == 2
    m = client.get("/api/meta").json()
    assert 0 < sum(m["tipos_conversa"].values()) <= m["total"] and m["apagados"] == 0
    assert m["status"]
    dias = [client.get("/api/audios", params={"dia_semana": d}).json()["total"] for d in range(7)]
    assert client.get("/api/audios", params={"dia_semana": "0,1,2,3,4,5,6"}).json()["total"] == sum(dias)

    p = client.get("/api/stats/painel/visao").json()
    assert p["resumo"]["itens"] == 10 and sum(t["n"] for t in p["por_tipo"]) == 10
    rede = client.get("/api/rede").json()
    assert rede["nos"] and rede["arestas"]
    e = next(x for x in rede["arestas"] if x["camada"] == "direta")
    prova = client.get("/api/rede/vinculo", params={"a": e["source"], "b": e["target"], "camada": "direta"}).json()
    assert prova["total"] == e["n"] and prova["itens"]
    assert client.get("/api/rede/identidade", params={"no": e["source"]}).json()["provas"]
    cam = client.get("/api/rede/caminho", params={"a": e["source"], "b": e["target"], "camadas": "direta"}).json()
    assert cam["caminhos"][0]["nos"] == [e["source"], e["target"]] and cam["caminhos"][0]["passos"][0]["ligacoes"]
    assert client.get("/api/participantes").json()
    convs = client.get("/api/conversas").json()
    assert client.get(f"/api/conversas/{convs[0]['id']}").json()["audios"]

    csv = client.get("/api/export/audios.csv", params={"q": "pix"})
    assert csv.status_code == 200 and csv.content.startswith(b"\xef\xbb\xbf")
    xlsx = client.get("/api/export/audios.xlsx")
    assert xlsx.content[:2] == b"PK"

    aud = client.get("/api/auditoria").json()
    assert {"ouvir", "revisar", "exportar"} <= {a["acao"] for a in aud}
    assert "login" in {a["acao"] for a in client.get("/api/auditoria/instancia").json()}


def test_painel_abas(client):
    login(client)
    assert client.get("/api/stats/painel/caso").json()["itens"] == 10
    for aba in ("visao", "pessoas", "conteudo", "tempo", "dinheiro", "comunicacao", "andamento", "custodia"):
        r = client.get(f"/api/stats/painel/{aba}", params={"de": "2000-01-01"})
        assert r.status_code == 200, (aba, r.text)
    assert client.get("/api/stats/painel/xyz").status_code == 422
    # Auditoria e produção por analista só para administradores.
    assert "auditoria" in client.get("/api/stats/painel/custodia").json()
    assert "equipe" in client.get("/api/stats/painel/andamento").json()
    client.post("/api/auth/logout", headers=H)
    login(client, "analista")
    assert "auditoria" not in client.get("/api/stats/painel/custodia").json()
    assert "equipe" not in client.get("/api/stats/painel/andamento").json()
    assert client.get("/api/audios", params={"apagado": "true"}).status_code == 200


def test_leitor_nao_edita(client):
    login(client, "leitor")
    assert client.put("/api/audios/1/revisao", json={"relevancia": 1}, headers=H).status_code == 403
    assert client.get("/api/usuarios").status_code == 403
    assert client.get("/api/audios").status_code == 200


def _esperar(client, tid, limite=15.0):
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        t = client.get(f"/api/tarefas/{tid}").json()
        if t["estado"] not in ("fila", "executando"):
            return t
        time.sleep(0.1)
    raise AssertionError("tarefa não terminou")


def test_sem_caso_selecionado(client):
    login(client)
    r = client.get("/api/audios", headers={"X-Kinsight-Caso": ""})
    assert r.status_code == 400
    assert client.get("/api/audios", headers={"X-Kinsight-Caso": "nao-existe"}).status_code == 404
    # Links diretos (player, downloads) usam ?caso=
    assert client.get("/api/audios", params={"caso": "caso-teste"}, headers={"X-Kinsight-Caso": ""}).status_code == 200


def test_casos(client, tmp_path):
    login(client)
    casos = client.get("/api/casos").json()
    assert casos[0]["slug"] == "caso-teste" and casos[0]["itens"] == 10
    r = client.post("/api/casos", json={"nome": "Operação Beta", "pasta_mae": str(tmp_path)}, headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["pasta"] == str(tmp_path / "operacao-beta") and r.json()["itens"] == 0
    assert client.get("/api/audios", headers={"X-Kinsight-Caso": "operacao-beta"}).json()["total"] == 0
    c = client.put("/api/caso/config", json={"sessao_gap_minutos": 30}, headers=H).json()
    assert c["reprocessar"] == ["sessao_gap_minutos"]
    assert client.get("/api/caso").json()["config"]["sessao_gap_minutos"] == 30


def test_leitor_nao_opera(client, dados):
    login(client, "leitor")
    assert client.post("/api/casos", json={"nome": "X"}, headers=H).status_code == 403
    assert client.get("/api/fs").status_code == 403
    r = client.post("/api/tarefas", json={"operacao": "reprocessar"}, headers=H)
    assert r.status_code == 403


def test_analista_nao_remove_fonte(client):
    login(client, "analista")
    r = client.post("/api/tarefas", json={"operacao": "remover_fonte", "parametros": {"fonte_id": 1}}, headers=H)
    assert r.status_code == 403


def test_fs(client, dados):
    login(client, "analista")
    csv_path, audios = dados
    r = client.get("/api/fs", params={"caminho": str(csv_path.parent), "mostrar": "todos"}).json()
    nomes = {i["nome"]: i["tipo"] for i in r["itens"]}
    assert nomes["audios.csv"] == "arquivo" and nomes["audios"] == "dir"
    r = client.get("/api/fs", params={"caminho": str(audios), "mostrar": "diretorios"}).json()
    assert r["audios"] == 10 and r["itens"] == [] and r["pai"] == str(audios.parent)
    assert client.get("/api/fs", params={"caminho": "relativo"}).status_code == 400
    assert client.get("/api/fs", params={"caminho": "/nao/existe"}).status_code == 404


def test_importar_pela_interface(client, tmp_path):
    from tests.ufdr_sintetico import gerar_ufdr

    login(client, "analista")
    ops = {o["nome"]: o for o in client.get("/api/operacoes").json()}
    assert ops["importar_ufdr"]["tem_previa"]
    assert ops["importar_ufdr"]["schema"]["properties"]["ufdr"]["formato"] == "arquivo"
    # a base do IPED é só do administrador (Fontes › Levar resultados): a prévia e a tarefa são recusadas
    base = {"operacao": "importar_transcricoes", "parametros": {"base": str(tmp_path / "transcriptions.db")}}
    assert client.post("/api/operacoes/previa", json=base, headers=H).status_code == 403
    assert client.post("/api/tarefas", json=base, headers=H).status_code == 403

    pedido = {"operacao": "importar_ufdr", "parametros": {"ufdr": str(gerar_ufdr(tmp_path / "u")), "rotulo": "Celular"}}
    prev = client.post("/api/operacoes/previa", json=pedido, headers=H)
    assert prev.status_code == 200, prev.text
    assert prev.json()["fonte_existente"] is None

    ruim = client.post(
        "/api/operacoes/previa",
        json={"operacao": "importar_ufdr", "parametros": {"ufdr": "/nao/existe.ufdr"}},
        headers=H,
    )
    assert ruim.status_code == 422

    t = client.post("/api/tarefas", json=pedido, headers=H)
    assert t.status_code == 200, t.text
    final = _esperar(client, t.json()["id"])
    assert final["estado"] == "concluida", final
    assert any("SHA-256" in e["mensagem"] for e in final["eventos"])
    assert [f["tipo"] for f in client.get("/api/fontes").json()] == ["iped_csv", "ufdr"]

    # SSE de uma tarefa encerrada: estado e fim.
    with client.stream("GET", f"/api/tarefas/{final['id']}/eventos") as s:
        corpo = "".join(s.iter_text())
    assert "event: tarefa" in corpo and "event: fim" in corpo and "event: log" in corpo

    assert client.get("/api/tarefas", params={"ativas": True}).json() == []
    ex = client.get("/api/execucoes").json()
    assert ex[0]["tipo"] == "importar_ufdr" and ex[0]["usuario"] == "analista"


def test_llm_triagem_e_filtros(client, banco):
    from kinsight.casos import ler_config
    from kinsight.pipeline.analise import Analisador
    from kinsight.pipeline.blocos import planejar
    from tests.test_llm import Falso

    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco))
    login(client)
    r = client.get("/api/audios", params={"llm_rel_min": 2, "ordem": "llm", "direcao": "desc"})
    assert r.status_code == 200 and r.json()["total"] == 3  # 2 × pix + entregar
    item = r.json()["itens"][0]
    assert item["llm_relevancia"] == 3 and item["llm_categorias"] == ["movimentacao_financeira"]
    assert client.get("/api/audios", params={"categoria": "movimentacao_financeira"}).json()["total"] == 3
    assert client.get("/api/audios", params={"triagem": "pendente", "llm_rel_min": 2}).json()["total"] == 3

    d = client.get(f"/api/audios/{item['id']}").json()
    assert d["llm"]["relevancia"] == 3 and d["llm"]["trechos"] and d["llm"]["modelo"] == "falso"

    # Ajustar: a relevância do analista prevalece e vai para "revisoes".
    r = client.post(f"/api/audios/{item['id']}/triagem", json={"acao": "ajustar", "relevancia": 1}, headers=H)
    assert r.status_code == 200 and r.json()["llm"]["triagem"] == "ajustado"
    assert client.get(f"/api/audios/{item['id']}").json()["relevancia"] == 1
    ids = [i["id"] for i in client.get("/api/audios", params={"triagem": "pendente", "llm_rel_min": 2}).json()["itens"]]
    assert client.post("/api/audios/triagem", json={"ids": ids, "acao": "confirmar"}, headers=H).json()["n"] == 2
    assert client.get("/api/audios", params={"triagem": "pendente", "llm_rel_min": 2}).json()["total"] == 0
    # Vários valores: qualquer um deles (pendente entra junto com as decisões).
    tri = {"triagem": "confirmado,ajustado", "llm_rel_min": 2}
    assert client.get("/api/audios", params=tri).json()["total"] == 3
    assert client.get("/api/audios", params={"triagem": "pendente,descartado", "llm_rel_min": 2}).json()["total"] == 0
    assert client.get("/api/audios", params={"categoria": "movimentacao_financeira,inexistente"}).json()["total"] == 3
    assert client.get("/api/audios", params={"triagem": "pendente,errado"}).status_code == 422

    res = client.get("/api/llm/resumo").json()
    assert res["analisados"] == 9 and res["relevancia"]["3"] == 3 and res["analises"][0]["estado"] == "concluida"
    assert res["triagem"] == {"ajustado": 1, "confirmado": 2}
    perfis = client.get("/api/llm/perfis").json()
    assert perfis["padrao"] and all("api_key" not in p for p in perfis["perfis"])
    assert client.get("/api/llm/perfis/nao-existe/detectar").status_code == 404

    # Leitor não faz triagem.
    client.post("/api/auth/logout", headers=H)
    login(client, "leitor")
    assert client.post(f"/api/audios/{item['id']}/triagem", json={"acao": "confirmar"}, headers=H).status_code == 403


def _uid(client, login_):
    return next(u["id"] for u in client.get("/api/usuarios").json() if u["login"] == login_)


def test_gestao_usuarios(client):
    login(client)
    eu, ana = _uid(client, "admin"), _uid(client, "analista")

    # Edição completa: login, nome, papel; renomear encerra as sessões do usuário.
    c2 = TestClient(client.app)
    c2.headers.update(client.headers)
    login(c2, "analista")
    r = client.patch(f"/api/usuarios/{ana}", json={"login": "Ana.Silva", "nome": "Ana", "papel": "admin"}, headers=H)
    assert r.status_code == 200 and r.json()["mudancas"]["login"] == ["analista", "ana.silva"]
    assert c2.get("/api/audios").status_code == 401
    assert (
        c2.post("/api/auth/login", json={"login": "ana.silva", "senha": "senha-forte-123"}, headers=H).status_code
        == 200
    )
    assert client.patch(f"/api/usuarios/{ana}", json={"login": "leitor"}, headers=H).status_code == 409
    assert client.patch(f"/api/usuarios/{ana}", json={"login": "a b"}, headers=H).status_code == 422
    aud = client.get("/api/auditoria/instancia", params={"acao": "usuario_editar"}).json()
    assert aud[0]["alvo"] == "analista" and "ana.silva" in aud[0]["detalhes"]

    # Proteções: o próprio usuário e o último admin ativo.
    assert client.patch(f"/api/usuarios/{eu}", json={"papel": "usuario"}, headers=H).status_code == 400
    assert client.patch(f"/api/usuarios/{eu}", json={"ativo": False}, headers=H).status_code == 400
    assert client.post(f"/api/usuarios/{eu}/apagar", json={"confirmacao": "admin"}, headers=H).status_code == 400
    assert client.patch(f"/api/usuarios/{eu}", json={"nome": "Chefe"}, headers=H).status_code == 200

    # Apagar exige digitar o login; sessões caem; o login fica marcado como já usado.
    assert client.post(f"/api/usuarios/{ana}/apagar", json={"confirmacao": "outro"}, headers=H).status_code == 400
    assert client.post(f"/api/usuarios/{ana}/apagar", json={"confirmacao": "ana.silva"}, headers=H).status_code == 200
    assert c2.get("/api/audios").status_code == 401
    assert all(u["login"] != "ana.silva" for u in client.get("/api/usuarios").json())
    assert client.get("/api/usuarios/login-apagado", params={"login": "Ana.Silva"}).json() == {"apagado": True}
    assert client.get("/api/usuarios/login-apagado", params={"login": "leitor"}).json() == {"apagado": False}
    assert client.post(f"/api/usuarios/{ana}/apagar", json={"confirmacao": "ana.silva"}, headers=H).status_code == 404


def test_ultimo_admin(inst):
    from kinsight.auth import apagar_usuario, criar_usuario, editar_usuario

    a = criar_usuario(inst, "chefe", "senha-forte-123", "admin")
    b = criar_usuario(inst, "vice", "senha-forte-123", "admin")
    assert editar_usuario(inst, b, papel="usuario") == {"papel": ["admin", "usuario"]}
    with pytest.raises(PermissionError):
        editar_usuario(inst, a, ativo=False)  # sem ator (CLI), mas é o último admin ativo
    with pytest.raises(PermissionError):
        apagar_usuario(inst, a)
    editar_usuario(inst, b, papel="admin")
    assert apagar_usuario(inst, a, ator_id=b)["login"] == "chefe"
    assert inst.execute("SELECT count(*) FROM usuarios").fetchone()[0] == 1


def test_ordenar_pelas_colunas_da_analise(client):
    """Tabela da página Análise: tipo, minha relevância e fonte ordenam; a relevância dada vem primeiro no desc."""
    login(client)
    todos = client.get("/api/audios", params={"limit": 1000}).json()["itens"]
    aid = todos[-1]["id"]
    assert client.put(f"/api/audios/{aid}/revisao", json={"relevancia": 3}, headers=H).status_code == 200
    for ordem in ("tipo", "relevancia", "fonte"):
        for direcao in ("asc", "desc"):
            r = client.get("/api/audios", params={"ordem": ordem, "direcao": direcao})
            assert r.status_code == 200 and r.json()["total"] == len(todos), (ordem, direcao)
    desc = client.get("/api/audios", params={"ordem": "relevancia", "direcao": "desc"}).json()["itens"]
    assert desc[0]["id"] == aid


def test_facetas_contam_o_resultado_sem_o_proprio_filtro(client):
    """Página Análise: a contagem de cada valor é o total que aparece ao marcar só ele, com os outros filtros."""
    login(client)
    todos = client.get("/api/audios", params={"limit": 1000}).json()["itens"]
    client.put(f"/api/audios/{todos[0]['id']}/tags", json={"tags": ["pix", "obra"]}, headers=H)
    client.put(f"/api/audios/{todos[1]['id']}/tags", json={"tags": ["pix"]}, headers=H)
    client.put(f"/api/audios/{todos[1]['id']}/revisao", json={"relevancia": 2, "verificado": True}, headers=H)
    tipo = todos[0]["item_tipo"]

    for base in ({}, {"itens": tipo}, {"tag": "pix"}, {"itens": tipo, "tag": "obra"}):
        r = client.get("/api/audios/facetas", params=base)
        assert r.status_code == 200, r.text
        campos = r.json()["campos"]
        assert set(campos) >= {"itens", "fontes", "tag", "relevancia_min", "verificado", "triagem", "analisado"}
        for nome, contagens in campos.items():
            if nome.endswith("_min"):
                continue  # "esta ou maior": conferida abaixo
            for c in contagens:
                total = client.get("/api/audios", params={**base, nome: c["valor"]}).json()["total"]
                assert c["n"] == total, (base, nome, c)
        # marcar um tipo não zera os outros: a contagem dos tipos ignora o próprio filtro
        if "itens" in base:
            sem = client.get("/api/audios/facetas", params={k: v for k, v in base.items() if k != "itens"}).json()
            assert campos["itens"] == sem["campos"]["itens"]

    rel = client.get("/api/audios/facetas", params={"campos": "relevancia_min,verificado"}).json()["campos"]
    assert set(rel) == {"relevancia_min", "verificado"}
    assert {"valor": "2", "n": 1} in rel["relevancia_min"] and {"valor": "true", "n": 1} in rel["verificado"]


def test_facetas_juntas_batem_com_uma_a_uma(client):
    """Os campos sem filtro próprio são contados numa passada só; o resultado é o mesmo de pedir um a um."""
    login(client)
    todos = client.get("/api/audios", params={"limit": 1000}).json()["itens"]
    client.put(f"/api/audios/{todos[0]['id']}/revisao", json={"relevancia": 0, "verificado": True}, headers=H)
    for base in ({}, {"relevancia_min": "0"}, {"itens": todos[0]["item_tipo"], "apagado": "false"}):
        juntas = client.get("/api/audios/facetas", params=base).json()["campos"]
        for nome, contagens in juntas.items():
            so = client.get("/api/audios/facetas", params={**base, "campos": nome}).json()["campos"][nome]
            assert so == contagens, (base, nome)


def test_vazios_e_nao_vazios_somam_o_total(client):
    """Funil da página Análise: Vazios e Não vazios (remetente, etiquetas, minha relevância) repartem o resultado."""
    login(client)
    todos = client.get("/api/audios", params={"limit": 1000}).json()["itens"]
    client.put(f"/api/audios/{todos[0]['id']}/tags", json={"tags": ["pix"]}, headers=H)
    client.put(f"/api/audios/{todos[1]['id']}/revisao", json={"relevancia": 0}, headers=H)
    contar = lambda **p: client.get("/api/audios", params={"limit": 1, **p}).json()["total"]  # noqa: E731
    for campo, esperado in (("com_tag", 1), ("com_relevancia", 1), ("com_remetente", None)):
        sim, nao = contar(**{campo: "true"}), contar(**{campo: "false"})
        assert sim + nao == len(todos), campo
        if esperado is not None:
            assert sim == esperado, campo
    # remetente marcado = o que a contagem diz
    rem = client.get("/api/audios/facetas", params={"campos": "remetentes"}).json()["campos"]["remetentes"]
    assert sum(x["n"] for x in rem) == contar(com_remetente="true")


def test_linha_do_tempo_soma_o_resultado_sem_o_periodo(client):
    """Página Análise: os intervalos somam o resultado sem o filtro de período, e o de/até de cada intervalo traz
    exatamente os itens dele (fuso do caso)."""
    login(client)
    contar = lambda **p: client.get("/api/audios", params={"limit": 1, **p}).json()["total"]  # noqa: E731
    todos = client.get("/api/audios", params={"limit": 1000}).json()["itens"]
    tipo = todos[0]["item_tipo"]
    for gran in ("auto", "hora", "dia", "semana", "mes"):
        r = client.get("/api/audios/linha-tempo", params={"granularidade": gran})
        assert r.status_code == 200, r.text
        lt = r.json()
        assert gran == "auto" or lt["granularidade"] == gran
        assert lt["total"] + lt["sem_data"] == len(todos)
        assert sum(i["n"] for i in lt["intervalos"]) == lt["total"]
        assert all(sum(i["series"].values()) == i["n"] for i in lt["intervalos"])
        assert [i["t"] for i in lt["intervalos"]] == sorted(i["t"] for i in lt["intervalos"])
        if gran in ("dia", "semana", "mes"):
            for i in lt["intervalos"]:
                if i["n"]:
                    assert contar(de=i["de"], ate=i["ate"]) == i["n"], (gran, i)
    com = client.get("/api/audios/linha-tempo", params={"granularidade": "dia", "itens": tipo}).json()
    assert com["total"] == sum(1 for i in todos if i["item_tipo"] == tipo and i["ts_local"])
    assert all(set(i["series"]) <= {tipo} for i in com["intervalos"])
    # o período não muda o gráfico (ele mostra e muda o recorte)
    dia = next(i for i in com["intervalos"] if i["n"])
    recorte = client.get(
        "/api/audios/linha-tempo", params={"granularidade": "dia", "itens": tipo, "de": dia["de"], "ate": dia["ate"]}
    )
    assert recorte.json() == com
    fontes = client.get("/api/audios/linha-tempo", params={"serie": "fonte"}).json()
    assert fontes["serie"] == "fonte" and all(k.isdigit() for i in fontes["intervalos"] for k in i["series"])


def test_posicao_bate_com_a_listagem(client):
    """Ir para o item na Análise: /posicao dá o índice do item na mesma ordem da listagem (qualquer coluna e direção,
    com nulos no fim), null fora do resultado; /ids segue a mesma ordem (Shift+clique em linhas não carregadas)."""
    login(client)
    ordens = [("ts", "asc"), ("ts", "desc"), ("relevancia", "desc"), ("tipo", "asc"), ("conversa", "desc")]
    for ordem, direcao in ordens:
        p = {"ordem": ordem, "direcao": direcao}
        lista = [i["id"] for i in client.get("/api/audios", params={**p, "limit": 1000}).json()["itens"]]
        assert client.get("/api/audios/ids", params=p).json()["ids"] == lista, (ordem, direcao)
        for k in {0, len(lista) // 2, len(lista) - 1}:
            r = client.get("/api/audios/posicao", params={**p, "id": lista[k]})
            assert r.status_code == 200, r.text
            assert r.json() == {"posicao": k, "total": len(lista)}, (ordem, direcao, k)
    todos = client.get("/api/audios", params={"limit": 1000}).json()["itens"]
    conversa = str(todos[0]["conversa_id"])
    fora = next(i["id"] for i in todos if str(i["conversa_id"]) != conversa)
    r = client.get("/api/audios/posicao", params={"id": fora, "conversas": conversa}).json()
    total = client.get("/api/audios", params={"conversas": conversa, "limit": 1}).json()["total"]
    assert r["posicao"] is None and r["total"] == total
    semantica = client.get("/api/audios/posicao", params={"id": fora, "q": "x", "modo": "semantica"}).json()
    assert semantica == {"posicao": None, "total": None}


def test_rotina_soma_o_resultado_sem_dia_e_hora(client):
    """Mapa de calor (Rotina) da Análise: a grade soma o resultado sem os filtros de dia e hora, cada célula traz
    exatamente os itens do filtro dia_semana + hora dela, e a faixa que vira a meia-noite (de 22 a 5) dá a volta."""
    login(client)
    contar = lambda **p: client.get("/api/audios", params={"limit": 1, **p}).json()["total"]  # noqa: E731
    todos = client.get("/api/audios", params={"limit": 1000}).json()["itens"]
    r = client.get("/api/audios/rotina")
    assert r.status_code == 200, r.text
    ro = r.json()
    assert len(ro["grade"]) == 7 and all(len(linha) == 24 for linha in ro["grade"])
    assert ro["total"] + ro["sem_data"] == len(todos) and sum(map(sum, ro["grade"])) == ro["total"]
    assert ro["total"] == sum(1 for i in todos if i["ts_local"])
    for f in ro["fontes"]:
        assert sum(map(sum, f["grade"])) <= ro["total"]
    cheias = [(d, h, n) for d, linha in enumerate(ro["grade"]) for h, n in enumerate(linha) if n]
    assert cheias
    for d, h, n in cheias[:5]:
        assert contar(dia_semana=str(d), hora_de=h, hora_ate=h) == n, (d, h)
    # os filtros de dia e hora não mudam o mapa (ele mostra e muda o recorte)
    d, h, _ = cheias[0]
    assert client.get("/api/audios/rotina", params={"dia_semana": str(d), "hora_de": h, "hora_ate": h}).json() == ro
    # de 22 a 5: 22h às 5h59
    por_hora = [sum(ro["grade"][dd][hh] for dd in range(7)) for hh in range(24)]
    assert contar(hora_de=22, hora_ate=5) == sum(por_hora[22:]) + sum(por_hora[:6])
    assert contar(hora_de=5, hora_ate=22) == sum(por_hora[5:23])


def test_intervalos_no_fuso_do_caso():
    """Dias começam à meia-noite local, semana na segunda, mês no dia 1; o último intervalo cobre o último item."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from kinsight.api.routes.audios_contagens import _granularidade_auto, _intervalos

    zi = ZoneInfo("America/Sao_Paulo")
    t0 = datetime(2024, 3, 6, 1, 30, tzinfo=zi).timestamp()  # quarta, 01:30 local (04:30 UTC)
    t1 = datetime(2024, 3, 12, 23, 10, tzinfo=zi).timestamp()
    dias = _intervalos(zi, t0, t1, "dia")
    assert [d[1].isoformat() for d in dias[:2]] == ["2024-03-06", "2024-03-07"] and len(dias) == 7
    assert dias[0][0] == datetime(2024, 3, 6, tzinfo=zi) and dias[-1][2].isoformat() == "2024-03-12"
    semanas = _intervalos(zi, t0, t1, "semana")
    assert [(s[1].isoformat(), s[2].isoformat()) for s in semanas] == [
        ("2024-03-04", "2024-03-10"),
        ("2024-03-11", "2024-03-17"),
    ]
    meses = _intervalos(zi, t0, datetime(2024, 5, 2, tzinfo=zi).timestamp(), "mes")
    assert [(m[1].isoformat(), m[2].isoformat()) for m in meses] == [
        ("2024-03-01", "2024-03-31"),
        ("2024-04-01", "2024-04-30"),
        ("2024-05-01", "2024-05-31"),
    ]
    horas = _intervalos(zi, t0, t0 + 2 * 3600, "hora")
    assert [h[0].hour for h in horas] == [1, 2, 3]
    assert _granularidade_auto(t0, t0 + 86400) == "hora" and _granularidade_auto(t0, t1) == "dia"
    assert _granularidade_auto(t0, t0 + 400 * 86400) == "semana" and _granularidade_auto(t0, t0 + 1000 * 86400) == "mes"


def test_previa_de_ler_formatos(client):
    login(client, "analista")
    pedido = {"operacao": "ler_formatos", "parametros": {}}
    prev = client.post("/api/operacoes/previa", json=pedido, headers=H)
    assert prev.status_code == 200, prev.text
    assert set(prev.json()) == {"anexos", "audios", "total"}


def test_rotina_varios_recortes_somam_a_uniao(client):
    """O filtro ``rotina`` (vários retângulos do mapa) é a união dos recortes dia×hora, sem contar item duas vezes,
    e não muda o mapa da Rotina."""
    login(client)
    contar = lambda **p: client.get("/api/audios", params={"limit": 1, **p}).json()["total"]  # noqa: E731
    ro = client.get("/api/audios/rotina").json()
    cheias = [(d, h, n) for d, linha in enumerate(ro["grade"]) for h, n in enumerate(linha) if n]
    assert len(cheias) >= 2
    (d1, h1, n1), (d2, h2, n2) = cheias[:2]
    soma = n1 + n2 if (d1, h1) != (d2, h2) else n1
    assert contar(rotina=f"{d1}:{h1}-{h1};{d2}:{h2}-{h2}") == soma
    # recorte repetido e sobreposto não conta em dobro
    assert contar(rotina=f"{d1}:{h1}-{h1};{d1}:{h1}-{h1}") == n1
    # só dias (sem faixa) e só faixa (sem dias); faixa que vira a meia-noite
    assert contar(rotina=f"{d1}:") == contar(dia_semana=str(d1))
    assert contar(rotina=":22-5") == contar(hora_de=22, hora_ate=5)
    # junto de outro filtro, os dois valem (E)
    assert contar(rotina=f"{d1}:{h1}-{h1}", dia_semana=str((d1 + 1) % 7)) == 0
    assert client.get("/api/audios/rotina", params={"rotina": f"{d1}:{h1}-{h1}"}).json() == ro
    assert client.get("/api/audios", params={"rotina": "9:1-2"}).status_code == 422


def test_meta_diz_se_ha_busca_por_significado(client, conn, cfg):
    """A interface começa a busca na Híbrida só onde há vetores do modelo configurado."""
    login(client)
    tem = lambda: client.get("/api/meta").json()["busca_significado"]  # noqa: E731
    assert tem() is False

    def indexar(modelo: str) -> None:
        conn.execute("DELETE FROM emb_trechos")
        conn.execute(
            "INSERT INTO emb_trechos(audio_id, modelo, seq, inicio, fim, texto_hash, vetor) "
            "VALUES (1, ?, 0, 0, 1, 'h', x'00')",
            (modelo,),
        )
        conn.commit()

    indexar("outro-modelo")
    assert tem() is False
    indexar(cfg.llm.embeddings.modelo)
    assert tem() is True
