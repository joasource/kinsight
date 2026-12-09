"""Leitor de e-mails, etapa 5: e-mails do UFDR (Cellebrite) com dados sintéticos."""

from __future__ import annotations

import hashlib
import json
import zlib

import pytest

from kinsight import emails, tarefas
from kinsight.casos import abrir_caso, ler_config
from kinsight.db import now_iso
from kinsight.emails import consulta, originais, original
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr
from tests.ufdr_sintetico import CAIXA, HTML_EMAIL, OUTRA_CAIXA, gerar_ufdr_emails


def _importar(conn, ufdr, pasta):
    fid = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (str(ufdr), now_iso())
    ).lastrowid
    res, _ = ingerir_ufdr(conn, ufdr, fonte_id=fid, pasta_midia=pasta, timezone="America/Sao_Paulo", gap_sessao_min=60)
    conn.commit()
    return fid, res


@pytest.fixture
def importado(conn, tmp_path):
    ufdr = gerar_ufdr_emails(tmp_path / "u")
    fid, res = _importar(conn, ufdr, tmp_path / "midia")
    return conn, fid, res, ufdr, tmp_path


def _por_assunto(conn, assunto):
    return conn.execute(
        "SELECT a.id, a.*, e.pasta, e.categoria, e.rotulos, e.lido, e.so_cabecalho, e.tem_anexo, e.fio "
        "FROM audios a JOIN emails e ON e.item_id = a.id WHERE a.nome = ?",
        (assunto,),
    ).fetchone()


def test_importa_emails_e_ignora_recentes(importado):
    conn, _fid, res, *_ = importado
    assert res.emails == 5 and res.emails_sem_corpo == 2 and res.vazias == 1
    assert conn.execute("SELECT count(*) FROM audios WHERE origem = 'ufdr' AND app = 'email'").fetchone()[0] == 5
    assert conn.execute("SELECT count(*) FROM emails").fetchone()[0] == 5
    # conta própria do celular, nunca a do provedor
    contas = {r[0] for r in conn.execute("SELECT numero FROM contas WHERE app = 'email'")}
    assert contas == {f"email:{CAIXA}", f"email:{OUTRA_CAIXA}"}


def test_pasta_categoria_lido_e_selos(importado):
    conn, *_ = importado
    a = _por_assunto(conn, "Proposta comercial")
    assert (a["pasta"], a["categoria"], a["lido"], a["so_cabecalho"], a["tem_anexo"]) == (
        "entrada", "Atualizações", 0, 0, 1,
    )  # fmt: skip
    assert json.loads(a["rotulos"]) == ["Important"]
    assert a["sha256"] is None and a["msg_uid"] is None
    enviado = _por_assunto(conn, "Re: Proposta comercial")
    assert (enviado["pasta"], enviado["de_titular"], enviado["lido"]) == ("enviados", 1, None)
    # sem pasta na origem: nunca vira "Entrada"; sem corpo, o trecho é o texto e o aviso fica em detalhes
    s = _por_assunto(conn, "Comunicado interno")
    assert (s["pasta"], s["so_cabecalho"]) == ("sem_pasta", 1)
    assert "KEYTRECHO" in s["texto"] and json.loads(s["detalhes"])["so_trecho"] is True
    rascunho = _por_assunto(conn, "(sem assunto)")
    assert (rascunho["pasta"], rascunho["de_titular"]) == ("rascunhos", 1)
    apagado = _por_assunto(conn, "Oferta")
    assert (apagado["pasta"], apagado["categoria"], apagado["deleted"]) == ("lixeira", "Promoções", 1)


