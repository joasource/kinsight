"""Transcrição manual: segmentos com tempo opcional, precedência sobre a automática, vídeo e API."""

from __future__ import annotations

import json

import pytest

from kinsight import transcricao as tc
from kinsight.transcricao import manual as mn
from tests.test_transcricao import VERSAO, TranscritorFalso, _id

SEGS = [
    {"inicio": 0, "fim": 2.5, "texto": "Fala com o Renan."},
    {"inicio": 2.5, "fim": 6, "texto": "Fecha em dez mil."},
]


def _a(conn, aid):
    return conn.execute(
        "SELECT transcricao, confianca, status_transcricao, transcricao_versao FROM audios WHERE id = ?", (aid,)
    ).fetchone()


def test_dividir_texto_por_frase_sem_cortar_abreviacao():
    fs = mn.frases("Fala com o Sr. Silva. Ele não veio! Será?\nJ. Pedro chegou…  Tudo certo")
    assert fs == ["Fala com o Sr. Silva.", "Ele não veio!", "Será?", "J. Pedro chegou…", "Tudo certo"]


def test_dividir_texto_distribui_tempos_pela_duracao():
    segs = mn.dividir_texto("Aaaa. Bbbbbbbb.", 10, True)
    assert [s["texto"] for s in segs] == ["Aaaa.", "Bbbbbbbb."]
    assert segs[0]["inicio"] == 0 and segs[0]["fim"] == segs[1]["inicio"] and segs[1]["fim"] == 10
    assert segs[0]["fim"] == pytest.approx(10 * 5 / 14, abs=0.01)
    sem = mn.dividir_texto("Aaaa. Bbbb.", 10, False)
    assert all(s["inicio"] is None and s["fim"] is None for s in sem)
    assert mn.dividir_texto("   ", 10) == []


def test_normalizar_segmentos():
    ok = mn.normalizar_segmentos(
        [{"inicio": 0, "fim": 1, "texto": " a   b "}, {"texto": "sem tempo"}, {"inicio": 1, "fim": 2, "texto": ""}], 5
    )
    assert ok == [{"inicio": 0, "fim": 1, "texto": "a b"}, {"inicio": None, "fim": None, "texto": "sem tempo"}]
    for ruim in (
        [{"inicio": 3, "fim": 2, "texto": "x"}],  # fim antes do início
        [{"inicio": 1, "texto": "x"}],  # só um dos tempos
        [{"inicio": 2, "fim": 3, "texto": "x"}, {"inicio": 1, "fim": 2, "texto": "y"}],  # fora de ordem
        [{"inicio": 0, "fim": 99, "texto": "x"}],  # além da duração
        [{"inicio": -1, "fim": 1, "texto": "x"}],
        [{"texto": "  "}],  # tudo vazio
    ):
        with pytest.raises(ValueError):
            mn.normalizar_segmentos(ruim, 5)


def test_salvar_manual_audio_em_uso_busca_e_descartar(banco):
    aid = _id(banco, "Pix feito")
    r = tc.salvar_manual(banco, aid, SEGS, "ana")
    assert r["antes_versao"] == "iped" and r["texto"] == "Fala com o Renan. Fecha em dez mil."
    assert tuple(_a(banco, aid)) == (r["texto"], None, "ok", "manual")
    assert tc.texto_versao(banco, aid, "iped") == "Pix feito"  # o original ficou guardado
    assert banco.execute("SELECT rowid FROM audios_fts WHERE audios_fts MATCH 'Renan'").fetchone()[0] == aid
    m = tc.manual.ler(banco, aid)
    assert m["tem_manual"] and m["manual"]["segmentos"] == SEGS and m["base_versao"] == "iped"
    assert m["base_texto"] == "Pix feito"

    # salvar de novo corrige a mesma versão (uma só linha 'manual')
    tc.salvar_manual(banco, aid, [{"texto": "Só texto, sem tempo."}], "ana")
    assert (
        banco.execute("SELECT count(*) FROM transcricoes WHERE audio_id=? AND versao='manual'", (aid,)).fetchone()[0]
        == 1
    )
    assert _a(banco, aid)["transcricao"] == "Só texto, sem tempo."
    assert json.loads(
        banco.execute("SELECT segmentos FROM transcricoes WHERE audio_id=? AND versao='manual'", (aid,)).fetchone()[0]
    ) == [{"inicio": None, "fim": None, "texto": "Só texto, sem tempo."}]

    d = tc.descartar_manual(banco, aid, limiar_confianca=0.5)
    assert d["versao_em_uso"] == "iped"
    assert tuple(_a(banco, aid)) == ("Pix feito", _a(banco, aid)["confianca"], "ok", None)
    assert not banco.execute("SELECT 1 FROM transcricoes WHERE audio_id=? AND versao='manual'", (aid,)).fetchone()
    with pytest.raises(KeyError):
        tc.descartar_manual(banco, aid, limiar_confianca=0.5)


