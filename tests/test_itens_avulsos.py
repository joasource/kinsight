"""Processar itens escolhidos (menu Processar): classificação avulsa com contexto e passos em sequência."""

from __future__ import annotations

import json

from kinsight import tarefas
from kinsight.casos import ler_config
from kinsight.db import now_iso
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import AVISO_AVULSOS, planejar, planejar_itens
from tests.test_api import client  # noqa: F401 — fixture
from tests.test_llm import Falso
from tests.test_mensagens_ia import FalsoMsgs, caso_msgs  # noqa: F401 — fixture


def _id(conn, iped_id: int) -> int:
    return conn.execute("SELECT id FROM audios WHERE iped_id = ?", (iped_id,)).fetchone()[0]


def _item(plano):
    return [i for c in plano.conversas for b in c.blocos for i in b]


def test_plano_avulso_com_contexto_e_memoria(banco):
    # Leitura em sequência com blocos de 1 item: o item 2 da conversa tem memória antes dele.
    Analisador(banco, Falso(), ler_config(banco)).executar(planejar(banco, tokens_por_bloco=1))
    alvo = _id(banco, 2)
    p = planejar_itens(banco, [alvo])
    assert p.avulso and p.itens == 1 and not p.fora
    it = _item(p)[0]
    assert it.audio_id == alvo and len(it.contexto) == 1
    assert "áudio: Vou entregar a encomenda amanhã" in it.contexto[0]
    cp = p.conversas[0]
    assert AVISO_AVULSOS in cp.cabecalho
    assert cp.memoria is not None and cp.memoria["fios_abertos"] == ["acompanhar pix"]
    # O primeiro item da conversa começa sem memória.
    assert planejar_itens(banco, [_id(banco, 1)]).conversas[0].memoria is None
    # Item sem transcrição fica de fora.
    sem = _id(banco, 3)
    assert planejar_itens(banco, [sem]).fora == [sem]


def test_classificacao_avulsa_nao_mexe_na_memoria_da_conversa(banco):
    cc = ler_config(banco)
    Analisador(banco, Falso(), cc).executar(planejar(banco))
    mem_antes = [tuple(r) for r in banco.execute("SELECT * FROM memorias_conversa ORDER BY conversa_id")]
    alvo = _id(banco, 5)  # "Pix feito"
    prov = Falso()
    an = Analisador(banco, prov, cc, reanalisar=True)
    s = an.executar(planejar_itens(banco, [alvo]))
    assert s.itens == 1 and len(prov.chamadas) == 1
    assert AVISO_AVULSOS in prov.chamadas[0]
    r = banco.execute("SELECT * FROM llm_itens WHERE audio_id = ?", (alvo,)).fetchone()
    assert r["analise_id"] == an.analise_id and r["relevancia"] == 3
    b = banco.execute("SELECT seq FROM analise_blocos WHERE analise_id = ?", (an.analise_id,)).fetchall()
    assert [x[0] for x in b] == [-1]
    assert [tuple(r) for r in banco.execute("SELECT * FROM memorias_conversa ORDER BY conversa_id")] == mem_antes


def test_espelho_continua_herdando(banco):
    cc = ler_config(banco)
    Analisador(banco, Falso(), cc).executar(planejar(banco))
    origem, copia = banco.execute("SELECT herdado_de, audio_id FROM llm_itens WHERE herdado_de IS NOT NULL").fetchone()
    an = Analisador(banco, Falso(), cc, reanalisar=True)
    an.executar(planejar_itens(banco, [origem]))
    r = banco.execute("SELECT analise_id, herdado_de FROM llm_itens WHERE audio_id = ?", (copia,)).fetchone()
    assert tuple(r) == (an.analise_id, origem)


def test_avulso_com_mensagens_leva_itens_anteriores(caso_msgs):  # noqa: F811
    p = planejar_itens(caso_msgs, [12])
    it = _item(p)[0]
    assert it.de == "titular da conta"
    # A linha anterior é uma mensagem classificável: entra com o texto.
    assert any("mensagem:" in c for c in it.contexto)
    prov = FalsoMsgs()
    s = Analisador(caso_msgs, prov, ler_config(caso_msgs), reanalisar=True).executar(p)
    assert s.itens == 1 and "[ref 1]" in prov.chamadas[0] and "[ref 2]" not in prov.chamadas[0]


