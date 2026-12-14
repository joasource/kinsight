"""Ações do admin sobre os produtos da análise e o navegador de dados: fazem o que devem e se desfazem."""

import pytest

from kinsight import controle
from kinsight.controle import dados, produtos, refazer
from tests.conftest import _foto

CTX = {"usuario": "adm", "motivo": "teste"}
AGORA = "2026-01-01T00:00:00Z"


@pytest.fixture
def cheio(rico):
    """Caso sintético com análise, síntese, pessoas, vozes e PIX."""
    c = rico
    conv = c.execute("SELECT conversa_id FROM audios WHERE id=1").fetchone()[0]
    c.execute(
        "INSERT INTO analises(id, iniciado_em, estado, perfil, provedor, modelo, prompt_versao, blocos) "
        "VALUES (1, ?, 'concluida', 'p', 'ollama', 'm', 'v1', 1)",
        (AGORA,),
    )
    c.execute(
        "INSERT INTO analise_blocos(id, analise_id, conversa_id, seq, audio_ids, entrada_hash, estado, "
        "criado_em) VALUES (1, 1, ?, 1, '[1,2]', 'h', 'ok', ?)",
        (conv, AGORA),
    )
    for aid in (1, 2):
        c.execute(
            "INSERT INTO llm_itens(audio_id, bloco_id, analise_id, relevancia, categorias, resumo, "
            "atualizado_em) VALUES (?, 1, 1, 2, '[\"financeiro\"]', 'resumo', ?)",
            (aid, AGORA),
        )
        c.execute("INSERT INTO llm_item_categorias(audio_id, categoria) VALUES (?, 'financeiro')", (aid,))
    c.execute("INSERT INTO mencoes(audio_id, bloco_id, tipo, valor, valor_norm) VALUES (1, 1, 'pessoa', 'Zé', 'ze')")
    c.execute(
        "INSERT INTO memorias_conversa(conversa_id, bloco_id, memoria, atualizado_em) VALUES (?, 1, '{}', ?)",
        (conv, AGORA),
    )
    c.execute(
        "INSERT INTO fatos(chave, tipo, descricao, conversa_id, audio_id, estado, criado_em) "
        "VALUES ('k1', 'evento', 'entrega', ?, 1, 'confirmado', ?)",
        (conv, AGORA),
    )
    c.execute(
        "INSERT INTO dossies(conversa_id, conteudo, entrada_hash, gerado_em) VALUES (?, '{}', 'h', ?)", (conv, AGORA)
    )
    c.execute(
        "INSERT INTO fios(conversa_id, texto, texto_norm, situacao, estado, atualizado_em) "
        "VALUES (?, 'pagar', 'pagar', 'aberto', 'resolvido', ?)",
        (conv, AGORA),
    )
    c.execute("INSERT INTO temas(id, nome, criado_em) VALUES (1, 'Dinheiro', ?)", (AGORA,))
    c.execute("INSERT INTO tema_audios(tema_id, audio_id) VALUES (1, 1)")
    c.execute(
        "INSERT INTO entidades(id, tipo, nome, origem, criado_em, atualizado_em) "
        "VALUES (1, 'pessoa', 'José', 'analista', ?, ?)",
        (AGORA, AGORA),
    )
    c.execute(
        "INSERT INTO entidade_ids(entidade_id, tipo, valor, valor_norm, origem, estado, decidido_por) "
        "VALUES (1, 'apelido', 'Zé', 'ze', 'llm', 'confirmado', 'ana')"
    )
    c.execute(
        "INSERT INTO vozes(id, rotulo, entidade_id, criado_em, atualizado_em) VALUES (1, 'Voz 1', 1, ?, ?)",
        (AGORA, AGORA),
    )
    c.execute("INSERT INTO voz_audios(audio_id, voz_id) VALUES (1, 1)")
    c.execute("INSERT INTO voz_separacoes(a, b, criado_em) VALUES (1, 2, ?)", (AGORA,))
    c.execute(
        "INSERT INTO pix_importacoes(id, arquivo, sha256, registros, importado_em) VALUES (1, 'c.csv', 's', 1, ?)",
        (AGORA,),
    )
    c.execute("INSERT INTO pix_chaves(importacao_id, chave, eventos, bruto) VALUES (1, '5527911111111', '[]', '{}')")
    c.commit()
    return c


