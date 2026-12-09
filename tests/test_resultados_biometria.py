"""Mesclar vozes e rostos: vetores e recortes, sem grupos nem marcas."""

from __future__ import annotations

import zipfile
from pathlib import Path

from kinsight import resultados
from kinsight.db import now_iso
from tests.resultados_apoio import _alvo, _copia


def _vozes_e_rostos(conn, pasta: Path) -> None:
    import hashlib

    conn.execute(
        "INSERT INTO voz_vetores(audio_id, modelo, vetor, fala_s, situacao, criado_em) VALUES (1,'ecapa',?,4.5,'ok',?)",
        (bytes(range(8)), now_iso()),
    )
    conn.execute(
        "INSERT INTO voz_vetores(audio_id, modelo, vetor, fala_s, situacao, criado_em) VALUES (2,'ecapa',NULL,0.2,"
        "'pouca_fala',?)",
        (now_iso(),),
    )
    conn.execute("INSERT INTO anexos(audio_id, seq, tipo, nome, sha256) VALUES (3, 0, 'imagem', 'a.jpg', 'AA')")
    anexo = conn.execute("SELECT id FROM anexos WHERE audio_id = 3").fetchone()[0]
    crop = b"jpeg-do-recorte"
    sha = hashlib.sha256(crop).hexdigest()
    (pasta / "midia" / "rostos").mkdir(parents=True, exist_ok=True)
    (pasta / "midia" / "rostos" / "r1.jpg").write_bytes(crop)
    cur = conn.execute(
        "INSERT INTO rosto_arquivos(sha256, motor, tipo, status, n_rostos, criado_em) "
        "VALUES ('aa','m','imagem','ok',1,?)",
        (now_iso(),),
    )
    conn.execute("INSERT INTO rosto_origens(arquivo_id, anexo_id) VALUES (?, ?)", (cur.lastrowid, anexo))
    conn.execute(
        "INSERT INTO rostos(arquivo_id, seq, caixa, qualidade, vetor, recorte, recorte_sha256, marca, marcado_por) "
        "VALUES (?,0,'[0,0,1,1]','boa',?,'midia/rostos/r1.jpg',?,'menor','ana')",
        (cur.lastrowid, bytes(range(16)), sha),
    )
    conn.commit()


def test_vozes_e_rostos_levam_vetores_e_recortes_sem_grupos_nem_marcas(banco, tmp_path):
    from kinsight.db import caminho_do_banco

    pasta_a = caminho_do_banco(banco).parent
    banco.execute("INSERT INTO anexos(audio_id, seq, tipo, nome, sha256) VALUES (3, 0, 'imagem', 'a.jpg', 'AA')")
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    banco.execute("DELETE FROM anexos WHERE audio_id = 3")
    _vozes_e_rostos(banco, pasta_a)
    r = resultados.exportar(banco, tmp_path / "s", ["vozes", "rostos"], caso="x")
    assert r["linhas"] == {"vozes": 2, "rostos": 1}
    with zipfile.ZipFile(r["arquivo"]) as zf:
        assert any(n.startswith("rostos_arquivos/") for n in zf.namelist())
    pasta_b = caminho_do_banco(b).parent
    previa = resultados.mesclar(b, r["arquivo"], ["vozes", "rostos"], gravar=False)
    assert previa["por_dominio"]["vozes"]["novos"] == 2 and previa["por_dominio"]["rostos"]["novos"] == 1
    assert not (pasta_b / "midia" / "rostos" / "r1.jpg").exists()  # prévia não grava arquivo
    feito = resultados.mesclar(b, r["arquivo"], ["vozes", "rostos"], gravar=True)
    b.commit()
    avisos = resultados.pendencias(feito["por_dominio"])
    assert len(avisos) == 2 and "Agrupar vozes" in avisos[0] and "Agrupar rostos" in avisos[1]
    assert _alvo(b, "SELECT situacao FROM voz_vetores ORDER BY audio_id")[1][0] == "pouca_fala"
    assert _alvo(b, "SELECT count(*) FROM vozes")[0][0] == 0  # sem grupos: reagrupar é no destino
    rosto = _alvo(b, "SELECT marca, recorte, vetor FROM rostos")[0]
    assert rosto[0] is None and bytes(rosto[2]) == bytes(range(16))  # marca do analista não viaja
    assert (pasta_b / "midia" / "rostos" / "r1.jpg").read_bytes() == b"jpeg-do-recorte"
    assert _alvo(b, "SELECT count(*) FROM rosto_origens")[0][0] == 1
    de_novo = resultados.mesclar(b, r["arquivo"], ["vozes", "rostos"], gravar=True)
    assert de_novo["por_dominio"]["vozes"]["iguais"] == 2 and de_novo["por_dominio"]["rostos"]["iguais"] == 1
    assert _alvo(b, "SELECT count(*) FROM rostos")[0][0] == 1
    assert resultados.pendencias(de_novo["por_dominio"]) == []  # nada novo, nada a agrupar


def test_recorte_que_ja_existe_com_outro_conteudo_nao_e_adotado(banco, tmp_path):
    """O caminho do recorte não leva o motor: um arquivo já no disco do destino era aceito sem conferir e o rosto
    importado passava a apontar para ele com o SHA-256 do pacote."""
    from kinsight.db import caminho_do_banco

    banco.execute("INSERT INTO anexos(audio_id, seq, tipo, nome, sha256) VALUES (3, 0, 'imagem', 'a.jpg', 'AA')")
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    banco.execute("DELETE FROM anexos WHERE audio_id = 3")
    _vozes_e_rostos(banco, caminho_do_banco(banco).parent)
    r = resultados.exportar(banco, tmp_path / "s", ["rostos"], caso="x")
    daqui = caminho_do_banco(b).parent / "midia" / "rostos" / "r1.jpg"
    daqui.parent.mkdir(parents=True)
    daqui.write_bytes(b"recorte de outro motor")
    assert resultados.mesclar(b, r["arquivo"], ["rostos"], gravar=True)["por_dominio"]["rostos"]["novos"] == 1
    assert tuple(_alvo(b, "SELECT recorte, recorte_sha256 FROM rostos")[0]) == (None, None)
    assert daqui.read_bytes() == b"recorte de outro motor"
