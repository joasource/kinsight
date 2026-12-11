"""Refazer sobrescreve: Central (refazer tudo), processar itens com refazer, versões anteriores apagadas, síntese
sem reaproveitar respostas e "Selecionar todos" do Explorador."""

from __future__ import annotations

import json

import pytest

from kinsight import midia, tarefas, transcricao
from kinsight.casos import ler_config
from kinsight.config import get_config
from kinsight.db import now_iso
from kinsight.entidades.resolucao import ConsultaIA
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import planejar
from kinsight.processamento import itens_da_etapa, situacao
from tests.test_api import client, login  # noqa: F401 — fixture
from tests.test_llm import Falso

ANTES = "2026-01-01T00:00:00Z"
H = {"X-Kinsight": "1"}


def _id(conn, iped_id: int) -> int:
    return conn.execute("SELECT id FROM audios WHERE iped_id = ?", (iped_id,)).fetchone()[0]


def _transcricao(conn, audio_id: int, versao: str, texto: str, criado_em: str, suspeita: str | None = None) -> None:
    conn.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, confianca, suspeita, parametros, criado_em) "
        "VALUES (?,?,?,0.9,?,'{}',?)",
        (audio_id, versao, texto, suspeita, criado_em),
    )


def _versoes(conn, audio_id: int) -> set[str]:
    return {r[0] for r in conn.execute("SELECT versao FROM transcricoes WHERE audio_id = ?", (audio_id,))}


# ─── Central: o que "refazer tudo" pega ──────────────────────────────────────


def test_refazer_pega_todos_os_elegiveis(cfg, banco):
    s = situacao(banco, get_config(), ids=True)
    tr = s["transcricao"]
    assert tr["elegiveis"] == len(tr["todos"]) > tr["pendentes"] == 1
    assert set(tr["ids"]) <= set(tr["todos"])
    assert itens_da_etapa(banco, get_config(), ["transcricao"], refazer=True) == (
        sorted(tr["todos"]),
        ["texto"],
        ["audio"],
    )
    # Sem ids, a tela não recebe as listas.
    s = situacao(banco, get_config())
    assert "todos" not in s["transcricao"] and "todas_ids" not in s["sintese"]
    assert all(s[e]["elegiveis"] == 0 for e in ("texto_imagens", "texto_documentos", "fala_videos", "descricao"))


def test_api_lancar_refazer(client, banco):  # noqa: F811
    login(client)
    s = client.get("/api/processamento").json()
    r = client.post("/api/processamento/lancar", json={"etapas": ["transcricao"], "refazer": True}, headers=H)
    assert r.status_code == 200, r.text
    (t,) = r.json()
    assert t["operacao"] == "processar_itens" and t["parametros"]["refazer"] is True
    assert len(t["parametros"]["itens"]) == s["transcricao"]["elegiveis"]
    # Classificação: análise completa sem reaproveitar respostas, depois dos itens.
    r = client.post(
        "/api/processamento/lancar", json={"etapas": ["transcricao", "classificacao"], "refazer": True}, headers=H
    )
    ops = [(x["operacao"], x["parametros"]) for x in r.json()]
    assert [o for o, _ in ops] == ["processar_itens", "analise_llm"]
    assert ops[0][1]["passos"] == ["texto"] and ops[1][1]["reanalisar"] is True and ops[1][1]["conversas"] == []


def test_api_lancar_refazer_sintese(client, banco):  # noqa: F811
    login(client)
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco))
    banco.commit()
    todas = situacao(banco, get_config(), ids=True)["sintese"]["todas_ids"]
    assert todas
    r = client.post("/api/processamento/lancar", json={"etapas": ["sintese"], "refazer": True}, headers=H)
    assert r.status_code == 200, r.text
    (t,) = r.json()
    assert t["operacao"] == "sintese" and t["parametros"]["refazer"] is True
    assert sorted(t["parametros"]["conversas"]) == sorted(todas)


