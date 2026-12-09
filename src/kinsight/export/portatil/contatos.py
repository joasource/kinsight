"""Caso portátil: o módulo Contatos, ligações e apagados (listas simples do aparelho, só leitura).

Três listas sobre o que está no pacote, cada uma em arquivo próprio lido quando a aba a abre:

- **Contatos**: a agenda do aparelho e os contatos dos aplicativos (``contatos``), das fontes ativas. É cadastro do
  aparelho, não item: no pacote do **caso inteiro** vai tudo; no **parcial** só o contato com algum telefone que é de
  conversa do pacote (número da conversa, membro do grupo ou remetente de item do pacote), como Pessoas e Financeiro.
- **Ligações**: os itens ``ligacao`` do pacote (o registro de chamadas, de WhatsApp e do telefone), com a conversa.
- **Apagados**: os itens do pacote que o aparelho tinha apagado ou que a extração recuperou por carving.

Ligações e apagados saem dos mesmos itens que o leitor leva (a tabela temporária de ``itens_pacote``): nada que o
recorte tirou aparece aqui. Cada linha leva o ``conversa_id`` e o ``id`` do item, que abrem o leitor naquele ponto.
Os filtros da página (busca, direção, aplicativo, tipo) rodam no navegador sobre a lista gravada."""

from __future__ import annotations

import json
import re
import sqlite3

from kinsight.ingest.sobreposicao import chave_telefone
from kinsight.query import ativa

from .itens_pacote import TABELA, tabela

LIMITE = 200_000  # linhas por lista; acima disso a página avisa que cortou
PREVIA = 160


def _chaves_do_pacote(conn: sqlite3.Connection, conversas: set[int]) -> set[str]:
    """Telefones (chave de comparação) das conversas do pacote: número, membros e remetentes dos itens."""
    lote = json.dumps(sorted(conversas))
    brutos = [
        r[0]
        for r in conn.execute(
            "SELECT numero FROM conversas WHERE id IN (SELECT value FROM json_each(?)) "
            "UNION SELECT telefone FROM conversa_membros WHERE conversa_id IN (SELECT value FROM json_each(?)) "
            f"UNION SELECT a.remetente FROM audios a JOIN temp.{TABELA} t ON t.id = a.id",
            (lote, lote),
        )
    ]
    return {c for c in (chave_telefone(re.sub(r"@.*$", "", b)) for b in brutos if b) if c}


def _contatos(conn: sqlite3.Connection, chaves: set[str] | None) -> list[dict]:
    """``chaves``: pacote parcial (só os contatos com telefone dentro delas); ``None``: a agenda inteira."""
    ids: dict[int, list[dict]] = {}
    for r in conn.execute("SELECT contato_id, tipo, valor, valor_norm, categoria FROM contato_ids ORDER BY 1, 2, 4"):
        ids.setdefault(r["contato_id"], []).append(
            {"tipo": r["tipo"], "valor": r["valor"], "categoria": r["categoria"], "norm": r["valor_norm"]}
        )
    out = []
    for r in conn.execute(
        f"SELECT id, fonte_id, app, nome, grupo, estado_origem FROM contatos c WHERE {ativa('c.fonte_id')} "
        "ORDER BY lower(coalesce(nome, '')), id"
    ):
        meus = ids.get(r["id"], [])
        if chaves is not None and not any(
            i["tipo"] == "telefone" and chave_telefone(i["norm"]) in chaves for i in meus
        ):
            continue
        out.append(
            {
                "id": r["id"],
                "fonte_id": r["fonte_id"],
                "app": r["app"],
                "nome": r["nome"],
                "grupo": r["grupo"],
                "apagado": 1 if (r["estado_origem"] or "").lower() == "deleted" else 0,
                "ids": [{k: v for k, v in i.items() if k != "norm"} for i in meus],
            }
        )
    return out


def _json(texto: str | None) -> dict:
    try:
        return json.loads(texto or "{}") or {}
    except ValueError:
        return {}


