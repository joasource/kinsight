"""Caso portátil (B4): o servidor local mínimo que acompanha o pacote (``servir.py``): só 127.0.0.1, só leitura, só a
pasta do pacote, com o token da sessão e o log de texto."""

from __future__ import annotations

import http.client
import re
import threading
from pathlib import Path

import pytest

from kinsight.export.portatil import servir_pacote as sv


@pytest.fixture
def servidor(tmp_path):
    pasta = tmp_path / "pacote"
    (pasta / "dados").mkdir(parents=True)
    (pasta / "index.html").write_text("<html>pacote</html>", encoding="utf-8")
    (pasta / "dados" / "a.js").write_text("window.K={};", encoding="utf-8")
    (pasta / "dados" / "foto 1.jpg").write_bytes(b"\xff\xd8jpeg")
    (tmp_path / "segredo.txt").write_text("fora do pacote", encoding="utf-8")
    log = sv.Auditoria(tmp_path / "auditoria.log")
    srv, token = sv.criar_servidor(pasta, 0, log)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    porta = srv.server_address[1]
    yield porta, token, tmp_path
    srv.shutdown()
    srv.server_close()


def _pedir(porta, caminho, metodo="GET", host=None, cookie=None, faixa=None):
    c = http.client.HTTPConnection("127.0.0.1", porta, timeout=5)
    cab = {"Host": host or f"127.0.0.1:{porta}"}
    if cookie:
        cab["Cookie"] = cookie
    if faixa:
        cab["Range"] = faixa
    c.request(metodo, caminho, headers=cab)
    r = c.getresponse()
    corpo = r.read()
    c.close()
    return r, corpo


def test_escuta_so_em_loopback(servidor):
    srv, _ = sv.criar_servidor(servidor[2] / "pacote", 0)
    try:
        assert srv.server_address[0] == "127.0.0.1"
    finally:
        srv.server_close()


def test_sem_token_nao_le(servidor):
    porta, _token, _ = servidor
    assert _pedir(porta, "/")[0].status == 403
    assert _pedir(porta, "/?t=errado")[0].status == 403
    assert _pedir(porta, "/dados/a.js", cookie="kinsight_pacote=errado")[0].status == 403


def test_token_na_url_vira_cookie(servidor):
    porta, token, _ = servidor
    r, corpo = _pedir(porta, f"/?t={token}")
    assert r.status == 200 and corpo == b"<html>pacote</html>" and r.getheader("Content-Type").startswith("text/html")
    cookie = r.getheader("Set-Cookie")
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    pedido = re.match(r"(kinsight_pacote=[^;]+)", cookie).group(1)
    r2, corpo2 = _pedir(porta, "/dados/a.js", cookie=pedido)
    assert r2.status == 200 and corpo2 == b"window.K={};" and "javascript" in r2.getheader("Content-Type")
    assert r2.getheader("Set-Cookie") is None and r2.getheader("Cache-Control") == "no-store"
    r3, _ = _pedir(porta, "/dados/foto%201.jpg", cookie=pedido)  # nome com espaço
    assert r3.status == 200 and r3.getheader("Content-Type") == "image/jpeg"


@pytest.mark.parametrize(
    ("faixa", "status", "corpo", "content_range"),
    [
        (None, 200, b"0123456789", None),
        ("bytes=2-4", 206, b"234", "bytes 2-4/10"),
        ("bytes=7-", 206, b"789", "bytes 7-9/10"),
        ("bytes=-3", 206, b"789", "bytes 7-9/10"),
        ("bytes=8-99", 206, b"89", "bytes 8-9/10"),
        ("bytes=10-", 416, b"", "bytes */10"),
        ("bytes=0-1,4-5", 200, b"0123456789", None),
        ("bytes=5-2", 200, b"0123456789", None),
    ],
)
def test_range_para_avancar_o_video(servidor, faixa, status, corpo, content_range):
    porta, token, raiz = servidor
    (raiz / "pacote" / "dados" / "v.mp4").write_bytes(b"0123456789")
    r, recebido = _pedir(porta, f"/dados/v.mp4?t={token}", faixa=faixa)
    assert (r.status, recebido, r.getheader("Content-Range")) == (status, corpo, content_range)
    assert r.getheader("Accept-Ranges") == "bytes" and r.getheader("Content-Security-Policy") == "sandbox"


def test_range_sem_token_nao_le(servidor):
    assert _pedir(servidor[0], "/dados/a.js", faixa="bytes=0-3")[0].status == 403


def test_host_de_fora_e_recusado(servidor):
    porta, token, _ = servidor
    assert _pedir(porta, f"/?t={token}", host="exemplo.com")[0].status == 403
    assert _pedir(porta, f"/?t={token}", host=f"localhost:{porta}")[0].status == 200


