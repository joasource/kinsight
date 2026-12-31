"""Pacote de markdown do caso para outra IA: formato do item, seleção, divisão, determinismo e modelos salvos."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from kinsight.export import markdown as md
from kinsight.export.markdown import modelos
from kinsight.export.markdown.pacote import _Bloco
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture


def _gerar(conn, cc, tmp_path, **kw) -> tuple[dict, Path]:
    r = md.gerar(conn, cc, tmp_path, usuario="ana", p=md.ParamsMarkdown(**kw))
    return r, Path(r["pasta"])


def _texto(pasta: Path) -> str:
    return "\n".join(f.read_text(encoding="utf-8") for f in sorted((pasta / "conversas").rglob("*.md")))


# ─── formato ─────────────────────────────────────────────────────────────────


def test_escapar_neutraliza_estrutura_do_markdown():
    forjado = "# Título falso\n> citação\n---\nnormal\n```\nbloco\n| a | b |"
    saida = md.escapar(forjado).splitlines()
    assert saida[0] == "\\# Título falso" and saida[1] == "\\> citação" and saida[2] == "\\---"
    assert saida[3] == "normal" and saida[4] == "\\```" and saida[6] == "\\| a | b |"


def test_hora_local_converte_do_utc_para_o_fuso_do_caso():
    assert md.hora_local("2024-03-10T12:00:00Z", "America/Sao_Paulo") == "10/03/2024 09:00"
    assert md.hora_local("2024-03-10T12:00:00Z", "UTC") == "10/03/2024 12:00"
    assert md.hora_local(None, "UTC") is None and md.hora_local("lixo", "UTC") is None


def test_item_leva_id_marcas_e_origem_da_extracao():
    r = {
        "id": 7,
        "ts_utc": "2024-03-10T12:00:00Z",
        "ts_fonte": "mtime_backup",
        "tipo": "imagem",
        "duracao": None,
        "encaminhada": 1,
        "deleted": 1,
        "carved": 0,
        "estado_origem": None,
        "resposta_id": 3,
        "duplicata_de": 4,
        "detalhes": None,
        "status_transcricao": None,
        "transcricao": None,
        "transcricao_versao": None,
        "confianca": None,
        "texto": "legenda\n# não é título",
    }
    anexos = [{"id": 90, "audio_id": 7, "tipo": "imagem", "nome": "a.jpg", "url": None, "sha256": "AB", "tem": 0}]
    longo = "palavra " * 1000  # mais de 4000 caracteres: o markdown não corta
    extracoes = {
        90: [
            {"tipo": "ocr", "versao": "tesseract:5", "status": "ok", "texto": longo, "confianca": 0.9},
            {"tipo": "descricao", "versao": "ollama:visao", "status": "ok", "texto": "uma mão", "confianca": None},
        ]
    }
    txt = md.item_markdown(r, "Fulano", anexos, extracoes, set(md.CONTEUDOS), "America/Sao_Paulo")
    cab = txt.splitlines()[0]
    assert cab.startswith("- **#7** · 10/03/2024 09:00 (data do arquivo no backup) · Fulano · imagem")
    for marca in ("[encaminhada]", "[apagada, recuperada]", "[resposta a #3]", "[cópia de #4"):
        assert marca in cab
    assert "\\# não é título" in txt and "(arquivo não localizado)" in txt and "SHA-256 AB" in txt
    assert "OCR" in txt or "Texto na imagem" in txt
    assert txt.count("palavra") == 1000  # texto inteiro
    assert "sugestão da IA a revisar" in txt and "confiança 90%" in txt


def test_conteudo_escolhido_limita_o_que_sai():
    r = {
        "id": 1, "ts_utc": None, "ts_fonte": None, "tipo": "audio", "duracao": 5.0, "encaminhada": 0,
        "deleted": 0, "carved": 0,
        "estado_origem": None, "resposta_id": None, "duplicata_de": None, "detalhes": None,
        "status_transcricao": "ok", "transcricao": "fala do áudio", "transcricao_versao": "whisper:large-v3",
        "confianca": 0.8, "texto": None,
    }  # fmt: skip
    com = md.item_markdown(r, None, [], {}, {"transcricao"}, "UTC")
    sem = md.item_markdown(r, None, [], {}, {"texto"}, "UTC")
    assert "fala do áudio" in com and "whisper:large-v3, confiança 80%" in com and "sem data" in com
    assert "fala do áudio" not in sem


# ─── divisão ─────────────────────────────────────────────────────────────────


def _blocos(*dados: tuple[int, str, int]) -> list[_Bloco]:
    return [_Bloco(i, mes, None, f"- #{i}", t) for i, mes, t in dados]


def test_divisao_nao_parte_item_e_item_grande_vai_sozinho():
    blocos = _blocos((1, "2024-01", 40), (2, "2024-01", 40), (3, "2024-01", 500), (4, "2024-02", 10))
    partes = md.particionar(blocos, "conversa", 100)
    assert [[b.id for b in bs] for _, bs in partes] == [[1, 2], [3], [4]]
    assert [[b.id for b in bs] for _, bs in md.particionar(blocos, "conversa", None)] == [[1, 2, 3, 4]]


def test_divisao_por_mes_e_nome_das_partes():
    blocos = _blocos((1, "2024-01", 60), (2, "2024-01", 60), (3, "2024-02", 10))
    partes = md.particionar(blocos, "mes", 100)
    assert [(m, [b.id for b in bs]) for m, bs in partes] == [("2024-01", [1]), ("2024-01", [2]), ("2024-02", [3])]
    from kinsight.export.markdown.pacote import _nomes_das_partes

    assert _nomes_das_partes("9-x", partes) == ["9-x-2024-01-parte-1.md", "9-x-2024-01-parte-2.md", "9-x-2024-02.md"]
    assert _nomes_das_partes("9-x", md.particionar(blocos, "conversa", 100)) == [
        "9-x-parte-1.md",
        "9-x-parte-2.md",
    ]
    assert _nomes_das_partes("9-x", md.particionar(blocos, "conversa", None)) == ["9-x.md"]


# ─── pacote ──────────────────────────────────────────────────────────────────


def test_pacote_tem_estrutura_manifesto_e_citacao_por_id(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    r, pasta = _gerar(conn, cc, tmp_path)
    for f in ("LEIAME.md", "00-indice.md", "01-resumo.md", "manifesto.json"):
        assert (pasta / f).is_file()
    m = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    assert m["formato"] == md.VERSAO_FORMATO and m["fuso"] == cc.timezone and m["parametros"]["destino"] == "arquivo"
    for a in m["arquivos"]:  # cada SHA-256 do manifesto confere com o arquivo
        assert hashlib.sha256((pasta / a["caminho"]).read_bytes()).hexdigest().upper() == a["sha256"]
    texto = _texto(pasta)
    assert "**#2**" in texto and "titular da conta" in texto and "Transcrição (" in texto
    assert "(sugestão da IA a revisar)" in texto or "sugestão da IA a revisar" in texto
    assert r["itens"] == m["conteudo"]["itens"] and r["conversas"] == 6
    assert conn.execute("SELECT count(*) FROM auditoria WHERE acao = 'exportar_markdown'").fetchone()[0] == 1
    linhas = (pasta / "00-indice.md").read_text(encoding="utf-8")
    for a in m["arquivos"]:
        if a["caminho"].startswith("conversas/"):
            assert f"({a['caminho']})" in linhas  # todo link do índice existe


def test_gerar_de_novo_repete_os_sha256_dos_arquivos(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    _, p1 = _gerar(conn, cc, tmp_path / "a")
    _, p2 = _gerar(conn, cc, tmp_path / "b")
    a = {x["caminho"]: x["sha256"] for x in json.loads((p1 / "manifesto.json").read_text(encoding="utf-8"))["arquivos"]}
    b = {x["caminho"]: x["sha256"] for x in json.loads((p2 / "manifesto.json").read_text(encoding="utf-8"))["arquivos"]}
    assert a == b and a


def test_limite_pequeno_divide_sem_partir_itens(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    r, pasta = _gerar(conn, cc, tmp_path, max_tokens_arquivo=1000)
    r2, pasta2 = _gerar(conn, cc, tmp_path / "x", max_tokens_arquivo=1000, dividir_por="mes")
    assert r["itens"] == r2["itens"]
    ids = [int(x.split("**#")[1].split("**")[0]) for x in _texto(pasta).splitlines() if x.startswith("- **#")]
    assert len(ids) == len(set(ids)) == r["itens"]  # cada item uma vez só
    assert any("-2024-03" in f.name for f in (pasta2 / "conversas").rglob("*.md"))
    partes = [f for f in (pasta / "conversas").rglob("*parte-*.md")]
    for f in partes:
        cab = f.read_text(encoding="utf-8").split("---")[1]
        assert "total_partes:" in cab and "parte:" in cab


def test_recortes_e_filtros(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    total = md.previa(conn, cc, md.ParamsMarkdown())["itens"]
    so_audio = md.previa(conn, cc, md.ParamsMarkdown(tipos_item=["audio"]))
    assert so_audio["itens_por_tipo"] == {"audio": 3} and so_audio["itens"] == 3
    assert md.previa(conn, cc, md.ParamsMarkdown(tipo_conversa="grupo"))["conversas"] == 1
    assert md.previa(conn, cc, md.ParamsMarkdown(conversas=[1]))["conversas"] == 1
    assert md.previa(conn, cc, md.ParamsMarkdown(de="2024-03-11", ate="2024-03-11"))["itens"] == 2
    assert md.previa(conn, cc, md.ParamsMarkdown(de="2024-03-12"))["itens"] < total
    conn.execute("INSERT INTO audio_tags(audio_id, tag) VALUES (2, 'pix'), (3, 'pix')")
    conn.execute("INSERT INTO marcadores(nome, cor) VALUES ('pix', '#ff0000') ON CONFLICT DO NOTHING")
    assert md.previa(conn, cc, md.ParamsMarkdown(recorte="marcados", marcadores=["pix"]))["itens"] == 2
    conn.execute("UPDATE fatos SET estado = 'confirmado' WHERE audio_id = 2")
    confirmados = md.previa(conn, cc, md.ParamsMarkdown(recorte="fatos_confirmados"))
    assert confirmados["itens"] == 1
    sem_enc = md.previa(conn, cc, md.ParamsMarkdown(encaminhadas=False))
    enc = conn.execute("SELECT count(*) FROM audios WHERE encaminhada = 1").fetchone()[0]
    assert enc and sem_enc["itens"] == total - enc  # os encaminhados ficam de fora


def test_fonte_fora_do_caso_e_duplicata_nao_entram(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    total = md.previa(conn, cc, md.ParamsMarkdown())["itens"]
    conn.execute("UPDATE audios SET duplicata_de = 2 WHERE id = 3")
    assert md.previa(conn, cc, md.ParamsMarkdown())["itens"] == total - 1
    com = md.previa(conn, cc, md.ParamsMarkdown(duplicatas=True))["itens"]
    assert com == total
    _, pasta = _gerar(conn, cc, tmp_path, duplicatas=True)
    assert "[cópia de #2" in _texto(pasta)
    conn.execute("UPDATE fontes SET fora_em = '2024-01-01T00:00:00Z'")
    with pytest.raises(ValueError, match="Nenhum item"):
        md.gerar(conn, cc, tmp_path / "y", usuario="a", p=md.ParamsMarkdown())


def test_conteudo_sem_extracoes_nao_traz_ocr(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    _, completo = _gerar(conn, cc, tmp_path / "a")
    _, enxuto = _gerar(conn, cc, tmp_path / "b", conteudo=["texto"])
    assert "Comprovante Pix" in _texto(completo)
    assert "Comprovante Pix" not in _texto(enxuto) and "Transcrição (" not in _texto(enxuto)


def test_sem_resumo_ia_nao_gera_01(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    _, pasta = _gerar(conn, cc, tmp_path, resumo_ia=False)
    assert not (pasta / "01-resumo.md").exists()


def test_resumo_rotula_confirmado_e_sugestao(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    conn.execute("UPDATE fatos SET estado = 'confirmado' WHERE audio_id = 2")
    conn.execute("UPDATE dossies SET revisado_por = 'ana' WHERE conversa_id = 1")
    _, pasta = _gerar(conn, cc, tmp_path)
    resumo = (pasta / "01-resumo.md").read_text(encoding="utf-8")
    assert "[confirmado] (transacao, #2)" in resumo and "[sugestão da IA] (transacao, #3)" in resumo
    assert "[confirmado: revisado por ana]" in resumo and "[sugestão da IA, não revisada]" in resumo


def test_previa_avisa_ia_externa_sem_autorizacao(ufdr_sintetizado):  # noqa: F811
    conn, cc = ufdr_sintetizado
    pv = md.previa(conn, cc, md.ParamsMarkdown(destino="ia_externa"))
    assert pv["autorizacao_registrada"] is False and "recusada" in pv["avisos"][0]
    cc2 = cc.model_copy(update={"autorizacao_llm_externo": "Ofício 12/2026"})
    pv2 = md.previa(conn, cc2, md.ParamsMarkdown(destino="ia_externa"))
    assert pv2["autorizacao_registrada"] and pv2["autorizacao"] == "Ofício 12/2026" and "texto puro" in pv2["avisos"][0]


def test_listar_e_zipar(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    r, pasta = _gerar(conn, cc, tmp_path)
    lista = md.listar(tmp_path)
    assert [x["nome"] for x in lista] == [r["nome"]] and lista[0]["bytes"] > 0
    assert md.pasta_pacote(tmp_path, r["nome"]) == pasta
    for ruim in ("../x", "portatil-1", "markdown-nao-existe"):
        with pytest.raises(KeyError):
            md.pasta_pacote(tmp_path, ruim)
    import zipfile

    z = md.zipar(pasta, tmp_path / "x.zip")
    with zipfile.ZipFile(z) as zf:
        assert f"{pasta.name}/manifesto.json" in zf.namelist() and zf.testzip() is None


def test_parametros_invalidos():
    with pytest.raises(ValueError, match="Tipo de item"):
        md.ParamsMarkdown(tipos_item=["foguete"])
    with pytest.raises(ValueError, match="Acervo"):
        md.ParamsMarkdown(acervos=["gaveta"])
    with pytest.raises(ValueError, match="ao menos um conteúdo"):
        md.ParamsMarkdown(conteudo=[])
    with pytest.raises(ValueError, match="depois da final"):
        md.ParamsMarkdown(de="2024-03-12", ate="2024-03-11")


# ─── modelos salvos ──────────────────────────────────────────────────────────


def test_modelos_salvos_no_caso(conn):
    assert md.listar_modelos(conn) == []
    md.salvar_modelo(conn, "  Só   áudios  ", md.ParamsMarkdown(tipos_item=["audio"], destino="ia_externa"))
    md.salvar_modelo(conn, "Tudo", md.ParamsMarkdown())
    nomes = [m["nome"] for m in md.listar_modelos(conn)]
    assert nomes == ["Só áudios", "Tudo"]
    m = md.listar_modelos(conn)[0]["parametros"]
    assert m["tipos_item"] == ["audio"] and "destino" not in m  # o destino não é salvo: cada geração declara o seu
    md.apagar_modelo(conn, "Tudo")
    assert [x["nome"] for x in md.listar_modelos(conn)] == ["Só áudios"]
    with pytest.raises(KeyError):
        md.apagar_modelo(conn, "Tudo")
    with pytest.raises(ValueError, match="nome"):
        md.salvar_modelo(conn, "   ", md.ParamsMarkdown())


def test_modelo_antigo_com_campo_desconhecido_ainda_abre(conn):
    from kinsight.db import set_meta

    set_meta(conn, modelos.CHAVE, json.dumps({"velho": {"tipos_item": ["texto"], "campo_que_saiu": 1}}))
    assert md.listar_modelos(conn)[0]["parametros"]["tipos_item"] == ["texto"]
    set_meta(conn, modelos.CHAVE, "{lixo")
    assert md.listar_modelos(conn) == []


def test_limite_de_modelos(conn):
    for i in range(modelos.MAX_MODELOS):
        md.salvar_modelo(conn, f"m{i}", md.ParamsMarkdown())
    with pytest.raises(ValueError, match="já tem"):
        md.salvar_modelo(conn, "um a mais", md.ParamsMarkdown())
    md.salvar_modelo(conn, "m0", md.ParamsMarkdown(tipos_item=["audio"]))  # trocar um existente é permitido


def test_resumo_obedece_ao_recorte_do_pacote(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    conn.execute("UPDATE fatos SET estado = 'confirmado' WHERE audio_id IN (2, 3)")
    conn.execute("UPDATE audios SET deleted = 0, carved = 0, estado_origem = NULL")
    conn.execute("UPDATE audios SET carved = 1 WHERE id = 3")
    _, pasta = _gerar(conn, cc, tmp_path, apagados=False)
    resumo = (pasta / "01-resumo.md").read_text(encoding="utf-8")
    assert "#2)" in resumo and "#3)" not in resumo
    assert "Dossiê não incluído" in resumo and "#3 " not in resumo
    assert "**#3**" not in _texto(pasta)


def test_item_recuperado_leva_a_marca_de_apagado(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    conn.execute("UPDATE audios SET deleted = 0, estado_origem = NULL, carved = 1 WHERE id = 3")
    _, pasta = _gerar(conn, cc, tmp_path)
    cab = next(linha for linha in _texto(pasta).splitlines() if linha.startswith("- **#3**"))
    assert "[apagada, recuperada]" in cab
