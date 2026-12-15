#!/usr/bin/env python3
"""Confere um pacote do Caso portátil sem o kinsight: recalcula o SHA-256 de cada arquivo e compara com o SHA256SUMS.

Uso:  python verificar.py [pasta do pacote]      (sem argumento: a pasta onde este arquivo está)
Só usa a biblioteca padrão do Python 3.8+. Sai com código 0 se tudo confere e 1 se algum arquivo mudou, faltou
ou sobrou. Imprime também o SHA-256 do manifesto.json, para comparar com o que o analista informou (fica na
auditoria do caso)."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

NAO_LISTADOS = {"SHA256SUMS", "manifesto.json", "auditoria.log"}  # o log do servidor local muda a cada uso


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def conferir(pasta: Path) -> tuple[list[str], int]:
    """(problemas, arquivos conferidos)."""
    sums = pasta / "SHA256SUMS"
    if not sums.is_file():
        return ["SHA256SUMS não encontrado: esta não é a pasta de um pacote."], 0
    esperado: dict[str, str] = {}
    for linha in sums.read_text(encoding="utf-8").splitlines():
        if linha.strip():
            soma, _, nome = linha.partition("  ")
            esperado[nome] = soma
    problemas: list[str] = []
    for nome, soma in esperado.items():
        arq = pasta / nome
        if not arq.is_file():
            problemas.append(f"FALTA     {nome}")
        elif sha256(arq) != soma.lower():  # o kinsight grava o SHA-256 em maiúsculas
            problemas.append(f"ALTERADO  {nome}")
    for arq in sorted(pasta.rglob("*")):
        nome = arq.relative_to(pasta).as_posix()
        if arq.is_file() and nome not in esperado and nome not in NAO_LISTADOS:
            problemas.append(f"SOBRA     {nome} (não consta no SHA256SUMS)")
    return problemas, len(esperado)


def main(argv: list[str]) -> int:
    pasta = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent
    problemas, n = conferir(pasta)
    manifesto = pasta / "manifesto.json"
    if manifesto.is_file():
        print(f"SHA-256 do manifesto.json: {sha256(manifesto).upper()}")
    if problemas:
        print("\n".join(problemas))
        print(f"\nPACOTE NÃO CONFERE ({len(problemas)} problema(s) em {n} arquivo(s) listados).")
        return 1
    print(f"Pacote íntegro: {n} arquivo(s) conferidos.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
