"""Rede de vínculos (kinsight.rede): pessoa como nó, camadas, prova e período (dados sintéticos)."""

from __future__ import annotations

import pytest

from kinsight import rede as rd
from kinsight.db import now_iso
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr
from kinsight.query import Filtros
from tests.ufdr_sintetico import CONTATO, GRUPO, TERCEIRO, TITULAR, gerar_ufdr, gerar_ufdr_contato

TZ = "America/Sao_Paulo"


def _importar(conn, ufdr, pasta, rotulo):
    fid = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', ?, ?, ?)",
        (rotulo, str(ufdr), now_iso()),
    ).lastrowid
    ingerir_ufdr(conn, ufdr, fonte_id=fid, pasta_midia=pasta, timezone=TZ, gap_sessao_min=60)
    return fid


@pytest.fixture
def dois(conn, tmp_path):
    _importar(conn, gerar_ufdr(tmp_path / "u1"), tmp_path / "m1", "Celular do titular")
    _importar(conn, gerar_ufdr_contato(tmp_path / "u2"), tmp_path / "m2", "Celular do contato")
    return conn


def _no(g, no_id):
    return next(n for n in g["nos"] if n["id"] == no_id)


def _aresta(g, a, b, camada):
    return next(
        (e for e in g["arestas"] if {e["source"], e["target"]} == {a, b} and e["camada"] == camada),
        None,
    )


T, C, G = f"t:{rd.chave_tel(TITULAR)}", f"t:{rd.chave_tel(CONTATO)}", f"g:{GRUPO}"


def test_chave_tel_tira_prefixo_de_operadora():
    assert (
        rd.chave_tel("01527999990108")
        == rd.chave_tel("5527999990108@s.whatsapp.net")
        == rd.chave_tel("tel:27999990108")
    )
    assert rd.chave_tel("01133334444") == rd.chave_tel("551133334444")
    assert rd.chave_tel("deus_fiel_ffe") is None and rd.chave_tel("System Message") is None


def test_pessoa_e_um_no_so_entre_aparelhos(dois):
    g = rd.rede(dois, TZ)
    # Cada titular é um nó, visto pelas duas fontes; o diálogo entre eles é uma aresta só, com o sentido.
    assert _no(g, T)["titular"] and _no(g, C)["titular"] and _no(g, T)["fontes"] == [1, 2]
    d = _aresta(g, T, C, "direta")
    assert d["ab"] + d["ba"] == d["n"] and d["ligacoes"] == 2 and d["ligacoes_atendidas"] == 1
    assert d["por_tipo"]["ligacao"] == 2 and d["primeiro"] <= d["ultimo"]
    # O mesmo arquivo nos dois lados do mesmo diálogo não vira "conteúdo compartilhado".
    assert _aresta(g, T, C, "conteudo") is None
    # Id do Messenger (só dígitos) não é telefone.
    assert any(n["id"].startswith("u:messenger:") for n in g["nos"])


def test_grupo_participacao_e_membro_calado(dois):
    g = rd.rede(dois, TZ)
    assert _no(g, G)["tipo"] == "grupo" and _no(g, G)["label"] == "Grupo da obra"
    assert _aresta(g, T, G, "grupo")["n"] >= 1 and _aresta(g, C, G, "grupo")["n"] >= 1
    m = _aresta(g, f"t:{rd.chave_tel(TERCEIRO)}", G, "membro")
    # o relatório do aparelho 1 o marca como administrador, mas o banco dele diz que foi removido (não é mais admin);
    # o aparelho 2 ainda o lista como membro, então a ligação não é de quem saiu
    assert m is not None and m["n"] == 0 and not m["admin"] and m["saiu"] is None


def test_resposta_em_grupo(dois):
    # No grupo: a mensagem do titular (fonte 1) cita uma do contato (titular da fonte 2).
    sql = (
        "SELECT a.id FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE c.jid = ? AND a.fonte_id = ? "
        "AND a.de_titular = 1 AND a.duplicata_de IS NULL AND a.tipo != 'sistema' LIMIT 1"
    )
    a, b = (dois.execute(sql, (GRUPO, f)).fetchone()[0] for f in (1, 2))
    dois.execute("UPDATE audios SET resposta_id = ? WHERE id = ?", (b, a))
    g = rd.rede(dois, TZ)
    e = _aresta(g, T, C, "resposta")
    assert e["n"] == 1 and (e["ab"] if e["source"] == T else e["ba"]) == 1
    v = rd.itens_do_vinculo(dois, TZ, None, T, C, "resposta")
    assert v["total"] == 1 and v["itens"][0]["id"] == a and v["itens"][0]["de"] == T


