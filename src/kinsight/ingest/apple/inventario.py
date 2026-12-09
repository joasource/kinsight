"""Varredura da pasta do retorno: agrupa os zips por alvo e categoria sem ler o conteúdo, só o diretório central."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from kinsight.ingest.apple.conta import ContaApple, ler_conta
from kinsight.ingest.apple.nomes import analisar_nome, rotulo_categoria
from kinsight.ingest.apple.zips import ZipIlegivel, resumir_zip


@dataclass
class ZipInventariado:
    nome: str
    caminho: str
    tamanho: int
    alvo: str
    categoria: str
    parte: int
    membros: int = 0
    bytes: int = 0  # soma dos tamanhos dos membros
    nao_stored: int = 0
    extensoes: list[tuple[str, int]] = field(default_factory=list)
    erro: str | None = None  # zip ilegível


@dataclass
class AlvoInventario:
    alvo: str
    zips: list[ZipInventariado] = field(default_factory=list)
    conta: ContaApple | None = None
    avisos: list[str] = field(default_factory=list)

    def por_categoria(self) -> list[dict]:
        """Uma linha por categoria, em ordem alfabética (saída determinística)."""
        cats: dict[str, dict] = {}
        for z in self.zips:
            c = cats.setdefault(
                z.categoria,
                {"categoria": z.categoria, "rotulo": rotulo_categoria(z.categoria), "zips": 0, "membros": 0,
                 "tamanho": 0, "extensoes": {}},
            )  # fmt: skip
            c["zips"] += 1
            c["membros"] += z.membros
            c["tamanho"] += z.tamanho
            for ext, n in z.extensoes:
                c["extensoes"][ext] = c["extensoes"].get(ext, 0) + n
        for c in cats.values():
            c["extensoes"] = sorted(c["extensoes"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        return [cats[k] for k in sorted(cats)]


@dataclass
class Inventario:
    pasta: str
    alvos: dict[str, AlvoInventario] = field(default_factory=dict)
    ignorados: list[str] = field(default_factory=list)  # arquivos da pasta fora do padrão de nome
    avisos: list[str] = field(default_factory=list)


def varrer(
    pasta: str | os.PathLike, alvos: list[str] | None = None, progresso: Callable[[int, int], None] | None = None
) -> Inventario:
    """Lista os zips da pasta (não recursivo). ``alvos`` vazio/None = todos. Zip ilegível vira aviso, não exceção."""
    inv = Inventario(pasta=str(pasta))
    queridos = {a.strip() for a in alvos or [] if a.strip()}
    achados: list[tuple[os.DirEntry, object]] = []
    with os.scandir(pasta) as it:
        for e in sorted(it, key=lambda e: e.name):
            if not e.is_file():
                continue
            n = analisar_nome(e.name)
            if n is None:
                inv.ignorados.append(e.name)
            elif not queridos or n.alvo in queridos:
                achados.append((e, n))
    for i, (e, n) in enumerate(achados):
        if progresso:
            progresso(i, len(achados))
        z = ZipInventariado(e.name, str(Path(e.path).resolve()), e.stat().st_size, n.alvo, n.categoria, n.parte)
        try:
            r = resumir_zip(e.path)
            z.membros, z.bytes, z.nao_stored, z.extensoes = r.membros, r.bytes, r.nao_stored, r.mais_comuns()
        except ZipIlegivel as ex:
            z.erro = str(ex)
        a = inv.alvos.setdefault(n.alvo, AlvoInventario(n.alvo))
        a.zips.append(z)
    if progresso:
        progresso(len(achados), len(achados))
    for k in sorted(queridos - set(inv.alvos)):
        inv.avisos.append(f"Alvo {k} não tem nenhum zip nesta pasta.")
    inv.alvos = {k: inv.alvos[k] for k in sorted(inv.alvos)}
    for a in inv.alvos.values():
        a.zips.sort(key=lambda z: (z.categoria, z.parte, z.nome))
        for z in a.zips:
            if z.erro:
                a.avisos.append(f"Zip ilegível (não será cadastrado): {z.erro}")
            elif z.nao_stored:
                a.avisos.append(
                    f"{z.nome}: {z.nao_stored} membro(s) com compressão; a leitura direta por deslocamento "
                    f"não vale para eles (serão lidos pelo zipfile)."
                )
        contas = [z for z in a.zips if z.categoria == "ACCOUNT" and not z.erro]
        if not contas:
            a.avisos.append("Sem o zip ACCOUNT: o Apple ID da fonte não pôde ser identificado.")
        else:
            a.conta = ler_conta(contas[0].caminho)
            a.avisos.extend(a.conta.avisos)
    return inv