def _segundos(duracao: object) -> int | None:
    """A duração como a fonte a informou ("00:02:35" ou número de segundos) em segundos."""
    if isinstance(duracao, (int, float)):
        return int(duracao)
    partes = str(duracao or "").split(":")
    if len(partes) == 3 and all(p.strip().isdigit() for p in partes):
        h, m, s = (int(p) for p in partes)
        return h * 3600 + m * 60 + s
    return None


def _parte(det: dict) -> str | None:
    """Com quem foi a ligação: o nome (ou o identificador) de cada outra parte, como a fonte informou."""
    nomes = [p.get("nome") or p.get("id") for p in det.get("partes") or [] if p.get("nome") or p.get("id")]
    return ", ".join(dict.fromkeys(nomes)) or None


def _ligacoes(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for r in conn.execute(
        "SELECT a.id, a.conversa_id, a.ts_local, a.app, a.de_titular, a.remetente_nome, a.texto, a.detalhes, "
        f"a.deleted, a.carved FROM audios a JOIN temp.{TABELA} t ON t.id = a.id WHERE a.tipo = 'ligacao' "
        "ORDER BY a.ts_epoch IS NULL, a.ts_epoch DESC, a.id DESC LIMIT ?",
        (LIMITE,),
    ):
        det = _json(r["detalhes"])
        out.append(
            {
                "id": r["id"],
                "conversa_id": r["conversa_id"],
                "ts": r["ts_local"],
                "app": r["app"],
                "de_titular": r["de_titular"],
                "parte": _parte(det) or r["remetente_nome"],
                "texto": r["texto"],
                "duracao": _segundos(det.get("duracao")),
                "video": 1 if det.get("video") else 0,
                "apagado": 1 if r["deleted"] or r["carved"] else 0,
            }
        )
    return out


def _apagados(conn: sqlite3.Connection, com_transcricao: bool) -> list[dict]:
    return [
        {
            "id": r["id"],
            "conversa_id": r["conversa_id"],
            "ts": r["ts_local"],
            "tipo": r["tipo"],
            "app": r["app"],
            "de_titular": r["de_titular"],
            "remetente": r["remetente_nome"],
            "previa": " ".join((r["texto"] or (r["transcricao"] if com_transcricao else None) or "").split())[:PREVIA]
            or None,
            "como": "recuperado" if r["carved"] and not r["deleted"] else "apagado",
        }
        for r in conn.execute(
            "SELECT a.id, a.conversa_id, a.ts_local, a.tipo, a.app, a.de_titular, a.remetente_nome, a.texto, "
            f"a.transcricao, a.deleted, a.carved FROM audios a JOIN temp.{TABELA} t ON t.id = a.id "
            "WHERE a.deleted = 1 OR a.carved = 1 ORDER BY a.ts_epoch IS NULL, a.ts_epoch DESC, a.id DESC LIMIT ?",
            (LIMITE,),
        )
    ]


def gerar(
    conn: sqlite3.Connection,
    itens: list[int],
    conversas: set[int],
    nomes: dict[int, str],
    parcial: bool,
    com_transcricao: bool = True,
) -> tuple[dict[str, dict], dict[str, int]]:
    """Chave de dado (a rota que a página pede) → resposta, e os totais para o manifesto."""
    with tabela(conn, itens):
        contatos = _contatos(conn, _chaves_do_pacote(conn, conversas) if parcial else None)
        ligacoes = _ligacoes(conn)
        apagados = _apagados(conn, com_transcricao)
    nomes_usados = {str(c): nomes[c] for c in {x["conversa_id"] for x in (*ligacoes, *apagados)} if c in nomes}
    dados = {
        "/portatil/contatos": {"itens": contatos, "total": len(contatos), "completo": not parcial},
        "/portatil/ligacoes": {"itens": ligacoes, "total": len(ligacoes), "cortado": len(ligacoes) >= LIMITE},
        "/portatil/apagados": {"itens": apagados, "total": len(apagados), "cortado": len(apagados) >= LIMITE},
        "/portatil/conversas-nomes": nomes_usados,
    }
    return dados, {"contatos": len(contatos), "ligacoes": len(ligacoes), "apagados": len(apagados)}
