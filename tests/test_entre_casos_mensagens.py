"""A mesma mensagem em dois casos (``entre_casos.mensagens``): casamento, diferenças, alcance e auditoria. Casos
sintéticos de ``entre_casos_sintetico`` com mensagens a mais, todas inventadas."""

from __future__ import annotations

import json

import pytest

from kinsight.casos import CasoErro, abrir_caso
from kinsight.db import connect
from kinsight.entre_casos import mensagens
from kinsight.mcp import entre_casos as fc
from kinsight.mcp.barreira import Recusa
from tests import entre_casos_sintetico as s
from tests.test_mcp import _auditoria, _autorizar, _config
from tests.test_mcp_entre_casos import _token, _usos

T = 1_700_000_000
OUTRO = "5527985556666"


def _uid(nome: str) -> str:
    return f"3EB0{nome.upper():0<16}"


def povoar(caso, x: dict, lado: str) -> dict:
    """O grupo em comum e a conversa entre os dois titulares, vistos de ``alfa`` ou de ``beta``."""
    a = lado == "alfa"
    conn = abrir_caso(caso)
    try:
        f, outro = x["fonte"], s.TITULAR["beta" if a else "alfa"]
        direta = s.conversa(conn, x["conta"], f"{outro}@s.whatsapp.net", numero=outro, nome="Outro alvo")
        ids = {"conversa_direta": direta, "grupo": x["grupo"]}

        def msg(nome, conv=x["grupo"], ts=T, **mais):
            dados = {"msg_uid": _uid(nome), "app": "whatsapp", "texto": f"texto {nome}"} | mais
            ids[nome] = s.item(conn, f, conv, ts=ts, **dados)

        for n in range(3):
            msg(f"grupo{n}", ts=T + n)
        msg("direta", direta, ts=T + (10 if a else 12), de_titular=int(a))
        msg("apagada", deleted=int(not a), texto="sumiu" if a else None)
        msg("texto", texto="combinado às 10h" if a else "combinado às 11h")
        msg("espacos", texto="mesma  frase" if a else "mesma frase")
        msg("midia", tipo="imagem", texto=None, **({"arquivo_local": "m/x.jpg", "sha256": "EF" * 32} if a else {}))
        msg("transcrito", tipo="audio", texto=None, transcricao="falou isso" if a else None)
        # o que não pode casar
        msg("longe", ts=T + (0 if a else mensagens.TOLERANCIA_WHATSAPP_S + 1))
        msg("outrogrupo", x["grupo"] if a else direta)
        msg("remetente", remetente=f"{s.TITULAR['alfa' if a else 'gama']}@s.whatsapp.net")
        msg("telegram", app="telegram")
        msg("gmail", app="email", msg_uid="gmail:123")
        msg("sistema", tipo="sistema")
        msg("email", app="email", msg_uid="<abc@exemplo.invalid>", ts=T + (20 if a else 3000))
        # o mesmo identificador duas vezes num caso (lista de transmissão): vale a hora mais próxima
        msg("repetida", ts=T + (50 if a else 52))
        if a:
            ids["repetida_longe"] = s.item(
                conn, f, direta, ts=T + 100, msg_uid=_uid("repetida"), app="whatsapp", texto="texto repetida"
            )
        conn.commit()
        return ids
    finally:
        conn.close()


@pytest.fixture
def cena(cfg, inst):
    x = s.cenario(cfg, inst)
    x["a"] = povoar(x["alfa"][0], x["alfa"][1], "alfa")
    x["b"] = povoar(x["beta"][0], x["beta"][1], "beta")
    povoar(x["gama"][0], x["gama"][1], "alfa")
    return x | {"cfg": cfg, "inst": inst}


CASADAS = {"grupo0", "grupo1", "grupo2", "direta", "apagada", "texto", "espacos", "midia", "transcrito", "email"}


def _pares(r: dict) -> list[tuple[int, int]]:
    return [(m["a"]["item"], m["b"]["item"]) for m in r["mensagens"]]


def _listar(cena, **kw) -> dict:
    return mensagens.listar(cena["inst"], cena["analista"], "alfa", "beta", limite=500, **kw)