def _volta(c, antes, r):
    controle.desfazer(c, r["operacao"], usuario="adm", motivo="volta")
    assert _foto(c) == antes


def _n(c, t, w="1=1", *p):
    return c.execute(f"SELECT count(*) FROM {t} WHERE {w}", p).fetchone()[0]


def test_analise(cheio):
    c = cheio
    antes = _foto(c)
    conv = c.execute("SELECT conversa_id FROM audios WHERE id=1").fetchone()[0]
    r = produtos.zerar_analise(c, conv, **CTX)
    assert r["itens"] == 2 and _n(c, "llm_itens") == 0 and _n(c, "analise_blocos") == 0
    assert _n(c, "analises") == 1  # o histórico da execução fica
    _volta(c, antes, r)

    r = produtos.apagar_analise(c, 1, com_resultados=True, **CTX)
    assert _n(c, "analises") == 0 and _n(c, "llm_itens") == 0 and _n(c, "mencoes") == 0
    _volta(c, antes, r)
    r = produtos.apagar_analise(c, 1, **CTX)  # sem resultados: itens ficam, sem a execução
    assert _n(c, "llm_itens") == 2 and _n(c, "llm_itens", "analise_id IS NULL") == 2
    _volta(c, antes, r)

    r = produtos.editar_item_llm(c, 1, {"relevancia": 3, "categorias": ["logistica", "financeiro"]}, **CTX)
    assert {x[0] for x in c.execute("SELECT categoria FROM llm_item_categorias WHERE audio_id=1")} == {
        "logistica",
        "financeiro",
    }
    _volta(c, antes, r)
    with pytest.raises(ValueError):
        produtos.editar_item_llm(c, 1, {"categorias": "nao é json"}, **CTX)


def test_sintese_vozes_pix_decisoes(cheio):
    c = cheio
    antes = _foto(c)
    r = produtos.zerar_sintese(c, **CTX)
    assert sum(_n(c, t) for t in ("fatos", "dossies", "fios", "temas", "tema_audios")) == 0
    _volta(c, antes, r)

    r = produtos.zerar_vozes(c, com_vetores=True, **CTX)
    assert _n(c, "vozes") == 0 and _n(c, "voz_audios") == 0 and _n(c, "voz_vetores") == 0
    _volta(c, antes, r)

    r = produtos.apagar_importacao_pix(c, 1, **CTX)
    assert _n(c, "pix_chaves") == 0
    _volta(c, antes, r)

    r = produtos.reabrir_decisoes(c, "entidade_ids", **CTX)
    assert r["reabertas"] == 1 and _n(c, "entidade_ids", "estado='sugerido' AND decidido_por IS NULL") == 1
    _volta(c, antes, r)
    r = produtos.reabrir_decisoes(c, "fios", **CTX)
    assert _n(c, "fios", "estado='pendente'") == 1
    _volta(c, antes, r)
    with pytest.raises(ValueError):
        produtos.reabrir_decisoes(c, "audios", **CTX)


