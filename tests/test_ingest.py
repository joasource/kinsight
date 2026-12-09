from kinsight import rede, stats
from kinsight.ingest.paths import classify_jid, format_phone, uf_from_number
from kinsight.query import Filtros, fts_query
from tests.conftest import COMUM, CONTA_A, CONTA_B, CONTATO

TZ = "America/Sao_Paulo"


def test_classify_jid():
    assert classify_jid("5527999999999@s.whatsapp.net", "5527888888888").tipo == "individual"
    assert classify_jid("5527888888888@s.whatsapp.net", "5527888888888").tipo == "proprio"
    g = classify_jid("5522999990107-1478267308@g.us", None)
    assert g.tipo == "grupo" and "2016" in g.notas
    assert classify_jid("120363000000000002@g.us", None).tipo == "grupo"
    assert classify_jid("192741271150624@lid", None).tipo == "lid"


def test_telefone():
    assert format_phone("5527999990001") == "+55 (27) 99999-0001"
    assert format_phone("553284224430") == "+55 (32) 8422-4430"
    assert uf_from_number("553284224430") == "MG"
    assert uf_from_number("5527999990001") == "ES"


def test_fts_query():
    assert fts_query("entreg pix") == '"entreg"* "pix"*'
    assert fts_query('"vou entregar" OU pix') == '"vou entregar" OR "pix"*'
    assert fts_query("  OU ") is None
    assert fts_query("a*b(c)") is None  # pontuação separa; palavras de 1 caractere não se buscam


def test_ingestao(banco):
    c = banco
    assert c.execute("SELECT count(*) FROM audios").fetchone()[0] == 10
    assert c.execute("SELECT count(*) FROM contas").fetchone()[0] == 2
    # Duplicata sha256 entre as contas (espelho).
    assert c.execute("SELECT count(*) FROM audios WHERE n_ocorrencias = 2").fetchone()[0] == 2
    # Sessões: 20:00 e 20:10 na sessão 1; dia seguinte na sessão 2.
    sess = [r[0] for r in c.execute("SELECT sessao FROM audios WHERE iped_id IN (1,2,3) ORDER BY iped_id")]
    assert sess == [1, 1, 2]
    st = dict(c.execute("SELECT iped_id, status_transcricao FROM audios").fetchall())
    assert st[1] == "ok" and st[2] == "baixa_confianca" and st[3] == "vazia"
    # UTC → America/Sao_Paulo (UTC−3).
    assert c.execute("SELECT ts_local FROM audios WHERE iped_id=1").fetchone()[0] == "2024-03-19 17:00:00"
    # Export: data vem do nome do arquivo.
    r = c.execute("SELECT ts_local, ts_fonte FROM audios WHERE iped_id=10").fetchone()
    assert tuple(r) == ("2024-06-23 16:02:07", "nome_arquivo")
    # Todos localizados e com hash conferido.
    assert c.execute("SELECT count(*) FROM audios WHERE hash_ok = 1").fetchone()[0] == 10


def test_participantes(banco):
    ps = {p["numero"]: p for p in stats.participantes(banco)}
    assert ps[CONTA_A]["papel"] == "dono" and ps[CONTA_B]["papel"] == "dono"
    assert ps["5532922222222"]["papel"] == "comum"
    assert ps[CONTATO]["papel"] == "contato"


def test_filtros_e_busca(banco):
    tz = "America/Sao_Paulo"
    w, p = Filtros(q="pix").sql(tz)
    n = banco.execute(
        f"SELECT count(*) FROM audios a LEFT JOIN conversas c ON c.id=a.conversa_id "
        f"LEFT JOIN revisoes r ON r.audio_id=a.id WHERE {w}",
        p,
    ).fetchone()[0]
    assert n == 2
    r = stats.resumo(banco, tz, Filtros(de="2024-03-21", ate="2024-03-21"))
    assert r["itens"] == 2


def test_rede_e_espelhos(banco):
    e = stats.espelhos(banco)
    assert e["total_conteudos"] == 1 and e["entre_contas"] == 1
    g = rede.rede(banco, TZ)
    ids = {n["id"] for n in g["nos"]}
    assert f"t:{rede.chave_tel(CONTA_A)}" in ids and f"t:{rede.chave_tel(CONTATO)}" in ids
    # O áudio espelhado é o diálogo entre as duas contas, visto de cada lado: não vira "mesmo arquivo".
    assert not any(a["camada"] == "conteudo" for a in g["arestas"])