def test_so_le_dentro_do_pacote(servidor):
    porta, token, _ = servidor
    for caminho in ("/../segredo.txt", "/dados/../../segredo.txt", "/%2e%2e/segredo.txt", "/dados/", "/nao-existe"):
        assert _pedir(porta, f"{caminho}?t={token}")[0].status == 404, caminho


def test_so_get_e_head_e_o_log(servidor):
    porta, token, raiz = servidor
    r, _ = _pedir(porta, f"/?t={token}", metodo="POST")
    assert r.status == 405 and r.getheader("Allow") == "GET, HEAD"
    r, corpo = _pedir(porta, f"/?t={token}", metodo="HEAD")
    assert r.status == 200 and corpo == b"" and r.getheader("Content-Length") == str(len("<html>pacote</html>"))
    linhas = (raiz / "auditoria.log").read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 1 and re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ  \S+  recusado  POST /", linhas[0])
    assert token not in linhas[0]  # o token não vai para o log


def test_pasta_sem_index_nao_abre(tmp_path, capsys):
    assert sv.main([str(tmp_path), "--sem-navegador"]) == 2


def test_main_registra_abertura_e_fechamento(tmp_path, monkeypatch):
    pasta = tmp_path / "p"
    pasta.mkdir()
    (pasta / "index.html").write_text("x", encoding="utf-8")

    def parar(self, *a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(sv.ThreadingHTTPServer, "serve_forever", parar)
    assert sv.main([str(pasta), "--sem-navegador"]) == 0
    acoes = [linha.split("  ")[2] for linha in (pasta / "auditoria.log").read_text(encoding="utf-8").splitlines()]
    assert acoes == ["abriu", "fechou"]


def test_pacote_leva_o_servir_e_o_verificar_ignora_o_log(tmp_path):
    from kinsight.export.portatil import verificar_pacote as vp

    assert "auditoria.log" in vp.NAO_LISTADOS and Path(sv.__file__).read_text(encoding="utf-8").startswith(
        "#!/usr/bin/env python3"
    )


def test_busca_sem_numpy_da_o_mesmo_resultado(tmp_path, monkeypatch):
    """Sem numpy (o executável da equipe pode não o trazer) a conta em Python puro dá a mesma ordem das notas."""
    import struct

    import numpy as np

    rng = np.random.default_rng(7)
    n, dim = 40, 16
    v = rng.normal(size=(n, dim)).astype(np.float32)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    m = np.clip(np.rint(v * 127), -127, 127).astype(np.int8)
    ids = list(range(1, n + 1))
    corpo = b"".join(struct.pack(f"<{n}i", *x) for x in (ids, [i * 10 for i in ids], [i * 100 for i in ids], [-1] * n))
    arq = tmp_path / "p.vetores"
    arq.write_bytes(sv.MAGIA_VETORES + f'{{"n": {n}, "dim": {dim}}}\n'.encode() + corpo + m.tobytes())
    com = sv.Vetores(arq).buscar(3, None, 0.0)
    monkeypatch.setattr(sv, "np", None)
    sem = sv.Vetores(arq).buscar(3, None, 0.0)
    assert [x["rosto_id"] for x in com] == [x["rosto_id"] for x in sem]
    assert max(abs(a["similaridade"] - b["similaridade"]) for a, b in zip(com, sem, strict=True)) < 0.01
    assert all(x["rosto_id"] != 3 for x in sem)


def test_so_as_paginas_do_pacote_tem_a_politica_ajustada(tmp_path):
    csp = "script-src file: 'sha256-x'; connect-src 'none'"
    (tmp_path / "midia").mkdir()
    for nome in ("index.html", "conversas.html", "midia/conversas.html", "midia/index.html"):
        (tmp_path / nome).write_text(csp, encoding="utf-8")
    assert b"script-src 'self' file:" in sv.pagina_servida(tmp_path, tmp_path / "conversas.html", False)
    assert b"connect-src 'self'" in sv.pagina_servida(tmp_path, tmp_path / "index.html", True)
    assert sv.pagina_servida(tmp_path, tmp_path / "index.html", False) is None
    # anexo apreendido com o mesmo nome de uma página do pacote vai como está
    assert sv.pagina_servida(tmp_path, tmp_path / "midia" / "conversas.html", True) is None
    assert sv.pagina_servida(tmp_path, tmp_path / "midia" / "index.html", True) is None


@pytest.mark.parametrize(
    ("caminho", "esperado"),
    [
        ("index.html", False),
        ("conversas.html", False),
        ("LEIA-ME.html", False),
        ("app/portatil.js", False),
        ("dados/leitor-base.js", False),
        ("midia/laudo.PDF", False),
        ("midia/anexo.html", True),
        ("midia/anexo.HTM", True),
        ("midia/figura.svg", True),
        ("midia/pagina.xhtml", True),
        ("midia/dados.xml", True),
        ("midia/index.html", True),
        ("midia/app/x.js", True),
        ("dados/anexo.html", True),
        ("app/anexo.svg", True),
        ("outro.html", True),
        ("midia/sem-extensao", True),
    ],
)
def test_o_que_veio_do_aparelho_vai_em_sandbox(tmp_path, caminho, esperado):
    assert sv.em_sandbox(tmp_path, tmp_path / caminho) is esperado


def test_o_cabecalho_de_sandbox_sai_na_resposta(servidor):
    porta, token, raiz = servidor
    (raiz / "pacote" / "dados" / "anexo.html").write_text("<script>1</script>", encoding="utf-8")
    r, _ = _pedir(porta, f"/dados/anexo.html?t={token}")
    assert r.status == 200 and r.getheader("Content-Security-Policy") == "sandbox"
    r, _ = _pedir(porta, f"/?t={token}")
    assert r.status == 200 and r.getheader("Content-Security-Policy") is None


# ─── Busca por foto nova ─────────────────────────────────────────────────────


class _Sessao:
    """Sessão ONNX falsa: o detector acha um rosto no meio da imagem, o vetor é sempre o mesmo."""

    def __init__(self, qual):
        self.qual = qual

    def get_inputs(self):
        return [type("E", (), {"name": "x"})()]

    def run(self, _saidas, _entrada):
        import numpy as np

        if self.qual == "vet":
            v = np.zeros((1, 4), np.float32)
            v[0, 0] = 1
            return [v]
        out = []
        for largura in (1, 4, 10):
            for passo in (8, 16, 32):
                out.append(np.zeros(((640 // passo) ** 2 * 2, largura), np.float32))
        meio = (20 * 40 + 20) * 2  # passo 16: a âncora em (320, 320)
        out[1][meio, 0] = 0.9
        out[4][meio] = 8
        out[7][meio] = [-3, -3, 3, -3, 0, 0, -2, 3, 2, 3]
        return out


@pytest.fixture
def com_foto(tmp_path, monkeypatch):
    """Pacote com dois rostos no ``.vetores`` (um igual ao que o motor falso devolve) e modelos falsos ao lado."""
    import hashlib
    import json
    import struct

    pasta = tmp_path / "pacote"
    pasta.mkdir()
    (pasta / "index.html").write_text("<!doctype html>", encoding="utf-8")
    cab = json.dumps({"n": 2, "dim": 4, "motor": sv.MOTOR_DOS_MODELOS}).encode()
    corpo = struct.pack("<8i", 7, 8, 70, 80, 700, 800, -1, -1) + struct.pack("8b", 127, 0, 0, 0, 0, 127, 0, 0)
    (tmp_path / "pacote.vetores").write_bytes(b"KVET1\n" + cab + b"\n" + corpo)
    modelos = tmp_path / "modelos-rostos"
    modelos.mkdir()
    falsos = {}
    for nome in sv.MODELOS:
        (modelos / nome).write_bytes(nome.encode())
        falsos[nome] = hashlib.sha256(nome.encode()).hexdigest()
    monkeypatch.setattr(sv, "MODELOS", falsos)
    log = sv.Auditoria(pasta / "auditoria.log")
    s, token = sv.criar_servidor(pasta, 0, log, fabrica=lambda d, v: (_Sessao("det"), _Sessao("vet")))
    t = threading.Thread(target=s.serve_forever, daemon=True)
    t.start()
    yield s.server_address[1], token, pasta
    s.shutdown()
    s.server_close()


def _post(porta, token, caminho, corpo, cabecalhos=None, cookie=True):
    import http.client

    c = http.client.HTTPConnection("127.0.0.1", porta, timeout=10)
    h = {"X-Kinsight": "1", **(cabecalhos or {})}
    if cookie:
        h["Cookie"] = f"{sv.COOKIE}={token}"
    else:
        caminho += f"?t={token}"
    c.request("POST", caminho, body=corpo, headers=h)
    r = c.getresponse()
    dados = r.read()
    c.close()
    return r.status, dados


def _foto(largura=64, altura=64):
    import struct

    return struct.pack("<II", largura, altura) + bytes(largura * altura * 3)


ROTA_FOTO = "/api/portatil/rostos-da-foto"
SHA = {"X-Kinsight-Sha256": "ab" * 32}


def test_busca_por_foto_acha_o_rosto_do_pacote(com_foto):
    import json

    porta, token, pasta = com_foto
    antes = sorted(p.name for p in pasta.parent.rglob("*"))
    status, dados = _post(porta, token, ROTA_FOTO, _foto(), SHA)
    assert status == 200
    r = json.loads(dados)
    assert [x["seq"] for x in r["rostos"]] == [0] and "vetor" not in r["rostos"][0]
    assert not (pasta / "auditoria.log").exists()  # achar os rostos não é busca: nada no log ainda
    status, dados = _post(
        porta, token, "/api/portatil/buscar-rostos", json.dumps({"foto": r["foto"], "seqs": [0], "motivo": "teste"})
    )
    assert status == 200
    assert [x["rosto_id"] for x in json.loads(dados)["resultados"]] == [7]
    linhas = (pasta / "auditoria.log").read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 1 and "foto sha256 abababababababab rostos 0" in linhas[0]
    # nem a foto nem o vetor dela vão para o disco: a única novidade é o log
    assert sorted(p.name for p in pasta.parent.rglob("*") if p.name != "auditoria.log") == antes


@pytest.mark.parametrize(
    ("corpo", "cabecalhos", "cookie", "esperado"),
    [
        (_foto(), SHA, False, 403),
        (_foto(), {**SHA, "X-Kinsight": "0"}, True, 403),
        (_foto(), {}, True, 422),
        (_foto()[:-1], SHA, True, 422),
        (_foto(8, 8), SHA, True, 422),
    ],
)
def test_foto_recusada(com_foto, corpo, cabecalhos, cookie, esperado):
    porta, token, _ = com_foto
    assert _post(porta, token, ROTA_FOTO, corpo, cabecalhos, cookie)[0] == esperado


def test_foto_grande_demais_e_recusada_pelo_tamanho_declarado(com_foto):
    import http.client

    porta, token, _ = com_foto
    c = http.client.HTTPConnection("127.0.0.1", porta, timeout=10)
    c.putrequest("POST", ROTA_FOTO)
    for k, v in {"X-Kinsight": "1", "Cookie": f"{sv.COOKIE}={token}", "Content-Length": "999999999", **SHA}.items():
        c.putheader(k, v)
    c.endheaders()
    assert c.getresponse().status == 413
    c.close()


def test_foto_desconhecida_ou_rosto_fora_da_foto(com_foto):
    import json

    porta, token, _ = com_foto
    rota = "/api/portatil/buscar-rostos"
    assert _post(porta, token, rota, json.dumps({"foto": "x"}))[0] == 410
    foto = json.loads(_post(porta, token, ROTA_FOTO, _foto(), SHA)[1])["foto"]
    assert _post(porta, token, rota, json.dumps({"foto": foto, "seqs": [5]}))[0] == 422
    assert _post(porta, token, rota, json.dumps({"foto": foto, "rosto_id": 7}))[0] == 422


def test_motivos_para_nao_haver_busca_por_foto(tmp_path, monkeypatch):
    class V:
        motor_do_caso = None

    assert "vetores" in sv.MotorFoto(None, []).motivo
    assert "versão anterior" in sv.MotorFoto(V(), []).motivo
    V.motor_do_caso = "outro"
    assert "outros modelos" in sv.MotorFoto(V(), []).motivo
    V.motor_do_caso = sv.MOTOR_DOS_MODELOS
    assert "Faltam os modelos" in sv.MotorFoto(V(), [tmp_path]).motivo
    for nome in sv.MODELOS:
        (tmp_path / nome).write_bytes(b"trocado")
    assert "não conferem" in sv.MotorFoto(V(), [tmp_path]).motivo


def test_os_modelos_do_servidor_sao_os_do_kinsight():
    from kinsight.rostos.instalacao import MODELOS

    assert sv.MODELOS == MODELOS
    det, vet = (MODELOS[n][:8] for n in ("det_10g.onnx", "w600k_r50.onnx"))
    assert f"insightface:det_10g@{det}+w600k_r50@{vet}" == sv.MOTOR_DOS_MODELOS


def test_o_exportador_leva_os_modelos_so_se_conferem(tmp_path, monkeypatch):
    import hashlib

    from kinsight.export.portatil import vetores_pacote
    from kinsight.rostos import instalacao

    origem, saida = tmp_path / "origem", tmp_path / "saida"
    origem.mkdir(), saida.mkdir()
    falsos = {}
    for nome in list(instalacao.MODELOS):
        (origem / nome).write_bytes(nome.encode())
        falsos[nome] = hashlib.sha256(nome.encode()).hexdigest()
    assert not vetores_pacote.levar_modelos(saida / "pacote", origem)
    assert not (saida / "modelos-rostos").exists()
    for nome, sha in falsos.items():
        monkeypatch.setitem(instalacao.MODELOS, nome, sha)
    assert vetores_pacote.levar_modelos(saida / "pacote", origem)
    assert sorted(p.name for p in (saida / "modelos-rostos").iterdir()) == sorted(falsos)
