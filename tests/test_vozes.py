"""Vozes (Etapa 4a): agrupamento, sugestões de titular e contato, conferência, decisões e uso confirmado."""

from __future__ import annotations

import numpy as np
import pytest

from kinsight import vozes as vz
from kinsight.casos import ler_config
from kinsight.config import Vozes
from kinsight.pipeline.blocos import planejar
from kinsight.pipeline.prompt import mensagem_bloco
from kinsight.vozes import agrupamento as ag
from kinsight.vozes.extracao import Vetor, extrair, pendentes

# Quem fala em cada áudio do CSV sintético (ids 1..10): A e B são os titulares; C é o contato da conta A.
FALA = {1: "A", 5: "A", 10: "A", 2: "C", 3: "C", 4: "B", 6: "B", 7: "B", 8: "B", 9: "B"}
BASE = {"A": 0, "B": 1, "C": 2}
CFG = Vozes(min_audios=2)


class ExtratorFalso:
    modelo = "falso"

    def __init__(self, conn):
        self.por_arquivo = {r[1]: r[0] for r in conn.execute("SELECT id, arquivo_local FROM audios")}
        self.rng = np.random.default_rng(0)
        self.chamadas = 0

    def vetor(self, caminho: str) -> Vetor:
        self.chamadas += 1
        v = np.zeros(16)
        v[BASE[FALA[self.por_arquivo[caminho]]]] = 1
        v += self.rng.normal(0, 0.05, 16)
        return Vetor((v / np.linalg.norm(v)).astype(np.float32), 10.0, "ok")


@pytest.fixture
def agrupado(banco, monkeypatch):
    monkeypatch.setattr(ag, "TITULAR_MIN_CONVERSAS", 2)
    ext = ExtratorFalso(banco)
    st = extrair(banco, ext, pendentes(banco, "falso"))
    assert st.ok == 10 and st.herdados == 1 and ext.chamadas == 9  # o espelho (4 e 6) é processado uma vez
    ag.agrupar(banco, CFG, "falso")
    return banco


def _voz(conn, audio_id):
    return conn.execute("SELECT voz_id FROM voz_audios WHERE audio_id = ?", (audio_id,)).fetchone()[0]


def test_agrupar_vetores_separa_falantes_e_descarta_isolados():
    rng = np.random.default_rng(1)
    x = []
    for k in range(3):
        base = np.zeros(8)
        base[k] = 1
        x += [base + rng.normal(0, 0.05, 8) for _ in range(5)]
    solto = np.zeros(8)
    solto[7] = 1
    x.append(solto)
    x = np.array(x) / np.linalg.norm(x, axis=1, keepdims=True)
    rot, sim, centros = ag.agrupar_vetores(x, np.ones(len(x)), 0.5, 3)
    assert len(centros) == 3 and rot[-1] == -1
    assert all(len(set(rot[i : i + 5])) == 1 for i in (0, 5, 10)) and len(set(rot[:15])) == 3
    assert (sim[:15] > 0.9).all()


def test_titular_contato_e_conferencia(agrupado):
    conn = agrupado
    va, vb, vc = _voz(conn, 1), _voz(conn, 4), _voz(conn, 2)
    assert len({va, vb, vc}) == 3 and _voz(conn, 6) == vb
    sug = {(r["voz_id"], r["tipo"]) for r in conn.execute("SELECT * FROM voz_sugestoes")}
    assert (va, "titular") in sug and (vb, "titular") in sug and (vc, "contato") in sug
    contato = conn.execute(
        "SELECT telefone FROM voz_sugestoes WHERE voz_id = ? AND tipo = 'contato'", (vc,)
    ).fetchone()[0]
    assert (
        contato
        == conn.execute(
            "SELECT numero FROM conversas c JOIN audios a ON a.conversa_id = c.id WHERE a.id = 2"
        ).fetchone()[0]
    )
    val = ag.validacao(conn)
    assert len(val) == 2 and all(v["explicado"] == 1.0 for v in val)
    s = vz.situacao(conn)
    assert s["vozes"] == 3 and s["com_voz"] == 10 and s["sugestoes"] == 3