# ─── Transcrição: sobrescrever ───────────────────────────────────────────────


def test_apagar_transcricoes_anteriores(banco):
    a, b, c = _id(banco, 1), _id(banco, 2), _id(banco, 4)
    inicio = now_iso()
    for x in (a, b, c):
        _transcricao(banco, x, "whisper:velho", "antigo", ANTES)
        _transcricao(banco, x, "iped", "original", ANTES)
    _transcricao(banco, a, "whisper:novo", "novo", inicio)
    _transcricao(banco, b, "whisper:novo", "novo", inicio, suspeita="repetição")
    # b segue usando a versão velha (a nova é suspeita e não foi adotada): ela fica.
    banco.execute("UPDATE audios SET transcricao_versao = 'whisper:velho' WHERE id = ?", (b,))
    # c não ganhou versão nova (falhou): nada sai.
    assert transcricao.apagar_anteriores(banco, [a, b, c], inicio) == 1
    assert _versoes(banco, a) == {"iped", "whisper:novo"}
    assert _versoes(banco, b) == {"iped", "whisper:velho", "whisper:novo"}
    assert _versoes(banco, c) == {"iped", "whisper:velho"}


def test_apagar_preserva_avaliacao_as_cegas(banco):
    a = _id(banco, 1)
    _transcricao(banco, a, "whisper:velho", "antigo", ANTES)
    _transcricao(banco, a, "whisper:novo", "novo", now_iso())
    banco.execute(
        "INSERT INTO avaliacoes_transcricao(nome, audio_id, estrato, versao_1, versao_2, ordem, criado_em) "
        "VALUES ('t', ?, 'aleatorio', 'whisper:velho', 'whisper:novo', 1, ?)",
        (a, ANTES),
    )
    assert transcricao.apagar_anteriores(banco, [a], ANTES[:4] + "-12-31T00:00:00Z") == 0
    assert "whisper:velho" in _versoes(banco, a)


def test_adotar_mesma_versao_refeita_troca_o_texto(banco):
    a = _id(banco, 1)
    _transcricao(banco, a, "whisper:x", "primeira", ANTES)
    lim = 0.5
    assert transcricao.adotar(banco, "whisper:x", limiar_confianca=lim, audios=[a])["trocados"] == 1
    # Refeita com o mesmo modelo: grava por cima e o texto em uso acompanha.
    banco.execute("UPDATE transcricoes SET texto = 'segunda' WHERE audio_id = ? AND versao = 'whisper:x'", (a,))
    assert transcricao.adotar(banco, "whisper:x", limiar_confianca=lim, audios=[a])["trocados"] == 1
    assert banco.execute("SELECT transcricao FROM audios WHERE id = ?", (a,)).fetchone()[0] == "segunda"
    # Sem mudança, nada a trocar.
    assert transcricao.adotar(banco, "whisper:x", limiar_confianca=lim, audios=[a])["trocados"] == 0


def test_processar_itens_refazer_apaga_a_anterior(cfg, inst, caso, banco, monkeypatch):
    from kinsight.tarefas import operacoes

    alvo = _id(banco, 1)
    _transcricao(banco, alvo, "whisper:velho", "antigo", ANTES)
    banco.execute(
        "UPDATE audios SET transcricao_versao = 'whisper:velho', transcricao = 'antigo' WHERE id = ?", (alvo,)
    )
    banco.commit()

    def whisper(self, ctx, p):
        for a in p.audios:
            _transcricao(ctx.conn, a, "whisper:falso", "refeito", now_iso())
        ctx.conn.commit()
        return {
            "versao": "whisper:falso",
            "transcritos": len(p.audios),
            "herdados": 0,
            "sem_arquivo": 0,
            "falhas": 0,
            "suspeitas": 0,
            "vazias": 0,
            "horas_audio": 0.0,
            "velocidade": None,
        }

    monkeypatch.setattr(operacoes.TranscreverWhisper, "executar", whisper)
    t = tarefas.criar(
        inst,
        caso,
        banco,
        "processar_itens",
        {"itens": [alvo], "passos": ["texto"], "refazer": True},
        usuario="t",
        origem="cli",
    )
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    res = json.loads(r["resultado"]) if isinstance(r["resultado"], str) else r["resultado"]
    assert res["adotados"] == 1 and res["anteriores_apagadas"] == 1
    assert _versoes(banco, alvo) == {"whisper:falso"}  # o caso já usava a velha (sem cópia do original aqui)
    assert banco.execute("SELECT transcricao FROM audios WHERE id = ?", (alvo,)).fetchone()[0] == "refeito"


