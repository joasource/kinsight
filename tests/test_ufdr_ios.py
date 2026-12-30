"""UFDR de iPhone (dados sintéticos: tests/ufdr_ios_sintetico.py)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from kinsight.db import now_iso
from kinsight.ingest.ufdr import campo_protobuf
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr, resumo_ufdr
from tests.ufdr_ios_sintetico import (
    A_LINK,
    CONTATO,
    GRUPO,
    GRUPO_WA,
    GRUPO_WA_BUSINESS,
    IMG_TAR,
    TITULAR,
    gerar_ufdr_ios,
)


def _importar(conn, ufdr: Path, pasta: Path, **kw):
    fid = conn.execute(
        "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (str(ufdr), now_iso())
    ).lastrowid
    calcular_hashes = kw.pop("calcular_hashes", False)
    res, _rel = ingerir_ufdr(
        conn,
        ufdr,
        fonte_id=fid,
        pasta_midia=pasta,
        timezone="America/Sao_Paulo",
        gap_sessao_min=30,
        calcular_hashes=calcular_hashes,
        **kw,
    )
    return fid, res


@pytest.fixture(
    params=[(False, GRUPO_WA), (True, GRUPO_WA), (False, GRUPO_WA_BUSINESS), (True, GRUPO_WA_BUSINESS)],
    ids=["logica", "completa", "logica-business", "completa-business"],
)
def ios(request, conn, tmp_path):
    # Extração lógica (/mobile/…/group.net.whatsapp.WhatsApp.shared) e completa (/root/private/var/mobile/…/<UUID>),
    # com o WhatsApp ou só com o WhatsApp Business (…WhatsAppSMB.shared): o mesmo resultado em todas.
    completa, grupo = request.param
    ufdr = gerar_ufdr_ios(tmp_path / "ufdr", completa=completa, grupo=grupo)
    fid, res = _importar(conn, ufdr, tmp_path / "midia", arquivos_aparelho=True)
    return conn, fid, res, tmp_path


def _anexo(conn, uid: str):
    return conn.execute(
        "SELECT n.* FROM anexos n JOIN audios a ON a.id = n.audio_id WHERE a.msg_uid = ?", (uid,)
    ).fetchone()


def test_vinculo_pelo_chatstorage_e_pelo_tar(ios):
    conn, _fid, res, tmp = ios
    assert res.por_vinculo == {"file_id": 1, "chatstorage": 3, "nao_localizado": 1}
    # solto no UFDR: o arquivo do aparelho, não a cópia do backup
    a = _anexo(conn, "IOSCS")
    assert a["vinculo"] == "chatstorage" and a["membro"].startswith("files/Audio/") and a["hash_ok"] == 1
    # só dentro do Media.tar, com hash no relatório
    a = _anexo(conn, "IOSTAR")
    assert a["membro"].startswith("files/Archives/Media.tar/Media/") and a["hash_ok"] == 1
    assert Path(a["arquivo_local"]).read_bytes() == IMG_TAR
    # hard link no tar, sem hash no relatório: hash calculado, conferência pelo hash do tar
    a = _anexo(conn, "IOSLINK")
    assert Path(a["arquivo_local"]).read_bytes() == A_LINK
    assert a["sha256"] == hashlib.sha256(A_LINK).hexdigest().upper() and a["hash_ok"] == 1
    item = conn.execute("SELECT sha256, status_transcricao FROM audios WHERE msg_uid = 'IOSLINK'").fetchone()
    assert item["sha256"] == a["sha256"] and item["status_transcricao"] == "pendente"
    # só a URL do servidor: sem arquivo
    assert _anexo(conn, "IOSURL")["arquivo_local"] is None
    # a cópia temporária dos tar foi apagada
    assert not list((tmp).glob(".tar-*"))


def test_tar_divergente_nao_confere(conn, tmp_path):
    ufdr = gerar_ufdr_ios(tmp_path / "ufdr", tar_corrompido=True)
    _importar(conn, ufdr, tmp_path / "midia")
    assert _anexo(conn, "IOSLINK")["hash_ok"] == 0  # sem hash próprio: vale o do tar, que diverge
    assert _anexo(conn, "IOSTAR")["hash_ok"] == 1  # hash próprio no relatório confere


def test_titular_das_ligacoes_e_sms(ios):
    conn, fid, res, _t = ios
    contas = {
        r["numero"]: r["app"]
        for r in conn.execute(
            "SELECT DISTINCT ct.numero, ct.app FROM contas ct JOIN audios a ON a.conta_id = ct.id WHERE a.fonte_id = ?",
            (fid,),
        )
    }
    assert set(contas) == {TITULAR, f"tel:{TITULAR}", "aparelho:350000000000071"}
    lig = conn.execute(
        "SELECT a.*, c.jid FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE a.tipo = 'ligacao'"
    ).fetchone()
    assert lig["jid"] == f"{CONTATO}@s.whatsapp.net"
    # mesma conversa das mensagens com o contato
    assert conn.execute("SELECT count(DISTINCT conversa_id) FROM audios WHERE app = 'whatsapp'").fetchone()[0] == 1
    sms = conn.execute(
        "SELECT c.numero, cv.notas FROM audios a JOIN contas c ON c.id = a.conta_id "
        "JOIN conversas cv ON cv.id = a.conversa_id WHERE a.origem_id = 'sms-ios'"
    ).fetchone()
    assert sms["numero"] == f"tel:{TITULAR}" and "único titular" in sms["notas"]
    assert res.titular_atribuido == 1
    assert not conn.execute("SELECT 1 FROM contas WHERE numero LIKE '%AAAAAAAA-0000%'").fetchone()


def test_recents_vazio_e_trash_sem_data(ios):
    conn, _fid, res, _t = ios
    assert res.vazias == 1
    assert not conn.execute("SELECT 1 FROM conversas WHERE app = 'recents'").fetchone()
    t = conn.execute("SELECT ts_epoch, estado_origem FROM audios WHERE msg_uid = 'IOSTRASH'").fetchone()
    assert t["ts_epoch"] is None and t["estado_origem"] == "Trash"


def test_fotos_de_perfil_do_iphone(ios):
    conn = ios[0]
    fotos = {r["chave"]: r for r in conn.execute("SELECT * FROM fotos_perfil")}
    assert set(fotos) == {f"{CONTATO}@s.whatsapp.net", GRUPO}
    assert fotos[f"{CONTATO}@s.whatsapp.net"]["caminho_origem"].endswith("-1710000000.jpg")  # a mais recente
    assert all(f["hash_ok"] == 1 for f in fotos.values())


def test_arquivos_do_aparelho_no_iphone(ios):
    conn, _fid, res, _t = ios
    aa = res.arquivos_aparelho
    app = (
        "WhatsApp Business"
        if ios[0].execute("SELECT 1 FROM anexos WHERE caminho_origem LIKE '%~WhatsAppSMB/%'").fetchone()
        else "WhatsApp"
    )
    assert aa["por_pasta"] == {
        "Câmera e galeria": 1,
        f"{app} — mídia sem mensagem · 5527911111171": 1,
        f"{app} — backup no iCloud · 5527911111171": 1,
    }
    # as cópias do backup do que já é anexo (mesmo nome UUID ou hash) e as miniaturas não entram
    assert aa["fora"]["fora das pastas do usuário"] >= 1
    bk = conn.execute(
        "SELECT n.membro, n.hash_ok FROM anexos n JOIN audios a ON a.id = n.audio_id "
        "WHERE a.app = 'aparelho' AND n.membro LIKE '%.tar/%'"
    ).fetchone()
    assert bk["membro"].endswith(".jpg") and bk["hash_ok"] == 1


@pytest.mark.parametrize("completa", [False, True], ids=["logica", "completa"])
def test_previa_do_iphone(tmp_path, completa):
    r = resumo_ufdr(gerar_ufdr_ios(tmp_path / "ufdr", completa=completa))
    assert r["banco_whatsapp"] == "chatstorage" and r["msgstore"] is True
    assert not any("não encontrado" in a for a in r["avisos"])
    assert r["estimativa"]["copia_bytes"] > 0 and r["estimativa"]["segundos"] > 0


def test_extracao_completa_sem_metadados_do_grupo(conn, tmp_path):
    """Sem o arquivo de metadados da pasta AppGroup/<UUID>, o ChatStorage do aparelho ainda liga os anexos; as fotos
    de perfil e a mídia sem mensagem, que dependem de saber que a pasta é do WhatsApp, ficam de fora."""
    ufdr = gerar_ufdr_ios(tmp_path / "ufdr", completa=True, metadados=False)
    assert resumo_ufdr(ufdr)["banco_whatsapp"] == "chatstorage"
    _fid, res = _importar(conn, ufdr, tmp_path / "midia", arquivos_aparelho=True)
    assert res.por_vinculo == {"file_id": 1, "chatstorage": 3, "nao_localizado": 1}
    assert not conn.execute("SELECT 1 FROM fotos_perfil").fetchone()
    assert "Câmera e galeria" in res.arquivos_aparelho["por_pasta"]


def test_relatorio_origem_no_tar(ios):
    from kinsight.casos import ler_config
    from kinsight.export.relatorio.coleta import coletar
    from kinsight.export.relatorio.documento import _linha_hash, _membro

    conn = ios[0]
    d = coletar(conn, ler_config(conn), "iphone")
    assert d.numeros["anexos_no_tar"] == 3 and d.numeros["anexos_sem_arquivo"] == 1
    x = dict(_anexo(conn, "IOSLINK"))
    assert _membro(x["membro"]).startswith("files/Archives/Media.tar (backup do WhatsApp), arquivo Media/")
    assert _linha_hash(x).startswith("SHA-256 (calculado na importação)") and _linha_hash(x).endswith("confere")
    assert _linha_hash(dict(_anexo(conn, "IOSTAR"))).startswith("SHA-256: ")


def test_resposta_pelo_chatstorage(ios):
    # Formato novo: o XML só traz QuotedMessageData com GUID; a citada sai do ZMETADATA do ChatStorage.
    conn, _fid, _res, _tmp = ios
    citada = conn.execute("SELECT id FROM audios WHERE msg_uid = 'IOSCS'").fetchone()[0]
    r = conn.execute("SELECT resposta_uid, resposta_id, detalhes FROM audios WHERE msg_uid = 'IOSRESP'").fetchone()
    assert r["resposta_uid"] == "IOSCS" and r["resposta_id"] == citada
    assert "resposta_sem_alvo" not in json.loads(r["detalhes"])
    s = conn.execute("SELECT resposta_uid, detalhes FROM audios WHERE msg_uid = 'IOSSEMALVO'").fetchone()
    assert s["resposta_uid"] is None and json.loads(s["detalhes"])["resposta_sem_alvo"] == 1
    # Apagada (QuotedMessageData com rótulo "Recalled") não é resposta.
    assert "resposta_sem_alvo" not in json.loads(_item_det(conn, "IOSRECALL"))
    # ZMETADATA ilegível (IOSTAR) não atrapalha.
    assert conn.execute("SELECT resposta_uid FROM audios WHERE msg_uid = 'IOSTAR'").fetchone()[0] is None


def test_whatsapp_e_business_no_mesmo_aparelho(conn, tmp_path):
    # Os dois bancos são lidos e juntados: a resposta do Business acha a citada, a do comum continua achando.
    ufdr = gerar_ufdr_ios(tmp_path / "ufdr", segundo_banco=True)
    assert resumo_ufdr(ufdr)["banco_whatsapp"] == "chatstorage"
    _fid, res = _importar(conn, ufdr, tmp_path / "midia")
    assert res.por_vinculo == {"file_id": 1, "chatstorage": 3, "nao_localizado": 1}
    uid = dict(
        conn.execute("SELECT msg_uid, resposta_uid FROM audios WHERE msg_uid IN ('IOSRESP', 'IOSBIZ')").fetchall()
    )
    assert uid == {"IOSRESP": "IOSCS", "IOSBIZ": "IOSFID"}


def _item_det(conn, uid: str) -> str:
    return conn.execute("SELECT detalhes FROM audios WHERE msg_uid = ?", (uid,)).fetchone()[0]


def test_campo_protobuf():
    meta = b"\x08\x96\x01" + b"\x11" + b"\0" * 8 + b"\x2a\x03abc" + b"\x2a\x01z"
    assert campo_protobuf(meta, 5) == b"abc"
    assert campo_protobuf(meta, 6) is None
    assert campo_protobuf(b"\x2a\x09ab", 5) is None  # comprimento além do fim
    assert campo_protobuf(b"\xff", 5) is None  # varint truncado
