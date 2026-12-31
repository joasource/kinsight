"""Apoio dos testes: o que saiu de um anexo (texto extraído, inclusive o do analista) sobrevive à releitura."""

from kinsight import tarefas


def conferir_releitura(cfg, inst, caso, conn):
    ids = [r[0] for r in conn.execute("SELECT id FROM anexos ORDER BY id")]
    assert ids
    conn.executemany(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, criado_em) "
        "VALUES (?, 'ocr', 'analista', 'ok', 'corrigido à mão', '2026-01-01T00:00:00Z')",
        [(i,) for i in ids],
    )
    conn.commit()
    t = tarefas.criar(inst, caso, conn, "ler_itens_apple", {}, usuario="teste", origem="cli")
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"
    assert [r[0] for r in conn.execute("SELECT anexo_id FROM extracoes ORDER BY anexo_id")] == ids
