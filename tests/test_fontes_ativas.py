"""Fonte fora do caso: o caso passa a considerar só as fontes ativas, sem apagar nada (dados sintéticos)."""

# ruff: noqa: F811 (as fixtures do cenário de duas fontes vêm de test_multifonte)

from __future__ import annotations

import pytest

from kinsight import fontes_ativas as fa
from kinsight.db import now_iso
from kinsight.query import Filtros
from tests.test_multifonte import _dup, _importar, api_dois, caso_um, dois_aparelhos  # noqa: F401 (fixtures)
from tests.ufdr_sintetico import gerar_ufdr


def _estado(conn) -> tuple:
    return (
        conn.execute("SELECT id, duplicata_de, duplicata_criterio, n_ocorrencias FROM audios ORDER BY id").fetchall(),
        conn.execute("SELECT id, dialogo_id FROM conversas ORDER BY id").fetchall(),
        conn.execute("SELECT chave, nome_fonte, origem_nome FROM nomes_fonte ORDER BY chave").fetchall(),
    )


def _total(conn, f: Filtros | None = None) -> int:
    from kinsight.query import BASE_FROM

    w, p = (f or Filtros()).sql("America/Sao_Paulo")
    return conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {w}", p).fetchone()[0]


def test_fora_e_de_volta_sem_perder_nada(dois_aparelhos):
    conn, _r = dois_aparelhos
    antes = [tuple(map(tuple, x)) for x in _estado(conn)]
    itens = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    principal, copia = _dup(conn, "KEYTXT1", 1), _dup(conn, "KEYTXT1", 2)
    assert copia["duplicata_de"] == principal["id"]

    r = fa.definir(conn, 1, False, usuario="ana")
    assert r["ativa"] is False and fa.fora(conn) == [1]
    # nada apagado; a cópia do outro aparelho passa a ser a mensagem; nenhuma conversa ligada (um aparelho só)
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == itens
    assert _dup(conn, "KEYTXT1", 2)["duplicata_de"] is None
    assert conn.execute("SELECT count(*) FROM conversas WHERE dialogo_id IS NOT NULL").fetchone()[0] == 0
    n2 = conn.execute("SELECT count(*) FROM audios WHERE fonte_id = 2").fetchone()[0]
    assert _total(conn) == n2
    # escolher a fonte pelo filtro ainda mostra os itens dela
    n1 = conn.execute("SELECT count(*) FROM audios WHERE fonte_id = 1").fetchone()[0]
    assert _total(conn, Filtros(fontes=[1])) == n1
    # escolha de análise: não vai para a auditoria
    assert not conn.execute("SELECT 1 FROM auditoria WHERE acao LIKE 'fonte%'").fetchone()

    fa.definir(conn, 1, True, usuario="ana")
    assert fa.fora(conn) == [] and [tuple(map(tuple, x)) for x in _estado(conn)] == antes


def test_regras(dois_aparelhos):
    conn, _r = dois_aparelhos
    with pytest.raises(fa.ErroFontes, match="já está no caso"):
        fa.definir(conn, 1, True, usuario="ana")
    with pytest.raises(KeyError):
        fa.definir(conn, 99, False, usuario="ana")
    fa.definir(conn, 2, False, usuario="ana")
    with pytest.raises(fa.ErroFontes, match="pelo menos uma"):
        fa.definir(conn, 1, False, usuario="ana")


def test_cruzamento_e_relatorio_so_com_as_ativas(dois_aparelhos, tmp_path):
    from docx import Document

    from kinsight.casos import ConfigCaso
    from kinsight.cruzamento import cruzamento
    from kinsight.export.relatorio.coleta import coletar
    from kinsight.export.relatorio.documento import Relatorio

    conn, _r = dois_aparelhos
    fa.definir(conn, 2, False, usuario="ana")
    assert cruzamento(conn)["varias"] is False
    d = coletar(conn, ConfigCaso(nome="Caso teste"), "caso-teste")
    assert [f["id"] for f in d.fontes] == [1]
    assert not hasattr(d, "fontes_fora")
    assert d.cruzamento is None and d.numeros["duplicatas"] == 0
    assert d.numeros["audios"] == conn.execute("SELECT count(*) FROM audios WHERE fonte_id = 1").fetchone()[0]
    destino = Relatorio(d).tecnico(tmp_path / "r.docx", gerado_por="teste", parametros={})
    doc = Document(destino)
    texto = "\n".join(p.text for p in doc.paragraphs) + "\n".join(
        c.text for t in doc.tables for row in t.rows for c in row.cells
    )
    # só a fonte ativa aparece; nada sobre a que ficou de fora
    assert "Celular do titular" in texto and "Celular do contato" not in texto and "fora do caso" not in texto