def test_casa_so_o_que_confere(cena):
    a, b = cena["a"], cena["b"]
    r = _listar(cena)
    assert r["comparado"] and r["total"] == len(CASADAS) + 1
    assert set(_pares(r)) == {(a[n], b[n]) for n in CASADAS | {"repetida"}}
    m = r["mensagens"][0]  # o #N se repete entre os casos: o link de cada lado diz o caso
    assert [m[x]["link"] for x in ("a", "b")] == [
        f"/analise?audio={m['a']['item']}&caso=alfa",
        f"/analise?audio={m['b']['item']}&caso=beta",
    ]
    res = mensagens.resumo(cena["inst"], cena["analista"], "alfa", "beta")
    assert res["casadas"] == res["total"] == 11
    assert res["descartadas"] == 3  # longe, outrogrupo, remetente
    assert [(c["conversa_a"]["id"], c["tipo"], c["mensagens"]) for c in res["conversas"]] == [
        (a["grupo"], "grupo", 10),
        (a["conversa_direta"], "individual", 1),
    ]
    direta = res["conversas"][1]
    assert direta["conversa_b"] == {"id": b["conversa_direta"], "nome": "Outro alvo"}
    assert (direta["primeira"], direta["ultima"]) == (T + 10, T + 10)
    m = next(m for m in r["mensagens"] if m["a"]["item"] == a["direta"])
    assert m["a"]["remetente"] == "titular" and m["a"]["quando"] == "14/11/2023 19:13" and m["a"]["fonte"]["sha256"]


def test_cada_diferenca(cena):
    a = cena["a"]
    res = mensagens.resumo(cena["inst"], cena["analista"], "alfa", "beta")
    assert res["diferencas"] == {
        "apagada": 1,
        "sem_texto": 1,
        "texto": 1,
        "midia": 1,
        "transcricao": 1,
        "qualquer": 4,
    }
    esperado = {
        "apagada": "apagada",
        "sem_texto": "apagada",
        "texto": "texto",
        "midia": "midia",
        "transcricao": "transcrito",
    }
    for diferenca, nome in esperado.items():
        r = _listar(cena, diferenca=diferenca)
        assert [m["a"]["item"] for m in r["mensagens"]] == [a[nome]], diferenca
        assert diferenca in r["mensagens"][0]["diferencas"]
    assert _listar(cena, diferenca="qualquer")["total"] == 4
    filtrado = mensagens.resumo(cena["inst"], cena["analista"], "alfa", "beta", diferenca="texto")
    assert (filtrado["total"], filtrado["total_conversas"], filtrado["casadas"]) == (1, 1, 11)
    with pytest.raises(ValueError, match="Diferença inválida"):
        _listar(cena, diferenca="cor")


def test_fonte_inativa_e_duplicata(cena):
    conn = abrir_caso(cena["beta"][0])
    conn.execute("UPDATE audios SET duplicata_de = ? WHERE id = ?", (cena["b"]["grupo0"], cena["b"]["grupo1"]))
    conn.commit()
    assert _listar(cena)["total"] == 10
    conn.execute("UPDATE fontes SET fora_em = '2026-01-01T00:00:00Z'")
    conn.commit()
    conn.close()
    r = _listar(cena)
    assert r["comparado"] and r["total"] == 0 and r["mensagens"] == []


def test_miniaturas_dos_dois_lados(cena):
    conn = abrir_caso(cena["alfa"][0])
    item = cena["a"]["midia"]
    anexo = s.inserir(conn, "anexos", audio_id=item, seq=9, tipo="imagem", nome="f.jpg", arquivo_local="/x/f.jpg")
    conn.commit()
    conn.close()
    lados = {m["a"]["item"]: m for m in _listar(cena)["mensagens"]}
    assert [v["id"] for v in lados[item]["a"]["visuais"]] == [anexo] and lados[item]["b"]["visuais"] == []


def test_paginacao_deterministica(cena):
    inteira = _pares(_listar(cena))
    juntas, offset = [], 0
    while True:
        r = mensagens.listar(cena["inst"], cena["analista"], "alfa", "beta", limite=4, offset=offset)
        juntas += _pares(r)
        offset += 4
        if offset >= r["total"]:
            break
    assert juntas == inteira == _pares(_listar(cena))
    assert _listar(cena, conversa_a=cena["a"]["conversa_direta"])["total"] == 1
    assert _listar(cena, conversa_b=cena["b"]["grupo"])["total"] == 10