# ─── Mídia: sobrescrever ─────────────────────────────────────────────────────


def _anexo(conn, audio_id: int) -> int:
    return conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome) VALUES (?, 99, 'imagem', 'x.jpg')", (audio_id,)
    ).lastrowid


def _extracao(conn, anexo: int, tipo: str, versao: str, status: str, em_uso: int, criado_em: str) -> None:
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, em_uso, criado_em) VALUES (?,?,?,?,'t',?,?)",
        (anexo, tipo, versao, status, em_uso, criado_em),
    )


def _extracoes(conn, anexo: int) -> set[tuple[str, str]]:
    return {(r[0], r[1]) for r in conn.execute("SELECT tipo, versao FROM extracoes WHERE anexo_id = ?", (anexo,))}


def test_apagar_extracoes_anteriores(banco):
    x, y, z = (_anexo(banco, _id(banco, i)) for i in (1, 2, 4))
    inicio = now_iso()
    # x: descrição de um modelo antigo sai; o OCR (outro tipo, não refeito) fica.
    _extracao(banco, x, "descricao", "ollama:velho", "ok", 0, ANTES)
    _extracao(banco, x, "ocr", "tesseract:1", "ok", 1, ANTES)
    _extracao(banco, x, "descricao", "ollama:novo", "ok", 1, inicio)
    # y: a correção do analista fica (e segue em uso).
    _extracao(banco, y, "descricao", "analista", "ok", 1, ANTES)
    _extracao(banco, y, "descricao", "ollama:velho", "ok", 0, ANTES)
    _extracao(banco, y, "descricao", "ollama:novo", "ok", 0, inicio)
    # z: a nova deu erro; a anterior fica.
    _extracao(banco, z, "descricao", "ollama:velho", "ok", 0, ANTES)
    _extracao(banco, z, "descricao", "ollama:novo", "erro", 1, inicio)
    assert midia.apagar_anteriores(banco, [x, y, z], {"descricao"}, inicio) == 2
    assert _extracoes(banco, x) == {("ocr", "tesseract:1"), ("descricao", "ollama:novo")}
    assert _extracoes(banco, y) == {("descricao", "analista"), ("descricao", "ollama:novo")}
    assert ("descricao", "ollama:velho") in _extracoes(banco, z)
    assert midia.apagar_anteriores(banco, [x], set(), inicio) == 0