def test_decisoes_sobrevivem_ao_reagrupamento(agrupado):
    from kinsight import entidades as ent

    conn = agrupado
    va, vc = _voz(conn, 1), _voz(conn, 2)
    eid = ent.criar(conn, "pessoa", "Titular A", usuario="ana")
    sug = conn.execute("SELECT id FROM voz_sugestoes WHERE voz_id = ? AND tipo = 'titular'", (va,)).fetchone()[0]
    vz.identificar(conn, va, eid, usuario="ana", sugestao_id=sug)
    vz.tirar_audio(conn, 10, usuario="ana")  # o analista discorda de um áudio
    vz.mover_audio(conn, 3, va, usuario="ana")  # e põe outro na voz A
    de_onde = conn.execute("SELECT voz_id FROM voz_exclusoes WHERE audio_id = 10").fetchone()[0]
    [r] = vz.ver(conn, de_onde)["retirados"]
    assert r["id"] == 10 and r["usuario"] == "ana" and r["criado_em"] and r["voz_atual_id"] is None
    vz.renomear(conn, vc, "Contato da conta A", usuario="ana")
    ag.agrupar(conn, CFG, "falso")  # reagrupar mantém tudo
    assert _voz(conn, 1) == va and _voz(conn, 3) == va and _voz(conn, 2) == vc
    assert conn.execute("SELECT count(*) FROM voz_audios WHERE audio_id = 10").fetchone()[0] == 0
    v = vz.ver(conn, va)
    assert v["estado"] == "confirmada" and v["entidade"] == "Titular A" and "centro" not in v
    assert vz.ver(conn, vc)["rotulo"] == "Contato da conta A"
    assert conn.execute("SELECT estado FROM voz_sugestoes WHERE id = ?", (sug,)).fetchone()[0] == "aceita"
    assert vz.falante(conn, 5)["entidade"] == "Titular A"
    acoes = {r[0] for r in conn.execute("SELECT acao FROM auditoria")}
    assert {"voz_identificar", "voz_tirar_audio", "voz_mover_audio", "voz_renomear"} <= acoes

    # só o confirmado chega à análise por LLM
    f = vz.falantes_confirmados(conn, list(FALA))
    assert set(f) == {1, 3, 5} and set(f.values()) == {"Titular A"}
    itens = {i.audio_id: i for c in planejar(conn).conversas for b in c.blocos for i in b}
    assert itens[5].falante == "Titular A" and itens[4].falante is None
    txt = mensagem_bloco("c", {}, [{"ref": 1, "data": "d", "texto": "t", "falante": itens[5].falante}])
    assert "falante provável, pela voz: Titular A" in txt

    vz.desfazer_identificacao(conn, va, usuario="ana")
    assert vz.falantes_confirmados(conn, list(FALA)) == {}


def test_vozes_na_conversa(agrupado, monkeypatch):
    from kinsight import entidades as ent
    from kinsight.export import texto_conversa

    conn = agrupado
    va, vb, vc = _voz(conn, 1), _voz(conn, 4), _voz(conn, 2)
    conv = conn.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]  # conta A ↔ contato
    d = vz.na_conversa(conn, conv)
    assert d["tipo"] == "individual" and d["total"] == d["com_voz"] == 3 and d["processadas"]
    assert {a: p["voz_id"] for a, p in d["por_audio"].items()} == {1: va, 2: vc, 3: vc}
    papeis = {v["voz_id"]: v["papel"] for v in d["resumo"]}
    assert papeis == {va: "titular", vc: "contato"} and d["resumo"][0]["voz_id"] == va
    assert d["resumo"][1]["n_audios"] == 2 and d["resumo"][1]["amostra"] in (2, 3) and d["atipicas"] == []
    # lado do balão em fonte sem remetente: titular = locutor (dono do backup), o resto = interlocutor
    assert {a: (p["papel"], p["lado"]) for a, p in d["por_audio"].items()} == {
        1: ("titular", "locutor"),
        2: ("contato", "interlocutor"),
        3: ("contato", "interlocutor"),
    }
    assert vz.lado_do_papel("titular_outra") == vz.lado_do_papel("outra") == "interlocutor"

    # a voz do titular da conta B num diálogo da conta A com terceiro: atípica
    monkeypatch.setattr(vz, "ATIPICA_MIN_AUDIOS", 2)
    vz.mover_audio(conn, 3, vb, usuario="ana")
    vz.mover_audio(conn, 2, vb, usuario="ana")
    d = vz.na_conversa(conn, conv)
    b = next(v for v in d["resumo"] if v["voz_id"] == vb)
    assert b["papel"] == "titular_outra" and b["conta_titular"]
    assert [(a["voz_id"], a["leitura"]) for a in d["atipicas"]] == [(vb, "outra_pessoa")]
    assert vz.na_conversa(conn, conv, {2, 3})["atipicas"][0]["leitura"] == "encaminhamento"
    monkeypatch.setattr(vz, "ATIPICA_MIN_AUDIOS", 3)
    assert vz.na_conversa(conn, conv)["atipicas"] == []

    # como "outra" voz (sem ser titular), B é atípica; se o centro dela for o do contato, é "parecida"
    monkeypatch.setattr(vz, "ATIPICA_MIN_AUDIOS", 1)
    vz.mover_audio(conn, 3, vc, usuario="ana")  # o 3 volta ao contato; o 2 fica com B
    conn.execute("UPDATE voz_sugestoes SET estado = 'rejeitada' WHERE voz_id = ? AND tipo = 'titular'", (vb,))
    d = vz.na_conversa(conn, conv)
    papeis = {v["voz_id"]: (v["papel"], v["parecida_com"]) for v in d["resumo"]}
    assert papeis == {va: ("titular", None), vc: ("contato", None), vb: ("outra", None)}
    assert [a["voz_id"] for a in d["atipicas"]] == [vb]
    conn.execute("UPDATE vozes SET centro = (SELECT centro FROM vozes WHERE id = ?) WHERE id = ?", (vc, vb))
    d = vz.na_conversa(conn, conv)
    b = next(v for v in d["resumo"] if v["voz_id"] == vb)
    assert b["parecida_com"]["voz_id"] == vc and b["parecida_com"]["similaridade"] > 0.99 and d["atipicas"] == []

    # grupo: ninguém é atípico; áudio sem voz entra na contagem
    grupo = conn.execute("SELECT conversa_id FROM audios WHERE id = 7").fetchone()[0]
    vz.tirar_audio(conn, 7, usuario="ana")
    g = vz.na_conversa(conn, grupo)
    assert g["tipo"] == "grupo" and g["atipicas"] == [] and g["sem_voz"]["fora_de_grupo"] == 1

    # TXT da conversa: só a voz confirmada sai
    assert "Falante provável" not in texto_conversa(conn, conv)[0]
    vz.identificar(conn, va, ent.criar(conn, "pessoa", "Titular A", usuario="ana"), usuario="ana")
    txt = texto_conversa(conn, conv)[0]
    assert txt.count("Falante provável (voz): Titular A") == 1 and "pista" in txt
    with pytest.raises(KeyError):
        vz.na_conversa(conn, 9999)


