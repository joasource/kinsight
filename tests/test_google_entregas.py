"""Retorno do Google: segunda entrega da mesma conta (fonte própria, o que se repete conta uma vez)."""

from __future__ import annotations

from pathlib import Path

import pytest

from kinsight.ingest.google import interpretar, inventario
from tests.google_sintetico import (
    EMAIL,
    GAIA,
    OUTRO,
    email_bytes,
    emails_gmail,
    internos_dados,
    internos_gmail,
    mbox_bytes,
    texto_pdf,
    zip_bytes,
)
from tests.test_google_dados import contar, importar, parametros

PRIMEIRA, SEGUNDA = "108000000-20260101", "109000000-20260301"
CAIXA = f"{EMAIL}.{GAIA}.Mail.Messages_001.zip"


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


def gravar(pasta: Path, protocolo: str, membros: dict[str, bytes], *, pdf: bool = True) -> Path:
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / f"{protocolo}-1.zip").write_bytes(zip_bytes(membros))
    if pdf:
        (pasta / f"Valores de Hash {protocolo[:9]}.pdf").write_text(texto_pdf(membros), encoding="utf-8")
    return pasta


def primeira() -> dict[str, bytes]:
    return internos_dados() | internos_gmail()


def segunda() -> dict[str, bytes]:
    """1001 foi para a Lixeira (mesmo conteúdo), o rascunho 1003 mudou, 1005 sumiu e chegou o 1008."""
    emails = dict(emails_gmail())
    emails[1001] = emails[1001].replace(b"X-Gmail-Labels: Inbox", b"X-Gmail-Labels: Trash")
    emails[1003] = email_bytes(1003, "Drafts", de=EMAIL, assunto="Rascunho", corpo="Texto reescrito.")
    del emails[1005]
    emails[1008] = email_bytes(1008, "Inbox", assunto="Só na segunda")
    mbox = "Mail/All mail Including Spam and Trash.mbox"
    return internos_dados() | {CAIXA: zip_bytes({mbox: mbox_bytes(sorted(emails.items()))})}


def fontes(conn, email=EMAIL):
    return conn.execute(
        "SELECT * FROM fontes WHERE json_extract(parametros, '$.email') = ? ORDER BY id", (email,)
    ).fetchall()


def emails(conn, fonte_id) -> dict[int, tuple]:
    """server_id → (é a principal?, apagado) dos e-mails da fonte."""
    return {
        int(r[0]): (r[1] is None, bool(r[2]))
        for r in conn.execute(
            "SELECT json_extract(detalhes, '$.gmail.server_id'), duplicata_de, deleted FROM audios "
            "WHERE fonte_id = ? AND app = 'email' ORDER BY id",
            (fonte_id,),
        )
    }


