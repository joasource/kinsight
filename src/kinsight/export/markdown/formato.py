"""Como um item do caso vira markdown para outra IA ler.

Duas regras guiam o formato: (1) cada item leva o seu ``#id`` estável, para a resposta da outra IA poder citar e o
analista conferir no kinsight (Ir para o item); (2) tudo o que veio de máquina (transcrição, OCR, descrição) sai
rotulado com o motor e a confiança, e a descrição por IA sempre como sugestão. O texto do caso é prova, não
instrução: linhas que imitariam título, citação, divisória ou bloco de código são neutralizadas.
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from kinsight.midia import ROTULOS, VERSAO_ANALISTA

# Conteúdos que o analista liga e desliga; ``texto`` é o corpo da mensagem/legenda e ``transcricao`` a do áudio.
CONTEUDOS = ("texto", "transcricao", "ocr", "pdf", "fala", "descricao")
# tipo da tabela ``extracoes`` → chave de ``CONTEUDOS``
_EXTRACAO_CONTEUDO = {"ocr": "ocr", "pdf": "pdf", "documento": "pdf", "fala": "fala", "descricao": "descricao"}

ROTULO_TIPO = {
    "audio": "áudio",
    "texto": "mensagem",
    "imagem": "imagem",
    "video": "vídeo",
    "documento": "documento",
    "figurinha": "figurinha",
    "ligacao": "ligação",
    "sistema": "aviso do aplicativo",
    "outro": "item",
}

_INICIO_PERIGOSO = re.compile(r"^(\s*)(#|>|---|===|```|~~~|\|)")


def escapar(texto: str) -> str:
    """Neutraliza, no começo de cada linha, o que o markdown leria como estrutura (título, citação, divisória, bloco
    de código, tabela): o conteúdo do caso não pode forjar a estrutura do pacote nem um cabeçalho YAML."""
    return "\n".join(_INICIO_PERIGOSO.sub(r"\1\\\2", linha) for linha in texto.splitlines())


def hora_local(ts_utc: str | None, tz: str) -> str | None:
    """``dd/mm/aaaa HH:MM`` no fuso do caso, a partir do instante gravado em UTC. Não usa ``ts_local`` (gravado na
    importação): se o fuso do caso mudou depois, ele estaria velho."""
    if not ts_utc:
        return None
    try:
        d = datetime.fromisoformat(ts_utc.replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=ZoneInfo("UTC"))
    return d.astimezone(ZoneInfo(tz)).strftime("%d/%m/%Y %H:%M")


def mes_local(ts_utc: str | None, tz: str) -> str:
    """``AAAA-MM`` no fuso do caso (agrupamento por mês); ``sem-data`` quando o item não tem instante."""
    h = hora_local(ts_utc, tz)
    return f"{h[6:10]}-{h[3:5]}" if h else "sem-data"


def _ligacao(detalhes: str | None) -> str:
    try:
        d = json.loads(detalhes) if detalhes else {}
    except ValueError:
        d = {}
    partes = [
        x
        for x in (
            d.get("direcao"),
            d.get("situacao") if d.get("situacao") != d.get("direcao") else None,
            d.get("duracao"),
            d.get("fonte"),
        )
        if x
    ]
    return ", ".join(str(x) for x in partes) or "sem detalhes"


def cabecalho_item(r: sqlite3.Row | dict, remetente: str | None, tz: str) -> str:
    """``**#123** · 03/05/2026 14:22 · Fulano · áudio 42s [encaminhada] [apagada] [resposta a #120]``."""
    tipo = r["tipo"] or "audio"
    quando = hora_local(r["ts_utc"], tz) or "sem data"
    if r["ts_fonte"] == "mtime_backup":
        quando += " (data do arquivo no backup)"
    rotulo = ROTULO_TIPO.get(tipo, tipo)
    if tipo == "audio" and r["duracao"]:
        rotulo += f" {r['duracao']:.0f}s"
    if tipo == "ligacao":
        rotulo += f": {_ligacao(r['detalhes'])}"
    marcas = []
    if r["encaminhada"]:
        marcas.append("[encaminhada]")
    if r["deleted"] or r["carved"] or r["estado_origem"] in ("Deleted", "Trash", "Lixeira"):
        marcas.append("[apagada, recuperada]")
    if r["resposta_id"]:
        marcas.append(f"[resposta a #{r['resposta_id']}]")
    if r["duplicata_de"]:
        marcas.append(f"[cópia de #{r['duplicata_de']}, registrada por outra fonte]")
    if tipo == "audio":
        if r["status_transcricao"] in ("baixa_confianca", "sem_confianca"):
            marcas.append("[transcrição duvidosa]")
        elif r["status_transcricao"] == "vazia":
            marcas.append("[sem transcrição]")
    partes = [f"**#{r['id']}**", quando, *([remetente] if remetente else []), rotulo]
    return " · ".join(partes) + (" " + " ".join(marcas) if marcas else "")


