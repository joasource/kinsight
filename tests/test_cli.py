"""Linha de comando: comandos de consulta, simulações e fluxos de casos, usuários e tarefas (dados sintéticos)."""

from __future__ import annotations

import json
import sqlite3

import pytest
from typer.testing import CliRunner

from kinsight.cli import app
from tests.test_portatil import visualizador  # noqa: F401 — fixture

run = CliRunner()


def _ok(*args: str, entrada: str | None = None):
    r = run.invoke(app, list(args), input=entrada, env={"COLUMNS": "250"})
    assert r.exit_code == 0, f"{args}: {r.output}\n{r.exception!r}"
    return r


def _falha(*args: str, entrada: str | None = None):
    r = run.invoke(app, list(args), input=entrada, env={"COLUMNS": "250"})
    assert r.exit_code == 1, f"{args}: {r.output}"
    return r


# ─── Consultas e simulações: não podem quebrar no caso sintético ──────────────

CONSULTAS = [
    ["sobre"],
    ["versao"],
    ["--version"],
    ["caso", "listar"],
    ["caso", "mostrar"],
    ["fontes", "listar"],
    ["tarefas", "listar"],
    ["estatisticas"],
    ["colecoes"],
    ["portatil", "modulos"],
    ["portatil", "listar"],
    ["portatil", "previa"],
    ["markdown", "previa"],
    ["markdown", "listar"],
    ["markdown", "modelos"],
    ["midia", "situacao"],
    ["rostos", "situacao"],
    ["rostos", "situacao", "--google-fotos"],
    ["rostos", "grupos"],
    ["rostos", "buscas"],
    ["processamento", "situacao"],
    ["processamento", "situacao", "--ids"],
    ["processamento", "situacao", "--ids", "--etapa", "texto_imagens"],
    ["processamento", "situacao", "--ids", "--etapa", "midia"],
    ["processamento", "lancar", "--etapa", "midia", "--simular"],
    ["calibracao", "amostras"],
    ["calibracao", "glossario"],
    ["llm", "perfis"],
    ["buscar", "pix", "--modo", "exata"],
    ["indexar", "--simular"],
    ["analisar", "--simular"],
    ["identificar", "--sem-ia", "--simular"],
    ["sintetizar", "--simular"],
    ["midia", "extrair", "--simular"],
    ["rostos", "detectar", "--simular"],
    ["rostos", "detectar", "--simular", "--google-fotos"],
    ["vozes", "--simular"],
]


@pytest.mark.parametrize("args", CONSULTAS, ids=lambda a: " ".join(a))
def test_consultas(banco, args):
    _ok(*args)


@pytest.mark.parametrize(
    "args",
    [
        ["caso", "listar"],
        ["caso", "mostrar"],
        ["fontes", "listar"],
        ["tarefas", "listar"],
        ["midia", "situacao"],
        ["rostos", "situacao"],
        ["colecoes"],
        ["llm", "perfis"],
    ],
    ids=lambda a: " ".join(a),
)
def test_consultas_json(banco, args):
    json.loads(_ok(*args, "--json").stdout)


def test_fontes_transcricoes_simular_vale_para_o_caso_e_nao_grava(banco, tmp_path):
    base = tmp_path / "transcriptions.db"
    c = sqlite3.connect(base)
    c.execute("CREATE TABLE transcriptions(id TEXT PRIMARY KEY, text TEXT, score REAL)")
    c.commit()
    c.close()
    antes = banco.execute("SELECT count(*) FROM audios WHERE md5 IS NOT NULL").fetchone()[0]
    r = _ok("fontes", "transcricoes", str(base), "--simular")
    assert "Caso:" in r.output and "simulação" in r.output
    assert banco.execute("SELECT count(*) FROM audios WHERE md5 IS NOT NULL").fetchone()[0] == antes


# ─── Casos ────────────────────────────────────────────────────────────────────