def test_entidade_confirmada_junta_telefones(dois):
    from kinsight import entidades as ent

    eid = ent.criar(dois, "pessoa", "Fulano", usuario="t", ids=[("telefone", CONTATO), ("telefone", TERCEIRO)])
    g = rd.rede(dois, TZ)
    ids = {n["id"] for n in g["nos"]}
    assert f"e:{eid}" in ids and C not in ids and f"t:{rd.chave_tel(TERCEIRO)}" not in ids
    assert _no(g, f"e:{eid}")["label"] == "Fulano"
    prov = rd.identidade(dois, f"e:{eid}")
    assert prov["entidade"]["nome"] == "Fulano" and len(prov["telefones"]) == 2
    assert {"conta", "telefone", "entidade"} <= {p["tipo"] for p in prov["provas"]}


def test_juntar_contas_do_aparelho(dois):
    # O aparelho 1 com um segundo telefone (o chip das ligações): sem juntar, as contas ficam em nós diferentes.
    dois.execute("UPDATE contas SET numero = 'tel:5527922222222' WHERE id = 3")
    x = f"t:{rd.chave_tel('5527922222222')}"
    g = rd.rede(dois, TZ)
    ap = next(a for a in g["aparelhos"] if a["fonte_id"] == 1)
    assert not ap["junto"] and ap["no"] is None and ap["nos"] == 4 and len(ap["contas"]) == 4
    assert {c["no"] for c in ap["contas"]} >= {T, x} and ap["contas"][0]["itens"] >= ap["contas"][-1]["itens"]
    assert rd.aparelhos_separaveis(dois) == [1]  # a tela da rede junta este por padrão
    assert _no(g, T)["titular"] and _aresta(g, T, C, "direta")
    antes = _aresta(g, T, C, "direta")["n"] + _aresta(g, x, C, "direta")["n"]

    j = rd.rede(dois, TZ, juntar=[1])
    ids = {n["id"] for n in j["nos"]}
    assert "a:1" in ids and not ids & {T, x} and not any(i.startswith("c:") for i in ids)
    assert rd.aparelhos_separaveis(dois) == [1]  # juntar não muda o que é separável
    a1 = _no(j, "a:1")
    assert a1["titular"] and a1["aparelho"] == 1 and a1["label"] == "Celular do titular" and a1["fontes"] == [1, 2]
    assert next(a for a in j["aparelhos"] if a["fonte_id"] == 1)["junto"]
    # O que o outro aparelho liga ao telefone do titular também vai para o nó juntado.
    d = _aresta(j, "a:1", C, "direta")
    assert d["n"] == antes and _aresta(j, "a:1", G, "grupo")
    v = rd.itens_do_vinculo(dois, TZ, None, "a:1", C, "direta", limite=500)  # pede a junção pelo nó
    assert v["total"] == d["n"] and {i["de"] for i in v["itens"]} <= {"a:1", C}
    prov = rd.identidade(dois, "a:1")
    assert len([p for p in prov["provas"] if p["tipo"] == "conta"]) == 4 and len(prov["telefones"]) >= 2
    assert all("juntadas" in p["detalhe"] for p in prov["provas"] if p["tipo"] == "conta")
    assert rd.caminhos(dois, TZ, None, "a:1", C)["caminhos"][0]["nos"] == ["a:1", C]
    # Com um telefone só (as contas sem número vão para ele), não há o que juntar: nada de titular do aparelho.
    dois.execute("UPDATE contas SET numero = 'telefone:aparelho:350000000000001' WHERE id = 3")
    j = rd.rede(dois, TZ, juntar=[1])
    assert "a:1" not in {n["id"] for n in j["nos"]} and T in {n["id"] for n in j["nos"]}
    assert not next(a for a in j["aparelhos"] if a["fonte_id"] == 1)["junto"]


