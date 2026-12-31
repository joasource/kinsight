"""Versões da transcrição (Whisper simulado), adoção reversível, reimportação e avaliação às cegas."""

from __future__ import annotations

from typing import ClassVar

import pytest

from kinsight import transcricao as tc
from kinsight.casos import ler_config
from kinsight.transcricao import avaliacao as av

VERSAO = "whisper:falso"


class TranscritorFalso:
    versao = VERSAO
    parametros: ClassVar[dict] = {"modelo": "falso"}

    def __init__(self):
        self.chamadas: list[str] = []

    def transcrever(self, caminho: str) -> tc.Resultado:
        self.chamadas.append(caminho)
        texto, segs, conf, susp = tc.consolidar(
            [
                {"inicio": 0, "fim": 2, "texto": f"texto novo {len(self.chamadas)}", "sem_fala": 0.01, "logprob": -0.2},
                {
                    "inicio": 2,
                    "fim": 3,
                    "texto": "Legendas pela comunidade Amara.org",
                    "sem_fala": 0.9,
                    "logprob": -1.5,
                },
            ]
        )
        return tc.Resultado(texto, segs, "pt", 0.99, conf, susp, 0.1)

    def fechar(self):
        pass


def _id(conn, texto: str) -> int:
    return conn.execute("SELECT id FROM audios WHERE transcricao = ?", (texto,)).fetchone()[0]


def test_consolidar_descarta_texto_inventado():
    seg = lambda t, sf=0.01, lp=-0.2, c=1.2: {  # noqa: E731
        "inicio": 0,
        "fim": 1,
        "texto": t,
        "sem_fala": sf,
        "logprob": lp,
        "compressao": c,
    }
    texto, mant, conf, susp = tc.consolidar(
        [seg("Vou levar amanhã"), seg("Obrigado por assistir"), seg("ruído", sf=0.8, lp=-1.4)]
    )
    assert texto == "Vou levar amanhã" and len(mant) == 1 and 0.8 < conf < 0.83 and susp is None
    assert tc.consolidar([seg("Legendas pela comunidade Amara.org")])[0] == ""
    assert tc.consolidar([seg("sim sim sim sim", c=3.1)])[3].startswith("texto repetitivo")


def test_transcrever_herda_repetidos_e_retoma(banco):
    ids = tc.selecionar(banco, "todos")
    tr = TranscritorFalso()
    st = tc.transcrever(banco, tr, ids)
    # os dois itens "Fala, parceiro" têm o mesmo conteúdo (espelho entre as contas): um transcrito, outro herda
    assert st.herdados == 1 and st.transcritos == len(ids) - 1 and st.falhas == 0
    assert "Amara" not in banco.execute("SELECT group_concat(texto) FROM transcricoes").fetchone()[0]
    assert tc.transcrever(banco, TranscritorFalso(), ids).transcritos == 0  # retomada: nada a refazer
    assert tc.selecionar(banco, "duvidosas")  # há itens duvidosos no CSV


def _adotar_lote(banco, adotados):
    def f(lote):
        adotados.append(list(lote))
        tc.adotar(banco, VERSAO, limiar_confianca=0.5, audios=lote)

    return f


def test_transcrever_entrega_cada_lote_e_o_que_sobrou_ao_cancelar(banco, monkeypatch):
    """Tarefa que cai no meio não deixa transcrições gravadas fora de uso."""
    monkeypatch.setattr(tc, "LOTE_COMMIT", 2)
    ids = tc.selecionar(banco, "todos")
    assert len(ids) >= 5
    adotados: list[list[int]] = []
    vistos = []

    def cancela_no_quinto():
        vistos.append(1)
        if len(vistos) == 5:
            raise RuntimeError("cancelada")

    with pytest.raises(RuntimeError):
        tc.transcrever(
            banco, TranscritorFalso(), ids, cancelado=cancela_no_quinto, ao_gravar=_adotar_lote(banco, adotados)
        )
    gravados = {r[0] for r in banco.execute("SELECT audio_id FROM transcricoes WHERE versao = ?", (VERSAO,))}
    assert len(gravados) == 4  # os quatro primeiros ficaram prontos antes do cancelamento
    assert {i for lote in adotados for i in lote} == gravados  # e todos foram entregues à adoção, em lotes de 2
    em_uso = {r[0] for r in banco.execute("SELECT id FROM audios WHERE transcricao_versao = ?", (VERSAO,))}
    assert em_uso == gravados - {  # (suspeitos de texto inventado nunca são adotados)
        r[0]
        for r in banco.execute("SELECT audio_id FROM transcricoes WHERE versao = ? AND suspeita IS NOT NULL", (VERSAO,))
    }


