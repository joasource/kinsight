"""Montagem comum dos testes do pacote de resultados: o "outro computador" e os resultados da GPU."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from kinsight import resultados
from kinsight.db import connect, copia_seguranca, now_iso


def _copia(conn, destino: Path):
    """O 'outro computador': mesmo caso (mesmas fontes e ids), partindo da mesma cópia do banco."""
    copia_seguranca(conn, destino)
    c = connect(destino)
    return c


def _resultados_de_gpu(conn) -> None:
    """O que o computador com GPU produz: duas versões de transcrição e um OCR/descrição de anexo."""
    for aid, versao, texto in ((1, "whisper:large-v3", "texto um"), (2, "whisper:large-v3", "texto dois")):
        conn.execute(
            "INSERT INTO transcricoes(audio_id, versao, texto, confianca, criado_em) VALUES (?,?,?,?,?)",
            (aid, versao, texto, 0.9, now_iso()),
        )
    conn.execute("INSERT INTO anexos(audio_id, seq, tipo, nome, sha256) VALUES (3, 0, 'imagem', 'a.jpg', 'AA')")
    aid = conn.execute("SELECT id FROM anexos WHERE audio_id = 3").fetchone()[0]
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, criado_em) VALUES (?,?,?,?,?,?)",
        (aid, "ocr", "tesseract:5", "ok", "texto na imagem", now_iso()),
    )
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, criado_em) VALUES (?,?,?,?,?,?)",
        (aid, "descricao", "gpu:x", "sem_arquivo", None, now_iso()),
    )
    conn.commit()


def _preparar(banco, tmp_path):
    """Devolve (A, B, pacote): A tem os resultados; B é a cópia anterior a eles."""
    banco.execute("INSERT INTO anexos(audio_id, seq, tipo, nome, sha256) VALUES (3, 0, 'imagem', 'a.jpg', 'AA')")
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    banco.execute("DELETE FROM anexos WHERE audio_id = 3")
    _resultados_de_gpu(banco)
    r = resultados.exportar(banco, tmp_path / "saida", ["transcricoes", "extracoes"], caso="Caso Teste")
    return banco, b, r


def _alvo(b, sql, *a):
    return b.execute(sql, a).fetchall()


def _item_e_conversa(banco):
    r = banco.execute(
        "SELECT a.id, a.conversa_id, c.jid, ct.numero FROM audios a JOIN conversas c ON c.id = a.conversa_id "
        "JOIN contas ct ON ct.id = c.conta_id WHERE a.id = 1"
    ).fetchone()
    return tuple(r)


def _pacote_com_manifesto(origem: Path, destino: Path, mudar) -> Path:
    """Reescreve o pacote com o manifesto alterado por ``mudar(manifesto) -> manifesto`` (ou outro valor JSON)."""
    with zipfile.ZipFile(origem) as zf:
        m = json.loads(zf.read("manifesto.json"))
        outros = {n: zf.read(n) for n in zf.namelist() if n != "manifesto.json"}
    with zipfile.ZipFile(destino, "w") as zf:
        zf.writestr("manifesto.json", json.dumps(mudar(m)))
        for n, b in outros.items():
            zf.writestr(n, b)
    return destino


def _sem(chave):
    return lambda m: {k: v for k, v in m.items() if k != chave}


MANIFESTOS_INVALIDOS = {
    "nao_e_objeto": lambda m: ["manifesto"],
    "sem_arquivos": _sem("arquivos"),
    "sem_fontes": _sem("fontes"),
    "arquivos_nao_e_dicionario": lambda m: m | {"arquivos": list(m["arquivos"])},
    "arquivo_fora_do_zip": lambda m: m | {"arquivos": m["arquivos"] | {"fantasma.jsonl": {"sha256": "0", "linhas": 1}}},
    "entrada_sem_sha256": lambda m: m | {"arquivos": {n: {"linhas": i["linhas"]} for n, i in m["arquivos"].items()}},
    "fonte_sem_sha256": lambda m: m | {"fontes": [{"arquivo": "x.ufdr"}]},
}