def test_contas_juntas_separadas_ocultas(dois):
    # Aparelho 1 com dois telefones (contas 1 e 3) e contas sem número: cada uma com o estado escolhido.
    dois.execute("UPDATE contas SET numero = 'tel:5527922222222' WHERE id = 3")
    x = f"t:{rd.chave_tel('5527922222222')}"
    ap = next(a for a in rd.rede(dois, TZ)["aparelhos"] if a["fonte_id"] == 1)
    conta_t = next(c["conta_id"] for c in ap["contas"] if c["no"] == T)
    sem_numero = [c["conta_id"] for c in ap["contas"] if c["no"].startswith("c:")]
    assert len(sem_numero) == 2 and all(c["estado"] == "separada" for c in ap["contas"])

    # Junto, com uma conta separada: ela volta ao nó dela, o resto fica no titular do aparelho.
    g = rd.rede(dois, TZ, juntar=[1], contas={3: "separada"})
    ap = next(a for a in g["aparelhos"] if a["fonte_id"] == 1)
    assert ap["junto"] and {c["conta_id"]: c["estado"] for c in ap["contas"]}[3] == "separada"
    ids = {n["id"] for n in g["nos"]}
    assert {"a:1", x} <= ids and T not in ids and not ids & {f"c:{n}" for n in ()}
    assert _aresta(g, "a:1", C, "direta") and _aresta(g, x, C, "direta")

    # Separado, juntando só duas contas pela escolha de cada uma.
    g = rd.rede(dois, TZ, contas={conta_t: "junta", sem_numero[0]: "junta"})
    ap = next(a for a in g["aparelhos"] if a["fonte_id"] == 1)
    est = {c["conta_id"]: c["estado"] for c in ap["contas"]}
    assert ap["junto"] and est[conta_t] == est[sem_numero[0]] == "junta" and est[3] == "separada"
    assert {"a:1", x} <= {n["id"] for n in g["nos"]}

    # Só uma conta junta: não há titular do aparelho.
    g = rd.rede(dois, TZ, contas={conta_t: "junta"})
    assert "a:1" not in {n["id"] for n in g["nos"]}

    # Oculta: os itens da conta ficam fora; o titular segue juntado com as outras.
    antes = rd.rede(dois, TZ, juntar=[1])
    ocultar = {sem_numero[0]: "oculta"}
    g = rd.rede(dois, TZ, juntar=[1], contas=ocultar)
    ap = next(a for a in g["aparelhos"] if a["fonte_id"] == 1)
    assert {c["conta_id"]: c["estado"] for c in ap["contas"]}[sem_numero[0]] == "oculta" and ap["junto"]
    n_antes = sum(e["n"] for e in antes["arestas"] if "a:1" in (e["source"], e["target"]))
    n_depois = sum(e["n"] for e in g["arestas"] if "a:1" in (e["source"], e["target"]))
    itens_conta = dois.execute("SELECT count(*) FROM audios WHERE conta_id = ?", (sem_numero[0],)).fetchone()[0]
    assert itens_conta == 0 or n_depois < n_antes
    prov = rd.identidade(dois, "a:1", ocultar)
    assert len([p for p in prov["provas"] if p["tipo"] == "conta"]) == 3

    # Oculto o segundo telefone, o aparelho fica com um só: as contas sem número vão para ele, sem titular juntado,
    # e os itens da conta oculta não entram (o outro aparelho continua ligando ao número dela).
    g = rd.rede(dois, TZ, juntar=[1], contas={3: "oculta"})
    ids = {n["id"] for n in g["nos"]}
    assert "a:1" not in ids and T in ids and not any(i.startswith("c:") for i in ids)
    v = rd.itens_do_vinculo(dois, TZ, None, T, C, "direta", limite=500, contas={3: "oculta"})
    usadas = {
        r[0]
        for r in dois.execute(
            "SELECT DISTINCT conta_id FROM audios WHERE id IN (SELECT value FROM json_each(?))",
            (str([i["id"] for i in v["itens"]]),),
        )
    }
    assert v["total"] and 3 not in usadas

    # Todas ocultas: o aparelho sai da rede (o que vem do outro aparelho fica).
    todas = {c["conta_id"]: "oculta" for c in ap["contas"]}
    g = rd.rede(dois, TZ, juntar=[1], contas=todas)
    ids = {n["id"] for n in g["nos"]}
    assert "a:1" not in ids and C in ids

    with pytest.raises(ValueError):
        rd.rede(dois, TZ, contas={3: "sumida"})


def test_periodo_e_prova(dois):
    g = rd.rede(dois, TZ, Filtros(de="2024-03-12", ate="2024-03-12"))
    assert all(e["primeiro"] is None or e["primeiro"].startswith("2024-03-12") for e in g["arestas"])
    assert _aresta(g, T, C, "direta") is None
    v = rd.itens_do_vinculo(dois, TZ, None, T, C, "direta", limite=3)
    assert v["total"] == _aresta(rd.rede(dois, TZ), T, C, "direta")["n"] and len(v["itens"]) == 3
    assert [i["ts_local"] for i in v["itens"]] == sorted(i["ts_local"] for i in v["itens"])