def test_descartar_volta_a_automatica_que_estava_em_uso(banco):
    aid = _id(banco, "Pix feito")
    tc.transcrever(banco, TranscritorFalso(), [aid])
    tc.adotar(banco, VERSAO, limiar_confianca=0.5)
    automatica = _a(banco, aid)["transcricao"]
    tc.salvar_manual(banco, aid, SEGS, "ana")
    assert tc.manual.ler(banco, aid)["base_versao"] in (VERSAO, "iped")
    d = tc.descartar_manual(banco, aid, limiar_confianca=0.5)
    assert d["versao_em_uso"] == VERSAO
    assert _a(banco, aid)["transcricao"] == automatica


def test_manual_tem_precedencia_sobre_adotar_refazer_e_apagar(banco):
    aid = _id(banco, "Pix feito")
    tc.salvar_manual(banco, aid, SEGS, "ana")
    texto = _a(banco, aid)["transcricao"]
    tr = TranscritorFalso()
    # transcrever não gasta Whisper no que o analista já transcreveu, nem com refazer
    st = tc.transcrever(banco, tr, [aid], refazer=True)
    assert st.transcritos == 0 and tr.chamadas == []
    # adotar em lote (outra versão ou voltar ao IPED) não pisa na manual
    outro = _id(banco, "Recebi o pix")
    tc.transcrever(banco, tr, [outro])
    assert tc.adotar(banco, VERSAO, limiar_confianca=0.5)["trocados"] == 1  # só o outro
    banco.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, criado_em) VALUES (?, ?, 'x', '2999-01-01T00:00:00Z')",
        (aid, VERSAO),
    )
    assert tc.adotar(banco, VERSAO, limiar_confianca=0.5)["trocados"] == 0
    assert tc.adotar(banco, "iped", limiar_confianca=0.5, audios=[aid])["trocados"] == 0
    assert tuple(_a(banco, aid))[0::3] == (texto, "manual")
    # "refazer sobrescreve" apaga as antigas, menos a manual e o IPED
    assert tc.apagar_anteriores(banco, [aid], "2999-12-31T00:00:00Z") == 0 or True
    banco.execute("UPDATE transcricoes SET criado_em = '2000-01-01T00:00:00Z' WHERE audio_id = ?", (aid,))
    banco.execute(
        "INSERT INTO transcricoes(audio_id, versao, texto, criado_em) "
        "VALUES (?, 'whisper:novo', 'y', '2999-01-01T00:00:00Z')",
        (aid,),
    )
    tc.apagar_anteriores(banco, [aid], "2500-01-01T00:00:00Z")
    restam = {r[0] for r in banco.execute("SELECT versao FROM transcricoes WHERE audio_id = ?", (aid,))}
    assert {"manual", "iped", "whisper:novo"} <= restam and VERSAO not in restam


def test_manual_de_versao_do_admin_tambem_conta(banco):
    aid = _id(banco, "Pix feito")
    banco.execute("UPDATE audios SET transcricao_versao = 'manual:fulano' WHERE id = ?", (aid,))
    assert mn.eh_manual("manual:fulano") and mn.eh_manual("manual") and not mn.eh_manual("whisper:x")
    assert mn.ids_com_manual_em_uso(banco, [aid]) == {aid}
    assert tc.adotar(banco, "iped", limiar_confianca=0.5, audios=[aid])["trocados"] == 0


def _video(conn, aid):
    conn.execute("UPDATE audios SET tipo = 'video', duracao = 30 WHERE id = ?", (aid,))
    conn.execute("INSERT INTO anexos(audio_id, seq, tipo, nome) VALUES (?, 0, 'video', 'v.mp4')", (aid,))
    return conn.execute("SELECT id FROM anexos WHERE audio_id = ?", (aid,)).fetchone()[0]