def test_central_oferece_adotar_o_que_ficou_gravado(banco, cfg):
    from kinsight.processamento import situacao

    ids = tc.selecionar(banco, "todos")
    tc.transcrever(banco, TranscritorFalso(), ids)
    t = situacao(banco, cfg, por_fonte=False)["transcricao"]
    assert t["nao_adotadas"] > 0 and t["versao_nao_adotada"] == VERSAO
    tc.adotar(banco, VERSAO, limiar_confianca=0.5)
    t = situacao(banco, cfg, por_fonte=False)["transcricao"]
    assert t["nao_adotadas"] == 0 and t["versao_nao_adotada"] is None


def test_arquivo_que_nao_e_audio_falha_com_motivo(banco, tmp_path):
    # Messenger: a Cellebrite liga o áudio a um JPEG/WebP do cache; o Whisper nem é chamado
    ids = tc.selecionar(banco, "todos")[:3]
    falsos = {
        ids[0]: b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 20,
        ids[1]: b"RIFF\x00\x00\x00\x00WEBPVP8X" + b"\x00" * 20,
        ids[2]: b"\x00" * 64,
    }
    for aid, dados in falsos.items():
        (arq := tmp_path / f"{aid}.opus").write_bytes(dados)
        banco.execute("UPDATE audios SET arquivo_local = ?, sha256 = NULL WHERE id = ?", (str(arq), aid))
    tr = TranscritorFalso()
    st = tc.transcrever(banco, tr, ids)
    assert st.falhas == 3 and st.transcritos == 0 and tr.chamadas == []
    assert ["imagem JPEG" in st.erros[0], "imagem WebP" in st.erros[1], "zerado" in st.erros[2]] == [True] * 3


def test_adotar_e_voltar(banco, dados):
    aid = _id(banco, "Pix feito")
    tc.transcrever(banco, TranscritorFalso(), [aid])
    novo = banco.execute("SELECT texto FROM transcricoes WHERE audio_id = ?", (aid,)).fetchone()[0]
    r = tc.adotar(banco, VERSAO, limiar_confianca=0.5)
    assert r["trocados"] == 1
    a = banco.execute(
        "SELECT transcricao, transcricao_versao, status_transcricao FROM audios WHERE id = ?", (aid,)
    ).fetchone()
    assert tuple(a) == (novo, VERSAO, "ok")
    assert banco.execute("SELECT rowid FROM audios_fts WHERE audios_fts MATCH 'novo'").fetchone()[0] == aid
    assert tc.texto_versao(banco, aid, "iped") == "Pix feito"
    assert [v["versao"] for v in tc.versoes(banco, aid) if v["em_uso"]] == [VERSAO]

    assert tc.adotar(banco, "iped", limiar_confianca=0.5)["trocados"] == 1
    a = banco.execute(
        "SELECT transcricao, transcricao_versao, status_transcricao FROM audios WHERE id = ?", (aid,)
    ).fetchone()
    assert tuple(a) == ("Pix feito", None, "ok")


def test_adotar_ignora_suspeitas(banco):
    aid = _id(banco, "Recebi o pix")
    tc.transcrever(banco, TranscritorFalso(), [aid])
    banco.execute("UPDATE transcricoes SET suspeita = 'x' WHERE audio_id = ?", (aid,))
    assert tc.adotar(banco, VERSAO, limiar_confianca=0.5)["trocados"] == 0
    assert tc.adotar(banco, VERSAO, limiar_confianca=0.5, incluir_suspeitas=True)["trocados"] == 1


