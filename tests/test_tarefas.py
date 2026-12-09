"""Casos, fontes e tarefas (dados sintéticos)."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.casos import (
    CasoErro,
    abrir_caso,
    abrir_instancia,
    atualizar_config,
    criar_caso,
    ler_config,
    resolver_caso,
)
from kinsight.db import SCHEMA_VERSION, connect, now_iso
from tests.ufdr_sintetico import gerar_ufdr


def _importar(cfg, inst, caso, ufdr):
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr)}, usuario="teste", origem="cli")
    finally:
        conn.close()
    return tarefas.executar(cfg, t["id"])


def test_casos_separados(cfg, inst, caso):
    outro = criar_caso(cfg, inst, "Operação Ágil")
    assert outro.slug == "operacao-agil" and outro.db_path.is_file()
    assert caso.db_path != outro.db_path
    with pytest.raises(CasoErro, match="vários casos"):
        resolver_caso(inst)
    assert resolver_caso(inst, "caso-teste").id == caso.id
    # Pasta ocupada não vira caso novo.
    with pytest.raises(CasoErro):
        criar_caso(cfg, inst, "Outro", pasta=outro.pasta)


def test_config_do_caso(cfg, inst, caso, conn):
    cc = ler_config(conn, caso.nome)
    assert cc.nome == "Caso Teste" and cc.timezone == "America/Sao_Paulo"
    nova, reproc = atualizar_config(inst, caso, conn, {"timezone": "UTC", "nome": "Renomeado"}, "teste")
    assert reproc == ["timezone"] and nova.timezone == "UTC"
    assert inst.execute("SELECT nome FROM casos WHERE id = ?", (caso.id,)).fetchone()[0] == "Renomeado"
    with pytest.raises(ValueError):
        atualizar_config(inst, caso, conn, {"timezone": "Marte/Base"}, "teste")


def test_importacao_como_tarefa(cfg, inst, caso, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u")
    t = _importar(cfg, inst, caso, ufdr)
    assert t["estado"] == "concluida", t["erro"]
    conn = abrir_caso(caso)
    n = conn.execute("SELECT count(*) FROM audios WHERE fonte_id = 1").fetchone()[0]
    assert n > 0
    ex = conn.execute("SELECT * FROM execucoes").fetchone()
    assert ex["tipo"] == "importar_ufdr" and ex["estado"] == "concluida" and ex["tarefa_uid"] == t["uid"]
    assert inst.execute("SELECT count(*) FROM tarefa_eventos WHERE tarefa_id = ?", (t["id"],)).fetchone()[0] > 3

    # Mesmo arquivo de novo: atualiza a mesma fonte, sem duplicar.
    t2 = _importar(cfg, inst, caso, ufdr)
    assert t2["estado"] == "concluida" and t2["resultado"]["fonte_id"] == 1
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == n
    conn.close()


def test_cancelar_no_meio_nao_grava_nada(cfg, inst, caso, tmp_path, monkeypatch):
    from kinsight.tarefas.base import Contexto

    monkeypatch.setattr(Contexto, "INTERVALO", 0)
    import kinsight.ingest.ufdr_ingestao as ufdr_ingestao

    orig = ufdr_ingestao.ingerir_ufdr

    def lento(*a, **kw):
        # Pede o cancelamento assim que a gravação começa (como o botão na interface).
        c = connect(cfg.instancia_db)
        c.execute("UPDATE tarefas SET cancelar = 1 WHERE estado = 'executando'")
        c.commit()
        c.close()
        kw["progresso"](1)
        return orig(*a, **kw)

    monkeypatch.setattr(ufdr_ingestao, "ingerir_ufdr", lento)
    t = _importar(cfg, inst, caso, gerar_ufdr(tmp_path / "u"))
    assert t["estado"] == "cancelada"
    conn = abrir_caso(caso)
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM fontes").fetchone()[0] == 0
    assert conn.execute("SELECT estado FROM execucoes").fetchone()[0] == "cancelada"
    conn.close()


def test_cancelar_na_fila(cfg, inst, caso, conn):
    t = tarefas.criar(inst, caso, conn, "reprocessar", {}, usuario="t", origem="web")
    assert tarefas.cancelar(inst, t["id"])["estado"] == "cancelada"
    with pytest.raises(ValueError):
        tarefas.executar(cfg, t["id"])


def test_uma_tarefa_por_caso(cfg, inst, caso, conn, dados):
    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, origem, pid, criado_em) "
        "VALUES ('x', ?, 'reprocessar', 'outra', '{}', 'executando', 'cli', ?, ?)",
        (caso.id, os.getpid(), now_iso()),
    )
    inst.commit()
    t = tarefas.criar(inst, caso, conn, "reprocessar", {}, usuario="t", origem="web")
    with pytest.raises(tarefas.Ocupado):
        tarefas.executar(cfg, t["id"])
    assert inst.execute("SELECT estado FROM tarefas WHERE id = ?", (t["id"],)).fetchone()[0] == "fila"
    # Processo morto: a tarefa antiga vira "interrompida" e a fila anda.
    inst.execute("UPDATE tarefas SET pid = 2147480000 WHERE uid = 'x'")
    inst.commit()
    assert tarefas.recuperar_interrompidas(inst) == 1
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"


def test_pid_reutilizado_ao_iniciar(inst, caso):
    """No contêiner o servidor é sempre o PID 1: a tarefa de antes da queda tem o mesmo PID do servidor novo."""
    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, origem, pid, criado_em) "
        "VALUES ('y', ?, 'reprocessar', 'de antes', '{}', 'executando', 'web', ?, ?)",
        (caso.id, os.getpid(), now_iso()),
    )
    inst.commit()
    assert tarefas.recuperar_interrompidas(inst) == 0  # durante a execução, o mesmo PID é uma tarefa viva
    assert tarefas.recuperar_interrompidas(inst, ao_iniciar=True) == 1
    assert inst.execute("SELECT estado FROM tarefas WHERE uid = 'y'").fetchone()[0] == "interrompida"


def test_processo_morto_ao_assumir_registra_o_erro(cfg, inst, caso, conn):
    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, origem, pid, criado_em) "
        "VALUES ('z', ?, 'reprocessar', 'morta', '{}', 'executando', 'cli', 2147480000, ?)",
        (caso.id, now_iso()),
    )
    inst.commit()
    t = tarefas.criar(inst, caso, conn, "reprocessar", {}, usuario="t", origem="web")
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    morta = inst.execute("SELECT estado, erro FROM tarefas WHERE uid = 'z'").fetchone()
    assert morta["estado"] == "interrompida" and "terminou inesperadamente" in morta["erro"]


def test_caso_some_entre_a_fila_e_a_execucao(cfg, inst, caso, conn, monkeypatch):
    """A tarefa já marcada como executando termina "falhou", e não trava as próximas do caso."""
    from kinsight.casos import CasoErro

    t = tarefas.criar(inst, caso, conn, "reprocessar", {}, usuario="t", origem="web")

    def sumiu(*_a, **_kw):
        raise CasoErro("Caso não encontrado: caso-teste")

    monkeypatch.setattr(tarefas, "obter_caso", sumiu)
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "falhou" and "Caso não encontrado" in r["erro"]
    monkeypatch.undo()
    t2 = tarefas.criar(inst, caso, conn, "reprocessar", {}, usuario="t", origem="web")
    assert tarefas.executar(cfg, t2["id"])["estado"] == "concluida"


def test_operacao_que_nao_existe_mais(cfg, inst, caso, conn):
    """Tarefa da fila de uma versão anterior, com operação que saiu do código: falha uma vez e sai da fila."""
    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, origem, criado_em) "
        "VALUES ('w', ?, 'operacao_antiga', 'antiga', '{}', 'fila', 'web', ?)",
        (caso.id, now_iso()),
    )
    inst.commit()
    tid = inst.execute("SELECT id FROM tarefas WHERE uid = 'w'").fetchone()[0]
    r = tarefas.executar(cfg, tid)
    assert r["estado"] == "falhou" and "não existe nesta versão" in r["erro"] and r["finalizado_em"]
    with pytest.raises(ValueError, match="não está na fila"):
        tarefas.executar(cfg, tid)
    t = tarefas.criar(inst, caso, conn, "reprocessar", {}, usuario="t", origem="web")
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"


def test_despachante_registra_falha_inesperada(cfg, monkeypatch, caplog):
    def quebra(*_a, **_kw):
        raise RuntimeError("banco da instância indisponível")

    monkeypatch.setattr(tarefas, "executar", quebra)
    with caplog.at_level("ERROR", logger="kinsight.tarefas"):
        tarefas.Despachante(cfg)._rodar(1)  # não levanta: a thread terminaria sem passar pelo log
    assert any(r.exc_info and "tarefa #1" in r.getMessage() for r in caplog.records)


def test_reprocessar_com_novo_fuso(cfg, inst, caso, banco):
    atualizar_config(inst, caso, banco, {"timezone": "UTC", "confianca_baixa": 0.9}, "teste")
    t = tarefas.criar(inst, caso, banco, "reprocessar", {}, usuario="t", origem="cli")
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    assert banco.execute("SELECT ts_local FROM audios WHERE iped_id=1").fetchone()[0] == "2024-03-19 20:00:00"
    assert banco.execute("SELECT status_transcricao FROM audios WHERE iped_id=1").fetchone()[0] == "baixa_confianca"


def test_falha_nos_formatos_nao_derruba_a_tarefa(cfg, inst, caso, tmp_path, monkeypatch):
    from kinsight import formatos

    def explode(*a, **k):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(formatos, "preencher", explode)
    r = _importar(cfg, inst, caso, gerar_ufdr(tmp_path / "u"))
    assert r["estado"] == "concluida", r["erro"]


def test_remover_fonte(cfg, inst, caso, banco):
    banco.execute("INSERT INTO revisoes(audio_id, relevancia) VALUES (1, 3)")
    banco.commit()
    t = tarefas.criar(inst, caso, banco, "remover_fonte", {"fonte_id": 1}, usuario="t", origem="cli")
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r["erro"]
    assert Path(r["resultado"]["backup"]).is_file()
    for tabela in ("audios", "fontes", "contas", "conversas", "revisoes"):
        assert banco.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] == 0, tabela
    # A cópia de segurança preserva tudo.
    bak = sqlite3.connect(r["resultado"]["backup"])
    assert bak.execute("SELECT count(*) FROM audios").fetchone()[0] == 10


def test_exportar(cfg, inst, caso, banco):
    t = tarefas.criar(inst, caso, banco, "exportar", {}, usuario="t", origem="cli")
    r = tarefas.executar(cfg, t["id"])["resultado"]
    manifesto = Path(r["destino"]) / "manifesto.json"
    assert manifesto.is_file() and caso.dir_exports in manifesto.parents
    assert '"fontes"' in manifesto.read_text(encoding="utf-8")


def test_migracao_instalacao_antiga(cfg, dados):
    """data/kinsight.db da Etapa 1 vira o primeiro caso, com usuários e revisões preservados."""
    from kinsight.auth import criar_usuario

    legado = cfg.db_legado
    legado.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(legado)
    c.row_factory = sqlite3.Row
    c.executescript((Path(__file__).parent / "data" / "schema_v1.sql").read_text(encoding="utf-8"))
    c.execute("PRAGMA user_version = 1")
    c.execute("INSERT INTO contas(numero) VALUES ('5527900000001')")
    c.execute("INSERT INTO conversas(conta_id, jid, tipo) VALUES (1, 'x@s.whatsapp.net', 'individual')")
    for i in (1, 2):
        c.execute(
            "INSERT INTO audios(iped_id, nome, conta_id, conversa_id, transcricao, sha256) "
            "VALUES (?, ?, 1, 1, 'pix feito', 'AB')",
            (i, f"{i}.opus"),
        )
    c.execute("INSERT INTO revisoes(audio_id, relevancia, verificado) VALUES (2, 3, 1)")
    c.execute("INSERT INTO meta VALUES ('ingestao_csv', ?), ('ingestao_csv_sha256', 'FF')", (str(dados[0]),))
    c.commit()
    criar_usuario(c, "admin", "senha-forte-123", "admin")
    c.close()

    inst = abrir_instancia(cfg)
    caso = resolver_caso(inst)
    assert inst.execute("SELECT login FROM usuarios").fetchone()[0] == "admin"
    assert not legado.exists() and list(legado.parent.glob("kinsight.db.migrado-*"))
    conn = abrir_caso(caso)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert conn.execute("SELECT count(*) FROM audios WHERE fonte_id = 1").fetchone()[0] == 2
    assert conn.execute("SELECT relevancia FROM revisoes WHERE audio_id = 2").fetchone()[0] == 3
    assert conn.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'pix'").fetchone()[0] == 2
    assert conn.execute("SELECT caminho FROM fontes").fetchone()[0] == str(dados[0])
    tabelas = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "usuarios" not in tabelas and "audios_v1" not in tabelas
    assert list(caso.pasta.glob("caso.v1-*.bak"))
