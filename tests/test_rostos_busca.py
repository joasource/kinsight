"""Rostos, etapa 4: busca por foto externa, por rosto e por grupo, com registro para a cadeia de custódia (motor
falso: o vetor de cada rosto depende da cor da imagem)."""

from __future__ import annotations

import hashlib
import json

import pytest

from kinsight.config import Rostos
from tests.test_rostos import MotorFalso, _montar, midias  # noqa: F401 — fixture

CFG = Rostos()


@pytest.fixture
def detectado(banco, midias):  # noqa: F811
    from kinsight.rostos import deteccao as dt

    ids = _montar(banco, midias)
    dt.detectar(banco, MotorFalso(), dt.fila(banco))
    return banco, ids, midias


def _rosto_do_anexo(conn, anexo_id):
    return conn.execute(
        "SELECT r.id FROM rostos r JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id WHERE o.anexo_id = ?",
        (anexo_id,),
    ).fetchone()[0]


def test_buscar_foto_registra_e_acha(detectado):
    from kinsight.midia import pasta_do_caso
    from kinsight.rostos import busca as bs

    conn, ids, m = detectado
    motor = MotorFalso()
    dados = m["vermelha"].read_bytes()
    env = bs.enviar_foto(conn, motor, dados, "suspeito.JPG")
    assert env["sha256"] == hashlib.sha256(dados).hexdigest() and len(env["rostos"]) == 1
    foto = pasta_do_caso(conn) / bs.PASTA_BUSCAS / env["sha256"][:2] / f"{env['sha256']}.jpg"
    assert foto.read_bytes() == dados  # guardada como veio
    bid = bs.buscar_foto(
        conn, motor, CFG, env["sha256"], None, bs.Filtros(), nome="suspeito.JPG", usuario="ana", motivo="ofício 12/2026"
    )
    b = bs.ver(conn, bid)
    vermelho = _rosto_do_anexo(conn, ids["vermelha"])
    assert [x["rosto_id"] for x in b["resultados"]] == [vermelho]  # o verde do vídeo não parece
    x = b["resultados"][0]
    assert x["faixa"] == "alta" and x["similaridade"] == pytest.approx(1.0, abs=1e-3)
    # o mesmo conteúdo aparece em dois anexos e na foto de perfil
    assert {o["tipo"] for o in x["origens"]} == {"anexo", "perfil"} and len(x["origens"]) == 3
    assert b["origem"] == "foto" and b["motivo"] == "ofício 12/2026" and b["usuario"] == "ana"
    assert b["sha256"] == env["sha256"] and b["parametros"]["filtros"]["minimo"] == CFG.faixa_fraca
    assert b["por_faixa"] == {"alta": 1, "provavel": 0, "fraca": 0} and "não perícia" in b["aviso"]
    assert bs.caminho(conn, bid, "foto") == foto.resolve() and bs.caminho(conn, bid, "recorte").is_file()
    a = conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'rosto_buscar'").fetchone()[0]
    assert json.loads(a)["sha256"] == env["sha256"]
    assert bs.listar(conn)[0]["id"] == bid
    # a mesma foto de novo: não duplica o arquivo nem re-detecta
    chamadas = motor.chamadas
    bs.enviar_foto(conn, motor, dados, "outra.jpg")
    assert motor.chamadas == chamadas


def test_filtros(detectado):
    from kinsight.rostos import busca as bs

    conn, _, m = detectado
    motor = MotorFalso()
    sha = bs.enviar_foto(conn, motor, m["vermelha"].read_bytes(), "x.jpg")["sha256"]

    def achar(**kw):
        b = bs.ver(conn, bs.buscar_foto(conn, motor, CFG, sha, None, bs.Filtros(**kw), usuario="ana"))
        return b["resultados"]

    assert achar(tipos=["video"]) == []
    so_perfil = achar(tipos=["perfil"])
    assert len(so_perfil) == 1
    conversa = conn.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]
    assert len(achar(conversas=[conversa])) == 1
    assert achar(conversas=[999999]) == []
    assert achar(desde="2999-01-01") == [] and achar(limite=1, minimo=0.99)


def test_foto_sem_rosto_e_motor_diferente(detectado):
    from kinsight.rostos import busca as bs

    conn, _, m = detectado
    sha = bs.enviar_foto(conn, MotorFalso(), m["azul"].read_bytes(), "azul.png")["sha256"]
    with pytest.raises(bs.ErroBusca, match="Nenhum rosto"):
        bs.buscar_foto(conn, MotorFalso(), CFG, sha, None, bs.Filtros(), usuario="ana")
    outro = MotorFalso()
    outro.versao = "outro:9"
    with pytest.raises(bs.ErroBusca, match="outro motor"):
        bs.buscar_foto(conn, outro, CFG, sha, None, bs.Filtros(), usuario="ana")
    with pytest.raises(bs.ErroBusca, match="inválido"):
        bs.buscar_foto(conn, MotorFalso(), CFG, "../../caso", None, bs.Filtros(), usuario="ana")
    with pytest.raises(bs.ErroBusca, match="vazio"):
        bs.enviar_foto(conn, MotorFalso(), b"", "x.jpg")
    assert conn.execute("SELECT count(*) FROM rosto_buscas").fetchone()[0] == 0  # nada registrado