def test_navegador_de_dados(cheio):
    c = cheio
    t = {x["tabela"]: x for x in dados.tabelas(c)}
    assert (
        t["audios"]["grupo"] == "Acervo"
        and t["pix_chaves"]["linhas"] == 1
        and t["audio_tags"]["pk"] == ["audio_id", "tag"]
    )
    r = dados.listar(c, "voz_vetores")
    assert r["linhas"][0]["vetor"] == {"blob": 16}
    assert dados.listar(c, "audios", busca="parceiro")["total"] == 2
    assert dados.listar(c, "audios", campo="conta_id", valor=None)["total"] == 0

    antes = _foto(c)
    r = dados.editar(c, "entidades", {"id": 1}, {"nome": "José da Silva"}, tz="America/Sao_Paulo", **CTX)
    assert c.execute("SELECT nome FROM entidades WHERE id=1").fetchone()[0] == "José da Silva"
    _volta(c, antes, r)
    r = dados.editar(c, "audios", {"id": 3}, {"transcricao": "via navegador"}, tz="America/Sao_Paulo", **CTX)
    assert c.execute("SELECT transcricao_versao FROM audios WHERE id=3").fetchone()[0] == "manual:adm"
    _volta(c, antes, r)

    r = dados.apagar(c, "audio_tags", chaves=[{"audio_id": 1, "tag": "pix"}], **CTX)
    assert r["linhas"] == 1 and _n(c, "audio_tags") == 1
    _volta(c, antes, r)
    r = dados.apagar(c, "entidades", todas_do_filtro=True, campo="tipo", valor="pessoa", **CTX)
    assert _n(c, "entidade_ids") == 0 and _n(c, "vozes", "entidade_id IS NULL") == 1  # cascata e SET NULL
    _volta(c, antes, r)
    # Auditoria: por padrão fica a linha "apagou N linhas"; sem rastro, nada.
    n_aud = _n(c, "auditoria")
    dados.apagar(c, "auditoria", todas_do_filtro=True, **CTX)
    assert [x["acao"] for x in c.execute("SELECT acao FROM auditoria")] == ["admin_apagar"]
    dados.apagar(c, "auditoria", todas_do_filtro=True, sem_rastro=True, **CTX)
    assert _n(c, "auditoria") == 0 and n_aud > 1
    with pytest.raises(LookupError):
        dados.listar(c, "nao_existe")
    with pytest.raises(ValueError):
        dados.apagar(c, "audio_tags", chaves=[{"audio_id": 1}], **CTX)


def test_api_dados(api, cheio):
    assert api.get("/api/admin/dados").status_code == 200
    assert api.post("/api/admin/produtos/vozes/zerar", json={}).status_code == 423
    api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "limpeza de teste"})
    r = api.post("/api/admin/produtos/analise/zerar", json={})
    assert r.status_code == 200, r.text
    assert _n(cheio, "llm_itens") == 0
    r = api.patch("/api/admin/dados/temas", json={"chave": {"id": 1}, "campos": {"nome": "Finanças"}})
    assert r.status_code == 200 and api.get("/api/admin/dados/temas").json()["linhas"][0]["nome"] == "Finanças"
    assert api.post("/api/admin/dados/temas/apagar", json={}).status_code == 400
    assert api.post("/api/admin/produtos/decisoes/audios/reabrir", json={}).status_code == 422


def test_backup_automatico_pela_cascata(cheio, monkeypatch):
    """Apagar UMA fonte pelo navegador atinge o acervo inteiro: a estimativa conta a cascata e faz backup."""
    from kinsight.controle import acervo

    c = cheio
    assert dados.estimar_cascata(c, "fontes", "id = ?", (1,)) > 20
    monkeypatch.setattr(acervo, "LIMIAR_BACKUP", 20)
    antes = _foto(c)
    r = dados.apagar(c, "fontes", chaves=[{"id": 1}], **CTX)
    assert r["backup"] and _n(c, "audios") == 0
    _volta(c, antes, r)
    r = dados.apagar(c, "temas", chaves=[{"id": 1}], **CTX)  # pequena: sem backup
    assert r["backup"] is None


def test_cli_produtos(cheio, caso):
    from typer.testing import CliRunner

    from kinsight.cli import app

    c, run = cheio, CliRunner()
    antes = _foto(c)
    r = run.invoke(app, ["admin", "zerar-vozes", "-m", "refazer", "--com-vetores", "-C", caso.slug])
    assert r.exit_code == 0, r.stdout
    assert "Vozes zeradas" in r.stdout and _n(c, "vozes") == 0 and _n(c, "voz_vetores") == 0
    op = int(r.stdout.split("Operação #")[1].split()[0])
    assert run.invoke(app, ["admin", "desfazer", str(op), "-m", "volta", "-C", caso.slug]).exit_code == 0
    assert _foto(c) == antes
    r = run.invoke(app, ["admin", "reabrir", "fios", "-m", "rever", "-C", caso.slug])
    assert r.exit_code == 0 and _n(c, "fios", "estado='pendente'") == 1
    r = run.invoke(app, ["admin", "reabrir", "audios", "-m", "x", "-C", caso.slug])
    assert r.exit_code == 1 and "Tabela sem decisões" in r.stdout
    r = run.invoke(app, ["admin", "apagar-importacao-pix", "99", "-m", "x", "-C", caso.slug])
    assert r.exit_code == 1 and "não encontrada" in r.stdout


