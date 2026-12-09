"""``My Activity/Deletion Markers`` e ``Settings``: o que foi apagado da conta (e quando) e o que estava ligado. Só
texto → estruturas; nada de banco. Não há conteúdo: são fatos sobre a conta, que vão para os parâmetros da fonte.

* ``PRIMARY.csv``: a ação de apagar, com os produtos e um registro técnico.
* ``SECONDARY.csv``: cada atividade apagada (quando foi processada e quando tinha acontecido), sem o que era."""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from collections.abc import Mapping
from datetime import UTC, datetime

from kinsight.ingest.google import datas

MASSA = 1000  # atividades apagadas num dia a partir das quais se avisa
# exclusão automática: apaga desde sempre até uma idade fixa, várias vezes
_REPETICOES, _FOLGA_DIAS = 3, 7

_USEC = re.compile(r"(min_timestamp_usec|max_timestamp_usec|time_usec):\s*(\d+)")

CONFIGURACOES = {
    "BARD_DATA_COLLECTION": "Atividade do Gemini guardada na conta",
    "WORKSPACE_SEARCH_ACTIVITY": "Histórico de pesquisa do Workspace",
}


def _linhas(dados: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(dados.decode("utf-8-sig", errors="replace"))))


def _usec(v: str) -> str | None:
    n = int(v)
    try:
        return datetime.fromtimestamp(n / 1_000_000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") if n else None
    except (ValueError, OverflowError, OSError):
        return None


def acoes(dados: bytes) -> list[dict]:
    """Linhas do PRIMARY, ainda sem o tipo (``classificar``)."""
    saida = []
    for r in _linhas(dados):
        quando = datas.iso(r.get("Timestamp"))
        if not quando:
            continue
        registro = " ".join((r.get("Deletion Marker Info") or "").split())
        campos = dict(_USEC.findall(registro))
        saida.append(
            {
                "data": quando,
                "operacao": registro.split(" ", 1)[0],
                "de": _usec(campos.get("min_timestamp_usec", "0")),
                "ate": _usec(campos.get("max_timestamp_usec", "0")),
                "produtos": [p for p in (r.get("Potentially Impacted Products") or "").split(";") if p],
                "registro": registro,
            }
        )
    return saida


def _idade(a: dict) -> int | None:
    """Dias entre a exclusão e o fim do que ela apagou, quando apaga desde o começo."""
    if a["de"] or not a["ate"] or a["operacao"] == "primary_footprint_delete":
        return None
    return (datetime.fromisoformat(a["data"]) - datetime.fromisoformat(a["ate"])).days


def classificar(lista: list[dict]) -> list[dict]:
    """Acrescenta ``tipo``: ``automatica`` (com ``meses``), ``periodo`` ou ``registros``. É interpretação: o registro
    original fica ao lado."""
    idades = [(i, d) for i, a in enumerate(lista) if (d := _idade(a)) is not None and d >= 60]
    automaticas = {}
    for i, d in idades:
        if sum(abs(d - outra) <= _FOLGA_DIAS for _, outra in idades) >= _REPETICOES:
            automaticas[i] = round(d / 30.44)
    for i, a in enumerate(lista):
        if i in automaticas:
            a["tipo"], a["meses"] = "automatica", automaticas[i]
        else:
            a["tipo"] = "registros" if a["operacao"] == "primary_footprint_delete" else "periodo"
    return sorted(lista, key=lambda a: (a["data"], a["registro"]))


def apagadas(dados: bytes) -> list[tuple[str, str, str]]:
    """Linhas do SECONDARY: ``(processada, aconteceu, produto)``, como vieram (com as repetidas)."""
    leitor = csv.reader(io.StringIO(dados.decode("utf-8-sig", errors="replace")))
    next(leitor, None)
    return [(r[0], r[1], r[2]) for r in leitor if len(r) >= 3]


def agregar(linhas: Mapping[tuple[str, str, str], int]) -> tuple[list[dict], list[dict]]:
    """``(lotes, massa)``: por dia do processamento (UTC) × produto, e os dias a partir de ``MASSA`` atividades.
    ``linhas``: cada linha distinta → quantas vezes aparece no arquivo do Google. ``quantas`` (e o limiar) conta as
    distintas; ``linhas`` guarda o total do arquivo, para quem confere no CSV achar o mesmo número."""
    lotes: dict[tuple[str, str], list] = {}
    dias: dict[str, list] = defaultdict(lambda: [0, None, None, 0])
    iso: dict[str, str | None] = {}

    def data(t: str) -> str | None:
        if t not in iso:
            iso[t] = datas.iso(t)
        return iso[t]

    for (processada, aconteceu, produto), copias in sorted(linhas.items()):
        quando, original = data(processada), data(aconteceu)
        if not quando:
            continue
        for alvo in (lotes.setdefault((quando[:10], produto), [0, None, None, 0]), dias[quando[:10]]):
            alvo[0] += 1
            alvo[3] += copias
            if original:
                alvo[1] = min(alvo[1] or original, original)
                alvo[2] = max(alvo[2] or original, original)
    return (
        [
            {"dia": d, "produto": p, "quantas": n, "linhas": brutas, "de": de, "ate": ate}
            for (d, p), (n, de, ate, brutas) in sorted(lotes.items())
        ],
        [
            {"dia": d, "quantas": n, "linhas": brutas, "de": de, "ate": ate}
            for d, (n, de, ate, brutas) in sorted(dias.items())
            if n >= MASSA
        ],
    )


def configuracoes(dados: bytes) -> list[dict]:
    return [
        {
            "chave": r["Setting"],
            "nome": CONFIGURACOES.get(r["Setting"], r["Setting"]),
            "data": datas.iso(r.get("Timestamp")),
            "estado": r.get("Status"),
        }
        for r in _linhas(dados)
        if r.get("Setting")
    ]