def test_fonte_fora_do_caso_some_da_rede(dois):
    dois.execute("UPDATE fontes SET fora_em = 'x' WHERE id = 2")
    g = rd.rede(dois, TZ)
    assert all(2 not in n.get("fontes", []) for n in g["nos"])
    assert f"t:{rd.chave_tel(TERCEIRO)}" not in {n["id"] for n in g["nos"] if n["grau"]}


def test_graphml(dois):
    from kinsight.export import grafo_graphml

    assert b"<graphml" in grafo_graphml(rd.rede(dois, TZ))


# ─── Etapa 2: camadas novas ──────────────────────────────────────────────────


def _itens(conn, a, b, camada):
    return rd.itens_do_vinculo(conn, TZ, None, a, b, camada, limite=500)["itens"]


def test_agenda_so_quem_esta_na_rede(dois):
    g = rd.rede(dois, TZ)
    e = _aresta(g, T, C, "agenda")
    assert e and e["origem"] == "observado" and {x["nome"] for x in e["nomes"]} == {"Contato Um"}
    assert all(x["de"] == T for x in e["nomes"])
    # O contato salvo no aparelho do contato também está na rede (membro do grupo): entra com o nome salvo.
    t3 = f"t:{rd.chave_tel(TERCEIRO)}"
    assert {x["nome"] for x in _aresta(g, C, t3, "agenda")["nomes"]} == {"Terceirão"}


def test_repasse_e_mencao(dois):
    recebido = next(i for i in _itens(dois, T, C, "direta") if i["de"] == C)
    enviado = next(i for i in _itens(dois, T, G, "grupo") if i["de"] == T)
    texto = "Segue o recado do chefe, repassa para todo mundo do grupo e confirma o horário de amanhã cedo"
    for i, ts in ((recebido["id"], "2024-03-10 08:00:00"), (enviado["id"], "2024-03-10 09:00:00")):
        dois.execute(
            "UPDATE audios SET tipo = 'texto', texto = ?, sha256 = NULL, ts_local = ? WHERE id = ?", (texto, ts, i)
        )
    outro = next(i for i in _itens(dois, T, G, "grupo") if i["de"] == T and i["id"] != enviado["id"])
    dois.execute("UPDATE audios SET tipo = 'texto', texto = ? WHERE id = ?", (f"@{CONTATO} olha isso", outro["id"]))
    g = rd.rede(dois, TZ)
    e = _aresta(g, C, G, "repasse")
    assert e["n"] == 1 and (e["ab"] if e["source"] == C else e["ba"]) == 1 and e["via"] == [{"no": T, "n": 1}]
    prova = _itens(dois, C, G, "repasse")
    assert [(i["id"], i["nota"]) for i in prova] == [(recebido["id"], "recebeu"), (enviado["id"], "repassou")]
    m = _aresta(g, T, C, "mencao")
    assert m["n"] == 1 and (m["ab"] if m["source"] == T else m["ba"]) == 1


def test_citou_o_telefone_no_texto(dois):
    from kinsight import identificadores as idf

    enviado = next(i for i in _itens(dois, T, G, "grupo") if i["de"] == T)
    marcado = next(i for i in _itens(dois, T, G, "grupo") if i["de"] == T and i["id"] != enviado["id"])
    d = CONTATO[2:]  # sem o DDI, como se escreve
    dois.execute(
        "UPDATE audios SET tipo = 'texto', texto = ? WHERE id = ?", (f"liga no ({d[:2]}) {d[2:]}", enviado["id"])
    )
    dois.execute("UPDATE audios SET tipo = 'texto', texto = ? WHERE id = ?", (f"@{CONTATO} olha", marcado["id"]))
    dois.commit()
    idf.atualizar(dois)
    g = rd.rede(dois, TZ)
    e = _aresta(g, T, C, "citou")
    assert e["n"] == 1 and (e["ab"] if e["source"] == T else e["ba"]) == 1  # a @marcação fica em "mencao"
    assert [i["id"] for i in _itens(dois, T, C, "citou")] == [enviado["id"]]
    # descartado pelo analista: some da rede
    idf.decidir(dois, "telefone", idf.extrair(f"({d[:2]}) {d[2:]}")[0].valor_norm, "descartado", None, "ana")
    assert _aresta(rd.rede(dois, TZ), T, C, "citou") is None