def test_sugestao_usa_pessoa_existente_e_mesclar_leva_a_voz(agrupado):
    from kinsight import entidades as ent

    conn = agrupado
    vc = _voz(conn, 2)
    sug = next(s for s in vz.ver(conn, vc)["sugestoes"] if s["tipo"] == "contato")
    assert sug["entidade_id"] is None and sug["nome_sugerido"] is None and sug["candidata"] is None
    # o analista já rotulou o número e há uma pessoa sugerida com esse nome
    conn.execute("UPDATE conversas SET rotulo = 'Fulano de Tal' WHERE numero = ?", (sug["telefone"],))
    eid = ent.criar(conn, "pessoa", "FULANO DE TÁL", usuario="ia", origem="ia", estado="sugerida")
    sug = next(s for s in vz.ver(conn, vc)["sugestoes"] if s["tipo"] == "contato")
    assert sug["nome_sugerido"] == "Fulano de Tal" and sug["candidata"] == {"id": eid, "nome": "FULANO DE TÁL"}

    # confirmar como a pessoa sugerida: ela passa a valer (o telefone entra pela rota, testada na API)
    vz.identificar(conn, vc, eid, usuario="ana", sugestao_id=sug["id"])
    assert conn.execute("SELECT estado FROM entidades WHERE id = ?", (eid,)).fetchone()[0] == "ativa"
    assert vz.falante(conn, 2)["entidade"] == "FULANO DE TÁL"

    # mesclar a pessoa em outra leva a identificação da voz e a sugestão
    outra = ent.criar(conn, "pessoa", "Fulano de Tal Junior", usuario="ana")
    ent.mesclar(conn, outra, eid, usuario="ana")
    assert vz.falante(conn, 2)["entidade"] == "Fulano de Tal Junior"
    assert conn.execute("SELECT entidade_id FROM voz_sugestoes WHERE id = ?", (sug["id"],)).fetchone()[0] == outra
    assert vz.falantes_confirmados(conn, [2, 3]) == {2: "Fulano de Tal Junior", 3: "Fulano de Tal Junior"}
    # identificar com a pessoa mesclada vai para a pessoa de destino
    vz.identificar(conn, _voz(conn, 1), eid, usuario="ana")
    assert vz.falante(conn, 1)["entidade_id"] == outra