def test_caso_criar_usar_definir_arquivar(caso, tmp_path):
    _ok("caso", "criar", "Outro Caso", "--descricao", "teste")
    casos = {c["slug"]: c for c in json.loads(_ok("caso", "listar", "--json").stdout)}
    assert set(casos) == {caso.slug, "outro-caso"} and casos["outro-caso"]["padrao"]

    _ok("caso", "usar", caso.slug)
    assert {c["slug"] for c in json.loads(_ok("caso", "listar", "--json").stdout) if c["padrao"]} == {caso.slug}
    _falha("caso", "usar", "nao-existe")

    briefing = tmp_path / "briefing.txt"
    briefing.write_text("Alvo principal: Fulano.", encoding="utf-8")
    r = _ok("caso", "definir", "sessao_gap_minutos=30", f"briefing=@{briefing}")
    assert "reprocessar" in r.output
    cfg = json.loads(_ok("caso", "mostrar", "--json").stdout)["config"]
    assert cfg["sessao_gap_minutos"] == 30 and cfg["briefing"] == "Alvo principal: Fulano."
    _falha("caso", "definir", "sem-igual")
    _falha("caso", "definir", f"briefing=@{tmp_path / 'nao-ha.txt'}")
    _falha("caso", "definir", "categorias={x")
    _falha("caso", "definir", "llm_perfil=perfil-inexistente")

    _ok("caso", "arquivar", "outro-caso")
    assert {c["slug"]: c for c in json.loads(_ok("caso", "listar", "--json").stdout)}["outro-caso"]["arquivado"]
    _ok("caso", "arquivar", "outro-caso", "--reativar")
    assert not {c["slug"]: c for c in json.loads(_ok("caso", "listar", "--json").stdout)}["outro-caso"]["arquivado"]


def test_sem_casos(cfg):
    assert "Nenhum caso" in _ok("caso", "listar").output
    assert json.loads(_ok("caso", "listar", "--json").stdout) == []
    _falha("caso", "mostrar")


# ─── Usuários ─────────────────────────────────────────────────────────────────


def test_usuarios(caso, inst):
    from kinsight.auth import autenticar

    senha = "senha-forte-123\nsenha-forte-123\n"
    r = _ok("usuario", "criar", "ana", "--nome", "Ana Teste", entrada=senha)
    assert "Ainda não enxerga nenhum caso" in r.output
    _ok("usuario", "criar", "chefe", "--papel", "admin", entrada=senha)
    assert "ana" in _ok("usuario", "listar").output

    assert "—" in _ok("usuario", "acessos", "ana").output
    assert "sem acesso → leitura" in _ok("usuario", "acesso", "ana", caso.slug, "leitura").output
    assert "Nada a alterar" in _ok("usuario", "acesso", "ana", caso.slug, "leitura").output
    assert "leitura" in _ok("usuario", "acessos", "ana").output
    assert "administrador" in _ok("usuario", "acessos", "chefe").output
    _falha("usuario", "acesso", "ninguem", caso.slug, "leitura")
    _falha("usuario", "acesso", "ana", "caso-inexistente", "leitura")

    assert "Nada a alterar" in _ok("usuario", "editar", "ana", "--nome", "Ana Teste").output
    assert "Ana Teste → Ana Maria" in _ok("usuario", "editar", "ana", "--nome", "Ana Maria").output
    assert "ana → ana2" in _ok("usuario", "editar", "ana", "--login", "ana2").output
    _ok("usuario", "editar", "ana2", "--login", "ana")
    _falha("usuario", "editar", "ana", "--login", "chefe")
    _ok("usuario", "senha", "ana", entrada="outra-senha-456\noutra-senha-456\n")
    assert autenticar(inst, "ana", "outra-senha-456") is not None

    _ok("usuario", "desativar", "ana")
    assert inst.execute("SELECT ativo FROM usuarios WHERE login='ana'").fetchone()[0] == 0

    _falha("usuario", "apagar", "ana", entrada="outro\n")
    _ok("usuario", "apagar", "ana", entrada="ana\n")
    assert inst.execute("SELECT 1 FROM usuarios WHERE login='ana'").fetchone() is None
    _falha("usuario", "apagar", "ana", "--sim")
    r = _ok("usuario", "criar", "ana", entrada=senha)
    assert "já pertenceu a um usuário apagado" in r.output

    acoes = [r[0] for r in inst.execute("SELECT acao FROM auditoria ORDER BY id")]
    assert {"usuario_criar", "usuario_editar", "usuario_senha", "usuario_apagar"} <= set(acoes)


# ─── Tarefas (executadas pela própria CLI) ────────────────────────────────────


