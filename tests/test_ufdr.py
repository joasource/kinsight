"""Importação de relatório UFDR (dados sintéticos: tests/ufdr_sintetico.py)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.casos import abrir_caso, ler_config
from kinsight.db import SCHEMA_VERSION, now_iso
from kinsight.ingest.ufdr import Arquivo
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr, resumo_ufdr, tipo_anexo
from kinsight.ingest.ufdr_ingestao.tars import copiar_do_zip
from tests.ufdr_sintetico import (
    AUDIO_1,
    CONTATO,
    EX_REMOVIDO,
    EX_SAIU,
    GRUPO,
    MEMBRO_SO_BANCO,
    TITULAR,
    gerar_ufdr,
)


def _importar(conn, ufdr: Path, pasta: Path, fonte_id: int | None = None):
    if fonte_id is None:
        fonte_id = conn.execute(
            "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (str(ufdr), now_iso())
        ).lastrowid
    res, _rel = ingerir_ufdr(
        conn, ufdr, fonte_id=fonte_id, pasta_midia=pasta, timezone="America/Sao_Paulo", gap_sessao_min=60
    )
    return fonte_id, res


def _item(conn, **filtro):
    w = " AND ".join(f"{k} = ?" for k in filtro)
    return conn.execute(f"SELECT * FROM audios WHERE {w}", tuple(filtro.values())).fetchone()


@pytest.fixture
def importado(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "ufdr")
    fid, res = _importar(conn, ufdr, tmp_path / "midia")
    return conn, fid, res, ufdr, tmp_path


def test_contas_conversas_e_decodificadores(importado):
    conn, _fid, res, _u, _t = importado
    contas = {r["numero"]: r for r in conn.execute("SELECT * FROM contas")}
    # WhatsApp pelo número (junta com fontes IPED); os demais aplicativos com prefixo.
    assert contas[TITULAR]["app"] == "whatsapp" and contas[TITULAR]["nome"] == "Titular"
    assert "messenger:100000000000001" in contas
    assert not [n for n in contas if n.startswith("whatsapp:")]  # chat sem titular → titular do aplicativo
    conv = {r["jid"]: r for r in conn.execute("SELECT * FROM conversas")}
    assert conv[f"{CONTATO}@s.whatsapp.net"]["tipo"] == "individual"
    assert conv[GRUPO]["tipo"] == "grupo" and conv[GRUPO]["nome"] == "Grupo da obra"
    assert "Titular não indicado" in conv["5527933333333@s.whatsapp.net"]["notas"]
    assert "pk-1" not in conv  # agrupamento do Genie só com repetição: não vira conversa
    membros = conn.execute("SELECT * FROM conversa_membros WHERE conversa_id = ?", (conv[GRUPO]["id"],)).fetchall()
    assert {m["telefone"] for m in membros if m["origem"] is None} == {TITULAR, CONTATO, "5527922222222"}
    assert any(m["admin"] for m in membros)
    # Genie do WhatsApp ignorado (há o nativo); Messenger só pelo Genie, sem a repetição.
    assert res.genie_ignoradas == {"whatsapp": 2} and res.genie_repetidas == 1
    assert _item(conn, texto="texto só no genie") is None
    assert conn.execute("SELECT count(*) FROM audios WHERE app = 'messenger'").fetchone()[0] == 2
    assert _item(conn, texto="Oi, tudo bem?")["decodificador"] == "genie"


def test_mensagens_tipos_e_campos(importado):
    conn, _fid, res, _u, _t = importado
    assert res.por_tipo == {"sistema": 1, "texto": 7, "audio": 3, "imagem": 1, "documento": 1, "ligacao": 2}
    t = _item(conn, msg_uid="KEYTXT1")
    assert t["tipo"] == "texto" and t["de_titular"] == 1 and t["remetente"] == f"{TITULAR}@s.whatsapp.net"
    assert t["ts_utc"] == "2024-03-10T12:01:00Z" and t["ts_local"] == "2024-03-10 09:01:00"
    a = _item(conn, msg_uid="KEYAUDIO1")
    assert a["tipo"] == "audio" and a["de_titular"] == 0 and a["status_transcricao"] == "pendente"
    assert a["resposta_id"] == t["id"]  # resposta resolvida pelo key_id
    assert json.loads(a["detalhes"])["resposta_texto"] == "Vou entregar amanhã"
    assert _item(conn, msg_uid="KEYAUDIO2")["encaminhada"] == 1
    assert _item(conn, msg_uid="KEYDEL")["deleted"] == 1
    sem = _item(conn, msg_uid="KEYSEMARQ")
    assert sem["tipo"] == "audio" and sem["arquivo_local"] is None
    assert sem["encaminhada"] == 1  # só o rótulo "Forwarded" (UFDR mais novo)
    assert sem["resposta_id"] is None and json.loads(sem["detalhes"])["resposta_sem_alvo"] == 1
    assert "resposta_sem_alvo" not in json.loads(a["detalhes"])  # resposta resolvida: sem a marca
    sistema = _item(conn, tipo="sistema")
    assert sistema["de_titular"] is None
    # Procedência: banco, tabela e offset de onde o Cellebrite leu a mensagem.
    assert json.loads(t["detalhes"])["origem"] == [
        {"arquivo": "/data/data/com.whatsapp/databases/msgstore.db", "tabela": "message", "offset": "4096"}
    ]
    # Busca cobre texto das mensagens.
    assert conn.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'galpão'").fetchone()[0] == 1


def test_arquivos_vinculo_e_hash(importado):
    conn, _fid, res, _u, tmp = importado
    a = _item(conn, msg_uid="KEYAUDIO1")
    assert a["nome"] == "PTT-20240310-WA0001.opus" and a["hash_ok"] == 1
    assert Path(a["arquivo_local"]).read_bytes() == AUDIO_1
    assert Path(a["arquivo_local"]).is_relative_to(tmp / "midia")
    vinculos = dict(conn.execute("SELECT vinculo, count(*) FROM anexos GROUP BY vinculo").fetchall())
    assert vinculos == {"msgstore": 2, "file_id": 1, "nome": 1, None: 2}
    assert conn.execute("SELECT tipo FROM anexos WHERE url IS NOT NULL").fetchone()[0] == "link"
    assert res.anexos_localizados == 4 and res.anexos_hash_divergente == 0


def test_hash_divergente(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u", hash_errado=True)
    _fid, res = _importar(conn, ufdr, tmp_path / "m")
    assert res.anexos_hash_divergente == 1
    assert _item(conn, msg_uid="KEYIMG")["hash_ok"] == 0


def test_ligacoes_sms_e_contatos(importado):
    conn, _fid, _res, _u, _t = importado
    lw = conn.execute(
        "SELECT a.*, c.jid FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE a.origem_id = 'call-wa'"
    ).fetchone()
    assert lw["tipo"] == "ligacao" and lw["jid"] == f"{CONTATO}@s.whatsapp.net" and lw["de_titular"] == 1
    assert "2 min 35 s" in lw["texto"]
    lt = conn.execute(
        "SELECT a.*, c.jid, c.numero FROM audios a JOIN conversas c ON c.id = a.conversa_id "
        "WHERE a.origem_id = 'call-tel'"
    ).fetchone()
    assert lt["app"] == "telefone" and lt["jid"] == f"tel:{CONTATO}" and lt["numero"] == CONTATO
    s = conn.execute(
        "SELECT a.*, c.jid FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE a.origem_id = 'sms-1'"
    ).fetchone()
    assert s["app"] == "sms" and s["jid"] == "tel:5527944444444"
    ids = conn.execute(
        "SELECT i.tipo, i.valor_norm FROM contato_ids i JOIN contatos c ON c.id = i.contato_id ORDER BY 1, 2"
    ).fetchall()
    assert [tuple(r) for r in ids] == [("email", "contato@exemplo.com"), ("telefone", CONTATO), ("telefone", CONTATO)]
    assert conn.execute("SELECT count(*) FROM contatos WHERE decodificador = 'genie'").fetchone()[0] == 0


def test_reimportar_nao_duplica(importado):
    conn, fid, _res, ufdr, tmp = importado
    antes = {
        t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
        for t in ("audios", "anexos", "contatos", "contato_ids", "conversas", "conversa_membros", "contas")
    }
    ids = [r[0] for r in conn.execute("SELECT id FROM audios ORDER BY id")]
    _importar(conn, ufdr, tmp / "midia", fonte_id=fid)
    depois = {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in antes}
    assert antes == depois
    assert ids == [r[0] for r in conn.execute("SELECT id FROM audios ORDER BY id")]  # revisões seguem o item


def test_previa(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u")
    r = resumo_ufdr(ufdr, conn)
    assert r["aparelho"]["imei"] == "350000000000001" and r["aparelho"]["examinador"] == "Perito Teste"
    assert r["capa"] == {"orgao": "Órgão Y / Unidade X", "procedimento": "0001/2024"}
    assert r["apps"]["whatsapp"]["genie"] == 2 and r["apps"]["messenger"]["nativo"] == 0
    assert r["msgstore"] is True and len(r["avisos"]) == 2
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == 0  # nada gravado
    ruim = tmp_path / "ruim.ufdr"
    ruim.write_bytes(b"nao e zip")
    with pytest.raises(ValueError, match="UFDR"):
        resumo_ufdr(ruim)


def _trocar_xml(ufdr: Path, destino: Path, trocar) -> Path:
    """Cópia do UFDR com o report.xml alterado por ``trocar(texto)``."""
    with zipfile.ZipFile(ufdr) as zi, zipfile.ZipFile(destino, "w") as zo:
        for info in zi.infolist():
            dados = zi.read(info)
            if info.filename == "report.xml":
                dados = trocar(dados.decode()).encode()
            zo.writestr(info, dados)
    return destino


def test_xml_com_caractere_de_controle(conn, tmp_path):
    # Num iPhone, a Cellebrite escreveu "&#x1;&#xC;" no nome de um ícone do sistema e o parser
    # recusava o report.xml inteiro (erro interno na prévia).
    ufdr = gerar_ufdr(tmp_path / "u")
    sujo = _trocar_xml(
        ufdr,
        tmp_path / "sujo.ufdr",
        lambda x: x.replace(' fsid="fs1"', ' fsid="fs1" name="Ƭ&#x1;&#xC;&#31;::a.heic"', 1),
    )
    assert resumo_ufdr(sujo, conn)["apps"] == resumo_ufdr(ufdr, conn)["apps"]
    _fid, res = _importar(conn, sujo, tmp_path / "midia")
    assert res.por_tipo["texto"] == 7 and res.anexos_localizados == 4


def test_xml_tolerante_em_blocos():
    from kinsight.ingest.ufdr import _XmlTolerante

    texto = b'<a n="x&#x1;y&#0012;z&#9;&#xA;&#13;&#x1F;&#32;&amp;">&#x0000001;</a>'
    for n in (1, 2, 3, 5, 7, 64):
        fluxo, saida = _XmlTolerante(io.BytesIO(texto)), b""
        while bloco := fluxo.read(n):
            saida += bloco
        assert saida == b'<a n="x&#xFFFD;y&#xFFFD;z&#9;&#xA;&#13;&#xFFFD;&#32;&amp;">&#xFFFD;</a>', n


def test_xml_invalido_vira_mensagem(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u")
    quebrado = _trocar_xml(ufdr, tmp_path / "quebrado.ufdr", lambda x: x.replace("<taggedFiles>", "<taggedFiles><<", 1))
    with pytest.raises(ValueError, match=r"report.xml do UFDR é XML inválido \(linha \d+"):
        resumo_ufdr(quebrado, conn)


def test_operacao_importar_ufdr(cfg, inst, caso, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u")
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr), "rotulo": "Celular 1"}, usuario="teste", origem="cli"
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    conn = abrir_caso(caso)
    try:
        f = conn.execute("SELECT * FROM fontes").fetchone()
        assert f["tipo"] == "ufdr" and f["rotulo"] == "Celular 1" and f["sha256"] and f["itens"] == 15
        ap = conn.execute("SELECT * FROM aparelhos").fetchone()
        assert ap["fonte_id"] == f["id"] and ap["imei"] == "350000000000001"
        a = conn.execute("SELECT arquivo_local FROM audios WHERE msg_uid = 'KEYAUDIO1'").fetchone()[0]
        assert Path(a).is_relative_to(caso.pasta / "midia" / f"f{f['id']}")
        cc = ler_config(conn)
        assert (cc.orgao, cc.procedimento) == ("Órgão Y / Unidade X", "0001/2024")
        assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'caso_configurar'").fetchone()[0] == 1
    finally:
        conn.close()


def test_migracao_v11_para_v12(conn):
    from kinsight.db import init_db
    from kinsight.db.migracoes import _COLUNAS_V12

    conn.execute("INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('iped_csv', 'x', ?)", (now_iso(),))
    conn.execute("INSERT INTO audios(fonte_id, iped_id, nome, transcricao) VALUES (1, 1, 'a.opus', 'pix feito')")
    for t in ("audios_ai", "audios_ad", "audios_au", "audios_identificadores_au"):
        conn.execute(f"DROP TRIGGER {t}")
    conn.execute("DROP TABLE audios_fts")
    conn.execute("DROP INDEX ix_audios_tipo")
    conn.execute("DROP INDEX ix_audios_uid")
    conn.execute("DROP INDEX ux_audios_origem")
    for indice in ("ix_audios_contagens", "ix_audios_com_midia", "ix_audios_compartilhado"):  # v50
        conn.execute(f"DROP INDEX {indice}")
    for tabela, colunas in _COLUNAS_V12.items():
        for coluna, _tipo in colunas:
            conn.execute(f"ALTER TABLE {tabela} DROP COLUMN {coluna}")
    conn.execute(
        "CREATE VIRTUAL TABLE audios_fts USING fts5(transcricao, content='audios', content_rowid='id', "
        'tokenize = "unicode61 remove_diacritics 2")'
    )
    conn.execute("INSERT INTO audios_fts(audios_fts) VALUES ('rebuild')")
    conn.execute("PRAGMA user_version = 11")
    conn.commit()
    init_db(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    a = conn.execute("SELECT tipo, texto FROM audios").fetchone()
    assert tuple(a) == ("audio", None)
    assert conn.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'pix'").fetchone()[0] == 1
    conn.execute("UPDATE audios SET texto = 'legenda galpão'")
    assert conn.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'galpão'").fetchone()[0] == 1


@pytest.mark.parametrize(
    ("mime", "nome", "url", "com", "esperado"),
    [
        ("audio/ogg; codecs=opus", "x.opus", None, True, "audio"),
        ("image/webp", "STK-20230509-WA0014.webp", None, True, "figurinha"),
        ("image/jpeg", "a.jpg", None, True, "imagem"),
        ("video/mp4", "v.mp4", None, True, "video"),
        ("application/pdf", "c.pdf", None, False, "documento"),
        (None, None, "https://cdn/x", False, "link"),
        (None, "/messaging/lightspeed/media_fallback/?entity_id=1", None, False, "link"),
        ("URL", "https:__site.com.br_noticia_", None, True, "link"),
        (None, "0", None, False, "outro"),
    ],
)
def test_tipo_anexo(mime, nome, url, com, esperado):
    assert tipo_anexo(mime, nome, url, com) == esperado


def test_so_audios_para_voz_e_transcricao(importado):
    from kinsight.transcricao import selecionar
    from kinsight.vozes.extracao import pendentes

    conn = importado[0]
    audios = {r[0] for r in conn.execute("SELECT id FROM audios WHERE tipo = 'audio'")}
    assert set(pendentes(conn, "m")) == audios
    assert set(selecionar(conn)) == {
        r[0] for r in conn.execute("SELECT id FROM audios WHERE tipo = 'audio' AND arquivo_local IS NOT NULL")
    }


def test_listagem_de_fontes_ufdr(importado):
    from kinsight.api.routes.fontes import _ufdr

    conn, fid = importado[0], importado[1]
    d = _ufdr(conn, fid)
    assert d["aparelho"]["imei"] == "350000000000001"
    assert d["arquivos"] == {"anexos": 6, "localizados": 4, "hash_ok": 4, "hash_divergente": 0, "links": 1}
    assert d["por_tipo"]["texto"] == 7 and d["por_app"]["whatsapp"] == 11 and d["contatos"] == 2


@pytest.fixture
def api_ufdr(importado, cfg, inst, caso):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario

    importado[0].commit()
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        yield c, importado[0]


def test_linha_do_tempo_da_conversa(api_ufdr):
    c, conn = api_ufdr
    img = _item(conn, msg_uid="KEYIMG")
    d = c.get(f"/api/conversas/{img['conversa_id']}").json()
    itens = {i["id"]: i for i in d["audios"]}
    i = itens[img["id"]]
    assert i["item_tipo"] == "imagem" and i["texto"] == "foto do local"
    assert i["anexos"][0]["tipo"] == "imagem" and i["anexos"][0]["tem_arquivo"]
    tipos = {x["item_tipo"] for x in d["audios"]}
    assert "texto" in tipos and "imagem" in tipos
    audio = _item(conn, msg_uid="KEYAUDIO1")
    assert itens[audio["id"]]["resposta_id"] == _item(conn, msg_uid="KEYTXT1")["id"]
    lig = _item(conn, tipo="ligacao")
    dl = c.get(f"/api/audios/{lig['id']}").json()
    assert dl["item_tipo"] == "ligacao" and isinstance(dl["ligacao"], dict) and dl["detalhes"] is not None


def test_arquivo_do_anexo(api_ufdr):
    from tests.ufdr_sintetico import IMAGEM, PDF

    c, conn = api_ufdr
    img = conn.execute(
        "SELECT n.id FROM anexos n JOIN audios a ON a.id = n.audio_id WHERE a.msg_uid = 'KEYIMG'"
    ).fetchone()[0]
    r = c.get(f"/api/anexos/{img}/arquivo")
    assert r.status_code == 200 and r.content == IMAGEM and r.headers["content-type"].startswith("image/")
    assert r.headers["content-disposition"].startswith("inline")
    doc = conn.execute(
        "SELECT n.id FROM anexos n JOIN audios a ON a.id = n.audio_id "
        "WHERE a.tipo = 'documento' AND n.arquivo_local IS NOT NULL"
    ).fetchone()[0]
    r = c.get(f"/api/anexos/{doc}/arquivo")
    assert r.status_code == 200 and r.content == PDF and r.headers["content-type"] == "application/pdf"
    sem = conn.execute("SELECT id FROM anexos WHERE arquivo_local IS NULL").fetchone()[0]
    assert c.get(f"/api/anexos/{sem}/arquivo").status_code == 404
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'abrir_anexo'").fetchone()[0] >= 1


def test_hashes_do_anexo_so_no_detalhe(api_ufdr):
    """O painel de informações da mídia (Análise) lê hashes, caminho e vínculo do anexo no detalhe do item."""
    c, conn = api_ufdr
    img = _item(conn, msg_uid="KEYIMG")
    sha, md5, caminho, vinculo = conn.execute(
        "SELECT sha256, md5, caminho_origem, vinculo FROM anexos WHERE audio_id = ?", (img["id"],)
    ).fetchone()
    n = c.get(f"/api/audios/{img['id']}").json()["anexos"][0]
    assert (n["sha256"], n["md5"], n["caminho"], n["vinculo"]) == (sha, md5, caminho, vinculo) and sha
    lista = c.get("/api/audios", params={"itens": "imagem"}).json()["itens"]
    assert all("sha256" not in x for i in lista for x in i["anexos"])


def test_filtro_por_tipo_de_item_e_txt(api_ufdr):
    c, conn = api_ufdr
    r = c.get("/api/audios", params={"itens": "texto"}).json()
    assert r["total"] == 7 and {i["item_tipo"] for i in r["itens"]} == {"texto"}
    assert c.get("/api/audios", params={"itens": "audio,imagem"}).json()["total"] == 4
    img = _item(conn, msg_uid="KEYIMG")
    txt = c.get(f"/api/export/conversa/{img['conversa_id']}.txt").text
    assert "Imagem" in txt and "Anexo (imagem)" in txt and "segundo o relatório" in txt
    t = _item(conn, msg_uid="KEYTXT1")
    txt = c.get(f"/api/export/conversa/{t['conversa_id']}.txt").text
    assert "Vou entregar amanhã" in txt and "(titular)" in txt


def test_anexo_servido_pelo_conteudo(api_ufdr):
    """Vídeo cujo arquivo extraído é só a miniatura JPEG: servido como imagem."""
    c, conn = api_ufdr
    n = conn.execute("SELECT id FROM anexos WHERE arquivo_local IS NOT NULL AND tipo = 'imagem'").fetchone()
    conn.execute("UPDATE anexos SET tipo = 'video', mime = 'video/mp4' WHERE id = ?", (n[0],))
    conn.commit()
    assert c.get(f"/api/anexos/{n[0]}/arquivo").headers["content-type"] == "image/jpeg"


def test_resposta_sem_alvo_vem_booleano():
    # Em produção a resposta não passa pelo modelo (só documenta): o SQL dá 0/1 e a interface, que testa o campo
    # com &&, desenhava um "0" solto nos balões. ``formatar`` entrega booleano.
    from kinsight.api.routes.audios import formatar

    assert formatar({"resposta_sem_alvo": 0})["resposta_sem_alvo"] is False
    assert formatar({"resposta_sem_alvo": 1})["resposta_sem_alvo"] is True


def test_membros_do_grupo(importado):
    from kinsight import membros as mb

    conn, *_ = importado
    gid = conn.execute("SELECT id FROM conversas WHERE jid = ?", (GRUPO,)).fetchone()[0]
    ms = {m["chave"]: m for m in mb.da_conversa(conn, [gid])}
    assert set(ms) == {TITULAR, CONTATO, EX_REMOVIDO, EX_SAIU, MEMBRO_SO_BANCO}
    assert ms[TITULAR]["titular"] and ms[TITULAR]["admin"]  # administrador segundo o banco do WhatsApp
    # o relatório marca Terceiro como administrador, mas o banco diz que foi removido: ex-membro não é admin
    assert ms[EX_REMOVIDO]["ex"] and not ms[EX_REMOVIDO]["admin"] and ms[EX_REMOVIDO]["nome_relatorio"] == "Terceiro"
    # o remetente das mensagens do grupo liga ao membro (é por ele que a tela conta e filtra)
    assert ms[CONTATO]["remetentes"] == [f"{CONTATO}@s.whatsapp.net"]
    assert ms[CONTATO]["telefone"].startswith("+55")


# ─── Membros dos grupos pelo banco do WhatsApp (v28) ─────────────────────────


def _membros_grupo(conn) -> dict[str, dict]:
    return {
        r["telefone"]: dict(r)
        for r in conn.execute(
            "SELECT m.* FROM conversa_membros m JOIN conversas c ON c.id = m.conversa_id WHERE c.jid = ?", (GRUPO,)
        )
    }


def test_membros_pelo_banco_do_whatsapp(importado):
    conn, _fid, res, _u, _t = importado
    m = _membros_grupo(conn)
    # quem saiu (com a data) e quem foi removido, mesmo listado pelo relatório como participante
    assert m[EX_SAIU]["como_saiu"] == "saiu" and m[EX_SAIU]["saiu_em"] == "2024-03-03T21:06:40Z"
    assert m[EX_SAIU]["origem"] == "banco"
    assert m[EX_REMOVIDO]["como_saiu"] == "removido" and m[EX_REMOVIDO]["origem"] is None
    # saiu e voltou: membro atual; dono do grupo e data de entrada (LID → telefone pela jid_map)
    assert m[CONTATO]["como_saiu"] is None and m[CONTATO]["dono"] == 1
    assert m[CONTATO]["entrou_em"] == "2024-02-15T12:26:40Z"
    assert m[TITULAR]["como_saiu"] is None and m[TITULAR]["entrou_em"] and m[TITULAR]["titular"]
    assert m[MEMBRO_SO_BANCO]["origem"] == "banco" and m[MEMBRO_SO_BANCO]["como_saiu"] is None
    # LID sem telefone e convite pendente não entram
    assert set(m) == {TITULAR, CONTATO, EX_REMOVIDO, EX_SAIU, MEMBRO_SO_BANCO}
    r = res.membros_banco
    assert r["bancos"] == ["/data/data/com.whatsapp/databases/msgstore.db"]
    assert (r["grupos"], r["ex_membros"], r["ex_no_relatorio"], r["atuais_novos"]) == (1, 2, 1, 1)
    assert (r["donos"], r["sem_telefone"]) == (1, 1)


def test_membros_refazer_e_reimportar(importado):
    from kinsight.ingest import membros_whatsapp as mw
    from kinsight.ingest.ufdr import ler_relatorio

    conn, fid, _res, ufdr, tmp = importado
    antes = _membros_grupo(conn)
    import zipfile

    with zipfile.ZipFile(ufdr) as zf:
        r = mw.completar(conn, zf, ler_relatorio(zf), fid)
    assert _membros_grupo(conn) == antes and r.ex_membros == 2
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fid,)).fetchone()[0])
    assert par["membros_banco"]["ex_membros"] == 2 and par["membros_banco"]["lido_em"]
    _importar(conn, ufdr, tmp / "midia", fid)  # o relatório de novo: a situação volta a vir do banco
    assert _membros_grupo(conn) == antes


def test_membros_de_dois_aparelhos_com_o_mesmo_numero(importado):
    """O mesmo número em dois aparelhos: as conversas (e os membros) são as mesmas. A leitura do banco de um aparelho
    não grava nas linhas que o outro trouxe, e refazê-la não desfaz o que o outro gravou."""
    import zipfile

    from kinsight.ingest import membros_whatsapp as mw
    from kinsight.ingest.ufdr import ler_relatorio

    conn, fid, _res, ufdr, _tmp = importado
    outra = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', '/outro/aparelho.ufdr', ?)", (now_iso(),)
    ).lastrowid
    # as linhas do relatório vieram do outro aparelho, que viu Terceiro ainda como membro
    conn.execute("DELETE FROM conversa_membros WHERE origem = 'banco'")
    conn.execute(
        "UPDATE conversa_membros SET fonte_id = ?, como_saiu = NULL, saiu_em = NULL, entrou_em = NULL, dono = NULL",
        (outra,),
    )
    antes = _membros_grupo(conn)
    with zipfile.ZipFile(ufdr) as zf:
        mw.completar(conn, zf, ler_relatorio(zf), fid)
    depois = _membros_grupo(conn)
    for tel, linha in antes.items():
        assert depois[tel] == linha  # nada do outro aparelho mudou
    # o que só este banco conhece entra como desta fonte (e sai quando ela refaz a leitura)
    assert depois[EX_SAIU]["fonte_id"] == fid and depois[EX_SAIU]["como_saiu"] == "saiu"
    assert depois[MEMBRO_SO_BANCO]["fonte_id"] == fid
    conn.execute(
        "UPDATE conversa_membros SET como_saiu = 'saiu' WHERE fonte_id = ? AND telefone = ?", (outra, EX_REMOVIDO)
    )
    with zipfile.ZipFile(ufdr) as zf:
        mw.completar(conn, zf, ler_relatorio(zf), fid)
    assert _membros_grupo(conn)[EX_REMOVIDO]["como_saiu"] == "saiu"  # o que o outro gravou fica


def test_membros_banco_ilegivel_nao_derruba_a_importacao(conn, tmp_path, monkeypatch):
    from kinsight.ingest import membros_whatsapp as mw

    def falha(*_a, **_k):
        raise OSError("No space left on device")

    monkeypatch.setattr(mw, "ler", falha)
    fid, res = _importar(conn, gerar_ufdr(tmp_path / "ufdr"), tmp_path / "midia")
    assert conn.execute("SELECT count(*) FROM audios WHERE fonte_id = ?", (fid,)).fetchone()[0]
    r = res.membros_banco
    assert not r["bancos"] and "No space left on device" in r["avisos"][0]
    assert not conn.execute("SELECT count(*) FROM conversa_membros WHERE como_saiu IS NOT NULL").fetchone()[0]
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fid,)).fetchone()[0] or "{}")
    assert "membros_banco" not in par  # a Central mostra a fonte como não lida


def test_membros_na_conversa(importado):
    from kinsight import membros as mb

    conn, *_ = importado
    cid = conn.execute("SELECT id FROM conversas WHERE jid = ?", (GRUPO,)).fetchone()[0]
    m = {x["numero"]: x for x in mb.da_conversa(conn, [cid])}
    assert m[EX_SAIU]["ex"] and m[EX_SAIU]["so_no_banco"] and m[EX_SAIU]["como_saiu"] == "saiu"
    assert m[EX_REMOVIDO]["ex"] and not m[EX_REMOVIDO]["so_no_banco"]
    assert not m[CONTATO]["ex"] and m[CONTATO]["dono"] and m[CONTATO]["saiu_em"] is None
    assert not m[MEMBRO_SO_BANCO]["ex"] and m[MEMBRO_SO_BANCO]["so_no_banco"]


def test_ex_membro_na_rede_nao_e_admin(importado):
    from kinsight.ingest.sobreposicao import chave_telefone
    from kinsight.rede import rede

    conn, *_ = importado
    no = f"t:{chave_telefone(EX_REMOVIDO)}"
    (e,) = [e for e in rede(conn, "America/Sao_Paulo")["arestas"] if {e["source"], e["target"]} == {no, f"g:{GRUPO}"}]
    # o relatório marca Terceiro como administrador; removido do grupo, a rede não diz "(administrador)"
    assert e["saiu"]["como"] == "removido" and not e["admin"]


def test_operacao_completar_membros(cfg, inst, caso, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u")
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr)}, usuario="teste", origem="cli")
    finally:
        conn.close()
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    conn = abrir_caso(caso)
    try:
        fid = conn.execute("SELECT id FROM fontes").fetchone()[0]
        # caso importado antes da v28: só o relatório
        conn.execute("DELETE FROM conversa_membros WHERE origem = 'banco'")
        conn.execute("UPDATE conversa_membros SET como_saiu = NULL, saiu_em = NULL, entrou_em = NULL, dono = NULL")
        conn.commit()
        op = tarefas.operacao("completar_membros")
        pv = op.prever(op.Params(fonte_id=fid), conn, ler_config(conn, caso.nome))
        assert (pv["grupos"], pv["ex_membros"]) == (1, 2) and pv["bancos"]
        t = tarefas.criar(inst, caso, conn, "completar_membros", {"fonte_id": fid}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["ex_membros"] == 2 and fim["resultado"]["ufdr_sha256"]
    conn = abrir_caso(caso)
    try:
        assert conn.execute("SELECT count(*) FROM conversa_membros WHERE como_saiu IS NOT NULL").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'membros_completar'").fetchone()[0] == 1
    finally:
        conn.close()


def test_membros_na_central(importado):
    from kinsight.processamento import membros_lidos

    conn, fid, *_ = importado
    (m,) = membros_lidos(conn)
    assert m["fonte_id"] == fid and m["lido_em"] and m["ex_membros"] == 2
    conn.execute("UPDATE fontes SET parametros = '{}'")  # importado antes da v28
    assert membros_lidos(conn)[0]["lido_em"] is None


def test_resposta_do_modelo_e_citacoes_android():
    import sqlite3

    from kinsight.ingest.ufdr import _citacoes_android
    from kinsight.ingest.ufdr_ingestao.comum import resposta_do_modelo

    # formato antigo
    assert resposta_do_modelo([{"_tipo": "ReplyMessageData", "OriginalMessageID": "A"}])["OriginalMessageID"] == "A"
    # formato 2025+: Reply traz OriginalMessageID
    assert (
        resposta_do_modelo([{"_tipo": "QuotedMessageData", "Label": "Reply", "OriginalMessageID": "B"}])[
            "OriginalMessageID"
        ]
        == "B"
    )
    # Recalled / Forwarded com OriginalMessageID NÃO são respostas
    assert resposta_do_modelo([{"_tipo": "QuotedMessageData", "Label": "Recalled", "OriginalMessageID": "C"}]) is None
    assert resposta_do_modelo([{"_tipo": "QuotedMessageData", "Label": "Forwarded", "OriginalMessageID": "D"}]) is None
    # Reply sem OriginalMessageID: devolve o modelo para acionar fallback do banco
    sem_id = resposta_do_modelo([{"_tipo": "QuotedMessageData", "Label": "Reply", "ReferenceId": "guid"}])
    assert sem_id is not None and not sem_id.get("OriginalMessageID")

    # Android msgstore.db: message_quoted
    c = sqlite3.connect(":memory:")
    assert _citacoes_android(c) == {}  # tabela ausente em esquemas antigos
    c.execute("CREATE TABLE message (_id INTEGER PRIMARY KEY, key_id TEXT)")
    c.execute("CREATE TABLE message_quoted (message_row_id INTEGER, key_id TEXT)")
    c.executemany("INSERT INTO message VALUES (?, ?)", [(1, "M1"), (2, "M2"), (3, "M3")])
    c.executemany("INSERT INTO message_quoted VALUES (?, ?)", [(2, "M1"), (3, "M3")])  # M3 auto-ref ignorada
    assert _citacoes_android(c) == {"M2": "M1"}
    c.close()


def test_operacao_completar_respostas(cfg, inst, caso, tmp_path):
    import json
    import zipfile

    from tests.ufdr_sintetico import _f, _id, chat, msg, parte

    def extra_qtd(label: str, original_id: str, ref: str = "guid") -> str:
        return (
            f'<model type="QuotedMessageData" id="{_id("qmd")}" deleted_state="Intact">'
            f"{_f('Label', label)}{_f('OriginalMessageID', original_id)}{_f('ReferenceId', ref)}</model>"
        )

    def extra_lbl(label: str) -> str:
        return f'<model type="MessageLabel" id="{_id("lbl")}" deleted_state="Intact">{_f("Label", label)}</model>'

    p_amigo = parte("5511999990001", "Amigo", False)
    p_eu = parte("5511999990002", "Eu", True)
    c_xml = chat(
        "WhatsApp",
        "5511999990001@s.whatsapp.net",
        (p_amigo, p_eu),
        (
            msg("WhatsApp", p_amigo, "Original", "2026-01-01T10:00:00+00:00", uid="MSG1"),
            msg(
                "WhatsApp",
                p_eu,
                "Resposta",
                "2026-01-01T10:01:00+00:00",
                uid="MSG2",
                extras=(extra_lbl("Reply"), extra_qtd("Reply", "MSG1")),
            ),
            msg(
                "WhatsApp",
                p_eu,
                "Apagada",
                "2026-01-01T10:02:00+00:00",
                uid="MSG3",
                extras=(extra_qtd("Recalled", "MSG1"),),
            ),
            msg(
                "WhatsApp",
                p_eu,
                "Encaminhada",
                "2026-01-01T10:03:00+00:00",
                uid="MSG4",
                extras=(extra_qtd("Forwarded", "MSG1"),),
            ),
            msg(
                "WhatsApp",
                p_eu,
                "Orfa",
                "2026-01-01T10:04:00+00:00",
                uid="MSG5",
                extras=(extra_lbl("Reply"), extra_qtd("Reply", "NOPE")),
            ),
        ),
    )
    ns = "http://pa.cellebrite.com/report/2.0"
    xml = (
        f'<?xml version="1.0" encoding="utf-8"?>'
        f'<project xmlns="{ns}" name="TesteRespostas" reportVersion="10.0">'
        f'<caseInformation><field fieldType="CaseNumber" name="Case">1</field></caseInformation>'
        f'<metadata section="Device Info"><item name="IMEI">123</item></metadata>'
        f'<decodedData><modelType type="Chat">{c_xml}</modelType></decodedData>'
        f"</project>"
    )
    ufdr = tmp_path / "resp.ufdr"
    with zipfile.ZipFile(ufdr, "w") as zf:
        zf.writestr("report.xml", xml)

    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr)}, usuario="teste", origem="cli")
    finally:
        conn.close()
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"

    conn = abrir_caso(caso)
    try:
        fid = conn.execute("SELECT id FROM fontes").fetchone()[0]
        por_uid = {
            r["msg_uid"]: (r["id"], r["resposta_uid"], r["resposta_id"], r["detalhes"])
            for r in conn.execute("SELECT id, msg_uid, resposta_uid, resposta_id, detalhes FROM audios")
        }
        assert por_uid["MSG2"][1] == "MSG1" and por_uid["MSG2"][2] == por_uid["MSG1"][0]
        assert por_uid["MSG3"][1] is None and por_uid["MSG3"][2] is None  # Recalled não é resposta
        assert por_uid["MSG4"][1] is None and por_uid["MSG4"][2] is None  # Forwarded não é resposta
        assert por_uid["MSG5"][1] == "NOPE" and por_uid["MSG5"][2] is None  # citada ausente

        # Simula fonte importada antes da correção + um anexo com extração (OCR) que NÃO pode sumir
        conn.execute(
            "UPDATE audios SET resposta_uid = NULL, resposta_id = NULL, detalhes = ? WHERE msg_uid = 'MSG2'",
            (json.dumps({"resposta_sem_alvo": 1}),),
        )
        anexo_id = conn.execute(
            "INSERT INTO anexos (audio_id, seq, nome, tipo) VALUES (?, 0, 'doc.jpg', 'imagem')",
            (por_uid["MSG2"][0],),
        ).lastrowid
        conn.execute(
            "INSERT INTO extracoes (anexo_id, tipo, versao, status, texto, criado_em) "
            "VALUES (?, 'ocr', 'tesseract:5.3.4', 'ok', 'texto preservado', '2026-01-01T10:00:00Z')",
            (anexo_id,),
        )
        conn.commit()

        t2 = tarefas.criar(inst, caso, conn, "completar_respostas", {"fonte_id": fid}, usuario="teste", origem="cli")
    finally:
        conn.close()

    fim = tarefas.executar(cfg, t2["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["resolvidas"] == 1 and fim["resultado"]["sem_alvo"] == 1

    conn = abrir_caso(caso)
    try:
        m2 = conn.execute("SELECT resposta_uid, resposta_id, detalhes FROM audios WHERE msg_uid = 'MSG2'").fetchone()
        assert m2["resposta_uid"] == "MSG1" and m2["resposta_id"] == por_uid["MSG1"][0]
        assert "resposta_sem_alvo" not in (m2["detalhes"] or "")
        # anexo e extração preservados intactos
        assert (
            conn.execute("SELECT texto FROM extracoes WHERE anexo_id = ?", (anexo_id,)).fetchone()[0]
            == "texto preservado"
        )
        assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'respostas_completar'").fetchone()[0] == 1
    finally:
        conn.close()


def test_caminho_que_sai_da_pasta_nao_e_gravado(tmp_path):
    zp = tmp_path / "x.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("../fora.txt", b"conteudo sintetico")
    pasta = tmp_path / "midias"
    a = Arquivo("1", "fora.txt", "../fora.txt", None, None, None, False, None)
    with zipfile.ZipFile(zp) as z:
        assert copiar_do_zip(z, a, pasta) == (None, None)
    assert not (tmp_path / "fora.txt").exists()
