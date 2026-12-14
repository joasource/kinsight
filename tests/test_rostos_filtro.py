"""Filtro por rosto da Análise: uma busca registrada por rosto, itens filtrados e ordenados pela semelhança (motor
falso: o vetor de cada rosto depende da cor da imagem)."""

from __future__ import annotations

import json

import pytest

from kinsight.query import BASE_FROM, Filtros, filtros_de_parametros
from tests.test_rostos import MotorFalso, midias  # noqa: F401 — fixture
from tests.test_rostos_busca import CFG, _rosto_do_anexo, detectado  # noqa: F401 — fixture


def _itens(conn, f: Filtros) -> list[int]:
    where, p = f.sql("America/Sao_Paulo")
    return [r[0] for r in conn.execute(f"SELECT a.id {BASE_FROM} WHERE {where} ORDER BY a.id", p)]


def _item_do_anexo(conn, anexo_id):
    return conn.execute("SELECT audio_id FROM anexos WHERE id = ?", (anexo_id,)).fetchone()[0]


def test_registra_uma_busca_por_rosto_e_filtra(detectado):  # noqa: F811
    from kinsight.rostos import filtro as fr

    conn, ids, _ = detectado
    vermelho = _rosto_do_anexo(conn, ids["vermelha"])
    [bid] = fr.registrar(conn, CFG, rostos=[vermelho], usuario="ana", motivo="teste")
    param = json.loads(conn.execute("SELECT parametros FROM rosto_buscas WHERE id = ?", (bid,)).fetchone()[0])
    assert param["uso"] == "filtro" and param["conjunto"] == [vermelho]
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'rosto_buscar'").fetchone()[0] == 1
    # o próprio item de origem entra no resultado, com semelhança 1
    origem = _item_do_anexo(conn, ids["vermelha"])
    achados = _itens(conn, Filtros(rostos=[bid]))
    assert origem in achados
    assert fr.notas(conn, [bid], [])[origem] == pytest.approx(1.0, abs=1e-3)
    assert _itens(conn, filtros_de_parametros({"rostos": str(bid)})) == achados
    assert _itens(conn, filtros_de_parametros({"combinado": json.dumps({"f": {"rostos": str(bid)}})})) == achados
    ref = fr.referencias(conn, [bid, 999])
    assert ref["faltam"] == [999] and ref["itens"][0]["rosto_id"] == vermelho and not ref["itens"][0]["cortado"]
    # marcado depois como "não é rosto": sai do filtro sem refazer a busca
    conn.execute("UPDATE rostos SET marca = 'nao_e_rosto' WHERE id = ?", (vermelho,))
    assert origem not in _itens(conn, Filtros(rostos=[bid]))


def test_ao_menos_um_e_todos(detectado):  # noqa: F811
    from kinsight.rostos import filtro as fr

    conn, ids, _ = detectado
    vermelho = _rosto_do_anexo(conn, ids["vermelha"])
    outro = conn.execute(
        "SELECT r.id FROM rostos r JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id "
        "WHERE o.anexo_id IS NOT NULL AND r.id != ? ORDER BY r.id DESC",
        (vermelho,),
    ).fetchone()[0]
    a, b = fr.registrar(conn, CFG, rostos=[vermelho, outro], minimo=0.9, usuario="ana")
    so_a, so_b = set(_itens(conn, Filtros(rostos=[a]))), set(_itens(conn, Filtros(rostos=[b])))
    assert set(_itens(conn, Filtros(rostos=[a, b]))) == so_a | so_b
    assert set(_itens(conn, Filtros(e_rostos=[a, b]))) == so_a & so_b
    assert set(fr.notas(conn, [], [a, b])) == so_a & so_b
    assert set(fr.notas(conn, [a, b], [])) == so_a | so_b


def test_recusas(detectado):  # noqa: F811
    from kinsight.rostos import busca as bs
    from kinsight.rostos import filtro as fr

    conn, ids, _ = detectado
    vermelho = _rosto_do_anexo(conn, ids["vermelha"])
    with pytest.raises(bs.ErroBusca):
        fr.registrar(conn, CFG, rostos=[], usuario="ana")
    with pytest.raises(KeyError):
        fr.registrar(conn, CFG, rostos=[vermelho, 999999], usuario="ana")
    assert conn.execute("SELECT count(*) FROM rosto_buscas").fetchone()[0] == 0  # nada pela metade


def test_foto_externa(detectado):  # noqa: F811
    from kinsight.rostos import busca as bs
    from kinsight.rostos import filtro as fr

    conn, ids, m = detectado
    motor = MotorFalso()
    sha = bs.enviar_foto(conn, motor, m["vermelha"].read_bytes(), "ref.jpg")["sha256"]
    [bid] = fr.registrar(conn, CFG, sha=sha, seqs=[1], motor=motor, nome="ref.jpg", usuario="ana")
    assert _item_do_anexo(conn, ids["vermelha"]) in _itens(conn, Filtros(rostos=[bid]))
    [ref] = fr.referencias(conn, [bid])["itens"]
    assert ref["origem"] == "foto" and ref["tem_recorte"] and "ref.jpg" in ref["descricao"]
    with pytest.raises(bs.ErroBusca):
        fr.registrar(conn, CFG, sha=sha, seqs=[7], motor=motor, usuario="ana")


def test_api(detectado, api):  # noqa: F811
    conn, ids, _ = detectado
    vermelho = _rosto_do_anexo(conn, ids["vermelha"])
    conn.commit()
    r = api.post("/api/rostos/filtro", json={"rostos": [vermelho], "minimo": 0.45})
    assert r.status_code == 200, r.text
    [ref] = r.json()["itens"]
    bid = ref["id"]
    assert api.get(f"/api/rostos/filtro?ids={bid}").json()["itens"][0]["rosto_id"] == vermelho
    q = {"rostos": bid, "ordem": "similaridade", "direcao": "desc", "duplicatas": "todas"}
    lista = api.get("/api/audios", params=q).json()
    notas = [i["semelhanca_rosto"] for i in lista["itens"]]
    assert lista["total"] == len(notas) > 0 and notas == sorted(notas, reverse=True)
    em_ordem = [i["id"] for i in lista["itens"]]
    assert api.get("/api/audios/ids", params=q).json()["ids"] == em_ordem
    pos = api.get("/api/audios/posicao", params=q | {"id": em_ordem[-1]}).json()
    assert pos == {"posicao": len(em_ordem) - 1, "total": len(em_ordem)}
    # em outra ordem a semelhança continua na linha; sem o filtro, "similaridade" é a ordem por data
    assert api.get("/api/audios", params={"rostos": bid}).json()["itens"][0]["semelhanca_rosto"] is not None
    assert api.get("/api/audios", params={"ordem": "similaridade"}).status_code == 200
    assert sum(
        t["n"]
        for t in api.get("/api/audios/facetas", params={"rostos": bid, "duplicatas": "todas"}).json()["campos"]["itens"]
    ) == len(em_ordem)
    assert api.post("/api/rostos/filtro", json={"rostos": [999999]}).status_code == 404
    assert api.post("/api/rostos/filtro", json={"rostos": []}).status_code == 422
