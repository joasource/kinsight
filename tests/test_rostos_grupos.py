"""Rostos, etapa 3: agrupamento ("Rosto N"), identidade entre execuções, decisões do analista e sugestões de
identidade (vetores sintéticos gravados direto no banco)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from kinsight.config import Rostos
from kinsight.db import now_iso

DIM = 8
CFG = Rostos()


def _vetor(eixo: int, ruido: float = 0.0, semente: int = 0) -> bytes:
    v = np.zeros(DIM)
    v[eixo] = 1.0
    v += np.random.default_rng(semente).normal(0, ruido, DIM)
    return (v / np.linalg.norm(v)).astype(np.float32).tobytes()


class Caso:
    """Monta exames de rosto: cada arquivo ligado a um anexo novo de um item, ou a uma foto de perfil."""

    def __init__(self, conn):
        self.conn = conn
        self.n = 0
        self.itens = [r[0] for r in conn.execute("SELECT id FROM audios ORDER BY id")]

    def arquivo(
        self,
        rostos: list[tuple],
        *,
        tipo: str = "imagem",
        item: int | None = None,
        foto: str | None = None,
        remetente: str | None = None,
        motor: str = "falso:1",
    ) -> list[int]:
        """``rostos``: (vetor, qualidade[, caixa]). Devolve os ids dos rostos."""
        self.n += 1
        c = self.conn
        aid = c.execute(
            "INSERT INTO rosto_arquivos(sha256, motor, tipo, status, n_rostos, criado_em) VALUES (?,?,?,?,?,?)",
            (f"{self.n:064x}", motor, tipo, "ok", len(rostos), now_iso()),
        ).lastrowid
        if foto:
            fid = c.execute(
                "INSERT INTO fotos_perfil(fonte_id, app, chave) VALUES (1, 'whatsapp', ?)", (foto,)
            ).lastrowid
            c.execute("INSERT INTO rosto_origens(arquivo_id, foto_id) VALUES (?,?)", (aid, fid))
        else:
            audio = item or self.itens[self.n % len(self.itens)]
            if remetente:
                c.execute("UPDATE audios SET remetente = ? WHERE id = ?", (remetente, audio))
            xid = c.execute(
                "INSERT INTO anexos(audio_id, seq, tipo) VALUES (?, (SELECT coalesce(max(seq), 0) + 1 "
                "FROM anexos WHERE audio_id = ?), ?)",
                (audio, audio, tipo),
            ).lastrowid
            c.execute("INSERT INTO rosto_origens(arquivo_id, anexo_id) VALUES (?,?)", (aid, xid))
        ids = []
        for seq, (v, q, *caixa) in enumerate(rostos, start=1):
            ids.append(
                c.execute(
                    "INSERT INTO rostos(arquivo_id, seq, caixa, deteccao, lado_px, qualidade, vetor) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (aid, seq, json.dumps(caixa[0] if caixa else [0.1, 0.1, 0.3, 0.3]), 0.9, 80, q, v),
                ).lastrowid
            )
        c.commit()
        return ids

    def anexo_de(self, rosto_id: int) -> int:
        return self.conn.execute(
            "SELECT o.anexo_id FROM rostos r JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id WHERE r.id = ?",
            (rosto_id,),
        ).fetchone()[0]


@pytest.fixture
def cenario(banco):
    """A em 3 arquivos (e um rosto ruim), B em 2, C só num vídeo (duas trilhas), D sozinho numa foto."""
    k = Caso(banco)
    ids = {"A": [], "B": []}
    for i in range(3):
        ids["A"] += k.arquivo([(_vetor(0, 0.05, i), "boa")])
    ids["A_ruim"] = k.arquivo([(_vetor(0, 0.05, 9), "ruim")])
    for i in range(2):
        ids["B"] += k.arquivo([(_vetor(1, 0.05, 10 + i), "media")])
    ids["C"] = k.arquivo([(_vetor(2, 0.05, 20), "boa"), (_vetor(2, 0.05, 21), "boa")], tipo="video")
    ids["D"] = k.arquivo([(_vetor(3), "boa")])
    return k, ids


def _grupo_de(conn, rosto_id):
    r = conn.execute("SELECT grupo_id FROM rosto_membros WHERE rosto_id = ?", (rosto_id,)).fetchone()
    return r[0] if r else None


def test_agrupar_forma_grupos_de_mais_de_um_arquivo(cenario):
    from kinsight.rostos.agrupamento import agrupar

    k, ids = cenario
    r = agrupar(k.conn, CFG)
    assert r.grupos == 2 and r.rostos == 8 and r.com_grupo == 5 and r.herdados == 0
    ga = {_grupo_de(k.conn, i) for i in ids["A"]}
    gb = {_grupo_de(k.conn, i) for i in ids["B"]}
    assert len(ga) == 1 and len(gb) == 1 and ga != gb and None not in ga
    assert _grupo_de(k.conn, ids["A_ruim"][0]) is None  # ruim fica fora
    assert {_grupo_de(k.conn, i) for i in ids["C"] + ids["D"]} == {None}  # um vídeo só / uma foto só
    g = k.conn.execute("SELECT * FROM rosto_grupos WHERE id = ?", (ga.pop(),)).fetchone()
    assert g["n_rostos"] == 3 and g["n_arquivos"] == 3 and g["capa_id"] in ids["A"] and g["rotulo"].startswith("Rosto")
    # de novo: os mesmos grupos (identidade mantida)
    r2 = agrupar(k.conn, CFG)
    assert r2.herdados == 2 and {_grupo_de(k.conn, i) for i in ids["A"]} == {g["id"]}


def test_decisoes_valem_no_proximo_agrupamento(cenario):
    from kinsight.rostos import grupos as gr
    from kinsight.rostos.agrupamento import agrupar

    k, ids = cenario
    c = k.conn
    agrupar(c, CFG)
    ga, gb = _grupo_de(c, ids["A"][0]), _grupo_de(c, ids["B"][0])
    # tirar um rosto: não volta
    gr.tirar_rosto(c, ids["A"][2], usuario="ana")
    agrupar(c, CFG)
    assert _grupo_de(c, ids["A"][2]) is None and _grupo_de(c, ids["A"][0]) == ga
    # pôr o rosto ruim no grupo: fica
    gr.mover_rosto(c, ids["A_ruim"][0], ga, usuario="ana")
    agrupar(c, CFG)
    assert _grupo_de(c, ids["A_ruim"][0]) == ga
    # fundir: continuam juntos
    gr.fundir(c, gb, ga, usuario="ana")
    assert _grupo_de(c, ids["B"][0]) == ga
    agrupar(c, CFG)
    assert _grupo_de(c, ids["B"][0]) == ga and _grupo_de(c, ids["A"][0]) == ga
    # separar: voltam a ser dois e não se juntam mais
    gr.separar(c, gb, usuario="ana")
    assert _grupo_de(c, ids["B"][0]) == gb
    agrupar(c, CFG)
    assert _grupo_de(c, ids["B"][0]) == gb and _grupo_de(c, ids["A"][0]) == ga
    assert c.execute("SELECT count(*) FROM rosto_separacoes").fetchone()[0] == 1
    # identificar e renomear: ficam
    from kinsight import entidades as ent

    eid = ent.criar(c, "pessoa", "Fulano de Tal", usuario="ana")
    gr.identificar(c, ga, eid, usuario="ana")
    gr.renomear(c, ga, "Homem de barba", usuario="ana")
    agrupar(c, CFG)
    g = c.execute("SELECT * FROM rosto_grupos WHERE id = ?", (ga,)).fetchone()
    assert g["estado"] == "confirmada" and g["entidade_id"] == eid and g["rotulo"] == "Homem de barba"
    assert gr.pessoas_confirmadas(c, ids["A"])[ids["A"][0]] == "Fulano de Tal"
    with pytest.raises(ValueError, match="outra pessoa"):
        gr.fundir(c, ga, gb, usuario="ana")
    # marcar o grupo B como irrelevante: some
    assert gr.marcar_grupo(c, gb, "irrelevante", usuario="ana") == 2
    agrupar(c, CFG)
    assert c.execute("SELECT count(*) FROM rosto_grupos WHERE id = ?", (gb,)).fetchone()[0] == 0
    assert {r[0] for r in c.execute("SELECT marca FROM rostos WHERE id IN (?, ?)", ids["B"])} == {"irrelevante"}
    acoes = {r[0] for r in c.execute("SELECT acao FROM auditoria WHERE acao LIKE 'rosto_%'")}
    assert {
        "rosto_tirar",
        "rosto_mover",
        "rosto_fundir",
        "rosto_separar",
        "rosto_identificar",
        "rosto_renomear",
        "rosto_marcar",
    } <= acoes


def test_grupo_abaixo_do_minimo_depois_de_mover_some(cenario):
    """O analista pôs num grupo um rosto de um grupo de dois; o outro não fica sozinho num "grupo"."""
    from kinsight.rostos import grupos as gr
    from kinsight.rostos.agrupamento import agrupar

    k, ids = cenario
    c = k.conn
    agrupar(c, CFG)
    ga, gb = _grupo_de(c, ids["A"][0]), _grupo_de(c, ids["B"][0])
    gr.mover_rosto(c, ids["B"][0], ga, usuario="ana")
    r = agrupar(c, CFG)
    assert _grupo_de(c, ids["B"][0]) == ga and _grupo_de(c, ids["B"][1]) is None
    assert c.execute("SELECT count(*) FROM rosto_grupos WHERE id = ?", (gb,)).fetchone()[0] == 0
    assert r.grupos == 1 and r.herdados == 1 and r.com_grupo == 4
    # o grupo feito pelo analista fica, mesmo com um rosto só
    gr.mover_rosto(c, ids["B"][0], ga, usuario="ana")
    gid = gr.novo_grupo(c, [ids["B"][1]], usuario="ana")
    agrupar(c, CFG)
    assert _grupo_de(c, ids["B"][1]) == gid


def test_sugestoes_que_concordam_apoiam_e_as_que_conflitam_ficam(cenario):
    """Confirmado pela selfie, o documento com o mesmo nome deixa de ficar pendente; outro nome é conflito."""
    from kinsight import entidades as ent
    from kinsight.rostos import grupos as gr
    from kinsight.rostos.agrupamento import agrupar, relacao

    k, ids = cenario
    c = k.conn
    agrupar(c, CFG)
    ga = _grupo_de(c, ids["A"][0])

    def sug(tipo, telefone=None, nome=None):
        return c.execute(
            "INSERT INTO rosto_sugestoes(grupo_id, tipo, telefone, nome, justificativa, criado_em) "
            "VALUES (?,?,?,?,'x',?)",
            (ga, tipo, telefone, nome, now_iso()),
        ).lastrowid

    selfie = sug("selfie", telefone="5527999990109")
    doc = sug("documento", nome="Teodoro Exemplo Lima")
    outro_doc = sug("documento", nome="Fulano Beltrano")
    outro_tel = sug("perfil", telefone="5511999990000")
    solto = sug("perfil", telefone="5521988887777")
    c.commit()
    beltrano = ent.criar(c, "pessoa", "Beltrano", usuario="ana", ids=[("telefone", "5511999990000")])
    eid = ent.criar(c, "pessoa", "Teodoro Lima", usuario="ana", ids=[("telefone", "5527999990109")])
    gr.identificar(c, ga, eid, usuario="ana", sugestao_id=selfie)
    v = {s["id"]: s for s in gr.ver(c, ga)["sugestoes"]}
    assert v[selfie]["estado"] == "aceita" and v[doc]["estado"] == "aceita"  # nome contido: concorda
    assert v[outro_doc]["estado"] == "sugerida" and v[outro_doc]["relacao"] == "conflita"
    assert v[outro_tel]["relacao"] == "conflita" and v[solto]["relacao"] is None  # número sem dono: não diz
    assert relacao(c, None, "Teodoro Lima", beltrano) == "conflita"
    a = c.execute("SELECT detalhes FROM auditoria WHERE acao = 'rosto_identificar' ORDER BY id DESC").fetchone()[0]
    assert json.loads(a)["aceitas_por_concordar"] == [doc]
    # reagrupar refaz as sugestões não decididas: a que concorda, num grupo identificado, já entra aceita
    c.execute("DELETE FROM rosto_sugestoes WHERE id = ?", (doc,))
    c.commit()
    from kinsight.rostos import agrupamento as ag

    c.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, criado_em) VALUES (?, 'ocr', 't', 'ok', ?, ?)",
        (
            k.anexo_de(ids["A"][0]),
            "REPÚBLICA FEDERATIVA DO BRASIL\nREGISTRO GERAL 1.234\nNOME\nTEODORO EXEMPLO LIMA\nFILIAÇÃO",
            now_iso(),
        ),
    )
    c.commit()
    ag.sugerir(c, CFG)
    novas = [
        s
        for s in gr.ver(c, ga)["sugestoes"]
        if s["tipo"] == "documento" and s["nome"] and s["nome"].startswith("Teodoro")
    ]
    assert novas and all(s["estado"] == "aceita" for s in novas)
    gr.desfazer_identificacao(c, ga, usuario="ana")
    assert {s["estado"] for s in gr.ver(c, ga)["sugestoes"]} == {"sugerida"}


def test_novo_grupo_do_analista(cenario):
    from kinsight.rostos import grupos as gr
    from kinsight.rostos.agrupamento import agrupar

    k, ids = cenario
    gid = gr.novo_grupo(k.conn, ids["C"], rotulo="Cantor", usuario="ana")  # o vídeo único vira grupo pelo analista
    agrupar(k.conn, CFG)
    assert {_grupo_de(k.conn, i) for i in ids["C"]} == {gid}
    v = gr.ver(k.conn, gid)
    assert v["rotulo"] == "Cantor" and len(v["rostos"]) == 2 and all(r["fixo"] for r in v["rostos"])
    assert v["rostos"][0]["origens"][0]["tipo"] == "anexo"


def test_sugestoes_perfil_documento_selfie(cenario):
    from kinsight.rostos import grupos as gr
    from kinsight.rostos.agrupamento import agrupar

    k, ids = cenario
    c = k.conn
    # foto de perfil pequena (ruim) com o rosto de A
    k.arquivo([(_vetor(0, 0.1, 30), "ruim")], foto="5527999990000@s.whatsapp.net")
    # documento: o maior rosto da imagem é o de A; o OCR traz o nome
    doc = k.arquivo([(_vetor(0, 0.1, 31), "media")])
    c.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, criado_em) VALUES (?, 'ocr', 't', 'ok', ?, ?)",
        (
            k.anexo_de(doc[0]),
            "REPÚBLICA FEDERATIVA DO BRASIL\nREGISTRO GERAL 1.234\nNOME\nFULANO DE TAL SOUZA\nFILIAÇÃO",
            now_iso(),
        ),
    )
    # selfies de B (um só rosto, grande) enviadas pelo mesmo número
    grande = [0.2, 0.1, 0.7, 0.8]
    for i in range(2):
        k.arquivo([(_vetor(1, 0.05, 40 + i), "boa", grande)], remetente="5521988887777@s.whatsapp.net")
    c.commit()
    agrupar(c, CFG)
    ga, gb = _grupo_de(c, ids["A"][0]), _grupo_de(c, ids["B"][0])
    sug = {(s["grupo_id"], s["tipo"]): s for s in c.execute("SELECT * FROM rosto_sugestoes")}
    assert sug[(ga, "perfil")]["telefone"] == "5527999990000"
    assert "parecido" in sug[(ga, "perfil")]["justificativa"]
    assert sug[(ga, "documento")]["nome"] == "Fulano De Tal Souza"
    assert sug[(gb, "selfie")]["telefone"] == "5521988887777" and sug[(gb, "selfie")]["apoio"] == 2
    # rejeitada: não volta no próximo agrupamento
    gr.rejeitar_sugestao(c, sug[(ga, "perfil")]["id"], usuario="ana")
    agrupar(c, CFG)
    assert (
        c.execute(
            "SELECT count(*) FROM rosto_sugestoes WHERE grupo_id = ? AND tipo = 'perfil' AND estado = 'sugerida'", (ga,)
        ).fetchone()[0]
        == 0
    )
    assert {s["tipo"] for s in gr.ver(c, ga)["sugestoes"]} == {"documento"}


def test_nome_do_documento():
    from kinsight.rostos.documento import nome_do_documento, parece_documento

    assert nome_do_documento("DEI\n\nnome TEODORO EXEMPLO LIMA\n\nFILIAÇÃO") == "Teodoro Exemplo Lima"
    assert nome_do_documento("sem nome aqui") is None
    assert parece_documento("CARTEIRA NACIONAL DE HABILITAÇÃO") and not parece_documento("vídeo de festa")


def test_faixas():
    from kinsight.rostos.agrupamento import faixa

    assert [faixa(s, CFG) for s in (0.7, 0.5, 0.4, 0.1, None)] == ["alta", "provavel", "fraca", None, None]


def test_motor_misturado_usa_o_principal(banco):
    from kinsight.rostos.agrupamento import agrupar

    k = Caso(banco)
    for i in range(2):
        k.arquivo([(_vetor(0, 0.05, i), "boa")])
    k.arquivo([(_vetor(0, 0.05, 5), "boa")], motor="outro:2")
    r = agrupar(banco, CFG)
    assert r.motor == "falso:1" and r.rostos == 2 and r.grupos == 1


def test_api_grupos(api, rico):
    k = Caso(rico)
    a = [k.arquivo([(_vetor(0, 0.05, i), "boa")])[0] for i in range(3)]
    b = [k.arquivo([(_vetor(1, 0.05, 10 + i), "boa")])[0] for i in range(2)]
    from kinsight.rostos.agrupamento import agrupar

    agrupar(rico, CFG)
    lista = api.get("/api/rostos/grupos").json()
    assert lista["grupos"] == 2 and len(lista["itens"]) == 2 and "centro" not in lista["itens"][0]
    ga, gb = (_grupo_de(rico, x[0]) for x in (a, b))
    v = api.get(f"/api/rostos/grupos/{ga}").json()
    assert len(v["rostos"]) == 3 and v["rostos"][0]["faixa"] == "alta" and "vetor" not in v["rostos"][0]
    r = api.post(f"/api/rostos/grupos/{ga}/identificar", json={"nova_pessoa": "Beltrano"}).json()
    assert r["estado"] == "confirmada" and r["entidade"] == "Beltrano"
    assert api.post(f"/api/rostos/grupos/{gb}/fundir", json={"origem": ga}).status_code == 422  # outra pessoa
    assert api.post(f"/api/rostos/{b[0]}/grupo", json={"grupo_id": None}).json()["grupo"] is None
    assert api.get(f"/api/rostos/{a[0]}/grupo").json()["grupo"]["id"] == ga
    assert api.post("/api/rostos/marcar", json={"rostos": [b[1]], "marca": "nao_e_rosto"}).json()["marcados"] == 1
    assert api.post("/api/rostos/marcar", json={"rostos": [b[1]], "marca": "outra"}).status_code == 422
    anexo = k.anexo_de(a[0])
    assert api.get(f"/api/rostos/anexo/{anexo}").json()["rostos"][0]["pessoa"] == "Beltrano"
    assert api.get("/api/rostos/situacao").json()["agrupamento"]["confirmados"] == 1
    assert api.get("/api/rostos/grupos/9999").status_code == 404


def test_operacao_agrupar_rostos(cfg, inst, caso, banco):
    from kinsight import tarefas
    from kinsight.casos import abrir_caso

    k = Caso(banco)
    for i in range(2):
        k.arquivo([(_vetor(0, 0.05, i), "boa")])
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "agrupar_rostos", {}, usuario="teste", origem="cli")
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    assert fim["estado"] == "concluida", fim
    assert fim["resultado"]["grupos"] == 1


def test_zerar_rostos(cenario):
    from kinsight.controle.produtos import zerar_rostos
    from kinsight.rostos.agrupamento import agrupar

    k, _ = cenario
    agrupar(k.conn, CFG)
    zerar_rostos(k.conn, usuario="admin", motivo="teste")
    assert k.conn.execute("SELECT count(*) FROM rosto_grupos").fetchone()[0] == 0
    assert k.conn.execute("SELECT count(*) FROM rosto_membros").fetchone()[0] == 0
    assert k.conn.execute("SELECT count(*) FROM rostos").fetchone()[0] == 9


def test_painel_e_mesclagem_levam_os_rostos(cenario):
    from kinsight import entidades as ent
    from kinsight.rostos import grupos as gr
    from kinsight.rostos.agrupamento import agrupar
    from kinsight.stats.painel import pessoas

    k, ids = cenario
    c = k.conn
    agrupar(c, CFG)
    ga = _grupo_de(c, ids["A"][0])
    e1 = ent.criar(c, "pessoa", "Fulano", usuario="ana")
    e2 = ent.criar(c, "pessoa", "Fulano da Silva", usuario="ana")
    gr.identificar(c, ga, e1, usuario="ana")
    ent.mesclar(c, e2, e1, usuario="ana")
    assert c.execute("SELECT entidade_id FROM rosto_grupos WHERE id = ?", (ga,)).fetchone()[0] == e2
    c.execute("UPDATE entidades SET alvo = 1 WHERE id = ?", (e2,))
    c.commit()
    p = pessoas(c, "America/Sao_Paulo")
    alvo = next(a for a in p["alvos"] if a["id"] == e2)
    assert alvo["rostos"][0]["id"] == ga and alvo["rostos"][0]["n_arquivos"] == 3
    assert p["fila"]["rostos_sem_identidade"] == 1 and "sugestoes_rosto" in p["fila"]


def test_contrato_decisoes_e_buscas(api, rico):
    """Caminhos que os outros testes não cobrem (fusão, separação, busca de grupo, rosto apagado depois da busca):
    em modo estrito, resposta fora do contrato vira erro 500."""
    from kinsight.rostos.agrupamento import agrupar

    k = Caso(rico)
    a = [k.arquivo([(_vetor(0, 0.05, i), "boa")])[0] for i in range(3)]
    b = [k.arquivo([(_vetor(1, 0.05, 10 + i), "boa")])[0] for i in range(2)]
    k.arquivo([(_vetor(0, 0.1, 30), "ruim")], foto="5527999990000@s.whatsapp.net")
    agrupar(rico, CFG)
    ga, gb = _grupo_de(rico, a[0]), _grupo_de(rico, b[0])

    def ok(r):
        assert r.status_code == 200, r.text
        return r.json()

    sug = ok(api.get("/api/rostos/grupos"))["itens"]
    perfil = next(s for g in sug for s in g["sugestoes"] if s["tipo"] == "perfil")
    assert ok(api.post(f"/api/rostos/sugestoes/{perfil['id']}/rejeitar")) == {"ok": True}
    novo = ok(api.post("/api/rostos/grupos", json={"rostos": [a[2]], "rotulo": "Separado"}))["id"]
    assert any(p["id"] == novo for p in ok(api.get(f"/api/rostos/grupos/{ga}"))["parecidos"])
    assert ok(api.patch(f"/api/rostos/grupos/{ga}", json={"rotulo": "Rosto A"}))["rotulo"] == "Rosto A"
    assert ok(api.post(f"/api/rostos/grupos/{gb}/marcar", json={"marca": "irrelevante"}))["marcados"] == 2
    assert ok(api.post(f"/api/rostos/grupos/{ga}/fundir", json={"origem": novo}))["fundidos"][0]["id"] == novo
    assert ok(api.post(f"/api/rostos/grupos/{novo}/separar"))["estado"] == "sem_identidade"
    assert ok(api.post(f"/api/rostos/grupos/{ga}/identificar", json={"nova_pessoa": "Fulano"}))["entidade"] == "Fulano"
    assert ok(api.post(f"/api/rostos/grupos/{ga}/desfazer"))["estado"] == "sem_identidade"
    assert ok(api.post(f"/api/rostos/{a[0]}/grupo", json={"grupo_id": novo}))["grupo"]["fixo"] == 1

    bg = ok(api.post("/api/rostos/busca", json={"origem": "grupo", "grupo_id": ga, "incluir_membros": True}))
    br = ok(api.post("/api/rostos/busca", json={"origem": "rosto", "rosto_id": a[1]}))
    assert bg["parametros"]["grupo_na_busca"]["id"] == ga and br["parametros"]["grupo_do_rosto"]["id"] == ga
    assert {o["tipo"] for x in bg["resultados"] for o in x["origens"]} == {"anexo", "perfil"}
    rico.execute("DELETE FROM rostos WHERE id = ?", (a[1],))
    rico.commit()
    assert any(x.get("apagado") for x in ok(api.get(f"/api/rostos/buscas/{bg['id']}"))["resultados"])
    assert len(ok(api.get("/api/rostos/buscas"))["itens"]) == 2


@pytest.mark.parametrize(
    ("texto", "nome"),
    [
        ("Nome: Fulana Exemplo da Silva", "Fulana Exemplo Da Silva"),
        ("2 e 1 NOME E SOBRENOME\nFULANA EXEMPLO SILVA\n3 DATA, LOCAL", "Fulana Exemplo Silva"),
        ("NOME FULANA EXEMPLO SILVA DATA DE NASCIMENTO", "Fulana Exemplo Silva"),
        ("NOME SOCIAL\n---\nNOME / NAME\nFULANA EXEMPLO", "Fulana Exemplo"),
        ("PASSAPORTE\nSOBRENOME / SURNAME\nEXEMPLO\nNOME / GIVEN NAMES\nFULANA", "Fulana Exemplo"),
        ("P<BRAEXEMPLO<SILVA<<FULANA<<<<<<<<", "Fulana Exemplo Silva"),
        ("IDBRA0000<<<<<\n000000<<<<\nEXEMPLO<<FULANA<<<<<<<", "Fulana Exemplo"),
        ("NOME\nFILIAÇÃO\nBELTRANO EXEMPLO\nSICRANA EXEMPLO", None),
        ("NOME DO PAI: BELTRANO EXEMPLO", None),
        ("REPÚBLICA FEDERATIVA DO BRASIL\no nome da rua é outro", None),
    ],
)
def test_nome_por_layout(texto, nome):
    from kinsight.rostos.documento import nome_do_documento

    assert nome_do_documento(texto) == nome


def test_tipos_de_documento():
    from kinsight.rostos.documento import nome_na_descricao, parece_documento

    assert parece_documento("CARTEIRA DE TRABALHO DIGITAL") and parece_documento("IDENTIDADE FUNCIONAL")
    assert parece_documento("P<BRAEXEMPLO<<FULANA") and not parece_documento("vou ao trabalho com a carteira")
    assert nome_na_descricao('Documento com o nome "Fulana Exemplo".') == "Fulana Exemplo"
    assert nome_na_descricao("Foto de um documento; o nome está ilegível.") is None


def test_documento_na_sugestao(cenario):
    """A sugestão diz de onde veio, lê o nome das gravadas sem ele e não volta depois de rejeitada."""
    from kinsight.rostos import grupos as gr
    from kinsight.rostos.agrupamento import agrupar

    k, _ = cenario
    c = k.conn
    a = [k.arquivo([(_vetor(0, 0.02, i), "boa")])[0] for i in range(3)]
    anexo = k.anexo_de(a[0])
    agora = now_iso()
    c.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, em_uso, criado_em) "
        "VALUES (?, 'ocr', 'falso', 'ok', ?, 1, ?)",
        (anexo, "CARTEIRA DE IDENTIDADE\nNome: Fulana Exemplo", agora),
    )
    c.commit()
    agrupar(c, CFG)
    gid = c.execute("SELECT grupo_id FROM rosto_membros WHERE rosto_id = ?", (a[0],)).fetchone()[0]
    c.execute("UPDATE rosto_sugestoes SET nome = NULL")  # como as gravadas antes desta regra
    c.commit()
    (s,) = gr.ver(c, gid)["sugestoes"]
    assert s["nome"] is None and s["nome_sugerido"] == "Fulana Exemplo"
    assert s["documento"]["anexo_id"] == anexo and s["documento"]["nome_lido_de"] == "ocr"
    assert c.execute("SELECT nome FROM rosto_sugestoes").fetchone()[0] is None  # consultar não grava
    gr.rejeitar_sugestao(c, s["id"], usuario="analista")
    agrupar(c, CFG)
    assert not gr.ver(c, gid)["sugestoes"]