def test_api(api_dois):
    c, conn = api_dois
    so_no_1 = [
        r[0] for r in conn.execute("SELECT conversa_id FROM audios GROUP BY conversa_id HAVING max(fonte_id) = 1")
    ]
    assert so_no_1
    r = c.put("/api/fontes/1/no-caso", json={"ativa": False})
    assert r.status_code == 200, r.text
    assert c.put("/api/fontes/1/no-caso", json={"ativa": False}).status_code == 409
    n2 = conn.execute("SELECT count(*) FROM audios WHERE fonte_id = 2").fetchone()[0]
    assert c.get("/api/audios", params={"limit": 1}).json()["total"] == n2
    meta = c.get("/api/meta").json()
    assert [f["id"] for f in meta["fontes"]] == [2] and [f["id"] for f in meta["fontes_fora"]] == [1]
    assert meta["total"] == n2 and all(ct["fontes"] == [2] for ct in meta["contas"] if ct["n"])
    lista = {x["id"] for x in c.get("/api/conversas").json()}
    assert not lista & set(so_no_1)
    d = c.get(f"/api/conversas/{so_no_1[0]}").json()
    assert d["fora_do_caso"] and d["audios"] and all(i["fonte_fora"] for i in d["audios"])
    fontes = {f["id"]: f for f in c.get("/api/fontes").json()}
    assert fontes[1]["fora_em"] and fontes[2]["fora_em"] is None
    assert c.put("/api/fontes/1/no-caso", json={"ativa": True}).status_code == 200
    assert {x["id"] for x in c.get("/api/conversas").json()} >= set(so_no_1)


def test_dossie_fica_desatualizado_e_volta(caso_um, tmp_path):
    from kinsight.ingest.duplicatas import marcar_duplicatas
    from kinsight.sintese import listar_dossies, listar_fatos
    from kinsight.sintese.base import material

    conn = caso_um
    _importar(conn, gerar_ufdr(tmp_path / "u-de-novo"), tmp_path / "m2", "Reextração")  # mesmas conversas
    marcar_duplicatas(conn)
    conv = conn.execute("SELECT conversa_id FROM audios WHERE msg_uid = 'KEYTXT1' LIMIT 1").fetchone()[0]
    a1 = conn.execute(
        "SELECT id FROM audios WHERE conversa_id = ? AND fonte_id = 1 AND tipo = 'texto' ORDER BY id LIMIT 1", (conv,)
    ).fetchone()[0]
    a2 = conn.execute(
        "SELECT id FROM audios WHERE conversa_id = ? AND fonte_id = 2 AND duplicata_de IS NULL "
        "AND tipo != 'sistema' ORDER BY id LIMIT 1",
        (conv,),
    ).fetchone()
    a2 = (
        a2[0]
        if a2
        else conn.execute(
            "SELECT id FROM audios WHERE conversa_id = ? AND fonte_id = 2 ORDER BY id LIMIT 1", (conv,)
        ).fetchone()[0]
    )
    for aid in (a1, a2):
        conn.execute(
            "INSERT INTO llm_itens(audio_id, relevancia, resumo, atualizado_em) VALUES (?, 3, 'r', ?)", (aid, now_iso())
        )
    conn.execute(
        "INSERT INTO fatos(chave, tipo, descricao, conversa_id, audio_id, criado_em) "
        "VALUES ('f1', 'evento', 'Fato da reextração', ?, ?, ?)",
        (conv, a2, now_iso()),
    )
    conn.execute(
        "INSERT INTO dossies(conversa_id, conteudo, entrada_hash, gerado_em) VALUES (?, '{}', ?, ?)",
        (conv, material(conn, conv).hash(), now_iso()),
    )
    conn.commit()

    def situacao():
        (d,) = [x for x in listar_dossies(conn) if x["conversa_id"] == conv]
        return d["desatualizado"], listar_fatos(conn)["total"]

    assert situacao() == (False, 1)
    fa.definir(conn, 2, False, usuario="ana")
    assert situacao() == (True, 0)  # o material mudou; o fato do item da fonte fora some
    assert [i.audio_id for i in material(conn, conv).itens] == [a1]
    fa.definir(conn, 2, True, usuario="ana")
    assert situacao() == (False, 1)