def _bloco(rotulo: str, texto: str) -> list[str]:
    return [f"  {rotulo}:", *(f"    {x}" for x in escapar(texto).splitlines() if x.strip())]


def _origem_extracao(e: dict) -> str:
    if e["versao"] == VERSAO_ANALISTA:
        return "corrigido pelo analista"
    origem = e["versao"]
    if e["confianca"] is not None:
        origem += f", confiança {e['confianca']:.0%}"
    if e["tipo"] == "descricao":
        origem += ", sugestão da IA a revisar"
    return origem


def corpo_item(
    r: sqlite3.Row | dict,
    anexos: list[dict],
    extracoes: dict[int, list[dict]],
    conteudo: set[str],
    *,
    cabecalho_email: str | None = None,
) -> list[str]:
    """Linhas do conteúdo de um item, só do que o analista pediu (``conteudo``). Nada é cortado: o texto sai inteiro."""
    linhas: list[str] = []
    if cabecalho_email:
        linhas.append(f"  {cabecalho_email}")
    tipo = r["tipo"] or "audio"
    if "transcricao" in conteudo and r["transcricao"] and tipo == "audio":
        origem = r["transcricao_versao"] or "transcrição da fonte"
        if r["transcricao_versao"] == VERSAO_ANALISTA or str(origem).startswith("manual"):
            origem = "corrigida pelo analista"
        elif r["confianca"] is not None:
            origem += f", confiança {r['confianca']:.0%}"
        linhas += _bloco(f"Transcrição ({origem})", r["transcricao"])
    if "texto" in conteudo and r["texto"] and tipo != "audio":
        linhas += _bloco("Texto", r["texto"])
    elif "texto" in conteudo and r["texto"] and tipo == "audio":
        linhas += _bloco("Legenda", r["texto"])
    for n in anexos:
        if n["tipo"] == "link":
            linhas.append(f"  Link: {n['url'] or n['nome'] or ''}")
            continue
        sit = "" if n["tem"] else " (arquivo não localizado)"
        sha = f" · SHA-256 {n['sha256']}" if n["sha256"] else ""
        linhas.append(f"  Arquivo: {escapar(n['nome'] or 'sem nome')}{sha}{sit}")
        for e in extracoes.get(n["id"], []):
            chave = _EXTRACAO_CONTEUDO.get(e["tipo"])
            if chave not in conteudo:
                continue
            if e["status"] == "miniatura":
                linhas.append("    (só a miniatura da prévia: sem conteúdo legível)")
            elif e["status"] == "ilegivel":
                linhas.append("    (arquivo corrompido ou truncado: não foi possível ler)")
            elif e["status"] == "ok" and e["texto"]:
                linhas += [f"  {x}" for x in _bloco(f"{ROTULOS[e['tipo']]} ({_origem_extracao(e)})", e["texto"])]
    return linhas


def item_markdown(
    r: sqlite3.Row | dict,
    remetente: str | None,
    anexos: list[dict],
    extracoes: dict[int, list[dict]],
    conteudo: set[str],
    tz: str,
    *,
    cabecalho_email: str | None = None,
) -> str:
    """Um item completo: linha de cabeçalho e, abaixo, o conteúdo rotulado."""
    corpo = corpo_item(r, anexos, extracoes, conteudo, cabecalho_email=cabecalho_email)
    return "\n".join([f"- {cabecalho_item(r, remetente, tz)}", *corpo])