def test_pix_liga_o_telefone_ao_titular_financeiro(dois):
    imp = dois.execute(
        "INSERT INTO pix_importacoes(arquivo, sha256, registros, importado_em) VALUES ('x.csv', 'h', 1, ?)",
        (now_iso(),),
    ).lastrowid
    dois.execute(
        "INSERT INTO pix_chaves(importacao_id, chave, tipo_chave, numero, cpf_cnpj, nome, status, eventos, bruto) "
        "VALUES (?, ?, 'TELEFONE', ?, '12345678909', 'Maria Financeira', 'ATIVO', '[]', '{}')",
        (imp, f"+{CONTATO}", CONTATO),
    )
    g = rd.rede(dois, TZ)
    f = _no(g, "f:12345678909")
    assert f["tipo"] == "financeiro" and f["label"] == "Maria Financeira" and f["documento"] == "123.456.789-09"
    assert _aresta(g, C, "f:12345678909", "pix")["pix"][0]["chave"] == f"+{CONTATO}"


def test_inferido_pela_ia_citacao_e_fato(dois):
    item = next(i for i in _itens(dois, T, C, "direta") if i["de"] == T)
    for valor in ("Terceirão", "Contato Um"):
        dois.execute(
            "INSERT INTO mencoes(audio_id, tipo, valor, valor_norm) VALUES (?, 'pessoa', ?, ?)",
            (item["id"], valor, valor.lower()),
        )
    dois.execute(
        "INSERT INTO fatos(chave, tipo, descricao, valor, valor_num, partes, audio_id, conversa_id, criado_em) "
        "VALUES ('k', 'transacao', 'Titular paga o contato', '1,5 mil', 1500, ?, ?, ?, ?)",
        ('["titular da conta", "Contato Um"]', item["id"], item["conversa_id"], now_iso()),
    )
    g = rd.rede(dois, TZ)
    # O nome sem identificação vira um nó próprio; citar o próprio interlocutor não liga nada além da conversa.
    c = _aresta(g, T, "n:terceirao", "citacao")
    assert c["origem"] == "ia" and _no(g, "n:terceirao")["tipo"] == "citado"
    assert _aresta(g, T, C, "citacao") is None
    f = _aresta(g, T, C, "fato")
    assert f["origem"] == "ia" and f["valor"] == 1500 and f["fatos"][0]["descricao"] == "Titular paga o contato"
    assert _itens(dois, T, C, "fato")[0]["nota"] == "Titular paga o contato"
    # Fato descartado pelo analista sai da rede.
    dois.execute("UPDATE fatos SET estado = 'descartado'")
    assert _aresta(rd.rede(dois, TZ), T, C, "fato") is None


def test_comunidades_numeradas_com_pontes(dois):
    g = rd.rede(dois, TZ)
    ids = [c["id"] for c in g["comunidades"]]
    assert ids == list(range(1, len(ids) + 1))
    for c in g["comunidades"]:
        membros = [n for n in g["nos"] if n["comunidade"] == c["id"]]
        assert len(membros) == c["membros"] >= rd.MIN_COMUNIDADE
        assert all(p["no"] in {n["id"] for n in membros} for p in c["principais"] + c["pontes"])
    # Arquivo, Pix e citado não entram na detecção (só camadas de conversa observadas).
    assert all(n["comunidade"] is None for n in g["nos"] if n["tipo"] in ("conteudo", "financeiro", "citado"))
    # Determinístico (semente fixa).
    assert rd.rede(dois, TZ)["comunidades"] == g["comunidades"]


def test_caminho_com_prova_por_passo(dois):
    terceiro = f"t:{rd.chave_tel(TERCEIRO)}"
    res = rd.caminhos(dois, TZ, None, T, terceiro)
    principal = res["caminhos"][0]
    assert principal["nos"][0] == T and principal["nos"][-1] == terceiro
    # Os alternativos nunca são mais curtos que o principal.
    assert all(len(c["nos"]) >= len(principal["nos"]) for c in res["caminhos"])
    # Só com camadas que não ligam os dois, não há caminho.
    assert rd.caminhos(dois, TZ, None, T, terceiro, ["pix"])["caminhos"] == []
    assert len(principal["passos"]) == len(principal["nos"]) - 1
    assert all(res["rotulos"][no] for no in principal["nos"])
    # Passo com itens traz a prova (até 3, em ordem de tempo).
    direto = rd.caminhos(dois, TZ, None, T, C, ["direta"])["caminhos"][0]
    lig = direto["passos"][0]["ligacoes"][0]
    assert direto["nos"] == [T, C] and lig["camada"] == "direta" and 1 <= len(lig["itens"]) <= 3
    assert [i["ts_local"] for i in lig["itens"]] == sorted(i["ts_local"] for i in lig["itens"])