def test_arquivos_vazios_nao_ligam_conversas(banco):
    from kinsight.ingest import SHA256_VAZIO, atualizar_ocorrencias

    antes = sum(a["camada"] == "conteudo" for a in rede.rede(banco, TZ)["arestas"])
    ids = [
        r[0] for r in banco.execute("SELECT min(id) FROM audios WHERE n_ocorrencias = 1 GROUP BY conversa_id LIMIT 3")
    ]
    assert len(ids) == 3
    banco.execute(
        f"UPDATE audios SET tamanho = 0, sha256 = ? WHERE id IN ({','.join('?' * len(ids))})", (SHA256_VAZIO, *ids)
    )
    atualizar_ocorrencias(banco)
    assert banco.execute("SELECT max(n_ocorrencias) FROM audios WHERE sha256 = ?", (SHA256_VAZIO,)).fetchone()[0] == 1
    assert stats.espelhos(banco)["total_conteudos"] == 1
    assert sum(a["camada"] == "conteudo" for a in rede.rede(banco, TZ)["arestas"]) == antes


def _mesmo_arquivo(banco, numeros: tuple[str, ...]) -> str:
    """Põe o mesmo SHA-256 num áudio da conversa com cada número (conversas diferentes)."""
    sha = "AB" * 32
    for n in numeros:
        banco.execute(
            "UPDATE audios SET sha256 = ?, n_ocorrencias = ? WHERE id = "
            "(SELECT min(a.id) FROM audios a JOIN conversas c ON c.id = a.conversa_id WHERE c.numero = ?)",
            (sha, len(numeros), n),
        )
    return sha


def test_rede_conteudo_entre_conversas_diferentes(banco):
    _mesmo_arquivo(banco, (CONTATO, COMUM))
    g = rede.rede(banco, TZ)
    e = [a for a in g["arestas"] if a["camada"] == "conteudo"]
    assert len(e) == 1 and {e[0]["source"], e[0]["target"]} == {f"t:{rede.chave_tel(x)}" for x in (CONTATO, COMUM)}
    # O período é o das aparições do arquivo (antes vinha sem data e o i2 avisava linha em branco).
    ts = [
        r[0]
        for r in banco.execute("SELECT ts_local FROM audios WHERE sha256 = ? AND ts_local IS NOT NULL", ("AB" * 32,))
    ]
    assert ts and (e[0]["primeiro"], e[0]["ultimo"]) == (min(ts), max(ts))


def test_rede_conteudo_em_muitas_conversas_vira_no(banco):
    sha = _mesmo_arquivo(banco, (CONTATO, COMUM))
    g = rede.rede(banco, TZ, max_direto=1)
    hub = next(n for n in g["nos"] if n["tipo"] == "conteudo")
    assert hub["id"] == f"h:{sha}" and hub["grau"] == 0
    assert sum(a["camada"] == "conteudo" and hub["id"] in (a["source"], a["target"]) for a in g["arestas"]) == 2
    assert all(a["primeiro"] for a in g["arestas"] if hub["id"] in (a["source"], a["target"]))


def test_filtro_sha256(banco):
    sha = banco.execute("SELECT sha256 FROM audios WHERE n_ocorrencias = 2 LIMIT 1").fetchone()[0]
    r = stats.resumo(banco, "America/Sao_Paulo", Filtros(sha256=sha.lower()))
    assert r["itens"] == 2 and r["contas"] == 2


def test_conversa_compartilhados_espelho_e_encaminhamento(banco):
    from kinsight.api.routes.conversas import _compartilhados
    from kinsight.ingest import atualizar_ocorrencias

    def conversa(iped_id):
        return banco.execute(
            """SELECT c.*, ct.numero AS conta_numero FROM conversas c
            JOIN contas ct ON ct.id = c.conta_id JOIN audios a ON a.conversa_id = c.id
            WHERE a.iped_id = ?""",
            (iped_id,),
        ).fetchone()

    # Áudio 4 (conta A → B) e 6 (conta B → A): o mesmo diálogo nos dois aparelhos.
    [g] = _compartilhados(banco, conversa(4))
    assert g["relacao"] == "espelho" and g["id"] == conversa(6)["id"] and g["n"] == 1
    # O mesmo arquivo numa conversa com terceiro: encaminhamento.
    banco.execute("UPDATE audios SET sha256 = (SELECT sha256 FROM audios WHERE iped_id = 4) WHERE iped_id = 1")
    atualizar_ocorrencias(banco)
    grupos = _compartilhados(banco, conversa(1))
    assert {g["relacao"] for g in grupos} == {"encaminhamento"} and len(grupos) == 2
    assert not any(g["via_exportacao"] for g in grupos)
