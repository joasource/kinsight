"""Retorno do Google (etapa 2): relatório (DOCX e aba Acessos) e Integridade."""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document
from openpyxl import load_workbook

from kinsight import tarefas
from kinsight.casos import ler_config
from kinsight.export.relatorio import coleta
from kinsight.ingest.google import interpretar, inventario
from kinsight.stats.painel.integridade import custodia
from tests.google_sintetico import (
    EMAIL,
    PROTOCOLO,
    gerar_dados,
    internos_atividade,
    internos_backup,
    internos_dados,
    internos_drive,
    internos_fotos,
    internos_gmail,
)


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


def rodar(cfg, inst, caso, conn, op, **params):
    t = tarefas.criar(inst, caso, conn, op, params, usuario="teste", origem="cli")
    t = tarefas.executar(cfg, t["id"])
    assert t["estado"] in ("concluida", "parcial"), t
    return t["resultado"]


def test_relatorio_e_integridade(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g")
    rodar(cfg, inst, caso, conn, "importar_google", pasta=str(tmp_path / "g"))
    config = ler_config(conn, caso.nome)

    item = conn.execute("SELECT id FROM audios ORDER BY id").fetchone()[0]
    conn.execute("INSERT INTO marcadores(nome, cor) VALUES ('agenda', '#ff0000')")
    conn.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (?, 'agenda')", (item,))
    conn.commit()
    r = rodar(cfg, inst, caso, conn, "relatorio", marcadores=["agenda"])
    pasta = Path(r["pasta"])
    texto = "\n".join(
        c.text for t in Document(str(pasta / "relatorio.docx")).tables for linha in t.rows for c in linha.cells
    )
    assert EMAIL in texto and "falha de login" in texto and "apagada em 01/06/2025" in texto
    assert "todos os produtos (Agenda, Dados da conta): " in texto  # períodos iguais: uma linha só
    linhas = list(load_workbook(pasta / "relatorio.xlsx")["Acessos"].values)
    assert len(linhas) == 5 and "porta" in linhas[1][-1]

    d = coleta.coletar(conn, config, caso=caso.nome, marcadores=["agenda"])
    ref = dict(d.audios[item]["origem_ref"])
    assert ref["Arquivo no zip"].endswith("events.ics") and len(ref["SHA-256 do zip"]) == 64

    g = custodia(conn, [], admin=False)["google"]
    assert sum(x["acessos"] for x in g) == 4 and all(x["lidos_em"] and not x["recusados"] for x in g)


def test_gmail_no_relatorio_e_na_integridade(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g", internos_dados() | internos_gmail())
    rodar(cfg, inst, caso, conn, "importar_google", pasta=str(tmp_path / "g"), demais="agora")
    item = conn.execute("SELECT id FROM audios WHERE app = 'email' ORDER BY id").fetchone()[0]
    conn.execute("INSERT INTO marcadores(nome, cor) VALUES ('mail', '#ff0000')")
    conn.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (?, 'mail')", (item,))
    conn.commit()
    r = rodar(cfg, inst, caso, conn, "relatorio", marcadores=["mail"])
    doc = Document(str(Path(r["pasta"]) / "relatorio.docx"))
    texto = "\n".join(c.text for t in doc.tables for linha in t.rows for c in linha.cells)
    assert "apagados definitivamente" in texto and "Ações no Gmail com IP" in texto

    g = custodia(conn, [], admin=False)["google"]
    com = [m for x in g for m in x["mboxes"]]
    assert com and all(len(m["sha256"]) == 64 and len(m["sha512"]) == 128 for m in com)
    assert sum(m["emails"] for m in com) == 9 and sum(m["repetidos"] for m in com) == 7
    assert any(x["acoes_email"] for x in g) and any(x["sem_informacao"] for x in g)


def _marcar(conn, nome, sql):
    conn.execute("INSERT INTO marcadores(nome, cor) VALUES (?, '#ff0000')", (nome,))
    ids = [r[0] for r in conn.execute(sql)]
    conn.executemany("INSERT INTO audio_tags(audio_id, tag) VALUES (?, ?)", [(i, nome) for i in ids])
    conn.commit()
    return ids


def test_citacao_dos_produtos_e_arquivos_entregues(cfg, inst, caso, conn, tmp_path):
    membros = internos_dados() | internos_gmail() | internos_drive() | internos_backup() | internos_atividade()
    gerar_dados(tmp_path / "g", membros | internos_fotos())
    rodar(cfg, inst, caso, conn, "importar_google", pasta=str(tmp_path / "g"), demais="agora", fotos="agora",
          backup="agora")  # fmt: skip
    ids = _marcar(conn, "um", "SELECT min(id) FROM audios GROUP BY app ORDER BY 1")
    d = coleta.coletar(conn, ler_config(conn, caso.nome), caso=caso.nome, marcadores=["um"])
    produtos = set()
    for i in ids:
        a = d.audios[i]
        ref = dict(a["origem_ref"])
        produtos.add(ref["Produto do Google"])
        # a conta é a da fonte do próprio item (o cadastro sintético repete o nome nas duas contas)
        sql = "SELECT json_extract(parametros, '$.email') FROM fontes WHERE id = ?"
        email = conn.execute(sql, (a["fonte_id"],)).fetchone()[0]
        assert ref["Conta Google"].endswith(f"<{email}>") or ref["Conta Google"] == email, ref
        assert ref["Zip entregue pelo Google"].startswith(PROTOCOLO) and len(ref["SHA-256 do zip entregue"]) == 64
        assert len(ref["SHA-512 do zip (calculado)"]) == 128
        assert ref["SHA-512 do zip (PDF do Google)"].endswith("— confere")
        assert ref["Arquivo no zip"] != "—" and "›" not in ref["Arquivo no zip"]
        assert "+google" not in (a["conta_nome"] or "")
        if a["app"] == "email":
            assert len(ref["SHA-256 do arquivo de e-mails (mbox)"]) == 64
    assert {"Gmail", "Google Fotos", "Minha Atividade", "Drive", "Agenda"} <= produtos

    # um e-mail com anexo, para a citação do anexo do Gmail
    com_anexo = conn.execute(
        "SELECT a.id FROM audios a JOIN anexos x ON x.audio_id = a.id WHERE a.app = 'email' ORDER BY a.id LIMIT 1"
    ).fetchone()[0]
    conn.execute("INSERT OR IGNORE INTO audio_tags(audio_id, tag) VALUES (?, 'um')", (com_anexo,))
    conn.commit()
    pasta = Path(rodar(cfg, inst, caso, conn, "relatorio", marcadores=["um"])["pasta"])
    textos = []
    for caminho in sorted(pasta.glob("*.docx")):  # principal, anexo de provas e anexo técnico
        doc = Document(str(caminho))
        textos += [p.text for p in doc.paragraphs]
        textos += [c.text for t in doc.tables for linha in t.rows for c in linha.cells]
    tudo = "\n".join(textos)
    assert "1 e-mails" not in tudo and "1 itens" not in tudo.replace("11 itens", "")
    assert "Todos os zips internos têm o SHA-512 calculado igual" in tudo
    assert "No zip do Google:" in tudo and "No UFDR" not in tudo and "+google" not in tudo
    assert "Conta (aparelho)" not in tudo
    # caso só do Google: nada de extração de aparelho, e singular quando é um só
    for fora in ("UFDR", "relatório de extração", "apagados no aparelho", "na base do aparelho", "Genie"):
        assert fora not in tudo, fora
    assert "do material entregue pelo Google" in tudo and "entre os aparelhos" not in tudo
    assert "apagados no aparelho" not in tudo and "Apagados no aparelho" not in tudo
    assert "1 zips" not in tudo and "1 zip entregue," in tudo
    anexo = next(x for x in tudo.split("\n") if x.startswith("No zip do Google:") and "a partir do byte" in x)
    assert anexo.count(".mbox") == 1 and "anexo n.º 1 do e-mail" in anexo, anexo
    wb = load_workbook(pasta / "relatorio.xlsx")
    registros = [linha[1] for linha in wb["Arquivos entregues"].values][1:]
    assert {"PDF de hashes do Google", "zip entregue", "zip interno"} == set(registros)
    itens = list(wb[next(n for n in wb.sheetnames if n.startswith("Itens"))].values)
    assert {"produto_google", "sha512_calculado", "comparacao_pdf", "id_item_no_provedor"} <= set(itens[0])
    assert "id_item_ufdr" not in itens[0]
    assert not any(linha[itens[0].index("path_iped")] for linha in itens[1:])
    na_planilha = " ".join(str(linha[itens[0].index("anexos")] or "") for linha in itens[1:])
    assert "anexo n.º 1 do e-mail" in na_planilha


def test_integridade_dos_zips_do_google(cfg, inst, caso, conn, tmp_path):
    gerar_dados(tmp_path / "g", internos_dados() | internos_gmail() | internos_drive())
    rodar(cfg, inst, caso, conn, "importar_google", pasta=str(tmp_path / "g"), demais="agora")
    z = custodia(conn, [], admin=False)["google"][0]["zips"]
    assert z["total"] == z["presentes"] > 0 and z["iguais_pdf"] == z["internos"] > 0
    assert z["pdf"]["hashes"] and z["conferido_em"] and not (z["pendentes"] or z["sem_hash_pdf"] or z["divergentes"])

    # a fonte com mais zips internos (as outras contas têm um só)
    fonte = conn.execute(
        "SELECT fonte_id FROM fonte_arquivos WHERE contentor_pai_id IS NOT NULL AND categoria <> 'mbox' "
        "GROUP BY fonte_id ORDER BY count(*) DESC, fonte_id LIMIT 1"
    ).fetchone()[0]

    def zips():
        return next(g["zips"] for g in custodia(conn, [], admin=False)["google"] if g["fonte_id"] == fonte)

    externo = Path(
        conn.execute(
            "SELECT zip_caminho FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NULL", (fonte,)
        ).fetchone()[0]
    )
    with externo.open("ab") as f:
        f.write(b"x")
    interno = (
        "SELECT id FROM fonte_arquivos WHERE fonte_id = ? AND contentor_pai_id IS NOT NULL "
        "AND categoria <> 'mbox' ORDER BY id LIMIT 3"
    )
    a, b, c = [r[0] for r in conn.execute(interno, (fonte,))]
    conn.execute("UPDATE fonte_arquivos SET sha512_google = 'f' WHERE id = ?", (a,))
    conn.execute("UPDATE fonte_arquivos SET sha512_google = NULL WHERE id = ?", (b,))
    conn.execute("UPDATE fonte_arquivos SET sha512 = NULL WHERE id = ?", (c,))
    conn.commit()
    z = zips()
    assert z["tamanho_alterado"] == 1 and z["problemas"][0].endswith("(tamanho diferente)")
    assert (z["divergentes"], z["sem_hash_pdf"], z["pendentes"]) == (1, 1, 1)
    externo.unlink()
    assert zips()["ausentes"] == 1
