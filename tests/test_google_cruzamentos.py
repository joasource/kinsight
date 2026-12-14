"""Dados cadastrais do Google, etapa 4a: a recuperação das contas e os IMEIs consultados cruzados com o resto do caso
(identificadores citados, aba Conta, Cruzamento de fontes, Retornos do Google) e os últimos acessos do cadastro no
"No mesmo momento". Dados sintéticos: o telefone de recuperação da conta é o do titular do UFDR sintético e o IMEI A
consultado é o do aparelho extraído."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from kinsight import identificadores, tarefas
from kinsight.cruzamento import cruzamento
from kinsight.db import now_iso
from kinsight.export.portatil.identificadores import _fica
from kinsight.ingest.google import acessos, cruzar, inventario
from kinsight.ingest.google.hashes_pdf import interpretar_carta
from kinsight.ingest.sobreposicao import chave_telefone
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr
from tests.google_sintetico import CAD_EMAIL, CAD_REDUZIDA, IMEI_A, IMEI_B, OFICIOS, gerar_oficios
from tests.ufdr_sintetico import TITULAR, gerar_ufdr

UFDR = "Celular do titular"
GOOGLE = (
    "INSERT INTO fontes(tipo, rotulo, caminho, parametros, importado_em) VALUES ('google_telematico', 'g', '/x', ?, ?)"
)
TEL = chave_telefone(TITULAR)


@pytest.fixture(autouse=True)
def carta_de_texto(monkeypatch):
    """A carta sintética é o próprio texto do ``pdftotext -raw``: o pdftotext fica de fora."""
    monkeypatch.setattr(inventario, "ler_carta", lambda c: interpretar_carta(Path(c).read_text(encoding="utf-8")))


def _pasta(chave: str) -> str:
    return OFICIOS[chave][0]


def rodar(cfg, inst, caso, conn, **params):
    t = tarefas.criar(inst, caso, conn, "importar_google", params, usuario="teste", origem="cli")
    t = tarefas.executar(cfg, t["id"])
    assert t["estado"] in ("concluida", "parcial"), t
    return t["resultado"]


def _ufdr(conn, tmp_path, imei: str = IMEI_A) -> int:
    ufdr = gerar_ufdr(tmp_path / "ufdr", imei=imei)
    fid = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', ?, ?, ?)", (UFDR, str(ufdr), now_iso())
    ).lastrowid
    ingerir_ufdr(
        conn, ufdr, fonte_id=fid, pasta_midia=tmp_path / "midia", timezone="America/Sao_Paulo", gap_sessao_min=60
    )
    return fid


def _fonte_google(conn, email: str) -> int:
    return conn.execute(
        "SELECT id FROM fontes WHERE tipo = 'google_telematico' AND json_extract(parametros, '$.email') = ?", (email,)
    ).fetchone()[0]


def _citar(conn, fonte_id: int, tipo: str, valor: str, valor_norm: str) -> int:
    aid = conn.execute("SELECT min(id) FROM audios WHERE fonte_id = ? AND tipo != 'sistema'", (fonte_id,)).fetchone()[0]
    conn.execute(
        "INSERT INTO identificadores (audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
        "VALUES (?, ?, ?, ?, 'texto', 0, 5)",
        (aid, tipo, valor, valor_norm),
    )
    conn.commit()
    return aid


@pytest.fixture
def cruzado(cfg, inst, caso, conn, tmp_path):
    """UFDR do titular (IMEI A) + os três ofícios, com a conta reduzida recuperada pelo telefone e pelo e-mail da
    outra."""
    ufdr = _ufdr(conn, tmp_path)
    gerar_oficios(tmp_path / "oficios", recuperacao_cruzada=True)
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "oficios"))
    return {"ufdr": ufdr, "fulano": _fonte_google(conn, CAD_EMAIL), "ciclano": _fonte_google(conn, CAD_REDUZIDA)}


# ─── valores das contas ──────────────────────────────────────────────────────


def test_valores_das_contas_normalizados_e_sem_repetir(conn):
    par = {
        "email": "Conta@Exemplo.com",
        "conta": {
            "email_recuperacao": "REC@exemplo.net",
            "sms_recuperacao": "+55 27 90000-0001 [BR]",
            "telefones": [{"numero": "+5527900000001"}],  # o mesmo do de recuperação: fica o de recuperação
            "emails_alternativos": ["alt@exemplo.org", "sem-arroba"],
        },
    }
    fid = conn.execute(
        GOOGLE,
        (json.dumps(par), now_iso()),
    ).lastrowid
    vs = cruzar.valores_contas(conn)
    assert [(v.tipo, v.chave, v.papel) for v in vs] == [
        ("email", "alt@exemplo.org", "email_alternativo"),
        ("email", "conta@exemplo.com", "email_conta"),
        ("email", "rec@exemplo.net", "email_recuperacao"),
        ("telefone", TEL, "sms_recuperacao"),
    ]
    assert (
        vs[3].valor == "+55 27 90000-0001"
        and vs[3].rotulo == "telefone de recuperação da conta Google Conta@Exemplo.com"
    )
    conn.execute("UPDATE fontes SET fora_em = ? WHERE id = ?", (now_iso(), fid))
    assert cruzar.valores_contas(conn) == []


# ─── A. identificadores citados ──────────────────────────────────────────────


def test_ligacoes_da_recuperacao_da_conta_e_do_imei(cruzado, conn):
    lig = identificadores.ligacoes(
        conn, [("telefone", TEL), ("email", CAD_EMAIL), ("imei", IMEI_A), ("imei", IMEI_A[:14])]
    )
    tel = [(d["tipo"], d["rotulo"], d["fonte_id"]) for d in lig[("telefone", TEL)]]
    assert ("conta", f"conta do aparelho em {UFDR}", cruzado["ufdr"]) in tel
    assert [x for x in tel if x[0] == "google"] == [
        ("google", f"telefone de recuperação da conta Google {CAD_REDUZIDA}", cruzado["ciclano"]),
        ("google", f"telefone de recuperação da conta Google {CAD_EMAIL}", cruzado["fulano"]),
    ]
    assert [d["rotulo"] for d in lig[("email", CAD_EMAIL)]] == [
        f"e-mail de recuperação da conta Google {CAD_REDUZIDA}",
        f"é a conta Google {CAD_EMAIL}",
    ]
    # o IMEI citado com 15 dígitos e com 14 chega às mesmas ligações
    for vn in (IMEI_A, IMEI_A[:14]):
        assert [(d["tipo"], d["rotulo"]) for d in lig[("imei", vn)]] == [
            ("aparelho", f"aparelho extraído em {UFDR} (Modelo Sintético)"),
            (
                "google",
                f"IMEI consultado no ofício {_pasta('imei')} (sem registros), aparelho da conta Google {CAD_EMAIL}",
            ),
            (
                "google",
                f"IMEI consultado no ofício {_pasta('repetido')} (sem registros), aparelho da conta Google {CAD_EMAIL}",
            ),
        ]
    # o IMEI do dual SIM não é de aparelho do caso nem chega a conta: só o ofício
    assert [d["rotulo"] for d in identificadores.ligacoes(conn, [("imei", IMEI_B)])[("imei", IMEI_B)]] == [
        f"IMEI consultado no ofício {_pasta('imei')} (sem registros)"
    ]


def test_lista_dos_identificadores_com_so_a_ligacao_google(cruzado, conn):
    _citar(conn, cruzado["ufdr"], "email", "beltrano@exemplo.net", "beltrano@exemplo.net")
    lista = identificadores.listar(conn, ligados=True, servico=True)
    [i] = [x for x in lista["identificadores"] if x["valor_norm"] == "beltrano@exemplo.net"]
    assert [(d["tipo"], d["fonte_id"]) for d in i["ligacoes"]] == [("google", cruzado["fulano"])]


def test_portatil_nao_leva_as_ligacoes_do_google():
    base = {"conversa_id": None, "entidade_id": None, "fonte_id": 1, "rotulo": "x"}
    assert not _fica(base | {"tipo": "google"}, set(), set(), True)
    assert _fica(base | {"tipo": "aparelho"}, set(), set(), True)


# ─── B. "o que bate no caso" na aba Conta ────────────────────────────────────


def test_aba_conta_mostra_o_que_bate_sem_a_propria_conta(cruzado, conn):
    _citar(conn, cruzado["ufdr"], "email", CAD_EMAIL, CAD_EMAIL)
    todas = identificadores.contas_google(conn)
    assert set(todas) == {cruzado["fulano"], cruzado["ciclano"]}
    r = todas[cruzado["fulano"]]
    por = {(x["tipo"], x["papel"]): x for x in r}
    # o e-mail de recuperação (beltrano@) não aparece em nada do caso: fica de fora
    assert set(por) == {("email", "email_conta"), ("telefone", "sms_recuperacao")}
    conta = por[("email", "email_conta")]
    assert conta["itens"] == 1 and [d["rotulo"] for d in conta["ligacoes"]] == [
        f"e-mail de recuperação da conta Google {CAD_REDUZIDA}"
    ]
    tel = por[("telefone", "sms_recuperacao")]
    assert tel["valor"] == "+5527900000001" and tel["valor_norm"] == TEL and tel["itens"] == 0
    assert all(not (d["tipo"] == "google" and d["fonte_id"] == cruzado["fulano"]) for d in tel["ligacoes"])
    assert {d["tipo"] for d in tel["ligacoes"]} >= {"conta", "google"}
    # a outra conta: o telefone e o e-mail de recuperação batem com a primeira
    outra = {(x["tipo"], x["papel"]) for x in todas[cruzado["ciclano"]]}
    assert outra == {("email", "email_recuperacao"), ("telefone", "sms_recuperacao")}


def test_api_no_caso_da_conta(api, cruzado, conn):
    r = api.get("/api/google/no-caso")
    assert r.status_code == 200, r.text
    contas = {c["fonte_id"]: c["itens"] for c in r.json()["contas"]}
    assert list(contas) == sorted([cruzado["fulano"], cruzado["ciclano"]])
    assert {x["papel"] for x in contas[cruzado["fulano"]]} == {"email_conta", "sms_recuperacao"}


# ─── C. Cruzamento de fontes e Retornos do Google ────────────────────────────


def test_cruzamento_avisa_imei_do_ufdr_e_recuperacao_entre_contas(cruzado, conn):
    d = cruzamento(conn)["dados_google"]
    [i] = d["imeis_ufdr"]
    assert i["imei"] == IMEI_A and [u["fonte_id"] for u in i["ufdr"]] == [cruzado["ufdr"]]
    assert [(c["oficio"], c["email"]) for c in i["consultas"]] == [
        (_pasta("imei"), CAD_EMAIL),
        (_pasta("repetido"), CAD_EMAIL),
    ]
    rec = {(x["tipo"], x["e_conta"]): x for x in d["recuperacao"]}
    assert set(rec) == {("email", True), ("telefone", False)}
    assert {c["conta"] for c in rec[("telefone", False)]["contas"]} == {CAD_EMAIL, CAD_REDUZIDA}
    assert {(c["conta"], c["papel"]) for c in rec[("email", True)]["contas"]} == {
        (CAD_EMAIL, "email_conta"),
        (CAD_REDUZIDA, "email_recuperacao"),
    }
    assert cruzamento(conn)["dados_google"] == d  # determinístico


def test_cruzamento_com_oficio_so_de_imei(cfg, inst, caso, conn, tmp_path):
    """O ofício só de IMEI não cria fonte; o IMEI dele que é do aparelho extraído ainda é aviso."""
    _ufdr(conn, tmp_path)
    gerar_oficios(tmp_path / "oficios")
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "oficios" / _pasta("imei")), contas=[])
    d = cruzamento(conn)["dados_google"]
    assert [i["imei"] for i in d["imeis_ufdr"]] == [IMEI_A] and d["recuperacao"] == []
    assert d["imeis_ufdr"][0]["consultas"][0]["email"] is None


def test_cruzamento_sem_nada_em_comum_nao_traz_o_quadro(cfg, inst, caso, conn, tmp_path):
    _ufdr(conn, tmp_path, imei="350000000000001")
    gerar_oficios(tmp_path / "oficios")
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "oficios"))
    assert "dados_google" not in cruzamento(conn)


def test_api_cruzamento_e_retornos(api, cruzado, conn):
    c = api.get("/api/cruzamento")
    assert c.status_code == 200, c.text
    assert c.json()["dados_google"]["imeis_ufdr"][0]["imei"] == IMEI_A
    d = api.get("/api/google/retornos").json()
    a = [x for x in d["consultas"] if x["valor"] == IMEI_A]
    assert a and all(
        x["ufdr"] == [{"fonte_id": cruzado["ufdr"], "rotulo": UFDR, "modelo": "Modelo Sintético"}] for x in a
    )
    assert all(x["ufdr"] == [] for x in d["consultas"] if x["valor"] != IMEI_A)
    assert f"O IMEI {IMEI_A} é do aparelho extraído em {UFDR}." in d["indicios"]


def test_previa_e_pagina_dao_o_mesmo_indicio_do_ufdr(api, cfg, inst, caso, conn, tmp_path):
    _ufdr(conn, tmp_path)
    gerar_oficios(tmp_path / "oficios")
    p = api.post(
        "/api/operacoes/previa",
        json={"operacao": "importar_google", "parametros": {"pasta": str(tmp_path / "oficios")}},
    ).json()
    assert f"O IMEI {IMEI_A} é do aparelho extraído em {UFDR}." in p["indicios"]
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path / "oficios"))
    assert api.get("/api/google/retornos").json()["indicios"] == p["indicios"]


# ─── E. últimos acessos no tempo ─────────────────────────────────────────────


def _epoch(iso: str) -> int:
    return int(datetime.fromisoformat(iso).replace(tzinfo=UTC).timestamp())


def test_ultimos_logins_no_mesmo_momento(api, cruzado, conn):
    r = api.get("/api/momento", params={"ts": _epoch("2025-08-06T09:10:00"), "antes": 30, "depois": 30})
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["logins_google"] == [
        {
            "fonte_id": cruzado["fulano"],
            "conta": CAD_EMAIL,
            "ts_utc": "2025-08-06T09:00:00Z",
            "ts_local": "2025-08-06 06:00:00",
        }
    ]
    assert m["acessos"] == [] and m["total_acessos"] == 0  # não viram acesso com IP


def test_ultimos_logins_gravados_como_texto(api, conn):
    """Conta importada antes de o campo virar lista: a página Fontes quebrava ao percorrer o texto."""
    conn.execute(
        GOOGLE,
        (
            json.dumps(
                {"email": "a@exemplo.com", "conta": {"ultimos_logins": "2025-01-02 00:00:00 Z, 2025-01-01 00:00:00 Z"}}
            ),
            now_iso(),
        ),
    )
    conn.commit()
    datas = ["2025-01-02T00:00:00Z", "2025-01-01T00:00:00Z"]
    fontes = [f for f in api.get("/api/fontes").json() if f["tipo"] == "google_telematico"]
    assert [f["parametros"]["conta"]["ultimos_logins"] for f in fontes] == [datas]
    from zoneinfo import ZoneInfo

    assert [x["ts_utc"] for x in acessos.ultimos_logins(conn, ZoneInfo("UTC"))] == datas[::-1]


def test_ultimos_logins_ignora_o_que_nao_e_data_e_ordena(conn):
    from zoneinfo import ZoneInfo

    for email, logins in (
        ("b@exemplo.com", ["2025-01-02T00:00:00Z", "sem data"]),
        ("a@exemplo.com", ["2025-01-01T00:00:00Z"]),
    ):
        conn.execute(
            GOOGLE,
            (json.dumps({"email": email, "conta": {"ultimos_logins": logins}}), now_iso()),
        )
    tz = ZoneInfo("UTC")
    assert [x["conta"] for x in acessos.ultimos_logins(conn, tz)] == ["a@exemplo.com", "b@exemplo.com"]
    assert (
        acessos.ultimos_logins(conn, tz, de_epoch=_epoch("2025-01-01T12:00:00"))[0]["ts_utc"] == "2025-01-02T00:00:00Z"
    )