def test_tarefa_pela_cli(banco, caso, tmp_path):
    _ok("reprocessar")
    _ok("exportar", "--destino", str(tmp_path / "saida"))
    tarefas = json.loads(_ok("tarefas", "listar", "--json").stdout)
    assert [t["estado"] for t in tarefas] == ["concluida", "concluida"]
    assert {t["origem"] for t in tarefas} == {"cli"}

    tid = tarefas[-1]["id"]
    t = json.loads(_ok("tarefas", "ver", str(tid), "--json").stdout)
    assert t["id"] == tid and t["eventos"]
    assert "Parâmetros" in _ok("tarefas", "ver", str(tid)).output
    _falha("tarefas", "ver", "9999")
    _falha("tarefas", "cancelar", "9999")
    assert "concluida" in _ok("tarefas", "cancelar", str(tid)).output
    assert any((tmp_path / "saida").rglob("*.csv"))


# ─── UFDR pela CLI: dois aparelhos, cruzamento, fonte fora do caso, entregas ───


def test_ufdr_pela_cli(caso, conn, tmp_path, visualizador):  # noqa: F811
    from tests.ufdr_sintetico import gerar_ufdr, gerar_ufdr_contato

    u1 = gerar_ufdr(tmp_path / "u1", soltos=True)
    u2 = gerar_ufdr_contato(tmp_path / "u2")
    _ok("fontes", "ufdr", str(u1), "--simular")
    assert conn.execute("SELECT count(*) FROM fontes").fetchone()[0] == 0

    _ok("fontes", "ufdr", str(u1), "--rotulo", "Celular 1", "--arquivos-aparelho")
    _ok("fontes", "ufdr", str(u2), "--rotulo", "Celular 2")
    fontes = json.loads(_ok("fontes", "listar", "--json").stdout)
    assert [f["rotulo"] for f in fontes] == ["Celular 1", "Celular 2"] and all(f["itens"] for f in fontes)
    assert "Celular 1" in _ok("fontes", "listar").output

    _ok("fontes", "fotos", "--fonte", "1")
    _ok("fontes", "arquivos", "--fonte", "1", "--simular")
    _ok("fontes", "cruzar", "--remarcar")
    json.loads(_ok("fontes", "cruzar", "--json").stdout)

    _ok("fontes", "fora", "2")
    assert "fora" in _ok("fontes", "listar").output
    _ok("fontes", "voltar", "2")
    assert all(f["fora_em"] is None for f in json.loads(_ok("fontes", "listar", "--json").stdout))

    _ok("relatorio", "--sem-audios")
    _falha("leitor", "--modelo", "integral", "--sem-arquivos")  # sem análise: precisa escolher as conversas
    conversa = str(conn.execute("SELECT min(id) FROM conversas").fetchone()[0])
    _ok("leitor", "--modelo", "integral", "--sem-arquivos", "--conversa", conversa)

    # Caso portátil: prévia, geração, lista e conferência do pacote.
    def prev_midia(*args):
        return json.loads(_ok("portatil", "previa", *args).stdout)

    assert json.loads(_ok("portatil", "previa", "--json").stdout)["itens"] >= 1
    r = run.invoke(app, ["portatil", "previa", "--modulo", "xyz"], env={"COLUMNS": "250"})
    assert r.exit_code == 2 and "desconhecido" in r.output
    assert "Defesa e juízo" in _ok("portatil", "predefinicoes").output
    assert {x["chave"] for x in json.loads(_ok("portatil", "predefinicoes", "--json").stdout)} >= {"defesa", "leve"}
    r = run.invoke(app, ["portatil", "previa", "--predefinicao", "xyz"], env={"COLUMNS": "250"})
    assert r.exit_code == 2 and "Predefinição inválida" in r.output
    prev = json.loads(_ok("portatil", "previa", "--predefinicao", "defesa", "--camada", "origem", "--json").stdout)
    assert [c["chave"] for c in prev["camadas"] if c["ativa"]] == [
        "origem"
    ]  # o que veio na linha vale sobre a predefinição
    # modo e tipos de mídia: o padrão é original + miniatura; --midia e --tipos-midia valem sobre a predefinição e o
    # --sem-arquivos
    assert prev_midia("--json")["midia"] == "originais_e_miniaturas"
    assert prev_midia("--sem-arquivos", "--json")["midia"] == "nenhuma"
    assert prev_midia("--predefinicao", "leve_miniaturas", "--json")["midia"] == "miniaturas"
    com = prev_midia("--predefinicao", "leve", "--midia", "originais", "--tipos-midia", "imagem, video", "--json")
    assert com["midia"] == "originais" and com["tipos_midia"] == ["imagem", "video"]
    r = run.invoke(app, ["portatil", "previa", "--midia", "tudo"], env={"COLUMNS": "250"})
    assert r.exit_code == 2 and "modo" in r.output
    r = run.invoke(app, ["portatil", "previa", "--tipos-midia", "gif"], env={"COLUMNS": "250"})
    assert r.exit_code == 2 and "Tipo de mídia inválido" in r.output
    _ok("portatil", "gerar", "--sem-arquivos", "--conversa", conversa)
    # com senha (da variável de ambiente, nunca como argumento): o pacote sai cifrado e sem mídia
    r = run.invoke(
        app,
        ["portatil", "gerar", "--com-senha", "--conversa", conversa],
        env={"KINSIGHT_PORTATIL_SENHA": "senha-da-cli-1234"},
    )
    assert r.exit_code == 0, r.output
    assert "senha-da-cli-1234" not in r.output
    assert len(list(caso.pasta.rglob("portatil-*/dados/cofre.js"))) == 1
    pacotes = json.loads(_ok("portatil", "listar", "--json").stdout)
    assert len(pacotes) == 2 and {bool(p["conteudo"]) for p in pacotes} == {True, False}
    pacotes = [p for p in pacotes if p["conteudo"]]
    assert len(pacotes) == 1 and pacotes[0]["nome"].startswith("portatil")
    for cifrado in caso.pasta.rglob("portatil-*/dados/cofre.js"):  # o pacote com senha também se confere
        assert "íntegro" in _ok("portatil", "verificar", str(cifrado.parent.parent)).output
    pasta = next(
        p.parent for p in caso.pasta.rglob("portatil-*/verificar.py") if not (p.parent / "dados/cofre.js").exists()
    )
    assert "íntegro" in _ok("portatil", "verificar", str(pasta)).output
    (pasta / "dados" / "leitor-base.js").write_text("alterado", encoding="utf-8")
    assert "ALTERADO" in _falha("portatil", "verificar", str(pasta)).output

    estados = [t["estado"] for t in json.loads(_ok("tarefas", "listar", "--json").stdout)]
    assert estados and set(estados) == {"concluida"}
    assert any((caso.pasta / "exports").rglob("*.docx"))


