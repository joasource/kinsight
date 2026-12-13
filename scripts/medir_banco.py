"""Mede o que ocupa espaço no banco de um caso, sem tocar no original.

Uso:
    python scripts/medir_banco.py <caso.db ou pasta> [...] [--tmp PASTA] [--linhas N]

Serve para decidir com número, e não pelo desenho do esquema, se vale tirar alguma parte do caso.db (os vetores
da busca semântica são o candidato) ou só compactá-lo. Cada banco é copiado pela API de backup para uma pasta
temporária, apagada no fim, e a medição é feita na cópia. A saída mostra só nomes de tabela e tamanhos: nada do
conteúdo, nem o nome ou o caminho do caso.

Com o contêiner no ar, rodar dentro dele (nunca o SQLite do host sobre ``data/``):
    docker compose exec -T kinsight python - "$PWD/data" < scripts/medir_banco.py
"""

from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path


def achar(caminhos: list[Path]) -> list[Path]:
    """Os ``caso.db`` pedidos; uma pasta é procurada por inteiro."""
    bancos: list[Path] = []
    for caminho in caminhos:
        bancos += sorted(caminho.rglob("caso.db")) if caminho.is_dir() else [caminho]
    return list(dict.fromkeys(bancos))


def medir(banco: Path, tmp: Path | None = None) -> dict:
    """Total, espaço livre e bytes por tabela (índices contam na tabela deles), medidos numa cópia do banco."""
    with tempfile.TemporaryDirectory(dir=tmp, prefix="medir_banco_") as pasta:
        if shutil.disk_usage(pasta).free < banco.stat().st_size:
            raise OSError("sem espaço para a cópia; indique outra pasta com --tmp")
        copia = Path(pasta) / "copia.db"
        somente_leitura = f"{banco.resolve().as_uri()}?mode=ro"
        with (
            closing(sqlite3.connect(somente_leitura, uri=True, timeout=30)) as origem,
            closing(sqlite3.connect(copia)) as alvo,
        ):
            origem.backup(alvo)
        with closing(sqlite3.connect(copia)) as conn:
            pagina, paginas, livres = (
                conn.execute(f"PRAGMA {p}").fetchone()[0] for p in ("page_size", "page_count", "freelist_count")
            )
            esquema = conn.execute("SELECT name, tbl_name, sql FROM sqlite_schema").fetchall()
            tabela_de = {nome: tabela for nome, tabela, _ in esquema}
            virtuais = [n for n, _, sql in esquema if (sql or "").upper().startswith("CREATE VIRTUAL TABLE")]
            tabelas: dict[str, int] = defaultdict(int)
            for nome, tamanho in conn.execute("SELECT name, SUM(pgsize) FROM dbstat GROUP BY name"):
                tabela = tabela_de.get(nome, nome)
                # o FTS5 guarda o índice em tabelas <nome>_data, _idx…: somam na tabela virtual
                tabela = next((v for v in virtuais if tabela.startswith(f"{v}_")), tabela)
                tabelas[tabela] += tamanho
    return {"total": pagina * paginas, "livre": pagina * livres, "tabelas": dict(tabelas)}


def tamanho_legivel(n: int) -> str:
    valor, unidade = (n / 2**30, "GB") if n >= 2**30 else (n / 2**20, "MB")
    return f"{valor:.1f} {unidade}".replace(".", ",")


def relatorio(titulo: str, medida: dict, linhas: int = 12) -> str:
    total = medida["total"] or 1

    def linha(nome: str, n: int) -> str:
        return f"  {nome:<32} {tamanho_legivel(n):>10}  {n / total:>4.0%}"

    ordem = sorted(medida["tabelas"].items(), key=lambda t: (-t[1], t[0]))
    saida = [f"{titulo}: {tamanho_legivel(medida['total'])}"]
    saida += [linha(nome, n) for nome, n in ordem[:linhas]]
    if resto := ordem[linhas:]:
        saida.append(linha(f"outras {len(resto)} tabelas", sum(n for _, n in resto)))
    saida.append(linha("espaço livre (compactável)", medida["livre"]))
    saida.append(linha("vetores da busca (emb_trechos)", medida["tabelas"].get("emb_trechos", 0)))
    return "\n".join(saida)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Mede o que ocupa espaço no banco de um caso (numa cópia).")
    ap.add_argument("caminhos", nargs="+", type=Path, help="caso.db ou pasta onde procurar")
    ap.add_argument("--tmp", type=Path, help="pasta para a cópia temporária")
    ap.add_argument("--linhas", type=int, default=12, help="quantas tabelas listar")
    args = ap.parse_args(argv)
    bancos = achar(args.caminhos)
    if not bancos:
        print("nenhum caso.db encontrado", file=sys.stderr)
        return 1
    falhas = 0
    for i, banco in enumerate(bancos, 1):
        try:
            print(relatorio(f"caso {i}", medir(banco, args.tmp), args.linhas), end="\n\n", flush=True)
        except (OSError, sqlite3.Error) as e:
            falhas += 1
            # a mensagem do sistema pode trazer o caminho (e nele o nome do caso): só o motivo
            print(f"caso {i}: não medido ({getattr(e, 'strerror', None) or e})", file=sys.stderr)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
