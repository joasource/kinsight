"""Caso portátil: o módulo E-mails (a página /emails do kinsight, lida do pacote).

O pacote não tem servidor: aqui se grava o que as rotas ``/api/emails*`` responderiam e o adaptador do navegador
(``web/src/portatil/adaptador.ts``) as emula. A lista dos fios vai num arquivo só (lido quando a página abre) e as
mensagens em blocos de ``FIOS_POR_BLOCO`` fios, lidos quando um fio do bloco é aberto (a busca os lê todos; por isso o
HTML original vai à parte, em arquivos de ``FIOS_POR_HTML`` fios). Tudo sai do recorte: o e-mail que
ficou de fora não existe em arquivo nenhum do pacote.

Opções da geração: o arquivo dos anexos (copiado e conferido como as mídias, com o nome inerte) e o ``.eml`` byte a
byte, as duas ligadas por padrão e desligadas no pacote com senha (arquivo binário ficaria à mostra); o HTML original,
higienizado como na página, também vai por padrão (é a leitura do computador). Os campos ``arquivo`` (anexo) e ``eml``
(mensagem e cada cópia dela) só existem no pacote."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

from kinsight import marcadores as mk
from kinsight.emails import consulta, original
from kinsight.export.leitor.recorte import Recorte

FIOS_POR_BLOCO = 200
FIOS_POR_HTML = 25  # dezenas de KB por e-mail: abrir um fio lê ~1 MB, não o HTML do caso inteiro

ARQUIVO_LISTA = "dados/emails/lista.js"


def _limpar_resumo(f: dict, r: Recorte) -> dict:
    if not r.tem("marcadores"):
        f["marcadores"] = []
    if not r.tem("ia"):
        f["relevancia_ia"] = None
        f["relevancia"] = None
    return f


def _limpar_fio(fio: dict, r: Recorte, anexos: dict[int, str]) -> dict:
    for m in fio["mensagens"]:
        if not r.tem("marcadores"):
            m["marcadores"] = []
        if not r.tem("ia"):
            m["relevancia_ia"] = m["relevancia"] = None
        if not r.tem("origem"):
            m["detalhes"] = {}
        for a in m["anexos"]:
            a["arquivo"] = anexos.get(a["id"])  # só o que foi de fato copiado para o pacote
            a["tem_arquivo"] = a["arquivo"] is not None
            if not r.tem("hashes"):
                a["sha256"] = None
        m["tem_original"] = False  # recalculado em ``gerar`` se o HTML original for levado
    return fio


def gerar(
    conn: sqlite3.Connection,
    itens: set[int],
    r: Recorte,
    *,
    pasta: Path,
    anexos: dict[int, str] | None = None,
    com_eml: bool = False,
    gravar_html: Callable[[str, str, dict], None] | None = None,
    etapa: Callable[[str, int | None], None] | None = None,
) -> tuple[dict[str, object], dict[str, object], dict]:
    """Devolve ``(dados, arquivos, resumo)``.

    ``dados``: respostas gravadas direto na casca (``/emails/caixas`` e uma por conta). ``arquivos``: caminho relativo →
    conteúdo (a lista e os blocos de fios), cada um lido sob demanda. ``resumo``: o que o manifesto e a prévia contam.
    ``itens``: os e-mails do recorte (ids dos itens). ``anexos``: anexo → caminho da cópia já feita no pacote.
    ``com_eml``: grava ``emails/<item>.eml`` em ``pasta`` (o do UFDR e o "só cabeçalho" não têm original).
    ``gravar_html(arquivo, chave, conteúdo)``: leva o HTML original; chamado a cada ``FIOS_POR_HTML`` fios, para os
    ~1 GB de HTML não ficarem na memória."""
    dados: dict[str, object] = {}
    caixas = consulta.caixas(conn, so=itens)
    if not r.tem("marcadores"):
        caixas["marcadores"] = []
    dados["/emails/caixas"] = caixas
    for c in caixas["contas"]:
        por_conta = consulta.caixas(conn, conta=c["id"], so=itens)
        if not r.tem("marcadores"):
            por_conta["marcadores"] = []
        dados[f"/emails/caixas?conta={c['id']}"] = por_conta

    pagina = consulta.listar(conn, so=itens, limite=max(1, len(itens)))  # uma consulta só: cada uma reagrupa tudo
    fios = [_limpar_resumo(f, r) for f in pagina["itens"]]
    bloco_de = {f["fio"]: n // FIOS_POR_BLOCO for n, f in enumerate(fios)}
    extra = {
        r[0]: (r[1], r[2])
        for r in conn.execute(
            "SELECT a.id, a.conversa_id, e.categoria FROM audios a JOIN emails e ON e.item_id = a.id "
            "WHERE a.id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(itens)),),
        )
    }
    posicao = {f["fio"]: n for n, f in enumerate(fios)}
    for f in fios:
        f["h"] = posicao[f["fio"]] // FIOS_POR_HTML  # em que arquivo está o HTML original
        f["b"] = bloco_de[f["fio"]]  # em que arquivo de fios está a mensagem
        # a lista guarda só o que o navegador precisa para filtrar sem abrir o bloco: a categoria de cada mensagem
        # ("" = sem categoria) e as conversas de origem (o link antigo /conversas/<id> de um e-mail leva ao fio)
        f["cats"] = sorted({extra[i][1] or "" for i in f["ids"] if i in extra})
        f["convs"] = sorted({extra[i][0] for i in f["ids"] if i in extra and extra[i][0] is not None})

    arquivos: dict[str, object] = {}
    blocos: dict[int, dict[str, dict]] = {}
    originais = 0
    mensagens = 0
    eml = eml_falhas = 0
    # o do UFDR e o "só cabeçalho" não têm original (a mesma regra que a prévia conta)
    sem_original = {
        x[0]
        for x in conn.execute(
            "SELECT a.id FROM audios a JOIN emails e ON e.item_id = a.id WHERE e.so_cabecalho = 1 OR a.origem = 'ufdr'"
        )
    }
    # na ordem da lista: o arquivo de HTML de um trecho fecha antes de o seguinte começar
    grupos = sorted(consulta.agrupar_fios(conn, None, None, itens), key=lambda g: posicao[min(x["fio"] for x in g)])
    html: dict[str, dict] = {}
    html_n = 0

    def fechar_html() -> None:
        if gravar_html and html:
            gravar_html(f"dados/emails/h{html_n}.js", f"/portatil/emails/html/{html_n}", dict(html))
            html.clear()

    if etapa:
        etapa("Gravando os e-mails", len(grupos))
    for g in grupos:
        fio = _limpar_fio(consulta.abrir_grupo(conn, g), r, anexos or {})
        if (n := posicao[fio["fio"]] // FIOS_POR_HTML) != html_n:
            fechar_html()
            html_n = n
        lidos: dict[int, tuple[bytes, str]] = {}
        mensagens += len(fio["mensagens"])
        for m in fio["mensagens"]:
            m["eml"] = None
            # o mesmo e-mail em outra conta é uma mensagem só na página, mas outro original (outros bytes, outro
            # SHA-256): vai o .eml de cada cópia, não só o da primeira
            for c in m["copias"]:
                c["eml"] = None
                if not com_eml or c["id"] in sem_original:
                    continue
                try:
                    conteudo, sha = original.ler_bytes(conn, c["id"])  # confere o SHA-256 antes de entregar
                except (original.SemOriginal, original.OriginalDivergente):
                    eml_falhas += 1
                    continue
                c["eml"] = f"emails/{c['id']}.eml"
                destino = pasta / c["eml"]
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(conteudo)
                eml += 1
                if c["id"] == m["id"]:
                    m["eml"] = c["eml"]
                    lidos[m["id"]] = (conteudo, sha)
        if gravar_html:
            for m in fio["mensagens"]:
                if m["so_cabecalho"]:
                    continue
                try:
                    o = original.abrir(conn, m["id"], lidos.get(m["id"]))
                except (original.SemOriginal, original.OriginalDivergente):
                    continue
                m["tem_original"] = True
                html[f"original:{m['id']}"] = o
                originais += 1
        blocos.setdefault(bloco_de[fio["fio"]], {})[fio["fio"]] = fio
    fechar_html()
    for n, conteudo in sorted(blocos.items()):
        arquivos[f"dados/emails/b{n}.js"] = conteudo
    arquivos[ARQUIVO_LISTA] = {"itens": fios}
    # os marcadores do analista que vão no pacote. O pacote não muda, mas quem lê pode adotá-los no navegador (editar,
    # tirar, apagar): `itens` dá os e-mails de cada um para a cópia levar as mesmas marcas nos dois leitores
    no_pacote = {m["nome"] for m in caixas["marcadores"]}
    por_marcador: dict[str, list[int]] = {}
    if no_pacote:
        for item, nomes in mk.marcas_por_item(conn).items():
            if item in itens:
                for nome in nomes:
                    por_marcador.setdefault(nome, []).append(item)
    dados["/portatil/emails/marcadores"] = {
        "marcadores": [
            {
                "nome": m["nome"],
                "cor": m["cor"],
                "comentario": m["comentario"],
                "itens": sorted(por_marcador.get(m["nome"], [])),
            }
            for m in mk.listar(conn)
            if m["nome"] in no_pacote
        ],
        "paleta": list(mk.PALETA),
    }
    resumo = {
        "fios": len(fios),
        "emails": caixas["total"],
        "mensagens": mensagens,
        "contas": len(caixas["contas"]),
        "originais_html": originais,
        "eml": eml,
        "eml_falhas": eml_falhas,
        "anexos": len(anexos or {}),
        "so_cabecalho": sum(1 for f in fios if f["so_cabecalho"]),
        "ids": sorted(itens),
    }
    return dados, arquivos, resumo
