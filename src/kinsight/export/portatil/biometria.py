"""Caso portátil (F4): o módulo Vozes e rostos — as pessoas que o analista **confirmou** pela voz e pelo rosto.

Segue a regra das outras saídas do caso (``kinsight.rostos.saidas``: relatório, planilha e leitor): grupos sem
identidade, sugestões (por regra ou por documento), buscas por foto e comparações entre grupos ficam na página de
rostos e de vozes, não no pacote. Cada pessoa leva o que o pacote tem dela:

- **Rosto**: quantos rostos e arquivos, os itens do pacote em que aparece (com link para o leitor) e até ``AMOSTRAS``
  recortes de rosto. O recorte é um pedaço da imagem, então **segue a mídia**: só vai se o pacote copiou o anexo de
  onde ele sai (pacote sem arquivos, vídeo acima do limite e tipo de mídia fora do recorte não levam recorte), nunca
  o de rosto marcado como "menor" e nunca o quadro inteiro do vídeo (o leitor já tem o vídeo). A cópia é conferida
  pelo SHA-256 que o exame gravou: recorte que não confere não vai.
- **Voz**: os áudios do pacote cuja voz o analista confirmou como da pessoa.

Tudo é recontado **só sobre os itens do pacote** (a mesma mensagem em duas fontes conta uma vez) e a pessoa sem item
no pacote não aparece. Nunca vão: o vetor de voz e o de rosto (são modelos biométricos), o centro dos grupos, quem
decidiu e quando, as sugestões, as buscas, as marcas do analista e as fotos de perfil (que não são de conversa)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from kinsight.ingest import sha256_arquivo
from kinsight.rostos import AVISO, caminho
from kinsight.rostos.saidas import _CONFIRMADOS, AMOSTRAS

from .itens_pacote import TABELA, tabela

LIMITE_ITENS = 2000  # itens listados por pessoa e por tipo; acima disso a página avisa que cortou
_SEM_COPIA_PRINCIPAL = f"(a.duplicata_de IS NULL OR a.duplicata_de NOT IN (SELECT id FROM temp.{TABELA}))"


def _item(r: sqlite3.Row) -> dict:
    return {"id": r["item_id"], "conversa_id": r["conversa_id"], "ts": r["ts_local"]}


def _rostos(conn: sqlite3.Connection, pasta: Path, copias: dict[str, dict] | None) -> dict[int, dict]:
    """Por pessoa (entidade): rostos, arquivos, itens do pacote e recortes copiados (``pasta/rostos``)."""
    pessoas: dict[int, dict] = {}
    candidatos: dict[int, list[sqlite3.Row]] = {}
    for r in conn.execute(
        _CONFIRMADOS + f" AND a.id IN (SELECT id FROM temp.{TABELA}) AND {_SEM_COPIA_PRINCIPAL} "
        "ORDER BY e.nome, a.ts_epoch, a.id, r.seq"
    ):
        p = pessoas.setdefault(
            r["entidade_id"], {"n_rostos": set(), "n_arquivos": set(), "itens": {}, "amostras": [], "nome": r["pessoa"]}
        )
        p["n_rostos"].add(r["rosto_id"])
        p["n_arquivos"].add(r["arquivo_id"])
        p["itens"].setdefault(r["item_id"], _item(r))
        if r["marca"] != "menor":
            candidatos.setdefault(r["entidade_id"], []).append(r)
    for eid, p in pessoas.items():
        melhores = sorted(
            candidatos.get(eid, []),
            key=lambda r: (
                r["qualidade"] != "boa",
                -(r["similaridade"] or 1) * min(r["lado_px"] or 0, 160),
                r["rosto_id"],
            ),
        )
        vistos: set[int] = set()
        for r in melhores:
            if len(p["amostras"]) >= AMOSTRAS:
                break
            if r["rosto_id"] in vistos or not (copias or {}).get(f"anexo:{r['anexo_id']}", {}).get("arquivo"):
                continue  # o recorte segue a mídia: sem a cópia do anexo de origem, não há recorte
            origem = caminho(conn, r["rosto_id"])
            if origem is None or not r["recorte_sha256"]:
                continue
            vistos.add(r["rosto_id"])
            destino = pasta / "rostos" / f"{r['rosto_id']}_{r['recorte_sha256'][:8]}{origem.suffix or '.jpg'}"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(origem.read_bytes())
            if sha256_arquivo(destino).lower() != r["recorte_sha256"].lower():
                destino.unlink()  # a cópia não confere com o que o exame gravou: não vai
                continue
            p["amostras"].append(
                {
                    "arquivo": f"rostos/{destino.name}",
                    "sha256": r["recorte_sha256"].lower(),
                    "item_id": r["item_id"],
                    "conversa_id": r["conversa_id"],
                    "qualidade": r["qualidade"],
                }
            )
    if (pasta / "rostos").is_dir() and not any((pasta / "rostos").iterdir()):
        (pasta / "rostos").rmdir()  # recorte que não conferiu: não sobra pasta vazia no pacote
    return pessoas


def _vozes(conn: sqlite3.Connection) -> dict[int, dict]:
    """Por pessoa: os áudios do pacote cuja voz foi confirmada como dela (mesmo gate de ``falantes_confirmados``)."""
    pessoas: dict[int, dict] = {}
    for r in conn.execute(
        f"""SELECT e.id AS entidade_id, e.nome AS pessoa, a.id AS item_id, a.conversa_id, a.ts_local, v.id AS voz_id
        FROM voz_audios va JOIN vozes v ON v.id = va.voz_id JOIN entidades e ON e.id = v.entidade_id
        JOIN audios a ON a.id = va.audio_id JOIN temp.{TABELA} t ON t.id = a.id
        WHERE v.estado = 'confirmada' AND {_SEM_COPIA_PRINCIPAL}
        ORDER BY e.nome, a.ts_epoch IS NULL, a.ts_epoch, a.id"""
    ):
        p = pessoas.setdefault(r["entidade_id"], {"itens": {}, "vozes": set(), "nome": r["pessoa"]})
        p["itens"].setdefault(r["item_id"], _item(r))
        p["vozes"].add(r["voz_id"])
    return pessoas


def estimativa(conn: sqlite3.Connection) -> tuple[int, int]:
    """(recortes, bytes) no máximo que o módulo copia: até ``AMOSTRAS`` por pessoa confirmada, no caso todo (o
    pacote leva só os de anexos que copiou; a prévia usa isto como teto)."""
    por_pessoa: dict[int, list[int]] = {}
    for r in conn.execute(
        _CONFIRMADOS + " AND a.duplicata_de IS NULL ORDER BY e.id, r.qualidade != 'boa', r.id",
    ):
        lista = por_pessoa.setdefault(r["entidade_id"], [])
        if r["marca"] != "menor" and len(lista) < AMOSTRAS and r["rosto_id"] not in lista:
            lista.append(r["rosto_id"])
    ids = [i for v in por_pessoa.values() for i in v]
    tamanho = 0
    for i in ids:
        if (p := caminho(conn, i)) is not None:
            tamanho += p.stat().st_size
    return len(ids), tamanho


def _cortar(itens: dict[int, dict]) -> tuple[list[dict], bool]:
    lista = list(itens.values())
    return lista[:LIMITE_ITENS], len(lista) > LIMITE_ITENS


def gerar(
    conn: sqlite3.Connection,
    itens: list[int],
    pasta: Path,
    copias: dict[str, dict] | None,
    nomes: dict[int, str],
) -> tuple[dict[str, dict], dict[str, int]]:
    """Chave de dado (a rota que a página pede) → resposta, e os totais para o manifesto. ``copias``: as mídias que o
    pacote copiou (``None``: nenhuma, então nenhum recorte de rosto)."""
    with tabela(conn, itens):
        rostos = _rostos(conn, pasta, copias)
        vozes = _vozes(conn)
        alvos = {r[0] for r in conn.execute("SELECT id FROM entidades WHERE alvo = 1")}
    saida = []
    for eid in sorted(
        rostos.keys() | vozes.keys(), key=lambda e: (e not in alvos, (rostos.get(e) or vozes[e])["nome"].lower(), e)
    ):
        r, v = rostos.get(eid), vozes.get(eid)
        d: dict = {"nome": (r or v)["nome"], "alvo": eid in alvos, "rostos": None, "voz": None}
        if r:
            lista, cortado = _cortar(r["itens"])
            d["rostos"] = {
                "n_rostos": len(r["n_rostos"]),
                "n_arquivos": len(r["n_arquivos"]),
                "n_itens": len(r["itens"]),
                "itens": lista,
                "cortado": cortado,
                "amostras": r["amostras"],
            }
        if v:
            lista, cortado = _cortar(v["itens"])
            d["voz"] = {"n_audios": len(v["itens"]), "n_vozes": len(v["vozes"]), "itens": lista, "cortado": cortado}
        saida.append(d)
    usadas = {x["conversa_id"] for p in saida for k in ("rostos", "voz") if p[k] for x in p[k]["itens"]}
    usadas |= {a["conversa_id"] for p in saida if p["rostos"] for a in p["rostos"]["amostras"]}
    dados = {
        "/portatil/biometria": {
            "aviso": AVISO,
            "pessoas": saida,
            "conversas": {str(c): nomes[c] for c in sorted(c for c in usadas if c in nomes)},
        }
    }
    resumo = {
        "pessoas": len(saida),
        "com_rosto": sum(1 for p in saida if p["rostos"]),
        "com_voz": sum(1 for p in saida if p["voz"]),
        "recortes": sum(len(p["rostos"]["amostras"]) for p in saida if p["rostos"]),
    }
    return dados, resumo