def test_visoes_salvas_api(conn, cfg, inst, caso):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario
    from kinsight.db import SCHEMA_VERSION, init_db
    from tests.usuarios import usuario

    # Migração v21 → v22 cria a tabela.
    conn.execute("DROP TABLE rede_visoes")
    conn.execute("PRAGMA user_version = 21")
    conn.commit()
    init_db(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION >= 22

    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    usuario(inst, "leitor", caso, "leitura")
    estado = {
        "filtros": {"de": "2024-01-01"},
        "camadas": ["direta", "grupo"],
        "minimo": 2,
        "foco": {"no": "t:1", "saltos": 2},
        "cor": "comunidade",
        "comunidade": 1,
        "contas": {"3": "oculta", "4": "separada"},
    }
    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "leitor", "senha": "senha-forte-123"}).status_code == 200
        assert c.get("/api/rede/visoes").json() == []
        assert c.post("/api/rede/visoes", json={"nome": "x", "estado": estado}).status_code == 403
        c.post("/api/auth/logout")
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        corpo = {"nome": " Núcleo ", "estado": estado, "posicoes": {"t:1": [1.5, -2]}}
        v = c.post("/api/rede/visoes", json=corpo).json()
        assert v["nome"] == "Núcleo" and v["autor"] == "admin" and v["estado"]["foco"]["saltos"] == 2
        assert v["posicoes"] == {"t:1": [1.5, -2]} and v["estado"]["contas"] == {"3": "oculta", "4": "separada"}
        assert c.get("/api/rede", params={"contas": "3:oculta,4:separada"}).status_code == 200
        assert c.get("/api/rede", params={"contas": "3:sumida"}).status_code == 422
        assert c.get("/api/rede", params={"contas": "x:oculta"}).status_code == 422
        lista = c.get("/api/rede/visoes").json()
        assert [x["id"] for x in lista] == [v["id"]] and "posicoes" not in lista[0]
        r = c.patch(f"/api/rede/visoes/{v['id']}", json={"nome": "Núcleo 2"}).json()
        assert r["nome"] == "Núcleo 2" and r["posicoes"] == v["posicoes"] and r["estado"] == v["estado"]
        assert c.delete(f"/api/rede/visoes/{v['id']}").json() == {"ok": True}
        assert c.get(f"/api/rede/visoes/{v['id']}").status_code == 404
        assert c.delete(f"/api/rede/visoes/{v['id']}").status_code == 404


def test_caminho_prefere_menos_passos_mesmo_fracos():
    """Dois passos de 1 item vencem três passos de 1000 itens (antes o custo 1 + 1/log₂ invertia)."""
    import networkx as nx

    g = nx.Graph()
    for x, y, n in [("a", "m", 1), ("m", "b", 1), ("a", "p", 1000), ("p", "q", 1000), ("q", "b", 1000)]:
        g.add_edge(x, y, custo=rd.custo_passo(n))
    assert nx.shortest_path(g, "a", "b", weight="custo") == ["a", "m", "b"]
    # Até MAX_PASSOS_CAMINHO o número de passos manda: k passos fracos custam menos que k + 1 fortes.
    k = rd.MAX_PASSOS_CAMINHO - 1
    assert k * rd.custo_passo(0) < (k + 1) * rd.custo_passo(10**9)
    assert rd.custo_passo(1) > rd.custo_passo(1000)


def test_saida_calculada_uma_vez_por_rede(dois, monkeypatch):
    r = rd._montar(dois, TZ, None, 3)
    chamadas = []
    original = rd._calcular_saida
    monkeypatch.setattr(rd.saida, "_calcular_saida", lambda *a: chamadas.append(1) or original(*a))
    assert rd._saida(r, 3) is rd._saida(r, 3)
    assert len(chamadas) == 1
    rd._saida(r, 2)
    assert len(chamadas) == 2


