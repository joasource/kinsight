"""As contas e os seus arquivos dentro dos zips externos, vindos de uma pasta solta ou das fontes de um caso.

Os dois caminhos entregam a mesma coisa (``ContaBruta``), e a cópia não sabe de onde veio. A detecção das contas é a
da importação (``ingest.google.inventario`` e ``ingest.apple.inventario``): aqui não há regra nova.

No Google, uma peça é um arquivo da conta **dentro** de um zip externo (a entrega mistura as contas). Na Apple, cada zip
é de um alvo só (o prefixo do nome), então a peça é o zip entregue, inteiro."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import zipfile
from dataclasses import dataclass, field

from kinsight.ingest.apple.inventario import varrer as varrer_apple
from kinsight.ingest.apple.nomes import analisar_nome
from kinsight.ingest.apple.zips import ZipIlegivel, ler_zip
from kinsight.ingest.google import varrer

TIPOS = ("google_telematico", "apple_telematico")


@dataclass(frozen=True)
class Peca:
    """Um arquivo de uma conta: no Google, dentro de um zip externo (em geral, um zip interno); na Apple, o próprio
    zip entregue (``externo`` é ele e ``membro``, o nome dele)."""

    externo: str  # caminho do zip externo
    membro: str
    tamanho: int
    sha512_google: str | None  # do PDF "Valores de Hash"
    sha512_importacao: str | None = None  # calculado quando o caso leu o arquivo
    externo_sha256: str | None = None  # já calculado na importação
    sha256_importacao: str | None = None  # Apple: do zip inteiro (nulo no que ficou para depois)
    categoria: str | None = None  # Apple


@dataclass
class ContaBruta:
    chave: str  # Google Account ID (ou o e-mail se a entrega não trouxe ID); na Apple, o número do alvo
    email: str  # na Apple, o Apple ID
    gaia: str | None
    pecas: list[Peca] = field(default_factory=list)  # ordenadas por (membro, zip externo)
    pdf_sha256: str | None = None
    alvo: str | None = None  # só na Apple
    entrega: int = 1  # Google: a 2ª entrega da conta é outra fonte e sai em outro zip

    @property
    def provedor(self) -> str:
        return "Apple" if self.alvo else "Google"

    @property
    def bytes(self) -> int:
        return sum(p.tamanho for p in self.pecas)

    @property
    def externos(self) -> list[str]:
        return sorted({p.externo for p in self.pecas})


def _ordenar(pecas: list[Peca]) -> list[Peca]:
    return sorted(pecas, key=lambda p: (p.membro, os.path.basename(p.externo), p.externo))


def _conta_apple(alvo: str, apple_id: str | None, zips: list[tuple[str, Peca]]) -> ContaBruta:
    """``zips``: (nome, peça). A ordem é categoria, parte e nome, a mesma em toda execução."""

    def ordem(par):
        n = analisar_nome(par[0])
        return (n.categoria, n.parte, par[0])

    email = (apple_id or "").strip().lower() or f"alvo {alvo}"
    return ContaBruta(alvo, email, None, [p for _, p in sorted(zips, key=ordem)], alvo=alvo)


def _apple_id_nas_pastas(caminho: str, alvo: str) -> set[str]:
    """O Apple ID que a própria Apple põe no caminho dos arquivos (``<appleid>-<alvo>/``)."""
    try:
        nomes = [m.nome for m in ler_zip(caminho)]
    except ZipIlegivel:
        return set()
    padrao = re.compile(rf"(?:^|/)([^/]+@[^/]+)-{re.escape(alvo)}/")
    return {m.group(1).lower() for n in nomes if (m := padrao.search(n))}


def _apple_da_pasta(pasta: str | os.PathLike) -> tuple[list[ContaBruta], list[str]]:
    inv = varrer_apple(pasta)
    contas, avisos = [], []
    for alvo, a in inv.alvos.items():
        apple_id = a.conta.apple_id if a.conta else None
        # o zip ilegível vai assim mesmo: a cópia é do arquivo, não do conteúdo
        avisos += [f"[{alvo}] zip ilegível, copiado como está: {z.erro}" for z in a.zips if z.erro]
        if not apple_id:
            avisos.append(f"[{alvo}] sem o Apple ID (zip ACCOUNT ausente ou ilegível): escolha pelo número do alvo.")
        for z in a.zips if apple_id else []:
            outros = _apple_id_nas_pastas(z.caminho, alvo) - {apple_id.lower()} if z.categoria == "ACCOUNT" else set()
            if outros:
                avisos.append(
                    f"[{alvo}] o ACCOUNT diz {apple_id}, mas as pastas do zip são de {', '.join(sorted(outros))}."
                )
        pecas = [(z.nome, Peca(z.caminho, z.nome, z.tamanho, None, categoria=z.categoria)) for z in a.zips]
        contas.append(_conta_apple(alvo, apple_id, pecas))
    return contas, avisos


def da_pasta(pasta: str | os.PathLike) -> tuple[list[ContaBruta], list[str]]:
    """(contas da pasta da entrega, avisos). Só lê os diretórios centrais, o PDF do Google e o ACCOUNT da Apple."""
    apple, avisos_apple = _apple_da_pasta(pasta)
    inv = varrer(pasta)
    caminhos = {e.nome: e.caminho for e in inv.externos}
    pdf = None
    if inv.pdf and inv.hashes:
        with open(inv.pdf, "rb") as f:
            pdf = hashlib.file_digest(f, "sha256").hexdigest()
    contas = [
        ContaBruta(
            c.chave,
            c.email,
            c.gaia,
            _ordenar([Peca(caminhos[i.externo], i.nome, i.tamanho, i.sha512_google) for i in c.internos]),
            pdf,
        )
        for c in inv.contas.values()
    ]
    return contas + apple, list(inv.avisos) + avisos_apple


def escolher(contas: list[ContaBruta], quais: list[str]) -> list[ContaBruta]:
    """Por e-mail ou Apple ID (todas as contas dele), Google Account ID ou número do alvo da Apple. O que não existir
    é erro: nada de exportar menos do que foi pedido sem avisar."""
    quer = [q.strip().lower() for q in quais if q and q.strip()]
    if falta := [q for q in quer if not any(q in (c.email, c.chave) for c in contas)]:
        raise ValueError(f"Conta não encontrada na entrega: {', '.join(falta)}")
    return [c for c in contas if c.email in quer or c.chave in quer]


def _conferir_zip(caminho: str, tamanho: int) -> None:
    if not os.path.isfile(caminho):
        raise ValueError(f"Zip não encontrado: {caminho}. Reaponte os caminhos do caso.")
    if os.path.getsize(caminho) != tamanho:
        raise ValueError(f"{caminho}: o tamanho mudou desde a importação.")


def _apple_da_fonte(conn: sqlite3.Connection, fonte_id: int, p: dict) -> ContaBruta:
    alvo = p["alvo"]
    linhas = conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ? ORDER BY id", (fonte_id,)).fetchall()
    zips = []
    for r in linhas:
        _conferir_zip(r["zip_caminho"], r["tamanho"])
        peca = Peca(
            r["zip_caminho"],
            r["zip_nome"],
            r["tamanho"],
            None,
            sha256_importacao=r["sha256"],
            categoria=r["categoria"],
        )
        zips.append((r["zip_nome"], peca))
    return _conta_apple(alvo, p.get("apple_id"), zips)


def fora_do_cadastro(conn: sqlite3.Connection, conta: ContaBruta) -> list[str]:
    """Zips do alvo da Apple que estão nas pastas da conta mas não no caso (ilegível na importação, ou posto lá
    depois). Não entram na exportação: o manifesto só leva o que o caso cadastrou; quem exporta é avisado."""
    if not conta.alvo:
        return []
    cadastrados = {r[0] for r in conn.execute("SELECT zip_nome FROM fonte_arquivos WHERE alvo = ?", (conta.alvo,))}
    achados = set()
    for pasta in {os.path.dirname(p.externo) for p in conta.pecas}:
        for nome in os.listdir(pasta):
            n = analisar_nome(nome)
            if n and n.alvo == conta.alvo and nome not in cadastrados:
                achados.add(nome)
    return sorted(achados)


def das_fontes(conn: sqlite3.Connection, fonte_ids: list[int]) -> list[ContaBruta]:
    """As contas das fontes escolhidas (Google ou Apple), com os caminhos e hashes que o caso já tem. Zip entregue
    que sumiu ou mudou de tamanho é erro."""
    contas = []
    for fonte_id in fonte_ids:
        f = conn.execute("SELECT * FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
        if f is None:
            raise ValueError(f"Fonte #{fonte_id} não existe neste caso.")
        if f["tipo"] not in TIPOS:
            raise ValueError(f"Fonte #{fonte_id} não é um retorno do Google nem da Apple.")
        p = json.loads(f["parametros"] or "{}")
        entrega = (p.get("entrega") or {}).get("n", 1)
        if f["tipo"] == "apple_telematico":
            contas.append(_apple_da_fonte(conn, fonte_id, p))
            continue
        linhas = conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ? ORDER BY id", (fonte_id,)).fetchall()
        externos = [r for r in linhas if r["contentor_pai_id"] is None]
        ids = {r["id"] for r in externos}
        internos = {r["zip_nome"]: r for r in linhas if r["contentor_pai_id"] in ids}  # sem o mbox, um nível abaixo
        pecas, achados = [], set()
        for e in externos:
            caminho = e["zip_caminho"]
            _conferir_zip(caminho, e["tamanho"])
            # o diretório central acha também a cópia repetida em outro externo, que o caso só registra uma vez
            with zipfile.ZipFile(caminho) as z:
                for info in z.infolist():
                    if r := internos.get(info.filename):
                        achados.add(info.filename)
                        # o hash da importação é de uma cópia só: a de outro externo se confere apenas com o PDF
                        lida = r["sha512"] if r["contentor_pai_id"] == e["id"] else None
                        pecas.append(
                            Peca(caminho, info.filename, info.file_size, r["sha512_google"], lida, e["sha256"])
                        )
        if falta := sorted(set(internos) - achados):
            raise ValueError(f"Fonte #{fonte_id}: {len(falta)} arquivo(s) não estão mais nos zips (ex.: {falta[0]}).")
        pdf = (p.get("pdf_hashes") or {}).get("sha256")
        contas.append(ContaBruta(p["chave"], p["email"], p.get("gaia"), _ordenar(pecas), pdf, entrega=entrega))
    return sorted(contas, key=lambda c: (c.email, c.chave))