def test_texto_sem_html_e_corpo_guardado_com_sha(importado):
    conn, *_ = importado
    a = _por_assunto(conn, "Proposta comercial")
    assert "KEYMAIL1 valor 1500" in a["texto"] and "<" not in a["texto"] and "alert" not in a["texto"]
    c = conn.execute("SELECT html, sha256 FROM emails_corpo WHERE item_id = ?", (a["id"],)).fetchone()
    bruto = zlib.decompress(c["html"])
    assert bruto.decode() == HTML_EMAIL
    assert c["sha256"] == hashlib.sha256(bruto).hexdigest().upper()
    # busca de texto (FTS) acha pelo corpo
    assert conn.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'KEYMAIL1'").fetchone()[0] == 1


def test_anexo_localizado_so_pelo_file_id(importado):
    conn, *_ = importado
    a = _por_assunto(conn, "Proposta comercial")
    anexos = conn.execute("SELECT nome, arquivo_local, vinculo FROM anexos WHERE audio_id = ? ORDER BY seq", (a["id"],))
    (pdf, logo) = anexos.fetchall()
    assert pdf["nome"] == "proposta.pdf" and pdf["arquivo_local"] and pdf["vinculo"] == "file_id"
    assert logo["arquivo_local"] is None and logo["vinculo"] is None


def test_fio_por_assunto_e_pastas_na_consulta(importado):
    conn, *_ = importado
    a, b = _por_assunto(conn, "Proposta comercial"), _por_assunto(conn, "Re: Proposta comercial")
    # contas do mesmo celular: o fio é por conta; aqui os dois estão na mesma caixa, mesmo assunto normalizado
    assert a["fio"] == b["fio"] and a["fio"].startswith("s")
    chaves = {p["chave"] for p in consulta.caixas(conn)["pastas"]}
    assert {"entrada", "enviados", "sem_pasta", "rascunhos", "lixeira"} <= chaves
    fio = consulta.abrir(conn, a["fio"])
    assert fio["por_assunto"] and all(m["relatorio_cellebrite"] for m in fio["mensagens"])


def test_original_higienizado_confere_sha_e_nao_tem_eml(importado):
    conn, *_ = importado
    a = _por_assunto(conn, "Proposta comercial")
    o = original.abrir(conn, a["id"])
    assert o["tem_html"] and "KEYMAIL1" in o["html"]
    assert "<script" not in o["html"] and "rastreio.exemplo" not in o["html"] and o["imagens_bloqueadas"] == 1
    assert ["Pasta no aplicativo", "Inbox, Updates, Important"] in o["cabecalhos"]
    with pytest.raises(original.SemOriginal):
        original.ler_bytes(conn, a["id"])  # não há .eml
    conn.execute("UPDATE emails_corpo SET sha256 = ? WHERE item_id = ?", ("0" * 64, a["id"]))
    with pytest.raises(original.OriginalDivergente):
        original.abrir(conn, a["id"])
    # só trecho: não há corpo a abrir
    with pytest.raises(original.SemOriginal):
        original.abrir(conn, _por_assunto(conn, "Comunicado interno")["id"])


def test_reimportar_nao_duplica(importado):
    conn, fid, _res, ufdr, tmp_path = importado
    _importar_de_novo = ingerir_ufdr(
        conn, ufdr, fonte_id=fid, pasta_midia=tmp_path / "midia", timezone="America/Sao_Paulo", gap_sessao_min=60
    )
    assert _importar_de_novo[0].emails == 5
    assert conn.execute("SELECT count(*) FROM emails").fetchone()[0] == 5
    assert conn.execute("SELECT count(*) FROM emails_corpo").fetchone()[0] == 3