def test_nomes_so_das_fontes_ativas(dois_aparelhos):
    conn, _r = dois_aparelhos
    # "Terceirão" só existe na agenda do aparelho do contato (fonte 2)
    nomes = {r[0] for r in conn.execute("SELECT nome_fonte FROM nomes_fonte")}
    assert "Terceirão" in nomes
    fa.definir(conn, 2, False, usuario="ana")
    assert "Terceirão" not in {r[0] for r in conn.execute("SELECT nome_fonte FROM nomes_fonte")}
    fa.definir(conn, 2, True, usuario="ana")
    assert "Terceirão" in {r[0] for r in conn.execute("SELECT nome_fonte FROM nomes_fonte")}


def test_migracao_para_v21(caso_um):
    from kinsight.db import SCHEMA_VERSION, init_db

    assert SCHEMA_VERSION >= 21
    caso_um.execute("PRAGMA user_version = 20")
    caso_um.commit()
    init_db(caso_um)
    assert caso_um.execute("SELECT fora_em FROM fontes").fetchall()
    assert caso_um.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_cli(dois_aparelhos, caso):
    from typer.testing import CliRunner

    from kinsight.cli import app

    conn, _r = dois_aparelhos
    conn.commit()
    run = CliRunner()
    r = run.invoke(app, ["fontes", "fora", "2", "--caso", caso.slug])
    assert r.exit_code == 0, r.output
    assert "fora do caso" in r.output and fa.fora(conn) == [2]
    r = run.invoke(app, ["fontes", "fora", "1", "--caso", caso.slug])
    assert r.exit_code == 1 and "pelo menos uma" in r.output
    r = run.invoke(app, ["fontes", "voltar", "2", "--caso", caso.slug])
    assert r.exit_code == 0 and fa.fora(conn) == []


def test_leitor_conversa_so_da_fonte_fora(dois_aparelhos):
    """Conversa cujos itens são todos da fonte fora: o leitor abre com o cabeçalho completo (contagens zeradas)."""
    from pydantic import TypeAdapter

    from kinsight.api.respostas.leitor import ConversaLeitorDetalhe
    from kinsight.export import leitor as lt

    conn, _r = dois_aparelhos
    fa.definir(conn, 1, False, usuario="ana")
    so_da_1 = conn.execute(
        "SELECT conversa_id FROM audios GROUP BY conversa_id HAVING min(fonte_id) = 1 AND max(fonte_id) = 1"
    ).fetchone()[0]
    d = lt.conversa(conn, so_da_1)
    TypeAdapter(ConversaLeitorDetalhe).validate_python(d)  # estrito: campo fora do modelo também falha
    assert d["n"] == 0 and d["itens"] == [] and d["ultimo"] is None and d["nome"]


# ─── Nome curto da fonte na interface ──


def _fonte(conn, tipo, rotulo, caminho, parametros=None, aparelho=None):
    import json

    fid = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, parametros, importado_em) VALUES (?,?,?,?,?)",
        (tipo, rotulo, caminho, json.dumps(parametros or {}), "2026-01-01T00:00:00Z"),
    ).lastrowid
    if aparelho:
        conn.execute(
            "INSERT INTO aparelhos(fonte_id, fabricante, modelo, extracao_inicio) VALUES (?,?,?,?)",
            (fid, *aparelho),
        )
    conn.commit()
    return fid