def test_build_web_acha_o_projeto_web(monkeypatch):
    """Regressão: ao virar pacote (cli/), o caminho relativo apontava para src/web."""
    from kinsight.cli import servidor

    assert (servidor.PROJETO_WEB / "package.json").is_file()
    chamados = []
    monkeypatch.setattr(servidor.subprocess, "run", lambda cmd, **kw: chamados.append((cmd, kw["cwd"])))
    _ok("build-web")
    assert [c for c, _ in chamados] == [["npm", "ci"], ["npm", "run", "build"]]
    assert {cwd for _, cwd in chamados} == {servidor.PROJETO_WEB}


def test_apple_pela_cli(caso, conn, tmp_path):
    from tests.apple_sintetico import ALVO, APPLE_ID, gerar_retorno

    pasta = gerar_retorno(tmp_path / "retorno")
    r = _ok("fontes", "apple", str(pasta), "--prever")
    assert APPLE_ID in r.output and "Backup do iCloud" in r.output and "Espaço extra em disco: nenhum" in r.output
    previa = json.loads(_ok("fontes", "apple", str(pasta), "--prever", "--json").stdout)
    assert previa["zips"] == 6 and previa["alvos"][0]["alvo"] == ALVO
    assert conn.execute("SELECT count(*) FROM fontes").fetchone()[0] == 0  # a prévia não grava

    _ok("fontes", "apple", str(pasta), "--rotulo", "Apreensão 1")
    _ok("fontes", "apple", str(pasta), "--reconferir")  # de novo: atualiza, não duplica
    fontes = json.loads(_ok("fontes", "listar", "--json").stdout)
    assert [f["tipo"] for f in fontes] == ["apple_telematico"] and fontes[0]["itens"] == 0
    assert not fontes[0]["sem_arquivo"]  # sem itens não é "sem arquivo" (o LEFT JOIN trazia uma linha nula)
    assert conn.execute("SELECT count(*) FROM fonte_arquivos").fetchone()[0] == 6
    _ok("relatorio", "--sem-audios")  # a cadeia de custódia aceita a fonte (pasta + manifesto dos zips)
    _falha("fontes", "apple", str(tmp_path), "--alvo", "9999999")


