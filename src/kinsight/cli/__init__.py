"""Linha de comando do kinsight.

Toda operação pesada (importar, localizar, reprocessar, exportar, remover fonte) roda como
tarefa: aparece ao vivo na interface web, pode ser cancelada de lá e fica registrada no caso.

Um módulo por domínio; cada um registra seus comandos no `app` (comum.py) ou no seu sub-Typer.
"""

# isort: off
# A ordem dos imports é a ordem dos comandos no `kinsight --help`.
from kinsight.cli.comum import app
from kinsight.cli import gerais, casos, fontes, fontes_apple, fontes_google, fontes_grupos, fontes_conteudo  # noqa: F401
from kinsight.cli import llm, analise, entregas, markdown, vozes, midia, rostos, processamento  # noqa: F401
from kinsight.cli import tarefas, servidor, usuarios, admin, calibracao, rede, contas, entre_casos  # noqa: F401
# isort: on

app.add_typer(casos.caso_app, name="caso")
app.add_typer(fontes.fontes_app, name="fontes")
app.add_typer(tarefas.tarefas_app, name="tarefas")
app.add_typer(usuarios.usuario_app, name="usuario")
app.add_typer(admin.admin_app, name="admin")
app.add_typer(llm.llm_app, name="llm")
app.add_typer(midia.midia_app, name="midia")
app.add_typer(processamento.processamento_app, name="processamento")
app.add_typer(calibracao.calibracao_app, name="calibracao")
app.add_typer(rostos.rostos_app, name="rostos")
app.add_typer(rede.rede_app, name="rede")
app.add_typer(entregas.portatil_app, name="portatil")
app.add_typer(markdown.markdown_app, name="markdown")
app.add_typer(contas.contas_app, name="contas")
app.add_typer(entre_casos.entre_casos_app, name="entre-casos")

__all__ = ["app"]