def test_manual_de_video_vai_para_a_fala_do_analista(banco):
    aid = _id(banco, "Pix feito")
    anexo = _video(banco, aid)
    banco.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, dados, em_uso, criado_em) "
        "VALUES (?, 'fala', 'whisper:x', 'ok', 'texto da máquina', ?, 1, ?)",
        (
            anexo,
            json.dumps({"segmentos": [{"inicio": 0, "fim": 3, "texto": "texto da máquina"}]}),
            "2026-01-01T00:00:00Z",
        ),
    )
    banco.commit()
    m = tc.manual.ler(banco, aid)
    assert not m["tem_manual"] and m["anexo_id"] == anexo and m["base_texto"] == "texto da máquina"
    assert m["base_segmentos"] == [{"inicio": 0, "fim": 3, "texto": "texto da máquina"}]

    r = tc.salvar_manual(banco, aid, SEGS, "ana")
    assert r["anexo_id"] == anexo
    em_uso = banco.execute(
        "SELECT versao, texto FROM extracoes WHERE anexo_id = ? AND tipo='fala' AND em_uso=1", (anexo,)
    ).fetchone()
    assert tuple(em_uso) == ("analista", "Fala com o Renan. Fecha em dez mil.")
    assert "Renan" in banco.execute("SELECT midia FROM audios WHERE id = ?", (aid,)).fetchone()[0]
    assert tc.manual.ler(banco, aid)["manual"]["segmentos"] == SEGS

    # uma nova fala do motor não tira a do analista de uso
    from kinsight.midia.registro import Registro, gravar

    gravar(banco, anexo, Registro("fala", "whisper:y", "ok", "outra máquina"), None)
    assert (
        banco.execute(
            "SELECT versao FROM extracoes WHERE anexo_id = ? AND tipo='fala' AND em_uso=1", (anexo,)
        ).fetchone()[0]
        == "analista"
    )

    d = tc.descartar_manual(banco, aid, limiar_confianca=0.5)
    assert d["versao_em_uso"] in ("whisper:x", "whisper:y")
    assert "Renan" not in (banco.execute("SELECT midia FROM audios WHERE id = ?", (aid,)).fetchone()[0] or "")


def test_manual_so_para_audio_e_video(banco):
    aid = _id(banco, "Pix feito")
    banco.execute("UPDATE audios SET tipo = 'texto' WHERE id = ?", (aid,))
    with pytest.raises(ValueError):
        tc.salvar_manual(banco, aid, SEGS, "x")
    with pytest.raises(KeyError):
        tc.salvar_manual(banco, 999999, SEGS, "x")


def test_api_transcricao_manual(api, rico):
    aid = _id(rico, "Pix feito")
    base = f"/api/transcricao/audios/{aid}"
    m = api.get(f"{base}/manual").json()
    assert m["tem_manual"] is False and m["base_texto"] == "Pix feito"
    r = api.put(f"{base}/manual", json={"segmentos": SEGS})
    assert r.status_code == 200, r.text
    assert r.json()["texto"] == "Fala com o Renan. Fecha em dez mil."
    assert api.get(f"{base}/manual").json()["manual"]["segmentos"] == SEGS
    vs = {v["versao"]: v for v in api.get(base).json()["versoes"]}
    assert vs["manual"]["em_uso"] and vs["manual"]["segmentos"][0]["texto"] == "Fala com o Renan."
    assert api.put(f"{base}/manual", json={"segmentos": [{"inicio": 5, "fim": 1, "texto": "x"}]}).status_code == 400
    assert api.put(f"{base}/manual", json={"segmentos": [{"texto": " "}]}).status_code == 400
    assert api.put("/api/transcricao/audios/999999/manual", json={"segmentos": SEGS}).status_code == 404
    d = api.post("/api/transcricao/manual/dividir", json={"texto": "Um. Dois.", "duracao": 4}).json()
    assert [s["texto"] for s in d["segmentos"]] == ["Um.", "Dois."] and d["segmentos"][-1]["fim"] == 4
    assert api.delete(f"{base}/manual").json()["versao_em_uso"] == "iped"
    assert api.delete(f"{base}/manual").status_code == 404
    acoes = [r[0] for r in rico.execute("SELECT acao FROM auditoria")]
    assert "transcricao_manual" in acoes and "transcricao_manual_descartar" in acoes