# ─── O que as tarefas sabem refazer ──────────────────────────────────────────


@pytest.fixture
def refaveis(cheio, caso):
    """Transcrições, texto das mídias, índices, sugestões da IA, rostos e vídeos, todos sintéticos."""
    c = cheio
    ins = c.execute
    ins("UPDATE audios SET transcricao='do whisper', transcricao_versao='whisper:large-v3' WHERE id=1")
    for audio, versao, texto in (
        (1, "iped", None),
        (1, "whisper:large-v3", "do whisper"),
        (1, "whisper:small", "outra"),
        (2, "iped", "da fonte"),
        (2, "manual", "do analista"),
        (2, "whisper:large-v3", "comparada"),
        (2, "whisper:small", "comparada também"),
    ):
        par = '{"status_transcricao": "pendente"}' if versao == "iped" else None
        ins(
            "INSERT INTO transcricoes(audio_id, versao, texto, parametros, criado_em) VALUES (?,?,?,?,?)",
            (audio, versao, texto, par, AGORA),
        )
    ins(
        "INSERT INTO avaliacoes_transcricao(nome, audio_id, estrato, versao_1, versao_2, ordem, criado_em) "
        "VALUES ('a', 2, 'aleatorio', 'whisper:large-v3', 'whisper:small', 1, ?)",
        (AGORA,),
    )
    ins("INSERT INTO anexos(id, audio_id, seq, tipo, nome) VALUES (900, 3, 90, 'imagem', 'a.jpg')")
    for tipo, versao, texto, em_uso in (
        ("ocr", "tesseract:5", "lido pelo motor", 1),
        ("descricao", "ollama:visao", "uma arma", 1),
        ("ocr", "analista", "corrigido", 0),
    ):
        dados_ = '{"itens": [{"categoria": "arma", "detalhe": "pistola"}]}' if tipo == "descricao" else None
        ins(
            "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, dados, em_uso, criado_em) "
            "VALUES (900,?,?,'ok',?,?,?,?)",
            (tipo, versao, texto, dados_, em_uso, AGORA),
        )
    ins("UPDATE audios SET midia='lido pelo motor' WHERE id=3")
    ins("INSERT INTO midia_itens(audio_id, anexo_id, categoria, detalhe) VALUES (3, 900, 'arma', 'pistola')")
    ins(
        "INSERT INTO emb_trechos(audio_id, modelo, seq, inicio, fim, texto_hash, vetor) "
        "VALUES (1, 'm', 0, 0, 5, 'h', x'0000803f')"
    )
    ins("INSERT OR REPLACE INTO meta(chave, valor) VALUES ('emb_versao', '1')")
    ins(
        "INSERT INTO identificadores(audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
        "VALUES (1, 'placa', 'ABC1D23', 'ABC1D23', 'transcricao', 0, 7)"
    )
    ins("INSERT OR REPLACE INTO identificadores_lidos(audio_id, versao) VALUES (1, '2'), (3, '2')")
    ins(
        "INSERT INTO entidades(id, tipo, nome, origem, estado, criado_em, atualizado_em) "
        "VALUES (50, 'pessoa', 'Sugerida', 'llm', 'sugerida', ?, ?)",
        (AGORA, AGORA),
    )
    ins(
        "INSERT INTO resolucoes_ia(chave, entrada_hash, modelo, pedido, criado_em) VALUES ('k', 'h', 'm', '[]', ?)",
        (AGORA,),
    )
    for no, estado in (("n1", "sugestao"), ("n2", "confirmado")):
        ins(
            "INSERT INTO rede_papeis(no, conteudo, entrada_hash, estado, gerado_em) VALUES (?, '{}', 'h', ?, ?)",
            (no, estado, AGORA),
        )
    for pid, estado in ((1, "pronta"), (2, "pensando")):
        ins(
            "INSERT INTO perguntas_ia(id, alvo, pergunta, modo, estado, criada_em) "
            "VALUES (?, '1', 'q', 'inteira', ?, ?)",
            (pid, estado, AGORA),
        )
        ins(
            "INSERT INTO sintese_ia(chave, entrada_hash, modelo, pedido, criado_em) VALUES (?, ?, 'm', '[]', ?)",
            (f"pergunta|{pid}", f"p{pid}", AGORA),
        )
    for termo, estado in (("sug", "sugerido"), ("conf", "confirmado")):
        ins(
            "INSERT INTO glossario(termo, termo_norm, tipo, estado, origem, criado_em, atualizado_em) "
            "VALUES (?, ?, 'giria', ?, 'ia', ?, ?)",
            (termo, termo, estado, AGORA, AGORA),
        )
    ins("INSERT INTO videos_exibicao(chave, situacao, em) VALUES ('s', 'convertido', ?)", (AGORA,))
    ins(
        "INSERT INTO rosto_arquivos(id, sha256, motor, tipo, status, criado_em) "
        "VALUES (1, 's', 'm', 'imagem', 'ok', ?)",
        (AGORA,),
    )
    ins(
        "INSERT INTO rostos(id, arquivo_id, seq, caixa, qualidade, vetor, marca) "
        "VALUES (1, 1, 0, '[0,0,1,1]', 'boa', x'0000803f', 'irrelevante')"
    )
    c.commit()
    for rel in ("midia/rostos/ab/r.jpg", "midia/rostos/buscas/cd/foto.jpg", "midia/exibicao/ab/v.mp4"):
        f = caso.pasta / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"x")
    return c