def test_pouca_fala_e_arquivo_ilegivel(banco):
    class Ext(ExtratorFalso):
        def vetor(self, caminho):
            aid = self.por_arquivo[caminho]
            if aid == 1:
                return Vetor(None, 1.2, "pouca_fala")
            if aid == 2:
                return Vetor(None, 0.0, "ilegivel")
            return super().vetor(caminho)

    st = extrair(banco, Ext(banco), pendentes(banco, "falso"))
    assert st.pouca_fala == 1 and st.ilegiveis == 1 and st.ok == 8
    assert pendentes(banco, "falso") == []


def test_operacao_e_api(cfg, inst, caso, banco, monkeypatch):
    from fastapi.testclient import TestClient

    from kinsight import tarefas
    from kinsight.auth import criar_usuario
    from kinsight.tarefas.operacoes import transcricao
    from kinsight.vozes import extracao

    class Ext(ExtratorFalso):
        def fechar(self):
            pass

    monkeypatch.setattr(extracao, "Extrator", lambda v, d: Ext(banco))
    monkeypatch.setattr(transcricao, "_cfg_vozes", lambda p=None: (cfg, CFG.model_copy(update={"modelo": "falso"})))
    monkeypatch.setattr(ag, "TITULAR_MIN_CONVERSAS", 2)
    op = transcricao.AgruparVozes()
    assert op.prever(op.Params(), banco, ler_config(banco))["pendentes"] == 10
    r = tarefas.executar(cfg, tarefas.criar(inst, caso, banco, "agrupar_vozes", {}, usuario="t", origem="cli")["id"])
    assert r["estado"] == "concluida", r["erro"]
    assert r["resultado"]["vozes"] == 3 and r["resultado"]["vetores"]["ok"] == 10

    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    from kinsight.api.app import create_app

    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        assert (
            c.post(
                "/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"}
            ).status_code
            == 200
        )
        c.headers.update({"X-Kinsight": "1"})
        d = c.get("/api/vozes").json()
        assert d["vozes"] == 3 and len(d["itens"]) == 3 and d["itens"][0]["amostras"] and "aviso" in d
        vc = _voz(banco, 2)
        sug = next(s for i in d["itens"] for s in i["sugestoes"] if s["tipo"] == "contato")
        v = c.post(f"/api/vozes/{vc}/identificar", json={"sugestao_id": sug["id"], "nova_pessoa": "Contato C"}).json()
        assert v["estado"] == "confirmada" and v["entidade"] == "Contato C"
        eid = v["entidade_id"]
        tel = banco.execute(
            "SELECT valor_norm FROM entidade_ids WHERE entidade_id = ? AND tipo = 'telefone'", (eid,)
        ).fetchone()[0]
        assert tel == sug["telefone"]
        assert c.get("/api/vozes/audio/2").json()["falante"]["entidade"] == "Contato C"
        assert c.post("/api/vozes/audio/2", json={}).json()["falante"] is None
        [fora] = c.get(f"/api/vozes/{vc}").json()["retirados"]  # contrato estrito: confere o modelo
        assert fora["id"] == 2
        assert c.post("/api/vozes/audio/2", json={"voz_id": vc}).json()["falante"]["id"] == vc
        assert c.get(f"/api/vozes/{vc}").json()["retirados"] == []
        c.post("/api/vozes/audio/2", json={})
        assert c.post(f"/api/vozes/{vc}/identificar", json={}).status_code == 400
        assert c.get("/api/vozes/9999").status_code == 404
        conv = banco.execute("SELECT conversa_id FROM audios WHERE id = 2").fetchone()[0]
        nc = c.get(f"/api/conversas/{conv}/vozes").json()
        assert nc["com_voz"] == 2 and nc["sem_voz"]["fora_de_grupo"] == 1 and nc["aviso"]  # o 2 saiu da voz acima
        assert {v["papel"] for v in nc["resumo"]} == {"titular", "contato"}
        assert c.get("/api/conversas/9999/vozes").status_code == 404
        # confirmar a sugestão de titular com uma pessoa já cadastrada leva o telefone para o cadastro dela
        va = _voz(banco, 1)
        st = next(s for s in c.get(f"/api/vozes/{va}").json()["sugestoes"] if s["tipo"] == "titular")
        pid = c.post("/api/entidades", json={"tipo": "pessoa", "nome": "Titular Real"}).json()["id"]
        r = c.post(f"/api/vozes/{va}/identificar", json={"entidade_id": pid, "sugestao_id": st["id"]}).json()
        assert r["entidade"] == "Titular Real"
        assert (
            banco.execute(
                "SELECT count(*) FROM entidade_ids WHERE entidade_id = ? AND tipo = 'telefone' AND valor_norm = ?",
                (pid, st["telefone"]),
            ).fetchone()[0]
            == 1
        )
        from kinsight import entidades as ent

        sid = ent.criar(banco, "pessoa", "Pessoa Sugerida", usuario="ia", origem="ia", estado="sugerida")
        banco.commit()
        assert sid in {e["id"] for e in c.get("/api/entidades", params={"sugeridas": "true"}).json()["itens"]}
        assert sid not in {e["id"] for e in c.get("/api/entidades").json()["itens"]}


