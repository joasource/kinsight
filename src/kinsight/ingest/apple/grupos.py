"""Grupos do retorno (fotos, backup, demais dados): o estado de cada um em ``fontes.parametros.grupos`` (sem mudar o
esquema).

``estado``: "depois" (zips cadastrados, sem itens), "importado" ou "parcial" (algum zip faltou ou foi recusado, ou a
leitura não chegou ao fim)."""

from __future__ import annotations

import json
import os
import sqlite3

from kinsight.db import now_iso
from kinsight.ingest import disco_zips as disco
from kinsight.ingest.apple.gravador import sha256_manifesto
from kinsight.ingest.apple.nomes import DEMAIS, ROTULOS_GRUPO, grupo_da_categoria, grupos_do_tipo

BACKUP_EXIGE_DEMAIS = (
    "O backup do aparelho usa o telefone e as mídias do Drive, que estão em Demais dados: marque Demais dados junto "
    "(ou importe-os antes), ou deixe o backup para depois."
)


def _fonte(conn: sqlite3.Connection, fonte_id: int) -> sqlite3.Row:
    return conn.execute("SELECT * FROM fontes WHERE id = ?", (fonte_id,)).fetchone()


def linhas(conn: sqlite3.Connection, fonte_id: int, grupo: str) -> list[sqlite3.Row]:
    """Zips cadastrados do grupo, na ordem de leitura."""
    tipo = _fonte(conn, fonte_id)["tipo"]
    rows = conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ? ORDER BY parte, zip_nome", (fonte_id,))
    return [r for r in rows if grupo_da_categoria(tipo, r["categoria"]) == grupo]


def _ja_lido(conn: sqlite3.Connection, fonte_id: int, grupo: str, par: dict) -> bool:
    if grupo == DEMAIS:  # antes de haver o grupo, esses zips eram sempre conferidos e lidos
        return all(z["sha256"] for z in linhas(conn, fonte_id, grupo))
    if grupo == "backup":  # o leitor só grava o inventário do backup quando consegue ler (manifesto presente)
        return "backup_icloud" in par
    return bool(
        conn.execute("SELECT 1 FROM audios WHERE fonte_id = ? AND app = 'fotos_icloud' LIMIT 1", (fonte_id,)).fetchone()
    )


def estado(conn: sqlite3.Connection, fonte_id: int, grupo: str) -> str | None:
    """Estado do grupo; ``None`` sem zips cadastrados. Fonte importada antes de haver estado: deduzido dos itens, e
    ``None`` se nada foi lido (a leitura dos itens continua lendo esses zips, como antes)."""
    f = _fonte(conn, fonte_id)
    par = json.loads(f["parametros"] or "{}")
    if not linhas(conn, fonte_id, grupo):
        return None
    gravado = (par.get("grupos") or {}).get(grupo, {}).get("estado")
    if gravado:
        return gravado
    return "importado" if _ja_lido(conn, fonte_id, grupo, par) else None


def _gravar(conn: sqlite3.Connection, fonte_id: int, grupo: str, **campos) -> None:
    f = _fonte(conn, fonte_id)
    par = json.loads(f["parametros"] or "{}")
    g = par.setdefault("grupos", {}).setdefault(grupo, {})
    g.update(campos)
    conn.execute("UPDATE fontes SET parametros = ? WHERE id = ?", (json.dumps(par, ensure_ascii=False), fonte_id))


def marcar_depois(conn: sqlite3.Connection, fonte_id: int, grupo: str, pasta: str) -> None:
    """Zips cadastrados para importar depois. Não rebaixa o grupo que já foi lido."""
    zips = linhas(conn, fonte_id, grupo)
    if not zips or estado(conn, fonte_id, grupo) in ("importado", "parcial"):
        return
    _gravar(
        conn, fonte_id, grupo, estado="depois", pasta=pasta, zips=len(zips),
        tamanho=sum(z["tamanho"] or 0 for z in zips), lidos_em=None,
    )  # fmt: skip


def marcar_lido(conn: sqlite3.Connection, fonte_id: int, grupo: str, recusados: list[str], pasta: str | None = None):
    """Depois de uma leitura: "importado" se todos os zips do grupo têm SHA-256 e nenhum foi recusado."""
    zips = linhas(conn, fonte_id, grupo)
    if not zips:
        return
    par = json.loads(_fonte(conn, fonte_id)["parametros"] or "{}")
    nomes = {z["zip_nome"] for z in zips}
    falhou = any(r.split(":", 1)[0] in nomes for r in recusados) or any(not z["sha256"] for z in zips)
    if grupo == "backup" and "backup_icloud" not in par:
        falhou = True
    campos = {
        "estado": "parcial" if falhou else "importado",
        "zips": len(zips),
        "tamanho": sum(z["tamanho"] or 0 for z in zips),
        "lidos_em": now_iso(),
    }
    if pasta:
        campos["pasta"] = pasta
    _gravar(conn, fonte_id, grupo, **campos)