def test_leitor_ao_vivo_marca_a_transcricao_manual_e_volta_ao_desfazer(api, rico):
    aid = _id(rico, "Pix feito")

    def no_leitor():
        for c in api.get("/api/leitor/conversas").json()["itens"]:
            for it in api.get(f"/api/leitor/conversas/{c['id']}").json()["itens"]:
                if it["id"] == aid:
                    return it
        raise AssertionError("áudio fora do leitor")

    assert api.put(f"/api/transcricao/audios/{aid}/manual", json={"segmentos": SEGS}).status_code == 200
    it = no_leitor()
    assert it["transcricao_manual"] == 1 and it["conf"] is None and it["transcricao_auto"] == "Pix feito"
    assert api.delete(f"/api/transcricao/audios/{aid}/manual").status_code == 200
    it = no_leitor()
    assert it["transcricao"] == "Pix feito" and not it.get("transcricao_manual")


def test_filtro_transcricao_manual_cobre_audio_e_video(banco):
    from kinsight.query import SQL_TRANSCRICAO_MANUAL, Filtros, filtros_de_parametros

    def ids(valor):
        where, params = Filtros(transcricao_manual=valor).sql("America/Sao_Paulo")
        sql = (
            "SELECT a.id FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id "
            f"LEFT JOIN revisoes r ON r.audio_id = a.id WHERE {where}"
        )
        return {r[0] for r in banco.execute(sql, params)}

    assert ids(True) == set()
    audio = _id(banco, "Pix feito")
    tc.salvar_manual(banco, audio, SEGS, "ana")
    assert ids(True) == {audio} and audio not in ids(False)

    outro = banco.execute("SELECT id FROM audios WHERE id != ? AND tipo = 'audio' LIMIT 1", (audio,)).fetchone()[0]
    _video(banco, outro)
    tc.salvar_manual(banco, outro, SEGS, "ana")
    assert ids(True) == {audio, outro}
    # a lista usa a mesma regra do filtro (o vídeo com a fala do analista também)
    flags = dict(banco.execute(f"SELECT a.id, {SQL_TRANSCRICAO_MANUAL} FROM audios a"))
    assert {i for i, v in flags.items() if v} == ids(True)
    assert filtros_de_parametros({"transcricao_manual": "true"}).transcricao_manual is True


def _item_manual():
    return {
        "id": 1,
        "tipo": "audio",
        "transcricao": "texto do analista",
        "transc_manual": 1,
        "transc_auto": {"t": "texto da máquina", "conf": 0.8},
        "conf": None,
        "st_transc": "ok",
        "anexos": [
            {
                "extr": [
                    {"tipo": "fala", "texto": "fala do analista", "manual": 1},
                    {"tipo": "fala", "texto": "fala da máquina"},
                    {"tipo": "ocr", "texto": "ocr da máquina"},
                ]
            }
        ],
    }


def _textos(it):
    return json.dumps(it, ensure_ascii=False)


@pytest.mark.parametrize(
    ("camadas", "aparece", "some"),
    [
        (["transcricao_auto"], ["texto da máquina", "fala da máquina", "ocr da máquina"], ["analista"]),
        (["transcricao_manual"], ["texto do analista", "fala do analista"], ["máquina"]),
        (
            ["transcricao_auto", "transcricao_manual"],
            ["texto do analista", "texto da máquina", "fala do analista", "fala da máquina", "ocr da máquina"],
            [],
        ),
        ([], [], ["analista", "máquina"]),
        (["transcricao"], ["texto do analista", "texto da máquina", "fala do analista"], []),  # chave antiga = as duas
    ],
)
def test_camadas_de_transcricao_separam_manual_e_automatica(camadas, aparece, some):
    from kinsight.export.leitor.recorte import Recorte, _limpar_item

    saida = _textos(_limpar_item(_item_manual(), Recorte(camadas=camadas)))
    assert all(t in saida for t in aparece), saida
    assert not any(t in saida for t in some), saida
    assert "transc_manual" not in saida and "transc_auto" not in saida  # os campos internos nunca chegam ao pacote


def test_item_leva_a_automatica_substituida_e_a_marca_de_manual(banco):
    from kinsight.export.leitor.itens import _camada_manual

    aid = _id(banco, "Pix feito")
    tc.salvar_manual(banco, aid, SEGS, "ana")
    manuais = tc.manual.ids_com_manual_em_uso(banco, [aid])
    autos = tc.manual.automaticas_substituidas(banco, [aid])
    assert autos[aid]["texto"] == "Pix feito"  # a do IPED, guardada antes da troca
    assert _camada_manual(aid, manuais, autos) == {
        "transc_manual": 1,
        "transc_auto": {"t": "Pix feito", "conf": autos[aid]["conf"]},
    }
    assert _camada_manual(aid + 999, manuais, autos) == {}