def test_operacao_processar_itens(cfg, inst, caso, banco, monkeypatch):
    from kinsight.tarefas import operacoes
    from kinsight.tarefas.operacoes import midia
    from kinsight.tarefas.operacoes.analise import llm

    # Quem valida é a midia (ProcessarItens); quem classifica é a analise (AnaliseLLM).
    for modulo in (llm, midia):
        monkeypatch.setattr(modulo, "provedor_da_analise", lambda p, c: Falso())
    alvo = _id(banco, 3)  # sem transcrição: o Whisper (simulado) transcreve, adota e a IA classifica

    def whisper(self, ctx, p):
        for a in p.audios:
            ctx.conn.execute(
                "INSERT INTO transcricoes(audio_id, versao, texto, confianca, parametros, criado_em) "
                "VALUES (?, 'whisper:falso', 'Manda o pix hoje', 0.9, '{}', ?)",
                (a, now_iso()),
            )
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
        {"itens": [alvo], "passos": ["texto", "classificar"]},
        usuario="t",
        origem="cli",
    )
    assert t["titulo"] == f"Processar item #{alvo} · texto → classificação"
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    res = json.loads(r["resultado"]) if isinstance(r["resultado"], str) else r["resultado"]
    assert res["adotados"] == 1 and res["classificacao"]["itens"] == 1
    a = banco.execute("SELECT transcricao, transcricao_versao FROM audios WHERE id = ?", (alvo,)).fetchone()
    assert tuple(a) == ("Manda o pix hoje", "whisper:falso")
    assert banco.execute("SELECT relevancia FROM llm_itens WHERE audio_id = ?", (alvo,)).fetchone()[0] == 3
    # A versão anterior (vazia, do IPED) fica guardada.
    assert (
        banco.execute("SELECT count(*) FROM transcricoes WHERE audio_id = ? AND versao = 'iped'", (alvo,)).fetchone()[0]
        == 1
    )


def test_processar_itens_valida(cfg, inst, caso, banco):
    import pytest

    with pytest.raises(ValueError, match="não existem"):
        tarefas.criar(
            inst, caso, banco, "processar_itens", {"itens": [99999], "passos": ["texto"]}, usuario="t", origem="cli"
        )


def test_versoes_da_classificacao(client, banco):  # noqa: F811
    from tests.test_api import login

    cc = ler_config(banco)
    Analisador(banco, Falso(), cc).executar(planejar(banco))
    alvo = _id(banco, 5)
    banco.execute("UPDATE audios SET transcricao = 'Tudo certo por aqui' WHERE id = ?", (alvo,))
    banco.commit()
    Analisador(banco, Falso(), cc, reanalisar=True).executar(planejar_itens(banco, [alvo]))
    login(client)
    v = client.get(f"/api/llm/itens/{alvo}/versoes").json()
    assert [(x["atual"], x["avulso"], x["relevancia"]) for x in v] == [(True, True, 0), (False, False, 3)]


def test_tarefa_com_bloco_falho_termina_parcial(cfg, inst, caso, banco, monkeypatch):
    from kinsight.llm.provedores import ErroLLM
    from kinsight.tarefas.operacoes.analise import llm

    monkeypatch.setattr(llm, "provedor_da_analise", lambda p, c: Falso(erro=ErroLLM("HTTP 429")))
    t = tarefas.criar(inst, caso, banco, "analise_llm", {"limite_itens": 2, "paralelo": 2}, usuario="t", origem="cli")
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "parcial" and "falharam" in r["erro"]
    res = json.loads(r["resultado"]) if isinstance(r["resultado"], str) else r["resultado"]
    assert res["blocos_falha"] > 0 and res["itens_faltando"] > 0
    assert banco.execute("SELECT estado FROM execucoes ORDER BY id DESC LIMIT 1").fetchone()[0] == "parcial"