def test_operacao_importar_emails_ufdr(cfg, inst, caso, tmp_path):
    """Fonte UFDR importada antes do leitor de e-mails: o complemento lê só os e-mails e não mexe no resto."""
    ufdr = gerar_ufdr_emails(tmp_path / "u")
    conn = abrir_caso(caso)
    try:
        fid = conn.execute(
            "INSERT INTO fontes(tipo, caminho, sha256, importado_em) VALUES ('ufdr', ?, ?, ?)",
            (str(ufdr), None, now_iso()),
        ).lastrowid
        conn.commit()
        op = tarefas.operacao("importar_emails_ufdr")
        pv = op.prever(op.Params(fonte_id=fid), conn, ler_config(conn, caso.nome))
        assert pv == {"no_relatorio": 6, "ja_importados": 0}
        t = tarefas.criar(inst, caso, conn, "importar_emails_ufdr", {"fonte_id": fid}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    r = fim["resultado"]
    assert (r["emails"], r["sem_corpo"], r["sem_conteudo"], r["anexos"], r["anexos_localizados"]) == (5, 2, 1, 2, 1)
    conn = abrir_caso(caso)
    try:
        assert conn.execute("SELECT count(*) FROM emails").fetchone()[0] == 5
        assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'emails_ufdr'").fetchone()[0] == 1
        assert emails.consulta.caixas(conn)["total"] == 5
    finally:
        conn.close()


def test_duplicatas_duas_extracoes_do_mesmo_aparelho_sim_provedor_nao(importado):
    from kinsight.ingest.duplicatas import marcar_duplicatas
    from kinsight.ingest.ufdr_ingestao import ingerir_ufdr

    conn, _fid, _res, ufdr, tmp_path = importado
    # o mesmo e-mail visto pelo provedor (Google): outra conta ("google:"), mesmo assunto, mesmo horário
    proposta = _por_assunto(conn, "Proposta comercial")
    conta_g = conn.execute("INSERT INTO contas(numero, app) VALUES (?, 'google')", (f"google:{CAIXA}",)).lastrowid
    conv_g = conn.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, app) VALUES (?, 'mail:x', 'individual', 'email')", (conta_g,)
    ).lastrowid
    fonte_g = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('google_telematico', 'x', ?)", (now_iso(),)
    ).lastrowid
    conn.execute(
        "INSERT INTO audios(fonte_id, conta_id, conversa_id, origem, tipo, app, nome, texto, ts_utc, ts_epoch, "
        "msg_uid) "
        "VALUES (?,?,?,'google','texto','email',?,?,?,?,?)",
        (
            fonte_g,
            conta_g,
            conv_g,
            proposta["nome"],
            proposta["texto"],
            proposta["ts_utc"],
            proposta["ts_epoch"],
            "<abc@x>",
        ),
    )
    # segunda extração do mesmo aparelho
    fonte2 = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (str(ufdr), now_iso())
    ).lastrowid
    ingerir_ufdr(
        conn, ufdr, fonte_id=fonte2, pasta_midia=tmp_path / "m2", timezone="America/Sao_Paulo", gap_sessao_min=60
    )
    conn.commit()
    marcar_duplicatas(conn)
    marcados = {
        (r["fonte_id"], r["nome"])
        for r in conn.execute("SELECT fonte_id, nome FROM audios WHERE app = 'email' AND duplicata_de IS NOT NULL")
    }
    assert (fonte2, "Proposta comercial") in marcados  # UFDR × UFDR do mesmo aparelho: a 2ª extração é cópia
    assert not any(f == fonte_g for f, _ in marcados)  # o provedor é prova à parte
    assert conn.execute("SELECT duplicata_de FROM audios WHERE id = ?", (proposta["id"],)).fetchone()[0] is None


def test_montar_fios_nao_espera_original_do_ufdr(importado):
    """O relatório não traz ``.eml``: nada fica "a ler", senão o aviso de montar fios nunca sumia."""
    conn, *_ = importado
    assert originais.contar(conn)["a_ler"] == 0
    r = originais.completar(conn)
    assert (r["lidos"], r["divergentes"], r["indisponiveis"]) == (0, 0, 0)
    assert consulta.caixas(conn)["sem_cabecalhos"] == 0
    a = _por_assunto(conn, "Proposta comercial")
    assert all(m["cabecalhos_lidos"] for m in consulta.abrir(conn, a["fio"])["mensagens"])