def test_avaliacao_as_cegas(banco):
    r = av.criar(banco, VERSAO, n=6, semente=1)
    assert len(r["audios"]) == 6 and r["relevantes"] == 0  # ainda sem análise: tudo sorteado
    itens = av.itens(banco, r["nome"])
    assert not any(i["pronto"] for i in itens)  # falta a transcrição nova
    tc.transcrever(banco, TranscritorFalso(), r["audios"])
    itens = av.itens(banco, r["nome"])
    assert all(i["pronto"] for i in itens)
    for i in itens:  # o analista sempre escolhe a transcrição nova (sem saber qual é)
        escolha = "1" if i["texto_1"].startswith("texto novo") else "2"
        av.votar(banco, r["nome"], i["audio_id"], escolha, "ana")
    res = av.resultado(banco, r["nome"])
    assert res["geral"]["nova"] == 6 and res["geral"]["iped"] == 0 and res["versao"] == VERSAO
    assert res["geral"]["p_valor"] == pytest.approx(2 / 64) and res["geral"]["iguais"] == 0
    # textos iguais (ignorando pontuação) não precisam de voto
    aid = itens[0]["audio_id"]
    banco.execute(
        "UPDATE transcricoes SET texto = (SELECT transcricao || '!' FROM audios WHERE id = ?) "
        "WHERE audio_id = ? AND versao = ?",
        (aid, aid, VERSAO),
    )
    av.votar(banco, r["nome"], aid, None, "ana")
    assert next(i for i in av.itens(banco, r["nome"]) if i["audio_id"] == aid)["iguais"]
    res = av.resultado(banco, r["nome"])
    assert res["geral"]["iguais"] == 1 and res["avaliados"] == 6
    with pytest.raises(ValueError):
        av.votar(banco, r["nome"], itens[0]["audio_id"], "3", "ana")
    assert av.teste_do_sinal(9, 1) == pytest.approx(0.02148, abs=1e-4)


def test_migracao_v6_para_v7(conn):
    from kinsight.db import init_db

    conn.execute("DROP INDEX ix_audios_contagens")  # v50
    conn.execute("ALTER TABLE audios DROP COLUMN transcricao_versao")
    conn.execute("PRAGMA user_version = 6")
    conn.commit()
    init_db(conn)
    assert "transcricao_versao" in {r[1] for r in conn.execute("PRAGMA table_info(audios)")}


def test_operacoes_e_api(cfg, inst, caso, banco, monkeypatch):
    from fastapi.testclient import TestClient

    from kinsight import tarefas
    from kinsight.auth import criar_usuario
    from kinsight.tarefas.operacoes import transcricao

    monkeypatch.setattr(tc, "Transcritor", lambda t, d, v=None: TranscritorFalso())
    monkeypatch.setattr(
        transcricao, "_cfg_transcricao", lambda p=None: (cfg, cfg.transcricao.model_copy(update={"modelo": "falso"}))
    )
    op = transcricao.TranscreverWhisper()
    prev = op.prever(op.Params(escopo="todos"), banco, ler_config(banco))
    assert prev["pendentes"] == prev["audios"] > 0 and prev["modelo"] == "falso"
    r = tarefas.executar(
        cfg, tarefas.criar(inst, caso, banco, "transcrever", {"escopo": "todos"}, usuario="t", origem="cli")["id"]
    )
    assert r["estado"] == "concluida", r["erro"]
    assert r["resultado"]["transcritos"] > 0

    ad = tarefas.executar(
        cfg, tarefas.criar(inst, caso, banco, "adotar_transcricao", {"versao": VERSAO}, usuario="t", origem="cli")["id"]
    )
    assert ad["estado"] == "concluida", ad["erro"]
    assert ad["resultado"]["trocados"] > 0 and caso.dir_backups.exists()
    with pytest.raises(ValueError):
        tarefas.criar(
            inst, caso, banco, "adotar_transcricao", {"versao": "whisper:inexistente"}, usuario="t", origem="cli"
        )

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
        s = c.get("/api/transcricao").json()
        assert s["versoes"][0]["versao"] == VERSAO and s["em_uso"][VERSAO] > 0
        # a tabela de itens guarda tudo (textos, imagens…): a tela de versões conta só os áudios
        so_audios = banco.execute("SELECT count(*) FROM audios WHERE tipo = 'audio'").fetchone()[0]
        assert s["audios"] == so_audios == sum(s["em_uso"].values())
        aid = banco.execute("SELECT id FROM audios WHERE transcricao_versao IS NOT NULL LIMIT 1").fetchone()[0]
        assert {v["versao"] for v in c.get(f"/api/transcricao/audios/{aid}").json()["versoes"]} == {"iped", VERSAO}
        # volta ao IPED para sortear a avaliação (só entram áudios ainda com a transcrição do IPED)
        tarefas.executar(
            cfg,
            tarefas.criar(inst, caso, banco, "adotar_transcricao", {"versao": "iped"}, usuario="t", origem="cli")["id"],
        )
        nova = c.post("/api/transcricao/avaliacoes", json={"n": 10, "versao": VERSAO}).json()
        v = c.get(f"/api/transcricao/avaliacoes/{nova['nome']}").json()
        assert v["resultado"] is None and all(i["pronto"] for i in v["itens"])  # já transcritos antes
        for i in v["itens"]:
            assert (
                c.post(
                    f"/api/transcricao/avaliacoes/{nova['nome']}/{i['audio_id']}", json={"escolha": "empate"}
                ).status_code
                == 200
            )
        v = c.get(f"/api/transcricao/avaliacoes/{nova['nome']}").json()
        assert v["completa"] and v["resultado"]["geral"]["empate"] == len(v["itens"])
        assert c.post(f"/api/transcricao/avaliacoes/{nova['nome']}/1", json={"escolha": "x"}).status_code == 422