def test_buscar_rosto_e_grupo(detectado):
    from kinsight.rostos import busca as bs
    from kinsight.rostos import grupos as gr

    conn, ids, _ = detectado
    verm, video = _rosto_do_anexo(conn, ids["vermelha"]), _rosto_do_anexo(conn, ids["video"])
    b = bs.ver(conn, bs.buscar_rosto(conn, CFG, video, bs.Filtros(), usuario="ana"))
    assert video not in [x["rosto_id"] for x in b["resultados"]]  # ele mesmo fica de fora
    gid = gr.novo_grupo(conn, [verm], usuario="ana")
    b = bs.ver(conn, bs.buscar_grupo(conn, CFG, gid, bs.Filtros(), usuario="ana"))
    assert b["resultados"] == [] and b["grupo_id"] == gid  # o membro fica de fora
    b = bs.ver(conn, bs.buscar_grupo(conn, CFG, gid, bs.Filtros(), usuario="ana", incluir_membros=True))
    assert [x["rosto_id"] for x in b["resultados"]] == [verm] and b["resultados"][0]["rosto"]["grupo_id"] == gid
    with pytest.raises(KeyError):
        bs.buscar_rosto(conn, CFG, 99999, bs.Filtros(), usuario="ana")


def test_busca_guarda_o_grupo_como_estava(detectado):
    """O registro da busca diz o grupo como era na hora, mesmo que depois seja renomeado, identificado ou desfeito."""
    from kinsight import entidades as ent
    from kinsight.rostos import busca as bs
    from kinsight.rostos import grupos as gr
    from kinsight.rostos.saidas import buscas

    conn, ids, _ = detectado
    verm = _rosto_do_anexo(conn, ids["vermelha"])
    gid = gr.novo_grupo(conn, [verm], rotulo="Homem de boné", usuario="ana")
    bg = bs.buscar_grupo(conn, CFG, gid, bs.Filtros(), usuario="ana")
    br = bs.buscar_rosto(conn, CFG, verm, bs.Filtros(), usuario="ana")
    assert bs.ver(conn, bg)["descricao"] == "grupo Homem de boné, 1 rosto, no momento da busca"
    assert bs.ver(conn, br)["descricao"] == f"rosto #{verm} do caso, do grupo Homem de boné no momento da busca"
    eid = ent.criar(conn, "pessoa", "Fulano de Tal", usuario="ana")
    gr.identificar(conn, gid, eid, usuario="ana")
    gr.renomear(conn, gid, "Fulano", usuario="ana")
    assert bs.ver(conn, bg)["descricao"].endswith("no momento da busca; hoje: Fulano (Fulano de Tal)")
    conn.execute("DELETE FROM rosto_grupos WHERE id = ?", (gid,))
    conn.commit()
    d = {b["id"]: b["descricao"] for b in buscas(conn)}
    assert d[bg] == "grupo Homem de boné, 1 rosto, no momento da busca; o grupo foi desfeito depois"
    assert next(b["descricao"] for b in bs.listar(conn) if b["id"] == br).startswith(f"rosto #{verm} do caso")


def test_caminho_so_dentro_das_buscas(detectado):
    from kinsight.rostos import busca as bs

    conn, _, m = detectado
    motor = MotorFalso()
    sha = bs.enviar_foto(conn, motor, m["vermelha"].read_bytes(), "x.jpg")["sha256"]
    bid = bs.buscar_foto(conn, motor, CFG, sha, None, bs.Filtros(), usuario="ana")
    conn.execute("UPDATE rosto_buscas SET arquivo = '../../caso.db' WHERE id = ?", (bid,))
    assert bs.caminho(conn, bid, "foto") is None


def test_api_busca(api, rico, midias, monkeypatch):  # noqa: F811
    from kinsight.rostos import busca as bs
    from kinsight.rostos import deteccao as dt

    ids = _montar(rico, midias)
    dt.detectar(rico, MotorFalso(), dt.fila(rico))
    motor = MotorFalso()
    monkeypatch.setattr(bs, "motor_da_busca", lambda cfg, base: motor)
    dados = midias["vermelha"].read_bytes()
    r = api.post("/api/rostos/busca/foto?nome=foto.jpg", content=dados)
    assert r.status_code == 200, r.text
    env = r.json()
    assert len(env["rostos"]) == 1
    rec = api.get(f"/api/rostos/busca/foto/{env['sha256']}/1")
    assert rec.status_code == 200 and rec.content[:2] == b"\xff\xd8"
    b = api.post(
        "/api/rostos/busca", json={"origem": "foto", "sha256": env["sha256"], "nome": "foto.jpg", "motivo": "teste"}
    ).json()
    assert b["n_resultados"] == 1 and b["resultados"][0]["faixa"] == "alta"
    assert api.get("/api/rostos/buscas").json()["itens"][0]["id"] == b["id"]
    assert api.get(f"/api/rostos/buscas/{b['id']}").json()["motivo"] == "teste"
    foto = api.get(f"/api/rostos/buscas/{b['id']}/foto")
    assert foto.status_code == 200 and foto.content == dados
    assert api.get(f"/api/rostos/buscas/{b['id']}/recorte").status_code == 200
    rid = rico.execute(
        "SELECT r.id FROM rostos r JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id WHERE o.anexo_id = ?",
        (ids["video"],),
    ).fetchone()[0]
    assert api.post("/api/rostos/busca", json={"origem": "rosto", "rosto_id": rid}).status_code == 200
    assert api.post("/api/rostos/busca", json={"origem": "foto"}).status_code == 400
    assert api.post("/api/rostos/busca", json={"origem": "grupo", "grupo_id": 999}).status_code == 404
    assert api.post("/api/rostos/busca/foto", content=b"").status_code == 422
    assert api.get("/api/rostos/buscas/999").status_code == 404
