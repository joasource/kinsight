"""Migração do banco do caso a partir de TODAS as versões antigas do esquema.

`tests/data/schema_v1.sql` e `tests/data/esquemas/vN.sql` são o `schema.sql` como estava no commit que criou cada
versão (tirados do histórico do git, sem dados). Cada teste cria um banco naquela versão, grava um caso sintético
mínimo com as colunas que existiam na época, abre com o `init_db` de hoje e confere que o resultado tem o mesmo
esquema de um banco novo e que nada do que estava gravado se perdeu. É a proteção do que mais custa perder: um
caso antigo que deixa de abrir depois de uma atualização.

Ao subir o `SCHEMA_VERSION`: copie o `schema.sql` ANTERIOR à mudança para `tests/data/esquemas/v<versão antiga>.sql`
(o teste `test_ha_um_esquema_guardado_para_cada_versao` cobra isso).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from kinsight.db import SCHEMA_VERSION, connect, init_db

DADOS = Path(__file__).parent / "data"
VERSOES = list(range(1, SCHEMA_VERSION))

# Caso sintético mínimo: de cada linha só entram as colunas que a tabela tinha na versão (tabela ausente é pulada).
LINHAS: list[tuple[str, dict]] = [
    (
        "fontes",
        {
            "id": 1,
            "tipo": "iped_csv",
            "caminho": "/sintetico/itens.csv",
            "sha256": "FF",
            "itens": 3,
            "importado_em": "2026-01-01T00:00:00Z",
            "importado_por": "teste",
            "atualizado_em": "2026-01-01T00:00:00Z",
        },
    ),
    ("contas", {"id": 1, "numero": "5527900000001"}),
    ("conversas", {"id": 1, "conta_id": 1, "jid": "5527911111111@s.whatsapp.net", "tipo": "individual"}),
    *[
        (
            "audios",
            {
                "id": i,
                "fonte_id": 1,
                "iped_id": i,
                "nome": f"{i}.opus",
                "ext": "opus",
                "sha256": f"AB{i}",
                "conta_id": 1,
                "conversa_id": 1,
                "ts_utc": f"2026-01-0{i}T12:00:00Z",
                "ts_epoch": 1767268800 + i * 86400,
                "transcricao": f"pagamento do pix número {i} foi feito ontem",
            },
        )
        for i in (1, 2, 3)
    ],
    ("revisoes", {"audio_id": 2, "relevancia": 3, "verificado": 1, "notas": "conferido pelo analista"}),
    ("audio_tags", {"audio_id": 2, "tag": "financeiro"}),
    ("auditoria", {"ts": "2026-01-02T00:00:00Z", "usuario": "teste", "acao": "revisar", "alvo": "audio:2"}),
    ("meta", {"chave": "timezone", "valor": "America/Sao_Paulo"}),
]


def _esquema_antigo(versao: int) -> str:
    arquivo = DADOS / "schema_v1.sql" if versao == 1 else DADOS / "esquemas" / f"v{versao}.sql"
    return arquivo.read_text(encoding="utf-8")


def _colunas(conn: sqlite3.Connection, tabela: str) -> dict[str, tuple]:
    """nome → (tipo, not null, padrão, posição na chave primária). A ordem não entra: coluna migrada vai para o fim."""
    return {r[1]: (r[2].upper(), r[3], r[4], r[5]) for r in conn.execute(f'PRAGMA table_xinfo("{tabela}")')}


def _retrato(conn: sqlite3.Connection) -> dict:
    """O esquema inteiro em forma comparável: colunas de cada tabela e o texto de índices, gatilhos e visões."""
    objetos = conn.execute(
        "SELECT type, name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
    ).fetchall()
    retrato: dict = {"tabelas": {}, "outros": {}}
    for tipo, nome, sql in objetos:
        if tipo == "table":
            retrato["tabelas"][nome] = _colunas(conn, nome)
        else:
            retrato["outros"][f"{tipo} {nome}"] = " ".join((sql or "").split())
    return retrato


def _gravar(conn: sqlite3.Connection) -> dict[str, int]:
    """Grava o caso sintético com as colunas existentes; devolve quantas linhas cada tabela recebeu."""
    gravadas: dict[str, int] = {}
    for tabela, linha in LINHAS:
        existentes = _colunas(conn, tabela)
        if not existentes:
            continue
        dados = {c: v for c, v in linha.items() if c in existentes}
        conn.execute(
            f"INSERT INTO {tabela}({', '.join(dados)}) VALUES ({', '.join('?' * len(dados))})", list(dados.values())
        )
        gravadas[tabela] = gravadas.get(tabela, 0) + 1
    conn.commit()
    return gravadas


@pytest.fixture(scope="module")
def novo(tmp_path_factory) -> dict:
    conn = connect(tmp_path_factory.mktemp("novo") / "caso.db")
    init_db(conn)
    retrato = _retrato(conn)
    conn.close()
    return retrato


def test_ha_um_esquema_guardado_para_cada_versao():
    faltam = [v for v in VERSOES if not (DADOS / "esquemas" / f"v{v}.sql").is_file() and v != 1]
    assert faltam == [], f"guarde o schema.sql antigo em tests/data/esquemas/ para: {faltam}"


@pytest.mark.parametrize("versao", VERSOES)
def test_banco_antigo_migra_para_o_esquema_atual(versao, novo, tmp_path):
    caminho = tmp_path / "caso.db"
    conn = connect(caminho)
    conn.executescript(_esquema_antigo(versao))
    conn.execute(f"PRAGMA user_version = {versao}")
    gravadas = _gravar(conn)
    assert gravadas["audios"] == 3
    conn.close()

    conn = connect(caminho)  # como o servidor faz ao abrir o caso depois de atualizado
    init_db(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert list(tmp_path.glob(f"caso.v{versao}-*.bak")), "a cópia de segurança de antes da migração não foi feita"

    migrado = _retrato(conn)
    assert sorted(migrado["tabelas"]) == sorted(novo["tabelas"])
    for tabela, colunas in novo["tabelas"].items():
        assert migrado["tabelas"][tabela] == colunas, f"tabela {tabela} difere da de um banco novo"
    assert migrado["outros"] == novo["outros"]

    # Nada do que estava gravado se perdeu, e os itens continuam com os mesmos números.
    for tabela, n in gravadas.items():
        assert conn.execute(f"SELECT count(*) FROM {tabela}").fetchone()[0] >= n, tabela
    itens = conn.execute("SELECT id, nome, sha256, transcricao, fonte_id FROM audios ORDER BY id").fetchall()
    assert [(r["id"], r["nome"], r["sha256"]) for r in itens] == [(i, f"{i}.opus", f"AB{i}") for i in (1, 2, 3)]
    assert all(r["fonte_id"] == 1 for r in itens)
    assert conn.execute("SELECT relevancia, verificado FROM revisoes WHERE audio_id = 2").fetchone()[:] == (3, 1)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    # A busca por texto acha o que já existia e o que entra depois (índice e gatilhos refeitos).
    busca = "SELECT rowid FROM audios_fts WHERE audios_fts MATCH ? ORDER BY rowid"
    assert [r[0] for r in conn.execute(busca, ("pix",))] == [1, 2, 3]
    conn.execute("UPDATE audios SET texto = 'comprovante da transferência' WHERE id = 3")
    assert [r[0] for r in conn.execute(busca, ("comprovante",))] == [3]

    # Abrir de novo não muda nada nem faz outra cópia.
    copias = len(list(tmp_path.glob("*.bak")))
    init_db(conn)
    assert _retrato(conn) == migrado
    assert len(list(tmp_path.glob("*.bak"))) == copias
    conn.close()


def test_v43_sha256_maiusculo_casa_entre_fontes_sem_perder_o_formato(tmp_path):
    sha = "ab" * 32
    conn = connect(tmp_path / "caso.db")
    conn.executescript(_esquema_antigo(42))
    conn.execute("PRAGMA user_version = 42")

    def inserir(tabela: str, dados: dict) -> None:
        marcas = ", ".join("?" * len(dados))
        conn.execute(f"INSERT INTO {tabela}({', '.join(dados)}) VALUES ({marcas})", list(dados.values()))

    for f in (1, 2):
        inserir("fontes", LINHAS[0][1] | {"id": f, "sha256": f"f{f}"})
        inserir("contas", {"id": f, "numero": f"552790000000{f}"})
        inserir("conversas", {"id": f, "conta_id": f, "jid": "x@s.whatsapp.net", "tipo": "individual"})
        inserir(
            "audios",
            {
                "id": f,
                "nome": "a.jpg",
                "fonte_id": f,
                "iped_id": 1,
                "conta_id": f,
                "conversa_id": f,
                "sha256": (sha, sha.upper())[f - 1],
                "tamanho": 10,
                "fmt": "jpg",
                "ts_epoch": 1767268800,
                "msg_uid": "m1",
            },
        )
        inserir("anexos", {"audio_id": f, "seq": 1, "tipo": "imagem", "sha256": sha, "fmt": "jpg"})
    conn.commit()

    init_db(conn)

    for tabela in ("audios", "anexos"):
        linhas = conn.execute(f"SELECT sha256, fmt FROM {tabela}").fetchall()
        assert {(r["sha256"], r["fmt"]) for r in linhas} == {(sha.upper(), "jpg")}
    assert conn.execute("SELECT duplicata_de FROM audios WHERE id = 2").fetchone()[0] == 1
    # os gatilhos voltaram: trocar o conteúdo ainda zera o formato
    conn.execute("UPDATE anexos SET sha256 = 'CD' WHERE audio_id = 1")
    assert conn.execute("SELECT fmt FROM anexos WHERE audio_id = 1").fetchone()[0] is None
    conn.close()