def test_rotulo_curto_poe_primeiro_o_que_distingue(conn):
    from kinsight.fontes_ativas import rotulos

    proto = "OFICIO 123 PROTOCOLO 4567890"
    g1 = _fonte(
        conn, "google_telematico", f"{proto} — Google — conta-a@exemplo.com", "/x/entrega",
        {"email": "conta-a@exemplo.com", "gaia": "111"},
    )  # fmt: skip
    g2 = _fonte(
        conn, "google_telematico", "Google — conta-b@exemplo.com", "/x/entrega", {"email": "conta-b@exemplo.com"}
    )
    ap = _fonte(
        conn, "apple_telematico", "Pedido 9 — Apple 2 — alvo@exemplo.com", "/x/apple",
        {"alvo": "2", "apple_id": "alvo@exemplo.com"},
    )  # fmt: skip
    uf = _fonte(conn, "ufdr", "Celular 2", "/x/extracao.ufdr", aparelho=("Apple", "iPhone 13", None))
    ip = _fonte(conn, "iped_csv", None, "/x/lista.csv")
    r = rotulos(conn)
    # Google: a conta primeiro, o protocolo (igual em todas as contas da entrega) no detalhe
    assert r[g1] == {"curto": "Google · conta-a@exemplo.com", "detalhe": f"{proto} · entrega"}
    assert r[g2] == {"curto": "Google · conta-b@exemplo.com", "detalhe": "entrega"}
    assert r[ap] == {"curto": "Apple · alvo@exemplo.com", "detalhe": "Pedido 9 · apple"}
    # UFDR: o rótulo do analista, com o aparelho ao lado
    assert r[uf] == {"curto": "Celular 2", "detalhe": "Apple iPhone 13 · extracao.ufdr"}
    assert r[ip] == {"curto": "lista.csv", "detalhe": None}


def test_rotulo_curto_desempata_nomes_iguais(conn):
    from kinsight.fontes_ativas import definir, rotulos

    # a mesma conta em duas entregas (IDs do Google diferentes) e duas extrações do mesmo aparelho sem rótulo
    g = "google_telematico"
    a = _fonte(conn, g, "Google — c@exemplo.com (ID 1)", "/x/a", {"email": "c@exemplo.com", "gaia": "1"})
    b = _fonte(conn, g, "Google — C@exemplo.com (ID 2)", "/x/b", {"email": "C@exemplo.com", "gaia": "2"})
    u1 = _fonte(conn, "ufdr", None, "/x/1.ufdr", aparelho=("Samsung", "A10", "2026-03-04T10:00:00"))
    u2 = _fonte(conn, "ufdr", None, "/x/2.ufdr", aparelho=("Samsung", "A10", "2026-05-06T10:00:00"))
    u3 = _fonte(conn, "ufdr", None, "/x/3.ufdr", aparelho=("Samsung", "A10", "2026-05-06T11:00:00"))
    r = rotulos(conn)
    assert r[a]["curto"] == "Google · c@exemplo.com (ID 1)"
    assert r[b]["curto"] == "Google · C@exemplo.com (ID 2)"
    assert r[a]["detalhe"] == "a"  # o rótulo era só a parte automática
    assert r[u1]["curto"] == "Samsung A10 · 04/03/2026"
    assert r[u2]["curto"] == "Samsung A10 · 06/05/2026 · #4"
    assert r[u3]["curto"] == "Samsung A10 · 06/05/2026 · #5"
    # a fonte fora do caso continua contando: o nome das outras não muda quando ela sai
    definir(conn, u1, False)
    assert rotulos(conn) == r


def test_rotulo_curto_na_central_e_na_api(api, conn):
    """O mesmo nome em /api/fontes e nas linhas por fonte da Central (validados pelo contrato estrito)."""
    g = _fonte(conn, "google_telematico", "Google — conta-a@exemplo.com", "/x/e", {"email": "conta-a@exemplo.com"})
    u = _fonte(conn, "ufdr", "Celular 2", "/x/c.ufdr")
    fontes = {f["id"]: f for f in api.get("/api/fontes").json()}
    assert fontes[g]["rotulo_curto"] == "Google · conta-a@exemplo.com"
    assert (fontes[u]["rotulo_curto"], fontes[u]["rotulo_detalhe"]) == ("Celular 2", "c.ufdr")
    s = api.get("/api/processamento").json()
    assert {f["fonte_id"]: f["rotulo_curto"] for f in s["por_fonte"]} == {
        i: f["rotulo_curto"] for i, f in fontes.items() if not f["fora_em"]
    }
