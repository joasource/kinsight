"""Arquivos do aparelho sem vínculo com mensagem (UFDR, importação opcional) — dados sintéticos."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.casos import abrir_caso, ler_config
from kinsight.db import now_iso
from kinsight.export import relatorio as rel
from kinsight.export.relatorio.coleta import referencia_origem
from kinsight.ingest.arquivos_aparelho import pasta_do_usuario, tipo_do_arquivo
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr, resumo_ufdr
from kinsight.rede import rede
from kinsight.tarefas.base import operacao
from tests import ufdr_sintetico as sintetico
from tests.test_relatorio import _texto_docx
from tests.ufdr_sintetico import SOLTO_IMG, SOLTOS, SOLTOS_DENTRO, gerar_ufdr

WA = "/data/media/0/Android/media/com.whatsapp/WhatsApp/Media/"


@pytest.mark.parametrize(
    "caminho, chave, rotulo",
    [
        (WA + "WhatsApp Images/a.jpg", "whatsapp/media/whatsapp images", "WhatsApp — imagens"),
        (WA + "WhatsApp Images/Sent/a.jpg", "whatsapp/media/whatsapp images/sent", "WhatsApp — imagens · enviadas"),
        (
            WA + "WhatsApp Images/Private/a.jpg",
            "whatsapp/media/whatsapp images/private",
            "WhatsApp — imagens · privadas (fora da galeria)",
        ),
        # a semana das mensagens de voz não separa a pasta
        (
            WA + "WhatsApp Voice Notes/202409/a.opus",
            "whatsapp/media/whatsapp voice notes",
            "WhatsApp — mensagens de voz",
        ),
        (
            "/sdcard/WhatsApp Business/Media/WhatsApp Business Video/v.mp4",
            "whatsapp business/media/whatsapp business video",
            "WhatsApp Business — vídeos",
        ),
        ("/Armazenamento interno compartilhado/DCIM/Camera/x.jpg", "dcim/camera", "Câmera"),
        ("/sdcard/DCIM/Camera/x.jpg", "dcim/camera", "Câmera"),  # a mesma pasta por outra raiz
        ("/sdcard/Pictures/Screenshots/s.png", "pictures/screenshots", "Capturas de tela"),
        ("/sdcard/Movies/Instagram/v.mp4", "movies/instagram", "Vídeos · Instagram"),
        ("/storage/emulated/0/Download/x.pdf", "download", "Downloads"),
    ],
)
def test_pastas_do_usuario(caminho, chave, rotulo):
    p = pasta_do_usuario(caminho)
    assert p is not None and (p.chave, p.rotulo) == (chave, rotulo)


@pytest.mark.parametrize(
    "caminho",
    [
        "/sdcard/Pictures/.thumbnails/1.jpg",
        "/sdcard/Movies/.thumbnails/1.jpg",
        "/apps/com.whatsapp/f/Stickers/x.webp",
        WA + "WhatsApp Stickers/x.webp",
        WA + "WhatsApp Profile Photos/x.jpg",
        "/sdcard/Android/data/com.kwai.video/cache/x.png",
        "/sdcard/Download/diario.pdf/img1.jpg",  # imagem de dentro de um PDF
        "/apps/com.facebook.orca/r/app_ras_blobs/FacebookEmoji.ttf/1.png",
        "/comprovante.pdf",
    ],
)
def test_fora_das_pastas_do_usuario(caminho):
    assert pasta_do_usuario(caminho) is None


def test_tipo_do_arquivo():
    assert [tipo_do_arquivo(n) for n in ("a.JPG", "b.opus", "c.mp4", "d.pdf", "e.apk", "f.db")] == [
        "imagem",
        "audio",
        "video",
        "documento",
        None,
        None,
    ]


def _importar(conn, ufdr: Path, pasta: Path, *, arquivos: bool, fonte_id: int | None = None):
    if fonte_id is None:
        fonte_id = conn.execute(
            "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (str(ufdr), now_iso())
        ).lastrowid
    res, _ = ingerir_ufdr(
        conn,
        ufdr,
        fonte_id=fonte_id,
        pasta_midia=pasta,
        timezone="America/Sao_Paulo",
        gap_sessao_min=60,
        arquivos_aparelho=arquivos,
    )
    return fonte_id, res


def test_sem_a_opcao_nada_muda(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u", soltos=True)
    _, res = _importar(conn, ufdr, tmp_path / "m", arquivos=False)
    assert res.arquivos_aparelho is None
    assert conn.execute("SELECT count(*) FROM audios WHERE app = 'aparelho'").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM conversas WHERE tipo = 'arquivos'").fetchone()[0] == 0


def test_importar_com_a_opcao(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u", soltos=True)
    _, base = _importar(conn, ufdr, tmp_path / "m0", arquivos=False)
    conn.execute("DELETE FROM audios")
    _, res = _importar(conn, ufdr, tmp_path / "m", arquivos=True)
    r = res.arquivos_aparelho
    assert r["incluidos"] == r["copiados"] == SOLTOS_DENTRO and r["hash_divergente"] == 0 and r["apagados"] == 1
    assert r["em_mensagens"] == 4  # áudios, imagem e PDF anexos de mensagens não entram de novo
    assert r["no_relatorio"] == 9 + len(SOLTOS)
    assert r["fora"] == {"fora das pastas do usuário": 9, "tipo de arquivo não incluído": 1, "sem conteúdo no UFDR": 1}
    assert r["por_pasta"] == {
        "WhatsApp — imagens": 1,
        "WhatsApp — imagens · enviadas": 1,
        "WhatsApp — mensagens de voz": 1,
        "Câmera": 1,
        "Capturas de tela": 1,
        "Downloads": 1,
    }
    # contas e conversas reais não mudam
    assert (res.contas, res.conversas, res.mensagens) == (base.contas, base.conversas, base.mensagens)

    conv = conn.execute("SELECT * FROM conversas WHERE tipo = 'arquivos' AND nome = 'Câmera'").fetchone()
    assert conv["jid"] == "arquivos:dcim/camera" and conv["app"] == "aparelho"
    ct = conn.execute("SELECT * FROM contas WHERE id = ?", (conv["conta_id"],)).fetchone()
    assert ct["numero"] == "aparelho:350000000000001" and ct["app"] == "aparelho"

    wa = conn.execute("SELECT * FROM audios WHERE origem_id = 's-wa'").fetchone()
    assert (wa["tipo"], wa["app"], wa["decodificador"], wa["estado_origem"], wa["deleted"]) == (
        "imagem",
        "aparelho",
        "arquivo",
        "Deleted",
        1,
    )
    assert wa["remetente"] is None and wa["de_titular"] is None and wa["msg_uid"] is None
    assert (wa["ts_utc"], wa["ts_fonte"], wa["ts_local"]) == (
        "2024-03-01T10:00:00Z",
        "arquivo_modificado",
        "2024-03-01 07:00:00",
    )
    assert wa["hash_ok"] == 1 and Path(wa["arquivo_local"]).read_bytes() == SOLTO_IMG
    det = json.loads(wa["detalhes"])
    assert det["arquivo_aparelho"]["pasta"] == "WhatsApp — imagens" and det["origem"][0]["arquivo"].endswith(
        "IMG-20240301-WA0009.jpg"
    )
    an = conn.execute("SELECT * FROM anexos WHERE audio_id = ?", (wa["id"],)).fetchall()
    assert len(an) == 1 and an[0]["vinculo"] == "arquivo" and an[0]["hash_ok"] == 1 and an[0]["membro"]
    ptt = conn.execute("SELECT * FROM audios WHERE origem_id = 's-ptt'").fetchone()
    assert ptt["tipo"] == "audio" and ptt["status_transcricao"] == "pendente"
    assert (
        conn.execute(
            "SELECT count(*) FROM audios WHERE origem_id IN ('s-thumb', 's-app', 's-dentro', 's-stk', "
            "'s-apk', 's-falta')"
        ).fetchone()[0]
        == 0
    )


def test_reimportar_nao_duplica(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u", soltos=True)
    fid, _ = _importar(conn, ufdr, tmp_path / "m", arquivos=True)
    n = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    _importar(conn, ufdr, tmp_path / "m", arquivos=True, fonte_id=fid)
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == n
    assert conn.execute("SELECT count(*) FROM conversas WHERE tipo = 'arquivos'").fetchone()[0] == 6


def _sem_hash(monkeypatch, soltos: list) -> None:
    """Arquivos soltos sem SHA-256 no relatório (os anexos das mensagens seguem com o deles)."""
    original = sintetico.arquivo_xml
    ids = {x[0] for x in soltos}

    def sem(fid, *args):
        xml = original(fid, *args)
        return re.sub(r'<item name="SHA256">.*?</item>', "", xml) if fid in ids else xml

    monkeypatch.setattr(sintetico, "arquivo_xml", sem)
    monkeypatch.setattr(sintetico, "SOLTOS", soltos)


def _copia_da_primeira(mesmo_membro: bool) -> list:
    """O ``s-sent`` com o conteúdo do ``s-wa``, no mesmo membro do ZIP ou num membro próprio."""
    wa, sent = sintetico.SOLTOS[0], sintetico.SOLTOS[1]
    copia = (sent[0], sent[1], wa[2] if mesmo_membro else sent[2], wa[3], sent[4], sent[5] and not mesmo_membro)
    return [wa, copia, *sintetico.SOLTOS[2:]]


def _locais(conn) -> dict[str, str]:
    return {r[0]: r[1] for r in conn.execute("SELECT origem_id, arquivo_local FROM audios WHERE app = 'aparelho'")}


@pytest.mark.parametrize("mesmo_membro", [True, False])
def test_copia_sem_hash_nao_apaga_arquivo_de_item(conn, tmp_path, monkeypatch, mesmo_membro):
    _sem_hash(monkeypatch, _copia_da_primeira(mesmo_membro))
    _, res = _importar(conn, gerar_ufdr(tmp_path / "u", soltos=True), tmp_path / "m", arquivos=True)
    locais = _locais(conn)
    assert "s-sent" not in locais and res.arquivos_aparelho["fora"]["cópia de outro arquivo incluído (mesmo conteúdo)"]
    assert all(Path(x).is_file() for x in locais.values())
    if not mesmo_membro:  # a cópia descartada não fica sobrando na pasta do caso
        assert not list((tmp_path / "m").rglob("IMG-20240301-WA0010.jpg"))


def test_reimportar_mantem_as_duas_copias_que_ja_eram_item(conn, tmp_path, monkeypatch):
    fid, _ = _importar(conn, gerar_ufdr(tmp_path / "u", soltos=True), tmp_path / "m", arquivos=True)
    assert "s-sent" in _locais(conn)
    _sem_hash(monkeypatch, _copia_da_primeira(False))
    _importar(conn, gerar_ufdr(tmp_path / "u2", soltos=True), tmp_path / "m", arquivos=True, fonte_id=fid)
    locais = _locais(conn)
    assert "s-sent" in locais and all(Path(x).is_file() for x in locais.values())


def test_previa_conta_o_teto(conn, tmp_path):
    r = resumo_ufdr(gerar_ufdr(tmp_path / "u", soltos=True), conn)["arquivos_aparelho"]
    # antes de ler as mensagens, os anexos (2 áudios, imagem, PDF) ainda contam
    assert r["teto"] and r["incluidos"] == SOLTOS_DENTRO + 4


def test_rede_ignora_arquivos(conn, tmp_path):
    _importar(conn, gerar_ufdr(tmp_path / "u", soltos=True), tmp_path / "m", arquivos=True)
    g = rede(conn, "America/Sao_Paulo")
    ids = {n["id"] for n in g["nos"]}
    assert not [i for i in ids if "aparelho" in i or "arquivos" in i]


def _docx(conn, base: Path) -> str:
    r = rel.gerar(conn, ler_config(conn), "C", base, usuario="ana")
    return _texto_docx(base / r["nome"] / "relatorio.docx")


def test_operacao_complementa_fonte_e_relatorio(cfg, inst, caso, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u", soltos=True)
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr)}, usuario="ana", origem="cli")
    finally:
        conn.close()
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    conn = abrir_caso(caso)
    try:
        fid = conn.execute("SELECT id FROM fontes").fetchone()[0]
        assert conn.execute("SELECT count(*) FROM audios WHERE app = 'aparelho'").fetchone()[0] == 0
        # relatório sem os arquivos: a limitação fica declarada
        texto = _docx(conn, tmp_path / "r1")
        assert "não foram importados nem examinados" in texto
        prev = operacao("importar_arquivos_aparelho")
        r = prev.prever(prev.Params(fonte_id=fid), conn, ler_config(conn))
        assert r["incluidos"] == SOLTOS_DENTRO and r["em_mensagens"] == 4 and not r["teto"]
        t = tarefas.criar(
            inst, caso, conn, "importar_arquivos_aparelho", {"fonte_id": fid}, usuario="ana", origem="cli"
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    conn = abrir_caso(caso)
    try:
        f = conn.execute("SELECT * FROM fontes").fetchone()
        reg = json.loads(f["parametros"])["arquivos_aparelho"]
        assert reg["incluidos"] == SOLTOS_DENTRO and reg["importado_por"] == "ana" and reg["regras"]
        assert f["itens"] == conn.execute("SELECT count(*) FROM audios").fetchone()[0]
        assert (
            conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'arquivos_aparelho_importar'").fetchone()[0] == 1
        )
        a = conn.execute(
            "SELECT a.*, f.tipo AS fonte_tipo, f.sha256 AS fonte_sha256, f.caminho AS fonte_caminho, "
            "f.rotulo AS fonte_rotulo FROM audios a JOIN fontes f ON f.id = a.fonte_id "
            "WHERE origem_id = 's-cam'"
        ).fetchone()
        assert Path(a["arquivo_local"]).is_relative_to(caso.pasta / "midia" / f"f{fid}")
        ref = dict(referencia_origem(dict(a)))
        assert ref["Caminho no aparelho"].endswith("DCIM/Camera/VID_20240302_101010.mp4")
        assert ref["Pasta"] == "Câmera" and ref["Vínculo com mensagem"].startswith("nenhum")
        texto = _docx(conn, tmp_path / "r2")
        assert f"Outros {SOLTOS_DENTRO} arquivos, das pastas do usuário" in texto
        assert "a data deles é a do sistema de arquivos (modificação ou criação), que muda com cópia" in texto
    finally:
        conn.close()


def test_data_sem_fuso_usa_o_atributo():
    """Relatórios reais: texto sem fuso, fuso só em formattedTimestamp (sem ele, a data seria descartada)."""
    from xml.etree import ElementTree as ET

    from kinsight.ingest.ufdr import NS, _arquivo

    el = ET.fromstring(
        f'<file xmlns="{NS[1:-1]}" path="/sdcard/DCIM/Camera/a.jpg" id="x" size="1"><accessInfo>'
        '<timestamp name="CreationTime" format="DateTimeOnly" formattedTimestamp="2023-05-08T16:26:25+00:00">'
        "2023-05-08T16:26:25.000</timestamp></accessInfo></file>"
    )
    a = _arquivo(el)
    assert a.criado is not None and a.criado.isoformat() == "2023-05-08T16:26:25+00:00" and a.modificado is None
