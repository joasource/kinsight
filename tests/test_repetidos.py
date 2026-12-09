"""Conteúdo repetido: envios, etiquetas e rotas (dados sintéticos)."""

from kinsight.ingest.duplicatas import marcar_duplicatas
from kinsight.stats import repetidos

SHA = "CD" * 32


def _preparar(conn, linhas):
    """Põe o mesmo SHA-256 em itens existentes: (conversa, ts, de_titular)."""
    ids = [r[0] for r in conn.execute("SELECT id FROM audios ORDER BY id LIMIT ?", (len(linhas),))]
    assert len(ids) == len(linhas)
    conn.execute("UPDATE audios SET sha256 = NULL")
    for i, (conversa, ts, de) in zip(ids, linhas, strict=True):
        conta = conn.execute("SELECT conta_id FROM conversas WHERE id = ?", (conversa,)).fetchone()[0]
        conn.execute(
            "UPDATE audios SET sha256=?, tamanho=9000, tipo='audio', conversa_id=?, conta_id=?, ts_epoch=?, "
            "ts_local=datetime(?, 'unixepoch'), de_titular=?, remetente=?, duplicata_de=NULL, "
            "ts_fonte='mensagem' WHERE id=?",
            (SHA, conversa, conta, ts, ts, de, None if de else "5527900000000", i),
        )
    conn.commit()
    return ids


def _conversas(conn):
    conta = conn.execute("SELECT id FROM contas ORDER BY id LIMIT 1").fetchone()[0]
    for n in range(4):
        conn.execute(
            "INSERT INTO conversas(conta_id, jid, tipo, rotulo) VALUES (?,?, 'individual', ?)",
            (conta, f"x{n}@t", f"Conversa {n}"),
        )
    return [r[0] for r in conn.execute("SELECT id FROM conversas WHERE jid LIKE 'x%' ORDER BY jid")]


def _etiquetas(conn):
    grupos, _ = repetidos.filtrar(conn)
    return [p["id"] for p in grupos[0]["padroes"]]


def test_disseminacao_repasse_e_reenvio(banco):
    a, b, c, d = _conversas(banco)
    _preparar(banco, [(a, 1000, 0), (b, 2000, 1), (c, 3000, 1), (d, 4000, 1)])
    assert _etiquetas(banco) == ["diss", "rep"]
    _preparar(banco, [(a, 1000, 1), (a, 90000, 1)])
    assert _etiquetas(banco) == ["re"]


def test_tres_contas_um_envio(banco):
    convs = []
    for n in range(3):
        conta = banco.execute("INSERT INTO contas(numero) VALUES (?)", (f"55279111100{n}",)).lastrowid
        convs.append(
            banco.execute(
                "INSERT INTO conversas(conta_id, jid, tipo) VALUES (?, 'g@g.us', 'grupo')", (conta,)
            ).lastrowid
        )
    banco.execute("UPDATE conversas SET dialogo_id = ? WHERE jid = 'g@g.us'", (convs[0],))
    ids = _preparar(banco, [(convs[0], 1000, 1), (convs[1], 1001, 0), (convs[2], 1002, 0)])
    d = repetidos.ocorrencias(banco, SHA)
    assert d["grupo"]["envios"] == 1 and d["grupo"]["n_contas"] == 3
    assert [p["id"] for p in d["grupo"]["padroes"]] == ["lados"]
    assert [r["item_id"] for r in d["linha"][0]["registros"]] == ids
    # A cópia marcada como duplicata continua sendo o registro do outro lado.
    banco.execute("UPDATE audios SET duplicata_de = ? WHERE id = ?", (ids[0], ids[1]))
    assert repetidos.ocorrencias(banco, SHA)["grupo"]["n_contas"] == 3


def test_backup_sem_horario_nao_e_envio(banco):
    a, b, *_ = _conversas(banco)
    ids = _preparar(banco, [(a, 1000, 1), (a, 90000, 1), (b, 95000, 1)])
    banco.execute("UPDATE audios SET ts_fonte='mtime_backup', de_titular=NULL, remetente=NULL")
    d = repetidos.ocorrencias(banco, SHA)
    g = d["grupo"]
    assert (g["envios"], g["sem_horario"], g["primeiro"], g["padroes"]) == (0, 3, None, [])
    assert not any(e["horario_da_mensagem"] for e in d["linha"])
    outra = banco.execute("INSERT INTO contas(numero) VALUES ('5527922220000')").lastrowid
    banco.execute("UPDATE audios SET conta_id=? WHERE id=?", (outra, ids[2]))
    assert _etiquetas(banco) == ["pres"]
    # Pasta ou álbum não é conversa, mesmo com data confiável (fotos do iCloud).
    banco.execute("UPDATE audios SET ts_fonte='data_original', de_titular=1")
    banco.execute("UPDATE conversas SET tipo='avulso' WHERE id IN (?,?)", (a, b))
    assert repetidos.ocorrencias(banco, SHA)["grupo"]["envios"] == 0


def test_rotas(api, rico):
    marcar_duplicatas(rico)  # liga a mesma conversa vista das duas contas, como a importação faz
    rico.commit()
    r = api.get("/api/stats/espelhos").json()
    # IPED: o horário é o do arquivo no backup, então não há envio provado.
    assert r["total"] == r["contagens"]["todos"] == 1 and r["contagens"]["pres"] == 1
    sha = r["grupos"][0]["sha256"]
    assert api.get(f"/api/stats/espelhos/{sha}").json()["grupo"]["sha256"] == sha
    assert api.get(f"/api/stats/espelhos/{'0' * 64}").status_code == 404
    assert api.get("/api/stats/espelhos?q=zzzzzz").json()["total"] == 0
    csv = api.get("/api/stats/espelhos.csv")
    assert csv.status_code == 200 and sha in csv.text