def _falante(base: int, variante: int, n: int, rng, dim: int = 24) -> list[np.ndarray]:
    """Áudios de um falante gravados num "microfone" (variante): base comum + desvio próprio + ruído."""
    c = np.zeros(dim)
    c[base] = 1
    c[8 + variante] = 0.5
    return [c + rng.normal(0, 0.04, dim) for _ in range(n)]


def test_fusao_junta_o_mesmo_falante_e_separa_pessoas():
    rng = np.random.default_rng(3)
    x = []
    for k in range(4):  # falante A em 4 microfones
        x += _falante(0, k, 12, rng)
    x += _falante(1, 0, 12, rng)  # falante B, no mesmo microfone que a variante 0 de A
    x = np.array(x) / np.linalg.norm(x, axis=1, keepdims=True)
    rot0, _, frags = ag.agrupar_vetores(x, np.ones(len(x)), 0.9, 3)
    assert len(frags) >= 3  # limiar alto: A fica fragmentado
    peso = np.bincount(rot0[rot0 >= 0], minlength=len(frags))
    grupo = ag.fundir_grupos(frags, 0.72, pesos=peso)
    rot, _, centros, _ = ag.consolidar(x, rot0, grupo, 0.5, 3)
    assert len(centros) == 2
    assert len(set(rot[:48])) == 1 and set(rot[48:]) == {1 - rot[0]}


def test_fundir_grupos_respeita_decisoes():
    c = np.array([[1, 0, 0], [0.95, 0.31, 0], [0, 0, 1], [0, 0.2, 0.98]], float)
    c /= np.linalg.norm(c, axis=1, keepdims=True)
    assert list(ag.fundir_grupos(c, 0.72)) == [0, 0, 1, 1]
    assert len(set(ag.fundir_grupos(c, 0.72, separar={frozenset((0, 1))}))) == 3
    g = ag.fundir_grupos(c, 0.72, juntar=[(0, 2)])  # decisão anterior do analista
    assert g[0] == g[2]


def test_fundir_e_separar_sobrevivem_ao_reagrupamento(agrupado):
    conn = agrupado
    va, vc = _voz(conn, 1), _voz(conn, 2)
    assert [p["id"] for p in vz.parecidas(conn, va, minimo=-1)]  # lista as outras vozes, da mais parecida
    vz.fundir(conn, vc, va, usuario="ana")
    assert _voz(conn, 2) == va and _voz(conn, 3) == va
    assert vc not in {v["id"] for v in vz.listar(conn)}
    assert [f["id"] for f in vz.ver(conn, va)["fundidas"]] == [vc]
    with pytest.raises(ValueError):
        vz.fundir(conn, vc, va, usuario="ana")

    ag.agrupar(conn, CFG, "falso")  # a fusão do analista continua valendo
    assert _voz(conn, 2) == va and _voz(conn, 3) == va and _voz(conn, 1) == va

    vz.separar(conn, vc, usuario="ana")
    assert _voz(conn, 2) == vc and _voz(conn, 3) == vc and _voz(conn, 1) == va
    ag.agrupar(conn, CFG.model_copy(update={"fusao": 0.5}), "falso")
    assert _voz(conn, 2) == vc and _voz(conn, 1) == va  # separadas pelo analista: não voltam a se fundir
    acoes = [r[0] for r in conn.execute("SELECT acao FROM auditoria WHERE acao LIKE 'voz_%' ORDER BY id")]
    assert acoes[-2:] == ["voz_fundir", "voz_separar"]


def test_fundir_voz_de_outra_pessoa_exige_desfazer(agrupado):
    from kinsight import entidades as ent

    conn = agrupado
    va, vc = _voz(conn, 1), _voz(conn, 2)
    vz.identificar(conn, vc, ent.criar(conn, "pessoa", "Contato C", usuario="ana"), usuario="ana")
    with pytest.raises(ValueError):
        vz.fundir(conn, vc, va, usuario="ana")


