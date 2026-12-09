#!/usr/bin/env python3
"""Lança uma versão do kinsight: python scripts/lancar.py X.Y.Z

1. Confere: número válido e maior que o atual, branch main, árvore limpa, igual ao GitHub,
   entradas em "Não lançado" no CHANGELOG.md.
2. Roda ruff (lint e formatação), a suíte de testes e confere o contrato da API; na web, tipos
   gerados, lint, formatação, typecheck e testes
   (--sem-testes pula tudo).
3. Atualiza o número (kinsight/__init__.py e web/package*.json) e move "Não lançado" para
   "X.Y.Z — data" no CHANGELOG.md.
4. Commit "Versão X.Y.Z", tag anotada vX.Y.Z e push (--sem-push deixa só local).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
NAO_LANCADO = "## Não lançado\n"
INIT = Path("src/kinsight/__init__.py")
VERSAO_INIT = re.compile(r'^__version__ = "([^"]+)"', re.M)


class Recusa(Exception):
    """Condição que impede o lançamento (mensagem para o usuário)."""


def numero(v: str) -> tuple[int, int, int]:
    m = SEMVER.match(v)
    if not m:
        raise Recusa(f"Versão inválida: {v!r} (use MAIOR.MENOR.CORREÇÃO, ex.: 0.3.0).")
    return int(m[1]), int(m[2]), int(m[3])


def versao_atual(raiz: Path) -> str:
    m = VERSAO_INIT.search((raiz / INIT).read_text(encoding="utf-8"))
    if not m:
        raise Recusa(f"__version__ não encontrado em {INIT}.")
    return m[1]


def mover_nao_lancado(changelog: str, versao: str, dia: date) -> str:
    """Move as entradas de "Não lançado" para uma seção nova da versão, deixando "Não lançado" vazio."""
    if NAO_LANCADO not in changelog:
        raise Recusa('CHANGELOG.md sem a seção "## Não lançado".')
    antes, depois = changelog.split(NAO_LANCADO, 1)
    m = re.search(r"^## ", depois, re.M)
    entradas, resto = (depois[: m.start()], depois[m.start() :]) if m else (depois, "")
    if not entradas.strip():
        raise Recusa('Nada em "Não lançado" no CHANGELOG.md: descreva o que muda nesta versão antes de lançar.')
    return f"{antes}{NAO_LANCADO}\n## {versao} — {dia.isoformat()}\n\n{entradas.strip()}\n\n{resto}".rstrip() + "\n"


def trocar_versao_json(texto: str, versao: str, vezes: int) -> str:
    """Troca as primeiras `vezes` ocorrências de "version" (package.json: 1; package-lock.json: 2)."""
    novo, n = re.subn(r'("version": ")[^"]+(")', rf"\g<1>{versao}\g<2>", texto, count=vezes)
    if n != vezes:
        raise Recusa('Campo "version" não encontrado no package da web.')
    return novo


def _git(raiz: Path, *args: str) -> str:
    r = subprocess.run(["git", *args], cwd=raiz, capture_output=True, text=True)
    if r.returncode != 0:
        raise Recusa(f"git {' '.join(args)} falhou: {r.stderr.strip()}")
    return r.stdout.strip()


def _rodar(raiz: Path, *cmd: str, pasta: str = "") -> None:
    print(f"→ {' '.join(cmd)}", flush=True)
    if subprocess.run(cmd, cwd=raiz / pasta).returncode != 0:
        raise Recusa(f"{cmd[0]} falhou; nada foi alterado.")


def lancar(raiz: Path, versao: str, testes: bool = True, push: bool = True, hoje: date | None = None) -> None:
    atual = versao_atual(raiz)
    if numero(versao) <= numero(atual):
        raise Recusa(f"A versão nova ({versao}) precisa ser maior que a atual ({atual}).")
    if _git(raiz, "rev-parse", "--abbrev-ref", "HEAD") != "main":
        raise Recusa("Lance a partir da branch main.")
    if _git(raiz, "status", "--porcelain"):
        raise Recusa("Há mudanças não commitadas: faça o commit (ou descarte) antes de lançar.")
    if f"v{versao}" in _git(raiz, "tag", "--list").split():
        raise Recusa(f"A tag v{versao} já existe.")
    if push:
        _git(raiz, "fetch", "-q", "origin")
        if _git(raiz, "rev-parse", "HEAD") != _git(raiz, "rev-parse", "origin/main"):
            raise Recusa("A main local está diferente da do GitHub: sincronize (pull/push) antes de lançar.")

    changelog = raiz / "CHANGELOG.md"
    novo_changelog = mover_nao_lancado(changelog.read_text(encoding="utf-8"), versao, hoje or date.today())

    if testes:
        _rodar(raiz, "ruff", "check", "src", "tests", "scripts")
        _rodar(raiz, "ruff", "format", "--check", "src", "tests", "scripts")
        _rodar(raiz, sys.executable, "-m", "pytest", "-q")
        _rodar(raiz, sys.executable, "scripts/gerar_openapi.py", "--check")
        if (raiz / "web" / "package.json").exists():
            for script in ("tipos:check", "lint", "format:check", "typecheck", "test"):
                _rodar(raiz, "npm", "run", "--silent", script, pasta="web")

    init = raiz / INIT
    init.write_text(VERSAO_INIT.sub(f'__version__ = "{versao}"', init.read_text(encoding="utf-8"), count=1), "utf-8")
    for nome, vezes in (("package.json", 1), ("package-lock.json", 2)):
        arq = raiz / "web" / nome
        if arq.exists():
            arq.write_text(trocar_versao_json(arq.read_text(encoding="utf-8"), versao, vezes), "utf-8")
    changelog.write_text(novo_changelog, "utf-8")

    alterados = [str(INIT), "CHANGELOG.md", "web/package.json", "web/package-lock.json"]
    _git(raiz, "add", *(p for p in alterados if (raiz / p).exists()))
    _git(raiz, "commit", "-q", "-m", f"Versão {versao}")
    _git(raiz, "tag", "-a", f"v{versao}", "-m", f"kinsight {versao}")
    if push:
        _git(raiz, "push", "-q", "--follow-tags", "origin", "main")
    print(f"kinsight {versao} lançado (tag v{versao}{'' if push else ', só local'}).")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("versao", help="Número da versão nova, ex.: 0.3.0")
    ap.add_argument("--sem-testes", action="store_true", help="Não roda as checagens e os testes (Python e web) antes.")
    ap.add_argument("--sem-push", action="store_true", help="Cria commit e tag só localmente.")
    a = ap.parse_args()
    raiz = Path(__file__).resolve().parents[1]
    try:
        lancar(raiz, a.versao, testes=not a.sem_testes, push=not a.sem_push)
    except Recusa as e:
        print(f"Não lançado: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