def test_cache_reaproveita_ate_o_banco_mudar(dois):
    import sqlite3

    dois.commit()
    r1 = rd._montar(dois, TZ, None, 3)
    assert rd._montar(dois, TZ, None, 3) is r1  # outro clique, mesmo banco: a mesma rede
    assert rd._montar(dois, TZ, Filtros(fontes=[1]), 3) is not r1  # outro recorte, outra rede
    # Gravação por outra conexão (ou outro processo): a rede é montada de novo e já sem a fonte.
    outra = sqlite3.connect(dois.execute("PRAGMA database_list").fetchone()[2])
    outra.execute("UPDATE fontes SET fora_em = 'x' WHERE id = 2")
    outra.commit()
    outra.close()
    r2 = rd._montar(dois, TZ, None, 3)
    assert r2 is not r1 and all(2 not in s for s in r2.fontes.values())


def test_cache_fora_de_transacao_aberta_e_resultado_copiado(dois):
    dois.commit()
    r1 = rd._montar(dois, TZ, None, 3)
    dois.execute("UPDATE fontes SET fora_em = 'x' WHERE id = 2")  # ainda não confirmada
    assert dois.in_transaction and rd._montar(dois, TZ, None, 3) is not r1
    dois.rollback()
    g = rd.rede(dois, TZ)
    g["nos"].clear()
    assert rd.rede(dois, TZ)["nos"]  # mexer no resultado não estraga o cache


def test_cache_sobrevive_ao_fechar_e_reabrir_o_banco(dois, tmp_path):
    """Como no servidor (uma conexão por pedido): fechar a última conexão apaga o WAL e o próximo pedido o recria com
    outra data; sem gravação no meio, a rede é a mesma."""
    import sqlite3

    from kinsight.db import connect

    dois.commit()
    copia = tmp_path / "copia.db"
    destino = sqlite3.connect(copia)
    dois.backup(destino)
    destino.close()
    c1 = connect(copia)
    r1 = rd._montar(c1, TZ, None, 3)
    c1.close()
    c2 = connect(copia)
    assert rd._montar(c2, TZ, None, 3) is r1
    c2.execute("UPDATE fontes SET fora_em = 'x' WHERE id = 2")
    c2.commit()
    c2.close()
    c3 = connect(copia)  # a gravação foi consolidada no banco ao fechar
    assert rd._montar(c3, TZ, None, 3) is not r1
    c3.close()


def test_impressao_nao_solta_a_trava_do_shm(dois, tmp_path):
    """Regressão (SIGBUS do servidor em 05 e 06/10/2026): calcular a impressão não pode abrir o -shm por fora do
    SQLite, porque fechar esse descritor soltava a trava do processo e outro processo zerava o -shm."""
    import subprocess
    import sys

    from kinsight.db import connect

    copia = tmp_path / "trava.db"
    destino = connect(copia)
    dois.backup(destino)
    destino.close()
    c = connect(copia)
    c.execute("SELECT count(*) FROM fontes").fetchone()  # a conexão já usa o -shm
    rd._impressao(c)
    # Outro processo tenta a trava exclusiva do byte DMS do -shm (o que o SQLite faz ao se achar o primeiro).
    r = subprocess.run(
        [
            sys.executable,
            "-c",
            "import fcntl, os, sys\n"
            f"fd = os.open({str(copia) + '-shm'!r}, os.O_RDWR)\n"
            "try:\n"
            "    fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 128)\n"
            "    sys.exit(1)\n"
            "except OSError:\n"
            "    sys.exit(0)\n",
        ],
    )
    c.close()
    assert r.returncode == 0, "a trava do -shm foi solta: outro processo zeraria o -shm"


def test_comunidade_desempata_pelo_no():
    from kinsight.rede.saida import _comunidades

    # Cinco pessoas todas ligadas entre si com o mesmo peso: força empatada, principais pelo id (não pela ordem do
    # conjunto, que muda a cada reinício).
    ids = ["p:e", "p:c", "p:a", "p:d", "p:b"]
    nos = [{"id": i, "label": i, "tipo": "pessoa"} for i in ids]
    arestas = [{"source": a, "target": b, "camada": "direta", "n": 1} for k, a in enumerate(ids) for b in ids[k + 1 :]]
    _, saida, _ = _comunidades(nos, arestas, {})
    assert [p["no"] for p in saida[0]["principais"]] == ["p:a", "p:b", "p:c"]


def _dois_blocos_com_ambiguo():
    """Dois blocos firmes (a1–a4, b1–b4) e o ``x``, ligado igualmente aos dois: o algoritmo escolhe um lado."""
    a = [f"p:a{i}" for i in range(1, 5)]
    b = [f"p:b{i}" for i in range(1, 5)]
    nos = [{"id": i, "label": i, "tipo": "pessoa"} for i in [*a, *b, "p:x"]]
    pares = [(u, v) for bloco in (a, b) for k, u in enumerate(bloco) for v in bloco[k + 1 :]]
    pares += [("p:x", a[0]), ("p:x", a[1]), ("p:x", b[0]), ("p:x", b[1])]
    arestas = [{"source": u, "target": v, "camada": "direta", "n": 5} for u, v in pares]
    return nos, arestas