# ─── Etapa 5: vozes × remetente (fonte com base de mensagens) ───────────────


def _com_remetentes(conn):
    """Remetentes declarados: A e B são os titulares (números das contas); C manda 2, 3 e o 10, que tem a voz de
    A (voz diferente do remetente); o 9 de B está marcado como encaminhado (voz de terceiro)."""
    conta = dict(conn.execute("SELECT a.id, ct.numero FROM audios a JOIN contas ct ON ct.id = a.conta_id"))
    tel = {"A": conta[1], "B": conta[7], "C": "5511977776666"}
    for aid, quem in FALA.items():
        remetente = tel["C"] if aid == 10 else tel[quem]
        conn.execute(
            "UPDATE audios SET remetente = ?, de_titular = ?, encaminhada = ? WHERE id = ?",
            (f"{remetente}@s.whatsapp.net", int(remetente == conta[aid]), int(aid == 9), aid),
        )
    conn.commit()
    return tel


def _confere(conn):
    return dict(conn.execute("SELECT audio_id, confere_remetente FROM voz_audios"))


def test_caso_sem_remetente_nao_muda(agrupado):
    conn = agrupado
    assert set(_confere(conn).values()) == {None}
    assert vz.situacao(conn)["remetentes"] is None and vz.fortes(conn) == []
    assert not conn.execute("SELECT count(*) FROM voz_sugestoes WHERE tipo = 'remetente'").fetchone()[0]


def test_voz_do_remetente_divergencia_e_encaminhado(agrupado, monkeypatch):
    from kinsight.query import Filtros
    from kinsight.vozes import remetentes as rm

    monkeypatch.setattr(rm, "MIN_AUDIOS", 2)
    conn = agrupado
    tel = _com_remetentes(conn)
    ag.sugerir(conn)
    va, vb, vc = _voz(conn, 1), _voz(conn, 4), _voz(conn, 2)
    c = _confere(conn)
    assert c[10] == 0 and c[9] is None and all(c[i] == 1 for i in (1, 2, 3, 4, 5, 6, 7, 8))
    sug = {r["telefone"]: r for r in conn.execute("SELECT * FROM voz_sugestoes WHERE estado = 'sugerida'")}
    # só sugestões por remetente: titular/contato por frequência não são estimados onde há remetente
    assert set(sug) == set(tel.values()) and {r["tipo"] for r in sug.values()} == {"remetente"}
    assert sug[tel["A"]]["voz_id"] == va and sug[tel["A"]]["conta_id"] is not None
    assert (sug[tel["B"]]["voz_id"], sug[tel["B"]]["apoio"], sug[tel["B"]]["total"]) == (vb, 4, 4)  # 9 é encaminhado
    assert (sug[tel["C"]]["voz_id"], sug[tel["C"]]["apoio"], sug[tel["C"]]["total"]) == (vc, 2, 3)

    conf = vz.situacao(conn)["remetentes"]
    assert conf["geral"] == {"confere": 8, "diverge": 1, "fracao": round(8 / 9, 3)}
    assert conf["encaminhados"] == 1 and [d["conversa_id"] for d in conf["conversas"]] == [
        conn.execute("SELECT conversa_id FROM audios WHERE id = 10").fetchone()[0]
    ]
    w, p = Filtros(voz_remetente="diverge").sql("America/Sao_Paulo")
    assert [
        r[0]
        for r in conn.execute(
            f"SELECT a.id FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id "
            f"LEFT JOIN revisoes r ON r.audio_id = a.id WHERE {w}",
            p,
        )
    ] == [10]

    rem = {d["chave"]: d for d in vz.ver(conn, vb)["remetentes"]}
    assert (rem[tel["B"]]["originais"], rem[tel["B"]]["terceiros"]) == (4, 1)
    conv = conn.execute("SELECT conversa_id FROM audios WHERE id = 10").fetchone()[0]
    nc = vz.na_conversa(conn, conv)
    assert nc["por_audio"][10]["confere"] == 0 and nc["divergentes"] == 1 and nc["com_remetente"]

    # mover o áudio para a voz do remetente faz ele conferir
    vz.mover_audio(conn, 10, vc, usuario="t")
    assert _confere(conn)[10] == 1


