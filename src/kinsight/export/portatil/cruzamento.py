"""Caso portátil (F4): o módulo Cruzamento e "No mesmo momento".

Três partes, cada uma sobre o que o pacote leva (nada do que o recorte tirou):

- **Cruzamento entre fontes** (``/cruzamento``): conversas entre os aparelhos, grupos em comum, números em comum e
  arquivos iguais, de ``kinsight.cruzamento`` com ``pacote=True``. A mensagem cuja cópia do outro lado o recorte
  tirou continua "nos dois lados" (a cópia é decidida pelo caso, só a contagem é do pacote); a agenda do aparelho
  não entra no pacote parcial. Fica de fora a fonte sem item no pacote, e o diálogo com menos de dois lados.
- **Momentos fora do padrão** (``/momento/fora-do-padrao``): picos e silêncios coordenados entre os aparelhos. A média
  "normal" de cada aparelho e as pausas só fazem sentido no caso inteiro (num recorte, uma conversa solta parece um
  pico e um período cortado parece um silêncio): saem **só no pacote do caso inteiro**, como Dossiês e Temas.
- **No mesmo momento** (``/portatil/momento``): o que aconteceu em volta de um item, em todas as conversas e fontes do
  pacote. A janela é escolhida na hora (item, minutos, horário aproximado), então não dá para gravar a resposta: o
  pacote leva uma lista curta por item com horário (epoch, id, conversa, fonte e bits) e o navegador refaz a conta
  com as mesmas regras de ``kinsight.momento.em_volta`` (``web/src/portatil/momento.ts``). As linhas que a tela mostra
  vêm da tabela do Explorador, então esta parte só existe com o módulo Explorador.

- **Acessos às contas** (``/portatil/acessos``): os do retorno do Google que aparecem em "No mesmo momento". O
  acesso é da conta, não de uma conversa: só das fontes com item no pacote, dentro do período do recorte, e o analista
  pode deixar todos de fora.

Bits de ``f``: 1 horário da própria mensagem, 2 ligação, 4 apagado, 8 cópia cuja principal também está no pacote
(conta uma vez só, como no servidor)."""

from __future__ import annotations

import sqlite3
from zoneinfo import ZoneInfo

from kinsight.api.respostas import conferir
from kinsight.api.respostas.cruzamento import Cruzamento
from kinsight.api.respostas.google import Acesso
from kinsight.api.respostas.momento import MomentosForaDoPadrao
from kinsight.cruzamento import cruzamento
from kinsight.export.leitor.recorte import Recorte
from kinsight.ingest.duplicatas import origem_das_fontes
from kinsight.ingest.google import acessos as acessos_google
from kinsight.momento import HORARIO_DA_MENSAGEM, momentos

from .itens_pacote import TABELA, tabela

BIT_HORARIO, BIT_LIGACAO, BIT_APAGADO, BIT_COPIA = 1, 2, 4, 8


def _linhas_do_momento(conn: sqlite3.Connection) -> dict[str, list]:
    """Os itens do pacote com horário, em ordem de horário e id (colunas: ep, id, conv, fonte, f)."""
    marcas = ",".join("?" * len(HORARIO_DA_MENSAGEM))
    cols: dict[str, list] = {"ep": [], "id": [], "conv": [], "fonte": [], "f": []}
    for r in conn.execute(
        f"""SELECT a.ts_epoch, a.id, a.conversa_id, a.fonte_id,
               (a.ts_fonte IN ({marcas})) AS hc, (a.tipo = 'ligacao') AS lig, (a.deleted = 1) AS ap,
               (a.duplicata_de IS NOT NULL AND a.duplicata_de IN (SELECT id FROM temp.{TABELA})) AS cp
        FROM audios a JOIN temp.{TABELA} t ON t.id = a.id WHERE a.ts_epoch IS NOT NULL
        ORDER BY a.ts_epoch, a.id""",
        HORARIO_DA_MENSAGEM,
    ):
        cols["ep"].append(r["ts_epoch"])
        cols["id"].append(r["id"])
        cols["conv"].append(r["conversa_id"])
        cols["fonte"].append(r["fonte_id"])
        cols["f"].append(
            (BIT_HORARIO if r["hc"] else 0)
            | (BIT_LIGACAO if r["lig"] else 0)
            | (BIT_APAGADO if r["ap"] else 0)
            | (BIT_COPIA if r["cp"] else 0)
        )
    return cols


def acessos_do_pacote(conn: sqlite3.Connection, tz: str, itens: list[int], r: Recorte) -> dict[str, list]:
    """``{ep, linhas}`` em ordem de horário e id: os acessos das fontes com item no pacote, no período do recorte.
    Sem a camada "origem" vai sem o nome do zip; a ação sobre um e-mail que ficou de fora vai sem o item."""
    with tabela(conn, itens):
        fontes = {
            x[0] for x in conn.execute(f"SELECT DISTINCT a.fonte_id FROM audios a JOIN temp.{TABELA} t ON t.id = a.id")
        }
    no_pacote = set(itens)
    achados: list[tuple[int, int, dict]] = []
    origem, vistos = origem_das_fontes(conn), {}
    for fonte in sorted(fontes):
        _, linhas = acessos_google.listar(conn, ZoneInfo(tz), fonte=fonte, de=r.de, ate=r.ate, fichas_de=fontes)
        if not linhas:
            continue
        epocas = dict(conn.execute("SELECT id, ts_epoch FROM acessos_conta WHERE fonte_id = ?", (fonte,)))
        for x in linhas:
            if not r.tem("origem"):
                x["arquivo"] = None
            if x["item_id"] not in no_pacote:
                x["item_id"] = None
            if fonte in origem:  # o registro que outra entrega da conta já pôs no pacote não vai de novo
                chave = (origem[fonte], x["ts_utc"], x["ip"], x["tipo"], x["android_id"] or "")
                if vistos.setdefault(chave, fonte) != fonte:
                    continue
            conferir(Acesso, x)
            achados.append((epocas[x["id"]], x["id"], x))
    achados.sort(key=lambda a: a[:2])
    return {"ep": [a[0] for a in achados], "linhas": [a[2] for a in achados]}


def gerar(
    conn: sqlite3.Connection,
    tz: str,
    itens: list[int],
    parcial: bool,
    com_explorador: bool,
    recorte: Recorte | None = None,
    acessos: bool = True,
) -> tuple[dict[str, object], dict]:
    """Chave de dado (a rota que a página pede) → resposta, e o resumo para o manifesto."""
    with tabela(conn, itens):
        cruz = cruzamento(conn, pacote=True, agenda=not parcial)
        conferir(Cruzamento, cruz)
        dados: dict[str, object] = {"/cruzamento": cruz}
        resumo: dict = {"varias": cruz["varias"], "fora_do_padrao": False, "em_volta": 0}
        if not parcial:
            # Picos e silêncios só sobre os itens que o pacote leva (no caso inteiro, os de todas as conversas).
            fora = momentos(conn, tz, pacote=True)
            conferir(MomentosForaDoPadrao, fora)
            dados["/momento/fora-do-padrao"] = fora
            resumo["fora_do_padrao"] = True
        if com_explorador:
            cols = _linhas_do_momento(conn)
            dados["/portatil/momento"] = cols
            resumo["em_volta"] = len(cols["id"])
    resumo["acessos"] = 0
    if com_explorador and acessos:
        levados = acessos_do_pacote(conn, tz, itens, recorte or Recorte())
        if levados["linhas"]:
            dados["/portatil/acessos"] = levados
            resumo["acessos"] = len(levados["linhas"])
    return dados, resumo