def test_apple_itens_pela_cli(caso, conn, tmp_path):
    from tests.apple_sintetico import gerar_itens, gerar_retorno

    pasta = gerar_itens(gerar_retorno(tmp_path / "retorno"))
    r = _ok("fontes", "apple", str(pasta), "--sem-itens")
    assert "Itens lidos" not in r.output and conn.execute("SELECT count(*) FROM audios").fetchone()[0] == 0
    r = _ok("fontes", "apple-itens")
    assert "Itens lidos do retorno da Apple" in r.output and "3 (1 na lixeira)" in r.output
    assert "consultas de capacidade do FaceTime" in r.output
    _ok("fontes", "apple-itens", "--fonte", "1")  # de novo: atualiza, não duplica
    assert conn.execute("SELECT count(*) FROM audios").fetchone()[0] == 11
    fontes = json.loads(_ok("fontes", "listar", "--json").stdout)
    assert fontes[0]["itens"] == 11
    _falha("fontes", "apple-itens", "--fonte", "99")


def test_transcricoes_importar_previa_e_aplicar(banco, tmp_path):
    from kinsight.db import caso_uid

    aid = banco.execute("SELECT id, sha256 FROM audios WHERE transcricao = 'Pix feito'").fetchone()
    arq = tmp_path / "transcricoes.json"
    itens = {str(aid["id"]): {"texto": "Pix de dez mil.", "sha": aid["sha256"]}}
    arq.write_text(
        json.dumps({"tipo": "kinsight-transcricoes-do-pacote", "versao": 1, "caso": caso_uid(banco), "itens": itens})
    )
    r = _ok("transcricoes-importar", str(arq))
    assert "Prévia apenas" in r.output and "1 novas" in r.output
    assert banco.execute("SELECT transcricao_versao FROM audios WHERE id = ?", (aid["id"],)).fetchone()[0] is None
    _ok("transcricoes-importar", str(arq), "--aplicar")
    assert banco.execute("SELECT transcricao, transcricao_versao FROM audios WHERE id = ?", (aid["id"],)).fetchone()[
        :
    ] == ("Pix de dez mil.", "manual")
    arq.write_text(json.dumps({"tipo": "x"}))
    assert "não é de transcrições" in _falha("transcricoes-importar", str(arq)).output


def test_fontes_formatos(banco):
    pendentes = "SELECT count(*) FROM anexos WHERE fmt IS NULL"
    antes = banco.execute(pendentes).fetchone()[0]
    assert "por ler" in _ok("fontes", "formatos", "--contar").output
    assert banco.execute(pendentes).fetchone()[0] == antes
    r = _ok("fontes", "formatos")
    assert "por ler 0 " in r.output or "Formato lido de" in r.output


def test_processamento_lancar(banco):
    # o plano da transcrição + texto das imagens: um processar_itens restrito aos tipos pedidos
    r = _ok("processamento", "lancar", "--etapa", "transcricao", "--etapa", "texto_imagens", "--simular", "--json")
    plano = json.loads(r.stdout)
    assert plano and plano[0]["operacao"] == "processar_itens"
    assert plano[0]["parametros"]["tipos"] == ["audio", "imagem"] and plano[0]["parametros"]["passos"] == ["texto"]
    # --fila só cria a tarefa (quem executa é o servidor); nada roda aqui
    r = _ok("processamento", "lancar", "--etapa", "transcricao", "--fila", "--json")
    (t,) = json.loads(r.stdout)
    assert t["operacao"] == "processar_itens"
    assert banco.execute("SELECT count(*) FROM audios").fetchone()[0] > 0
    _falha("processamento", "lancar", "--etapa", "xyz")
    _falha("processamento", "lancar")
    _falha("processamento", "lancar", "--etapa", "transcricao", "--json")  # --json exige --fila ou --simular