def test_aceitar_em_lote_so_as_fortes(agrupado, monkeypatch):
    from kinsight.vozes import remetentes as rm

    monkeypatch.setattr(rm, "MIN_AUDIOS", 2)
    monkeypatch.setattr(rm, "FORTE_MIN_AUDIOS", 3)
    conn = agrupado
    tel = _com_remetentes(conn)
    ag.sugerir(conn)
    vb = _voz(conn, 4)
    fortes = vz.fortes(conn)
    # A tem 2 áudios originais e C, 2 de 3: só B é forte
    assert [(f["voz_id"], f["telefone"], f["acao"]) for f in fortes] == [(vb, tel["B"], "cadastrar")]
    feitos = vz.aceitar_fortes(conn, None, usuario="analista")
    assert len(feitos) == 1
    v = conn.execute("SELECT estado, entidade_id FROM vozes WHERE id = ?", (vb,)).fetchone()
    assert v["estado"] == "confirmada"
    assert (
        conn.execute(
            "SELECT count(*) FROM entidade_ids WHERE entidade_id = ? AND tipo = 'telefone' AND valor_norm = ?",
            (v["entidade_id"], tel["B"]),
        ).fetchone()[0]
        == 1
    )
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'voz_aceitar_lote'").fetchone()[0] == 1
    assert vz.fortes(conn) == []
    # a decisão sobrevive a novas sugestões
    ag.sugerir(conn)
    assert (
        conn.execute("SELECT estado FROM voz_sugestoes WHERE voz_id = ? AND tipo = 'remetente'", (vb,)).fetchone()[0]
        == "aceita"
    )


def test_lote_deixa_de_fora_voz_de_dois_remetentes(agrupado, monkeypatch):
    from kinsight.vozes import remetentes as rm

    monkeypatch.setattr(rm, "MIN_AUDIOS", 2)
    monkeypatch.setattr(rm, "FORTE_MIN_AUDIOS", 2)
    conn = agrupado
    tel = _com_remetentes(conn)
    # 7 e 8 (voz de B) passam a vir de outro número: a voz de B é a de dois remetentes
    conn.execute("UPDATE audios SET remetente = '5511955554444@s.whatsapp.net', de_titular = 0 WHERE id IN (7, 8)")
    ag.sugerir(conn)
    vb = _voz(conn, 4)
    assert (
        conn.execute("SELECT count(*) FROM voz_sugestoes WHERE voz_id = ? AND tipo = 'remetente'", (vb,)).fetchone()[0]
        == 2
    )
    assert vb not in {f["voz_id"] for f in vz.fortes(conn)}
    assert tel["A"] in {f["telefone"] for f in vz.fortes(conn)}


def test_leitor_manda_o_lado_pela_voz_so_sem_remetente(agrupado):
    from kinsight.export.leitor.itens import _CAMPOS_ITEM, _FROM_ITEM, _itens

    conn = agrupado
    conv = conn.execute("SELECT conversa_id FROM audios WHERE id = 1").fetchone()[0]

    def lados():
        rows = conn.execute(
            f"SELECT {_CAMPOS_ITEM} {_FROM_ITEM} WHERE a.conversa_id = ? ORDER BY a.id", (conv,)
        ).fetchall()
        return {i["id"]: i.get("lado") for i in _itens(conn, rows, {}, {})}

    por_voz = lados()
    assert por_voz[1] == "locutor" and por_voz[2] == por_voz[3] == "interlocutor"
    conn.execute("DELETE FROM voz_audios WHERE audio_id = 3")
    assert lados()[3] == "neutro"
    # com remetente na fonte a voz só confere: o lado não é decidido por ela
    conn.execute("UPDATE audios SET remetente = '5527999990000@s.whatsapp.net' WHERE id = 2")
    assert set(lados().values()) == {None}