def test_processar_itens_tipos_restringe_o_texto(cfg, inst, caso, banco, monkeypatch):
    """``tipos`` limita só o passo texto: só o OCR das imagens, sem mexer em PDF, fala e áudios; o refazer apaga só
    as extrações do tipo pedido."""
    from kinsight.tarefas.operacoes import midia as op_midia

    itens = [_id(banco, i) for i in (1, 2, 4)]
    img, doc, vid = itens
    ids = {}
    for audio, tipo in ((img, "imagem"), (doc, "documento"), (vid, "video")):
        ids[tipo] = banco.execute(
            "INSERT INTO anexos(audio_id, seq, tipo, nome) VALUES (?, 98, ?, 'x')", (audio, tipo)
        ).lastrowid
    inicio_falso = ANTES
    for tipo, ext in (("imagem", "ocr"), ("documento", "documento"), ("video", "fala")):
        _extracao(banco, ids[tipo], ext, "motor:velho", "ok", 0, inicio_falso)
    banco.commit()
    chamadas = []

    def falso(ctx, anexos, **kw):
        chamadas.append((sorted({a["tipo"] for a in anexos}), kw))
        # o motor "grava" a nova extração do que recebeu
        for a in anexos:
            if a["tipo"] in kw["tipos_texto"] or (a["tipo"] == "video" and kw["falas"]):
                _extracao(
                    ctx.conn,
                    a["id"],
                    {"imagem": "ocr", "documento": "documento", "video": "fala"}[a["tipo"]],
                    "motor:novo",
                    "ok",
                    1,
                    now_iso(),
                )
        ctx.conn.commit()
        return {}

    monkeypatch.setattr(op_midia, "_processar_midia", falso)
    monkeypatch.setattr(op_midia, "ler_identificadores", lambda ctx: None)
    monkeypatch.setattr(
        op_midia.TranscreverWhisper, "executar", lambda self, ctx, p: pytest.fail("não transcreve áudio")
    )
    # tarefa executada pelo teste não precisa de Whisper nem de tesseract
    t = tarefas.criar(
        inst,
        caso,
        banco,
        "processar_itens",
        {"itens": itens, "passos": ["texto"], "refazer": True, "tipos": ["imagem"]},
        usuario="t",
        origem="cli",
    )
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    ((tipos_vistos, kw),) = chamadas
    assert tipos_vistos == ["imagem"] and kw["tipos_texto"] == {"imagem"} and kw["falas"] is False
    assert _extracoes(banco, ids["imagem"]) == {("ocr", "motor:novo")}
    assert _extracoes(banco, ids["documento"]) == {("documento", "motor:velho")}
    assert _extracoes(banco, ids["video"]) == {("fala", "motor:velho")}


# ─── Síntese: refazer chama a IA de novo ─────────────────────────────────────


class _Prov:
    def __init__(self):
        self.perfil = type("P", (), {"modelo": "m"})()
        self.n = 0

    def gerar(self, mensagens, esquema, nome):
        self.n += 1
        return type("R", (), {"dados": {"n": self.n}, "modelo": "m", "tokens_entrada": 1, "tokens_saida": 1})()


def test_consulta_ia_sem_reaproveitar(banco):
    prov = _Prov()
    msgs = [{"role": "user", "content": "x"}]
    assert ConsultaIA(banco, prov, "sintese_ia")("k", msgs, {}, "n") == {"n": 1}
    assert ConsultaIA(banco, prov, "sintese_ia")("k", msgs, {}, "n") == {"n": 1}  # reaproveitada
    ia = ConsultaIA(banco, prov, "sintese_ia", reusar=False)
    assert ia("k", msgs, {}, "n") == {"n": 2} and ia.chamadas == 1
    # Grava por cima: o próximo pedido idêntico reaproveita a resposta nova.
    assert banco.execute("SELECT count(*) FROM sintese_ia").fetchone()[0] == 1
    assert ConsultaIA(banco, prov, "sintese_ia")("k", msgs, {}, "n") == {"n": 2}


# ─── Explorador: selecionar todos ────────────────────────────────────────────


def test_ids_do_filtro(client, banco):  # noqa: F811
    login(client)
    total = client.get("/api/audios", params={"limit": 1}).json()["total"]
    ids = client.get("/api/audios/ids").json()["ids"]
    assert len(ids) == total == len(set(ids)) > 1
    pend = client.get("/api/audios/ids", params={"pendente": "transcricao"}).json()["ids"]
    assert pend == situacao(banco, get_config(), ids=True)["transcricao"]["ids"]
    r = client.get("/api/audios/ids", params={"q": "pix", "modo": "semantica"})
    assert r.status_code == 400