def test_estabilidade_marca_fronteira():
    from kinsight.rede.saida import _comunidades

    nos, arestas = _dois_blocos_com_ambiguo()
    de, saida, estab = _comunidades(nos, arestas, {})
    # Os dois blocos de quatro são firmes; o nó ligado aos dois lados é o menos estável de todos.
    assert estab["p:x"] == min(estab.values())
    assert all(estab[n] >= estab["p:x"] for n in estab)
    assert estab["p:a3"] > rd.LIMIAR_FRONTEIRA and estab["p:b3"] > rd.LIMIAR_FRONTEIRA
    assert all(0 <= v <= 1 for v in estab.values())
    k = next(c for c in saida if c["id"] == de["p:x"])
    assert 0 < k["coesao"] <= 1
    assert all(f["estabilidade"] < rd.LIMIAR_FRONTEIRA for c in saida for f in c["fronteira"])


def test_estabilidade_deterministica():
    from kinsight.rede.saida import _comunidades

    nos, arestas = _dois_blocos_com_ambiguo()
    # Também não depende da ordem em que as ligações e os nós chegam.
    assert _comunidades(nos, arestas, {}) == _comunidades(list(reversed(nos)), list(reversed(arestas)), {})


def test_estabilidade_bloco_isolado_e_total():
    from kinsight.rede.saida import _comunidades

    # Um bloco completo sem ambiguidade: todos ficam sempre juntos.
    ids = ["p:a", "p:b", "p:c", "p:d"]
    nos = [{"id": i, "label": i, "tipo": "pessoa"} for i in ids]
    arestas = [{"source": a, "target": b, "camada": "direta", "n": 1} for k, a in enumerate(ids) for b in ids[k + 1 :]]
    _, saida, estab = _comunidades(nos, arestas, {})
    assert set(estab.values()) == {1.0}
    assert saida[0]["coesao"] == 1.0 and saida[0]["fronteira"] == []


def test_mesmo_arquivo_sem_figurinha(dois):
    # O mesmo arquivo no diálogo com o contato e no grupo liga os dois; se é figurinha, não liga ninguém.
    item = next(i for i in _itens(dois, T, C, "direta") if i["de"] == C)["id"]
    no_grupo = next(i for i in _itens(dois, T, G, "grupo") if i["de"] == T)["id"]
    sha = "AB" * 32
    dois.execute(
        "UPDATE audios SET tipo = 'imagem', sha256 = ?, n_ocorrencias = 2 WHERE id IN (?, ?)", (sha, item, no_grupo)
    )
    assert _aresta(rd.rede(dois, TZ), C, G, "conteudo")["n"] == 1
    dois.execute("UPDATE audios SET tipo = 'figurinha' WHERE id IN (?, ?)", (item, no_grupo))
    assert _aresta(rd.rede(dois, TZ), C, G, "conteudo") is None


def test_arquivo_encaminhado_vai_para_circulacao(dois):
    # Encaminhado em qualquer conversa do caso: o arquivo sai de "Mesmo arquivo" e vai para "Arquivo em circulação",
    # com o motivo de cada item na prova.
    item = next(i for i in _itens(dois, T, C, "direta") if i["de"] == C)["id"]
    no_grupo = next(i for i in _itens(dois, T, G, "grupo") if i["de"] == T)["id"]
    sha = "CD" * 32
    dois.execute(
        "UPDATE audios SET tipo = 'video', sha256 = ?, n_ocorrencias = 2 WHERE id IN (?, ?)", (sha, item, no_grupo)
    )
    g = rd.rede(dois, TZ)
    assert _aresta(g, C, G, "circulacao") is None
    assert {i["nota"] for i in _itens(dois, C, G, "conteudo")} == {"não encaminhado"}
    dois.execute("UPDATE audios SET encaminhada = 1 WHERE id = ?", (item,))
    g = rd.rede(dois, TZ)
    assert _aresta(g, C, G, "conteudo") is None
    assert _aresta(g, C, G, "circulacao")["n"] == 1
    notas = {i["id"]: i["nota"] for i in _itens(dois, C, G, "circulacao")}
    assert notas == {item: "encaminhado", no_grupo: "encaminhado em outra conversa"}
