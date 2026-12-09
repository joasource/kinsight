"""Marcadores: as etiquetas do analista com cor, comentário e tecla (página Análise, como os do IPED).

O item continua marcado em ``audio_tags`` (tag = nome do marcador); a tabela ``marcadores`` guarda só a aparência.
Etiqueta sem linha aqui (gravada por um caminho antigo) aparece com a cor que ganharia, e passa a ter linha na
primeira vez que a interface a usa. Cor inicial pelo nome (a mesma em todo caso), pulando as já usadas no caso.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3

from kinsight.db import now_iso
from kinsight.query import ativa

# Paleta do IPED: 4 fileiras × 9 matizes (escura, saturada, clara, pastel) + 3 cinzas.
PALETA = (
    "#660006", "#7C3713", "#7F6A10", "#426D36", "#175226", "#1B4772", "#202F5B", "#2E134B", "#4E1141",
    "#CF000F", "#F27935", "#E6C828", "#87D37C", "#26A65B", "#3498DB", "#446CB3", "#663398", "#831D6D",
    "#F06E78", "#FAAA78", "#FAE696", "#B5EBAA", "#78C896", "#8CBEF0", "#8CA0DC", "#B48CDC", "#BE82B4",
    "#F5CCCF", "#FCE4D7", "#FDF6D9", "#E7F6E5", "#D4EDDE", "#D6EAF8", "#DAE2F0", "#F3EFF8", "#E6D2E2",
)  # fmt: skip
CINZAS = ("#646464", "#C8C8C8", "#DCDCDC")
TECLAS = tuple("0123456789")
MAX_NOME = 60
_COR = re.compile(r"^#[0-9A-Fa-f]{6}$")


class MarcadorInvalido(ValueError):
    pass


class MarcadorInexistente(KeyError):
    pass


def normalizar(nome: str) -> str:
    """Como as etiquetas sempre foram gravadas: sem espaços sobrando e em minúsculas."""
    n = re.sub(r"\s+", " ", nome or "").strip().lower()
    if not n:
        raise MarcadorInvalido("Dê um nome ao marcador.")
    if len(n) > MAX_NOME:
        raise MarcadorInvalido(f"Nome longo demais (máximo {MAX_NOME} caracteres).")
    return n


def cor_inicial(nome: str, usadas: set[str] | frozenset[str] = frozenset()) -> str:
    """Cor da paleta pelo nome (estável entre casos), pulando as já usadas; com todas usadas, a do nome."""
    inicio = int(hashlib.sha1(nome.encode()).hexdigest(), 16) % len(PALETA)
    usadas = {c.upper() for c in usadas}
    for k in range(len(PALETA)):
        cor = PALETA[(inicio + k) % len(PALETA)]
        if cor not in usadas:
            return cor
    return PALETA[inicio]


def _cor(cor: str) -> str:
    if not _COR.match(cor or ""):
        raise MarcadorInvalido("Cor inválida (use #RRGGBB).")
    return cor.upper()


def _tecla(tecla: str | None) -> str | None:
    if tecla in (None, ""):
        return None
    if tecla not in TECLAS:
        raise MarcadorInvalido("A tecla do marcador é um algarismo de 0 a 9.")
    return tecla


def _usadas(conn: sqlite3.Connection) -> set[str]:
    return {r[0].upper() for r in conn.execute("SELECT cor FROM marcadores")}


def garantir(conn: sqlite3.Connection, nomes: list[str], login: str | None = None) -> None:
    """Cria (com a cor automática) o marcador das etiquetas que ainda não têm (sem commit)."""
    existentes = {r[0] for r in conn.execute("SELECT nome FROM marcadores")}
    usadas = _usadas(conn)
    for nome in dict.fromkeys(nomes):
        if nome in existentes:
            continue
        cor = cor_inicial(nome, usadas)
        usadas.add(cor)
        conn.execute(
            "INSERT OR IGNORE INTO marcadores(nome, cor, criado_por, criado_em) VALUES (?,?,?,?)",
            (nome, cor, login, now_iso()),
        )


def preencher(conn: sqlite3.Connection) -> None:
    """Migração v26: um marcador para cada etiqueta já usada no caso, em ordem alfabética (cores estáveis)."""
    garantir(conn, [r[0] for r in conn.execute("SELECT DISTINCT tag FROM audio_tags ORDER BY tag")])


def listar(conn: sqlite3.Connection) -> list[dict]:
    """Todos os marcadores do caso com quantos itens (das fontes ativas) têm cada um, em ordem alfabética."""
    n = dict(
        conn.execute(
            f"SELECT t.tag, count(*) FROM audio_tags t JOIN audios a ON a.id = t.audio_id WHERE {ativa()} "
            "GROUP BY t.tag"
        ).fetchall()
    )
    linhas = {r["nome"]: dict(r) for r in conn.execute("SELECT nome, cor, comentario, tecla FROM marcadores")}
    usadas = {d["cor"].upper() for d in linhas.values()}
    soltas = sorted({r[0] for r in conn.execute("SELECT DISTINCT tag FROM audio_tags")} - set(linhas))
    for nome in soltas:  # etiqueta gravada sem marcador: mostra a cor que vai ganhar
        cor = cor_inicial(nome, usadas)
        usadas.add(cor)
        linhas[nome] = {"nome": nome, "cor": cor, "comentario": None, "tecla": None}
    return [{**linhas[k], "n": n.get(k, 0)} for k in sorted(linhas)]


def marcas_por_item(conn: sqlite3.Connection) -> dict[int, list[str]]:
    """Marcadores de cada item marcado (das fontes ativas), em ordem alfabética. É o que o Leitor e Conversas pedem
    ao voltar para a aba para saber se alguém marcou ou desmarcou em outra tela."""
    marcas: dict[int, list[str]] = {}
    for audio_id, tag in conn.execute(
        f"SELECT t.audio_id, t.tag FROM audio_tags t JOIN audios a ON a.id = t.audio_id WHERE {ativa()} "
        "ORDER BY t.audio_id, t.tag"
    ):
        marcas.setdefault(audio_id, []).append(tag)
    return marcas


def obter(conn: sqlite3.Connection, nome: str) -> dict:
    for m in listar(conn):
        if m["nome"] == nome:
            return m
    raise MarcadorInexistente(f"Marcador não encontrado: {nome}")


def _existe(conn: sqlite3.Connection, nome: str) -> bool:
    return bool(
        conn.execute("SELECT 1 FROM marcadores WHERE nome = ?", (nome,)).fetchone()
        or conn.execute("SELECT 1 FROM audio_tags WHERE tag = ? LIMIT 1", (nome,)).fetchone()
    )


def _soltar_tecla(conn: sqlite3.Connection, tecla: str | None, menos: str) -> str | None:
    """Tira a tecla de outro marcador (passa para o que está sendo gravado); devolve o nome de quem a tinha."""
    if tecla is None:
        return None
    r = conn.execute("SELECT nome FROM marcadores WHERE tecla = ? AND nome != ?", (tecla, menos)).fetchone()
    if r:
        conn.execute("UPDATE marcadores SET tecla = NULL WHERE nome = ?", (r[0],))
    return r[0] if r else None


def criar(
    conn: sqlite3.Connection,
    nome: str,
    login: str,
    cor: str | None = None,
    comentario: str | None = None,
    tecla: str | None = None,
) -> dict:
    nome = normalizar(nome)
    if _existe(conn, nome):
        raise MarcadorInvalido(f"Já existe o marcador {nome!r}.")
    tecla = _tecla(tecla)
    cor = _cor(cor) if cor else cor_inicial(nome, _usadas(conn))
    tirou = _soltar_tecla(conn, tecla, nome)
    conn.execute(
        "INSERT INTO marcadores(nome, cor, comentario, tecla, criado_por, criado_em) VALUES (?,?,?,?,?,?)",
        (nome, cor, (comentario or "").strip() or None, tecla, login, now_iso()),
    )
    conn.commit()
    return {**obter(conn, nome), "tecla_de": tirou}


def editar(conn: sqlite3.Connection, nome: str, mudancas: dict, login: str) -> tuple[dict, dict]:
    """Muda nome, cor, comentário e/ou tecla. Renomear leva os itens junto. Devolve (marcador, antes)."""
    antes = obter(conn, nome)
    garantir(conn, [nome], login)
    novo = normalizar(mudancas["nome"]) if mudancas.get("nome") is not None else nome
    if novo != nome and _existe(conn, novo):
        raise MarcadorInvalido(f"Já existe o marcador {novo!r}.")
    tirou = None
    if "tecla" in mudancas:
        tecla = _tecla(mudancas["tecla"])
        tirou = _soltar_tecla(conn, tecla, nome)
        conn.execute("UPDATE marcadores SET tecla = ? WHERE nome = ?", (tecla, nome))
    if mudancas.get("cor"):
        conn.execute("UPDATE marcadores SET cor = ? WHERE nome = ?", (_cor(mudancas["cor"]), nome))
    if "comentario" in mudancas:
        comentario = (mudancas["comentario"] or "").strip() or None
        conn.execute("UPDATE marcadores SET comentario = ? WHERE nome = ?", (comentario, nome))
    if novo != nome:
        conn.execute("UPDATE marcadores SET nome = ? WHERE nome = ?", (novo, nome))
        conn.execute("UPDATE audio_tags SET tag = ? WHERE tag = ?", (novo, nome))
    conn.commit()
    return {**obter(conn, novo), "tecla_de": tirou}, antes


def apagar(conn: sqlite3.Connection, nome: str) -> int:
    """Tira o marcador de todos os itens e o apaga. Devolve quantos itens o tinham."""
    obter(conn, nome)
    n = conn.execute("DELETE FROM audio_tags WHERE tag = ?", (nome,)).rowcount
    conn.execute("DELETE FROM marcadores WHERE nome = ?", (nome,))
    conn.commit()
    return n


def aplicar(conn: sqlite3.Connection, ids: list[int], nomes: list[str], remover: bool, login: str) -> list[int]:
    """Põe (ou tira) os marcadores nos itens. Devolve os itens que mudaram (para o Desfazer)."""
    nomes = list(dict.fromkeys(normalizar(n) for n in nomes))
    mudaram: set[int] = set()
    if not remover:
        garantir(conn, nomes, login)
    for nome in nomes:
        for lote in (ids[k : k + 900] for k in range(0, len(ids), 900)):
            marca = ",".join("?" * len(lote))
            if remover:
                sql = f"DELETE FROM audio_tags WHERE tag = ? AND audio_id IN ({marca}) RETURNING audio_id"
            else:
                sql = (
                    f"INSERT OR IGNORE INTO audio_tags(audio_id, tag) SELECT id, ? FROM audios WHERE id IN ({marca}) "
                    "RETURNING audio_id"
                )
            mudaram.update(r[0] for r in conn.execute(sql, [nome, *lote]).fetchall())
    conn.commit()
    return sorted(mudaram)