def test_zerar_transcricoes(refaveis):
    c = refaveis
    antes = _foto(c)
    lidos = _n(c, "identificadores_lidos")
    r = refazer.zerar_transcricoes(c, **CTX)
    assert (r["versoes"], r["voltaram"], r["mantidas_avaliacao"]) == (3, 1, 2)
    a = c.execute("SELECT transcricao, status_transcricao, transcricao_versao FROM audios WHERE id=1").fetchone()
    assert tuple(a) == (None, "pendente", None)
    assert {x[0] for x in c.execute("SELECT versao FROM transcricoes WHERE audio_id=2")} == {
        "iped",
        "manual",
        "whisper:large-v3",
        "whisper:small",
    }
    assert _n(c, "identificadores") == 0
    _volta(c, antes, r)
    assert _n(c, "identificadores_lidos") == lidos
    outra = c.execute("SELECT max(id) + 1 FROM conversas").fetchone()[0]
    assert refazer.zerar_transcricoes(c, outra, **CTX)["versoes"] == 0


def test_zerar_midia(refaveis):
    c = refaveis
    antes = _foto(c)
    r = refazer.zerar_midia(c, ["ocr", "descricao"], **CTX)
    assert r["extracoes"] == 2 and r["itens"] == 1
    assert [tuple(x) for x in c.execute("SELECT versao, em_uso FROM extracoes")] == [("analista", 1)]
    assert c.execute("SELECT midia FROM audios WHERE id=3").fetchone()[0] == "corrigido"
    assert _n(c, "midia_itens") == 0
    assert c.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'corrigido'").fetchone()[0] == 1
    _volta(c, antes, r)
    assert c.execute("SELECT count(*) FROM audios_fts WHERE audios_fts MATCH 'corrigido'").fetchone()[0] == 0
    with pytest.raises(ValueError):
        refazer.zerar_midia(c, [], **CTX)