def test_versao_whisper_inclui_precisao_e_glossario():
    from kinsight.config import Transcricao

    assert tc.versao_whisper(Transcricao(compute_type="int8_float16")) == "whisper:large-v3"  # versões antigas
    assert tc.versao_whisper(Transcricao(compute_type="float16")) == "whisper:large-v3:fp16"
    assert tc.versao_whisper(Transcricao(), glossario=True) == "whisper:large-v3:fp16:glossario"


def test_vocabulario_so_grafias_confirmadas_investigados_primeiro(banco):
    agora = "2026-01-01T00:00:00Z"
    ent = lambda nome, alvo, estado="ativa": (  # noqa: E731
        banco.execute(
            "INSERT INTO entidades(tipo, nome, alvo, origem, estado, criado_em, atualizado_em) "
            "VALUES ('pessoa', ?, ?, 'analista', ?, ?, ?)",
            (nome, alvo, estado, agora, agora),
        ).lastrowid
    )
    outro = ent("Fulano de Tal", 0)
    alvo = ent("Beltrano Exemplo", 1)
    ent("Descartado Silva", 1, "descartada")
    for valor, estado in (("Bel", "confirmado"), ("Beltraninho", "confirmado"), ("Marzinho", "sugerido")):
        banco.execute(
            "INSERT INTO entidade_ids(entidade_id, tipo, valor, valor_norm, origem, estado) "
            "VALUES (?, 'apelido', ?, ?, 'analista', ?)",
            (alvo, valor, valor.lower(), estado),
        )
    for termo, estado, variantes in (
        ("K7", "confirmado", None),
        ("Renan", "confirmado", '["Renam"]'),
        ("Bolsa", "sugerido", None),
    ):
        banco.execute(
            "INSERT INTO glossario(termo, termo_norm, variantes, tipo, estado, origem, criado_em, "
            "atualizado_em) VALUES (?, ?, ?, 'pessoa', ?, 'analista', ?, ?)",
            (termo, termo.lower(), variantes, estado, agora, agora),
        )
    assert outro
    # "K7" é curto demais (mínimo 3 letras); variantes (erros de transcrição) e sugeridos ficam de fora.
    assert tc.vocabulario(banco) == ["Beltrano Exemplo", "Renan", "Bel", "Beltraninho", "Fulano de Tal"]


def test_copiou_vocabulario():
    hw = "Marcelo Antunes, Patrícia Lemos, Toninho, Galego, Barrigudo"
    seg = lambda t: [{"texto": t}]  # noqa: E731
    assert tc.copiou_vocabulario(seg("Marcelo Antunes, Patrícia Lemos, Toninho, Galego"), hw)
    assert tc.copiou_vocabulario(seg("Antunes Lemos Antunes Galego"), hw)  # pedaços dos termos
    assert not tc.copiou_vocabulario(seg("E aí, Barrigudo, fala com o Toninho amanhã cedo sobre o dinheiro"), hw)
    assert not tc.copiou_vocabulario(seg("Marcelo Antunes, Patrícia Lemos"), None)


def test_selecionar_com_lista_maior_que_o_limite_de_variaveis(conn):
    """Dezenas de milhares de áudios de uma vez estouravam o limite de variáveis do SQLite."""
    from kinsight.transcricao import selecionar

    ids = list(range(1, 40001))
    assert selecionar(conn, "todos", audios=ids) == selecionar(conn, "todos")
    assert selecionar(conn, "todos", audios=ids, conversas=ids) is not None