def iniciar_demais(conn: sqlite3.Connection, fonte_id: int) -> None:
    """Antes de ler os demais dados pela primeira vez: "parcial" até ``marcar_lido``. Sem isso, uma tarefa cancelada no
    meio deixaria zips com SHA-256 e sem itens passando por "importado"."""
    if estado(conn, fonte_id, DEMAIS) != "importado":
        _gravar(conn, fonte_id, DEMAIS, estado="parcial", lidos_em=None)


def demais_pendente(conn: sqlite3.Connection, fonte_id: int | None, na_pasta: bool) -> bool:
    """Há demais dados (na pasta ou cadastrados) que a fonte ainda não importou por inteiro?"""
    if fonte_id is None:
        return na_pasta
    if estado(conn, fonte_id, DEMAIS) == "importado":
        return False
    return na_pasta or bool(linhas(conn, fonte_id, DEMAIS))


def mudar_pasta(conn: sqlite3.Connection, fonte_id: int, grupo: str, pasta: str) -> None:
    _gravar(conn, fonte_id, grupo, pasta=pasta)


def atualizar_manifesto(conn: sqlite3.Connection, fonte_id: int, *, completo: bool = True) -> str | None:
    """Manifesto da fonte com os zips já conferidos. Falta de SHA-256 só é aceita em zip de grupo "depois"; qualquer
    outra deixa o manifesto anterior como está (e devolve ``None``)."""
    f = _fonte(conn, fonte_id)
    rows = conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ?", (fonte_id,)).fetchall()
    adiados = {g for g in grupos_do_tipo(f["tipo"]) if estado(conn, fonte_id, g) in ("depois", "parcial")}
    conferidos = [(r["zip_nome"], r["sha256"]) for r in rows if r["sha256"]]
    manifesto = None
    if (
        completo
        and conferidos
        and all(r["sha256"] or grupo_da_categoria(f["tipo"], r["categoria"]) in adiados for r in rows)
    ):
        manifesto = sha256_manifesto(conferidos)
    conn.execute(
        "UPDATE fontes SET sha256 = coalesce(?, sha256), tamanho = ?, atualizado_em = ? WHERE id = ?",
        (manifesto, sum(r["tamanho"] or 0 for r in rows), now_iso(), fonte_id),
    )
    return manifesto


def liberar(conn: sqlite3.Connection, fonte_id: int, grupo: str) -> None:
    """O grupo "depois" passou a ser pedido para agora: deixa de estar adiado."""
    f = _fonte(conn, fonte_id)
    par = json.loads(f["parametros"] or "{}")
    if (par.get("grupos") or {}).get(grupo, {}).get("estado") == "depois":
        del par["grupos"][grupo]
        conn.execute("UPDATE fontes SET parametros = ? WHERE id = ?", (json.dumps(par, ensure_ascii=False), fonte_id))


def resumo(conn: sqlite3.Connection, fonte_id: int) -> list[dict]:
    """Uma linha por grupo para a página Fontes e a Integridade. Só olha o disco (tamanho dos zips), sem SHA-256."""
    f = _fonte(conn, fonte_id)
    par = json.loads(f["parametros"] or "{}")
    saida = []
    for grupo in grupos_do_tipo(f["tipo"]):
        zips = linhas(conn, fonte_id, grupo)
        pastas = [os.path.dirname(z["zip_caminho"]) for z in zips]
        pasta = disco.pasta_mais_comum(pastas) or (par.get("grupos") or {}).get(grupo, {}).get("pasta")
        saida.append(
            {
                "grupo": grupo,
                "rotulo": ROTULOS_GRUPO[grupo],
                "estado": estado(conn, fonte_id, grupo) or ("depois" if zips else "sem_zips"),
                "pasta": pasta or f["caminho"],
                "zips": len(zips),
                "tamanho": sum(z["tamanho"] or 0 for z in zips),
                "livre": disco.livre(pasta),
                "indisponiveis": disco.indisponiveis(zips),
                "sem_sha256": sum(not z["sha256"] for z in zips),
            }
        )
    return saida