def test_zerar_indices_sugestoes_e_arquivos(refaveis, caso):
    c = refaveis
    antes = _foto(c)

    r = refazer.zerar_busca(c, **CTX)
    assert _n(c, "emb_trechos") == 0
    assert c.execute("SELECT valor FROM meta WHERE chave='emb_versao'").fetchone()[0] != "1"
    _volta(c, antes, r)

    r = refazer.zerar_identificadores(c, **CTX)
    assert _n(c, "identificadores") == 0 and _n(c, "identificadores_lidos") == 0
    _volta(c, antes, r)

    r = refazer.zerar_identificacao(c, **CTX)
    assert _n(c, "entidades", "id=50") == 0 and _n(c, "entidades", "id=1") == 1 and _n(c, "resolucoes_ia") == 0
    _volta(c, antes, r)

    r = refazer.zerar_rede_ia(c, **CTX)
    assert _n(c, "rede_papeis") == 1
    _volta(c, antes, r)
    r = refazer.zerar_rede_ia(c, com_revisadas=True, **CTX)
    assert _n(c, "rede_papeis") == 0
    _volta(c, antes, r)
    r = produtos.reabrir_decisoes(c, "rede_papeis", **CTX)
    assert r["reabertas"] == 1
    _volta(c, antes, r)

    r = refazer.apagar_perguntas(c, **CTX)
    assert [x[0] for x in c.execute("SELECT id FROM perguntas_ia")] == [2]
    assert [x[0] for x in c.execute("SELECT chave FROM sintese_ia WHERE chave LIKE 'pergunta|%'")] == ["pergunta|2"]
    _volta(c, antes, r)

    r = refazer.zerar_calibracao(c, **CTX)
    assert [x[0] for x in c.execute("SELECT termo FROM glossario")] == ["conf"]
    _volta(c, antes, r)

    video = caso.pasta / "midia/exibicao/ab/v.mp4"
    r = refazer.zerar_videos(c, **CTX)
    assert r["pastas"] == 1 and not video.exists() and _n(c, "videos_exibicao") == 0
    _volta(c, antes, r)
    assert video.exists()

    recorte, busca = caso.pasta / "midia/rostos/ab/r.jpg", caso.pasta / "midia/rostos/buscas/cd/foto.jpg"
    r = produtos.zerar_rostos(c, **CTX)
    assert _n(c, "rostos") == 1 and recorte.exists()
    r = produtos.zerar_rostos(c, com_deteccao=True, **CTX)
    assert _n(c, "rostos") == 0 and _n(c, "rosto_arquivos") == 0 and not recorte.exists() and busca.exists()
    controle.desfazer(c, r["operacao"], usuario="adm", motivo="volta")
    assert recorte.exists() and _n(c, "rostos", "marca='irrelevante'") == 1

    produtos.zerar_rostos(c, com_deteccao=True, sem_rastro=True, **CTX)
    assert not recorte.exists() and busca.exists() and not list((caso.pasta / "lixeira").rglob("r.jpg"))


def test_api_contagens_e_zerar(api, refaveis):
    r = api.get("/api/admin/produtos/contagens")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["transcricoes"] == 3 and d["midia"]["ocr"] == 1 and d["busca"] == 1 and d["rede_revisadas"] == 1
    api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "limpeza de teste"})
    for rota, corpo in (
        ("transcricoes/zerar", {}),
        ("midia/zerar", {"tipos": ["ocr"]}),
        ("busca/zerar", {}),
        ("identificadores/zerar", {}),
        ("identificacao/zerar", {}),
        ("rede/zerar", {"com_revisadas": True}),
        ("perguntas/apagar", {}),
        ("calibracao/zerar", {}),
        ("videos/zerar", {}),
        ("rostos/zerar", {"com_deteccao": True}),
        ("decisoes/glossario/reabrir", {}),
    ):
        r = api.post(f"/api/admin/produtos/{rota}", json=corpo)
        assert r.status_code == 200, f"{rota}: {r.text}"
    assert api.post("/api/admin/produtos/midia/zerar", json={"tipos": []}).status_code == 422
    d = api.get("/api/admin/produtos/contagens").json()
    assert d["transcricoes"] == d["busca"] == d["rede"] == d["rede_revisadas"] == d["videos"] == 0