def test_voz_so_e_titular_de_uma_conta_e_avisa_o_que_nao_foi_confirmado(agrupado):
    conn = agrupado
    va, vb = _voz(conn, 1), _voz(conn, 4)
    conta_a = conn.execute(
        "SELECT conta_id FROM voz_sugestoes WHERE voz_id = ? AND tipo = 'titular'", (va,)
    ).fetchone()[0]
    conta_b = conn.execute(
        "SELECT conta_id FROM voz_sugestoes WHERE voz_id = ? AND tipo = 'titular'", (vb,)
    ).fetchone()[0]
    conv_a, conv_b = (
        conn.execute(
            "SELECT min(c.id) FROM conversas c JOIN audios a ON a.conversa_id = c.id WHERE c.conta_id = ?", (c,)
        ).fetchone()[0]
        for c in (conta_a, conta_b)
    )

    antes = vz.na_conversa(conn, conv_b)
    assert antes["titular_confirmado"] is False and not antes["titular_em_varias_contas"]

    # a voz A também é sugerida como titular da conta B, com apoio menor que o dela na conta A
    conn.execute("UPDATE voz_sugestoes SET apoio = 4, total = 4 WHERE voz_id = ? AND tipo = 'titular'", (va,))
    conn.execute(
        "INSERT INTO voz_sugestoes (voz_id, tipo, conta_id, apoio, total, justificativa, criado_em) "
        "VALUES (?, 'titular', ?, 1, 4, 'teste', '2026-01-01')",
        (va, conta_b),
    )
    # na conta B ela perde para a voz B (que segue titular) e vira titular de outra conta; na A segue titular
    rb = vz.na_conversa(conn, conv_b)
    assert {v["voz_id"]: v["papel"] for v in rb["resumo"]}[vb] == "titular"
    ra = vz.na_conversa(conn, conv_a)
    assert {v["voz_id"]: v["papel"] for v in ra["resumo"]}[va] == "titular" and ra["titular_em_varias_contas"]

    # se a conta B só tivesse a voz A (a voz B rejeitada), a sugestão mais fraca não a faz titular dela
    conn.execute("UPDATE voz_sugestoes SET estado = 'rejeitada' WHERE voz_id = ? AND tipo = 'titular'", (vb,))
    rb = vz.na_conversa(conn, conv_b)
    assert all(v["papel"] != "titular" for v in rb["resumo"]) and rb["titular_confirmado"] is None

    # aceitar a sugestão da conta B muda o vencedor: a aceita vale mais que a fração, e a conta A fica sem titular
    conn.execute("UPDATE voz_sugestoes SET estado = 'aceita' WHERE voz_id = ? AND conta_id = ?", (va, conta_b))

    def titular_da(conv):
        c = conn.execute("SELECT id, tipo, numero, conta_id FROM conversas WHERE id = ?", (conv,)).fetchone()
        return vz._titular_e_contato(conn, c, conv)

    _, titular, _, estado = titular_da(conv_b)
    assert titular == va and estado == {"confirmado": True, "em_varias_contas": True}
    assert titular_da(conv_a)[1] is None


def test_um_lado_so_com_dez_audios_e_95_por_cento():
    def audios(loc, inter):
        return {i: {"lado": "locutor" if i < loc else "interlocutor"} for i in range(loc + inter)}

    assert vz._um_lado(audios(0, 9)) is None  # poucos áudios
    assert vz._um_lado(audios(0, 10)) == "interlocutor"
    assert vz._um_lado(audios(20, 0)) == "locutor"
    assert vz._um_lado(audios(1, 19)) == "interlocutor"  # 95%
    assert vz._um_lado(audios(2, 18)) is None


def test_audio_retirado_por_engano_volta_a_voz(agrupado):
    conn = agrupado
    va, vc = _voz(conn, 1), _voz(conn, 2)
    vz.tirar_audio(conn, 1, usuario="ana")
    vz.mover_audio(conn, 1, vc, usuario="ana")  # posto em outra voz depois de retirado
    [r] = vz.ver(conn, va)["retirados"]
    assert r["id"] == 1 and r["voz_atual_id"] == vc and r["voz_atual"]

    vz.mover_audio(conn, 1, va, usuario="ana")  # Devolver
    assert vz.ver(conn, va)["retirados"] == [] and vz.ver(conn, vc)["retirados"] == []
    assert conn.execute("SELECT voz_id, fixo FROM voz_audios WHERE audio_id = 1").fetchone()[:] == (va, 1)
    ag.agrupar(conn, CFG, "falso")
    assert _voz(conn, 1) == va


def test_falantes_em_lote_separa_nome_confirmado_de_rotulo(agrupado):
    from kinsight import entidades as ent

    conn = agrupado
    va, vb = _voz(conn, 1), _voz(conn, 4)
    vz.identificar(conn, va, ent.criar(conn, "pessoa", "Titular A", usuario="ana"), usuario="ana")
    f = vz.falantes(conn, list(FALA))
    assert set(f) == set(FALA)  # todo áudio com voz aparece
    assert f[1] == {
        "voz_id": va,
        "rotulo": conn.execute("SELECT rotulo FROM vozes WHERE id = ?", (va,)).fetchone()[0],
        "pessoa": "Titular A",
    }
    assert f[4]["voz_id"] == vb and f[4]["pessoa"] is None  # sem confirmação: só o rótulo
    assert vz.falantes(conn, [999]) == {}  # áudio sem voz não aparece
    # a regra antiga continua igual: só o confirmado, em qualquer tamanho de lote
    assert vz.falantes_confirmados(conn, list(FALA)) == {a: "Titular A" for a, x in f.items() if x["pessoa"]}