def test_alcance_e_auditoria(cena):
    with pytest.raises(CasoErro, match="Caso não encontrado: gama"):
        mensagens.resumo(cena["inst"], cena["analista"], "alfa", "gama")
    with pytest.raises(ValueError, match="diferentes"):
        mensagens.resumo(cena["inst"], cena["analista"], "alfa", "alfa")
    r = _listar(cena, conversa_a=cena["a"]["conversa_direta"])
    assert r["pares_mesma_extracao"] == []
    for nome, outro, lado in (("alfa", "beta", "a"), ("beta", "alfa", "b")):
        conn = connect(cena[nome][0].db_path)
        [linha] = [x[0] for x in conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'entre_casos_mensagens'")]
        conn.close()
        assert json.loads(linha)["itens"] == [cena[lado]["direta"]]
        assert outro not in linha.lower() and s.TITULAR[outro] not in linha
    sql = "SELECT detalhes FROM auditoria WHERE acao = 'entre_casos_mensagens'"
    assert json.loads(cena["inst"].execute(sql).fetchone()[0])["casos"] == ["alfa", "beta"]


def test_caso_fora_nao_compara_e_aviso_de_copia(cena):
    conn = abrir_caso(cena["beta"][0])
    conn.execute("UPDATE fontes SET sha256 = ?", (s.SHA_FONTE["alfa"],))
    conn.commit()
    conn.close()
    assert _listar(cena)["pares_mesma_extracao"][0]["casos"] == ["alfa", "beta"]
    from kinsight.casos import atualizar_config

    conn = abrir_caso(cena["beta"][0])
    atualizar_config(cena["inst"], cena["beta"][0], conn, {"autorizacao_entre_casos": ""}, "admin")
    conn.close()
    r = mensagens.resumo(cena["inst"], cena["analista"], "alfa", "beta")
    assert not r["comparado"] and r["total"] == 0 and r["fora"]["sem_autorizacao"][0]["slug"] == "beta"
    with pytest.raises(CasoErro, match="beta"):
        mensagens.exigir_comparado(r)


def test_api_e_cli(cena):
    from fastapi.testclient import TestClient
    from typer.testing import CliRunner

    from kinsight.api.app import create_app
    from kinsight.cli import app

    rota = "/api/entre-casos/mensagens"
    par = {"caso_a": "alfa", "caso_b": "beta"}
    with TestClient(create_app()) as api:
        api.headers.update({"X-Kinsight": "1"})
        assert api.get(rota, params=par).status_code == 401
        assert api.get(rota + "/itens", params=par).status_code == 401
        api.post("/api/auth/login", json={"login": "leitora", "senha": s.SENHA})
        r = api.get(rota, params=par)
        assert r.status_code == 200 and r.json()["casadas"] == 11, r.text
        r = api.get(rota + "/itens", params=par | {"diferenca": "texto"})
        assert r.status_code == 200 and len(r.json()["mensagens"]) == 1, r.text
        assert api.get(rota, params=par | {"caso_b": "gama"}).status_code == 404
        assert api.get(rota, params=par | {"caso_b": "alfa"}).status_code == 400
    cli = CliRunner()
    r = cli.invoke(app, ["entre-casos", "mensagens", "alfa", "beta"])
    assert r.exit_code == 0 and "11 em comum" in r.output, r.output
    r = cli.invoke(app, ["entre-casos", "mensagens", "alfa", "beta", "--diferenca", "texto", "--listar", "--json"])
    assert r.exit_code == 0 and len(json.loads(r.output)["mensagens"]) == 1, r.output
    r = cli.invoke(app, ["entre-casos", "mensagens", "alfa", "beta", "--listar"])
    assert r.exit_code == 0 and "combinado" in r.output, r.output


def test_mcp(cena):
    cfg = cena["cfg"]
    _config(cfg, habilitado=True, allow_remote=True)
    for nome in s.TITULAR:
        _autorizar(cena[nome][0])
    for permissoes in (["cruzar"], ["ler"]):
        with pytest.raises(Recusa):
            fc.mensagens_em_comum(_token(cena, permissoes=permissoes), "alfa", "beta")
    ctx = _token(cena)
    r = fc.mensagens_em_comum(ctx, "alfa", "beta", limite=1)
    assert r["comparado"] and r["casadas"] == 11 and len(r["conversas"]) == 1 and r["proximo_offset"] == 1
    assert r["conversas"][0]["primeira"] == "14/11/2023 19:13"
    r = fc.mensagens_em_comum(ctx, "alfa", "beta", listar=True, limite=2)
    assert len(r["mensagens"]) == 2 and r["proximo_offset"] == 2 and r["mensagens"][0]["a"]["item"]
    assert not any("visuais" in m[x] for m in r["mensagens"] for x in ("a", "b"))
    with pytest.raises(Recusa, match="gama"):
        fc.mensagens_em_comum(ctx, "alfa", "gama")
    assert ("alfa", "mensagens_em_comum", 2, 0) in _usos(cena)
    assert _auditoria(cena["alfa"][0], "mcp_mensagens_em_comum")
    ctx.cfg.mcp.max_caracteres = 3000
    r = fc.mensagens_em_comum(ctx, "alfa", "beta", listar=True)
    assert r["truncado"] and len(json.dumps(r, ensure_ascii=False)) <= 3000 and r["proximo_offset"]
