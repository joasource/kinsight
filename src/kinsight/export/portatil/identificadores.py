"""Caso portátil: o módulo Identificadores citados (telefones, CPF/CNPJ, chaves PIX, e-mails, placas… lidos do texto).

Os mesmos dados de ``/api/identificadores`` (lista sem filtros, até ``LIMITE`` valores), contados **só sobre os itens do
pacote** (``listar(so_itens=…)``): em quantos itens, conversas e aparelhos o valor aparece, e o período, já vêm do
recorte. A página filtra a lista gravada no navegador (``adaptador.ts``), porque o servidor que filtraria não existe.

- A decisão do analista (confirmado/descartado) só vai com a camada ``triagem`` e a nota dele com ``comentarios``.
- As ligações que apontam para conversa fora do pacote saem (o nome da conversa de fora é conteúdo de fora).
- A situação da leitura (itens ainda por ler) é operacional: sai zerada."""

from __future__ import annotations

import sqlite3

from kinsight import identificadores as idf
from kinsight.api.respostas import conferir
from kinsight.api.respostas.identificadores import ListaIdentificadores
from kinsight.export.leitor.recorte import Recorte

from .itens_pacote import tabela

LIMITE = 10_000  # valores gravados (os que aparecem em mais lugares primeiro); acima disso a lista diz que cortou


def _fica(x: dict, conversas: set[int], pessoas: set[int], com_pix: bool) -> bool:
    """Uma ligação só vai se o que ela nomeia também está no pacote: conversa do pacote, pessoa do módulo Pessoas e
    chave PIX do módulo Financeiro (que, sendo parcial, não leva todas: aí a ligação PIX sai). As do Google (conta,
    recuperação, IMEI consultado) não vão: o pacote não leva os retornos do Google, como os avisos do Cruzamento."""
    if x["tipo"] == "google":
        return False
    if x["conversa_id"] is not None and x["conversa_id"] not in conversas:
        return False
    if x["tipo"] == "pessoa":
        return x["entidade_id"] in pessoas
    return x["tipo"] != "pix" or com_pix


def gerar(
    conn: sqlite3.Connection, itens: list[int], conversas: set[int], r: Recorte, pessoas: set[int], com_pix: bool
) -> dict[str, object]:
    with tabela(conn, itens) as so_itens:
        # sem as duas camadas de transcrição (o achado não diz de qual veio), o que só aparece na transcrição ou no
        # texto das mídias não existe no pacote
        campos = None if r.transcricao_inteira else ("texto",)
        lista = idf.listar(conn, servico=True, limite=LIMITE, so_itens=so_itens, campos=campos)
    linhas = []
    for i in lista["identificadores"]:
        visiveis = i["ligacoes"]
        mantidas = [x for x in visiveis if _fica(x, conversas, pessoas, com_pix)]
        linhas.append(
            i
            | {
                "ligacoes": mantidas,
                "ligacoes_total": max(len(mantidas), i["ligacoes_total"] - (len(visiveis) - len(mantidas))),
                "decisao": i["decisao"] if r.tem("triagem") else None,
                "nota": i["nota"] if r.tem("comentarios") and r.tem("triagem") else None,
            }
        )
    com_texto = len(itens)
    dados = {
        "total": lista["total"],
        "cortado": lista["total"] > LIMITE,
        "ocultos_servico": 0,
        "por_tipo": lista["por_tipo"],
        "identificadores": linhas,
        "situacao": {"com_texto": com_texto, "lidos": com_texto, "pendentes": 0, "ocorrencias": lista["total"]},
        "rotulos": idf.ROTULOS,
    }
    conferir(ListaIdentificadores, dados)
    return {"/identificadores": dados}