def estado_da_fonte(conn, fonte_id):
    return (
        [tuple(r) for r in conn.execute("SELECT * FROM audios WHERE fonte_id = ? ORDER BY id", (fonte_id,))],
        [tuple(r) for r in conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ? ORDER BY id", (fonte_id,))],
    )


@pytest.fixture
def duas(cfg, inst, caso, conn, tmp_path):
    importar(cfg, inst, caso, conn, gravar(tmp_path / "e1", PRIMEIRA, primeira()))
    antes = estado_da_fonte(conn, fontes(conn)[0]["id"])
    importar(cfg, inst, caso, conn, gravar(tmp_path / "e2", SEGUNDA, segunda()))
    return antes


def test_segunda_entrega_vira_outra_fonte_sem_mexer_na_primeira(conn, duas):
    f1, f2 = fontes(conn)
    assert parametros(conn, f2["id"])["entrega"] == {"n": 2, "data": "2026-03-01"}
    assert f2["rotulo"].endswith("(2ª entrega, 01/03/2026)") and "entrega" not in parametros(conn, f1["id"])
    assert estado_da_fonte(conn, f1["id"]) == duas


def test_o_igual_conta_uma_vez_e_o_que_mudou_fica(conn, duas):
    f1, f2 = fontes(conn)
    e = emails(conn, f2["id"])
    assert e[1001] == (False, True)  # mesmo conteúdo, agora na Lixeira: não conta de novo
    assert e[1003] == (True, False)  # rascunho reescrito: item próprio
    assert e[1008] == (True, False) and e[1002][0] is False and 1005 not in e
    assert emails(conn, f1["id"])[1005] == (True, False)  # o que só a 1ª tem continua contando
    repetidos = "SELECT count(*) FROM audios WHERE fonte_id = ? AND duplicata_criterio = 'entrega_google'"
    assert contar(conn, repetidos, f2["id"]) > 0
    so_na_segunda = "SELECT nome FROM audios WHERE fonte_id = ? AND duplicata_de IS NULL ORDER BY nome"
    assert [r[0] for r in conn.execute(so_na_segunda, (f2["id"],))] == ["Rascunho", "Só na segunda"]


def test_importar_de_novo_nao_cria_terceira(cfg, inst, caso, conn, duas, tmp_path):
    for pasta in ("e1", "e2"):
        importar(cfg, inst, caso, conn, tmp_path / pasta)
    assert len(fontes(conn)) == 2
    assert estado_da_fonte(conn, fontes(conn)[0]["id"])[0] == duas[0]


def test_copia_com_outro_nome_de_zip_fica_na_mesma_fonte(cfg, inst, caso, conn, tmp_path):
    mesmos = primeira()  # uma vez só: as fronteiras MIME mudam a cada geração
    importar(cfg, inst, caso, conn, gravar(tmp_path / "e1", PRIMEIRA, mesmos))
    n = contar(conn, "SELECT count(*) FROM audios")
    importar(cfg, inst, caso, conn, gravar(tmp_path / "copia", SEGUNDA, mesmos))
    assert len(fontes(conn)) == 1 and len(fontes(conn, OUTRO)) == 1
    assert contar(conn, "SELECT count(*) FROM audios") == n


def test_duas_entregas_na_mesma_pasta_mae(cfg, inst, caso, conn, tmp_path):
    gravar(tmp_path / "tudo" / "a", PRIMEIRA, primeira())
    gravar(tmp_path / "tudo" / "b", SEGUNDA, segunda())
    importar(cfg, inst, caso, conn, tmp_path / "tudo")
    importar(cfg, inst, caso, conn, tmp_path / "tudo")
    f1, f2 = fontes(conn)
    assert emails(conn, f2["id"])[1003] == (True, False) and emails(conn, f2["id"])[1001] == (False, True)
    assert 1008 not in emails(conn, f1["id"])


def test_hash_adiado_nao_recebe_o_do_zip_de_outra_entrega(cfg, inst, caso, conn, tmp_path):
    importar(cfg, inst, caso, conn, gravar(tmp_path / "e1", PRIMEIRA, primeira(), pdf=False), demais="depois")
    importar(cfg, inst, caso, conn, gravar(tmp_path / "e2", SEGUNDA, segunda(), pdf=False))
    f1, f2 = fontes(conn)
    linha = "SELECT sha512 FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?"
    assert contar(conn, linha, f1["id"], CAIXA) is None and contar(conn, linha, f2["id"], CAIXA)


def test_contas_brutas_das_duas_entregas_sao_dois_zips(conn, duas, tmp_path):
    from kinsight.export import contas_brutas

    contas = contas_brutas.das_fontes(conn, [f["id"] for f in fontes(conn)])
    nomes = [contas_brutas.nome_do_zip(c) for c in contas]
    assert len(set(nomes)) == 2 and any("entrega2" in n for n in nomes)


def test_a_conta_nao_coincide_com_ela_mesma(conn, duas):
    from zoneinfo import ZoneInfo

    from kinsight.cruzamento import cruzamento
    from kinsight.fontes_ativas import rotulos
    from kinsight.ingest.google import acessos, cruzar

    f1, f2 = fontes(conn)
    tz = ZoneInfo("America/Sao_Paulo")
    so_a_primeira = acessos.listar(conn, tz, fonte=f1["id"])[0]
    outras = contar(conn, "SELECT count(*) FROM acessos_conta WHERE fonte_id NOT IN (?, ?)", f1["id"], f2["id"])
    assert so_a_primeira and acessos.listar(conn, tz)[0] == so_a_primeira + outras  # os mesmos logins uma vez
    assert acessos.listar(conn, tz, fonte=f2["id"])[0] > 0  # com a fonte escolhida, mostra tudo o que ela tem
    for x in cruzar.ips_comuns(conn):
        assert {f["fonte_id"] for f in x["fontes"]} != {f1["id"], f2["id"]}
    for x in cruzar.dados_google(conn)["recuperacao"]:
        assert {c["fonte_id"] for c in x["contas"]} != {f1["id"], f2["id"]}
    for a in cruzamento(conn)["arquivos"]:
        assert {i["fonte_id"] for i in a["itens"]} != {f1["id"], f2["id"]}
    nomes = rotulos(conn)
    assert nomes[f1["id"]]["curto"] == f"Google · {EMAIL}"
    assert nomes[f2["id"]]["curto"] == f"Google · {EMAIL} · 2ª entrega"


def test_comparacao_diz_o_que_mudou(api, conn, duas):
    f1, f2 = fontes(conn)
    r = api.get(f"/api/fontes/{f2['id']}/entregas", params={"limite": 200}).json()
    assert r["anterior"] == f1["id"]
    por_categoria = {(x["categoria"], x["titulo"]): x for x in r["linhas"] if x["grupo"] == "E-mails"}
    lixeira = por_categoria["estado", "Nas duas"]
    assert (lixeira["estado_antes"], lixeira["estado_depois"]) == ("Normal", "Lixeira")
    assert ("conteudo", "Rascunho") in por_categoria and ("so_nova", "Só na segunda") in por_categoria
    assert ("so_antiga", "Prêmio") in por_categoria
    assert api.get(f"/api/fontes/{f1['id']}/entregas").status_code == 404
    so = api.get(f"/api/fontes/{f2['id']}/entregas", params={"categoria": "so_nova"}).json()
    assert so["total"] == len(so["linhas"]) > 0 and {x["categoria"] for x in so["linhas"]} == {"so_nova"}
