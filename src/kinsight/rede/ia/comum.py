"""Comum ao relacionamento e ao papel: listas fechadas, par, refs, limpeza de texto, resultado e gravação."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from kinsight import rede as rd
from kinsight.db import now_iso

PROMPT_VERSAO = "1.1"  # 1.1: natureza com o tipo antes da justificativa; textos sem (A)/(B) nem [ref N]
Estado = Literal["sugestao", "confirmado", "descartado"]
ESTADOS = ("sugestao", "confirmado", "descartado")

CAMADAS_RELACAO = ("direta", "resposta", "mencao", "repasse", "citacao", "fato")
_CAMADA_NOTA = {
    "resposta": "resposta em grupo",
    "mencao": "marcação em grupo",
    "repasse": "repasse",
    "citacao": "citação (IA)",
    "fato": "fato (IA)",
}


MAX_TEXTO_ITEM = 600
MAX_REFS = 8

NATUREZAS = {
    "familiar": "Familiar",
    "afetiva": "Afetiva",
    "comercial": "Comercial",
    "financeira": "Financeira",
    "trabalho": "Trabalho / hierarquia",
    "coordenacao": "Coordenação de atividade",
    "social": "Social",
    "indeterminada": "Indeterminada",
}
PAPEIS = {
    "lideranca": "Liderança / coordenação",
    "operador_financeiro": "Operador financeiro",
    "interposta_pessoa": "Interposta pessoa (laranja)",
    "intermediario": "Intermediário / elo",
    "executor": "Executor / operacional",
    "fornecedor": "Fornecedor",
    "cliente": "Cliente / comprador",
    "circulo_pessoal": "Círculo pessoal",
    "prestador": "Prestador de serviço / profissional",
    "contato_eventual": "Contato eventual",
    "outro": "Outro",
}
CONFIANCAS = ("baixa", "media", "alta")
SECOES_RELACAO = ("sintese", "natureza", "marcos", "assuntos", "pontos_atencao")
LIMITES_RELACAO = {"sintese": 3, "natureza": 3, "marcos": 12, "assuntos": 8, "pontos_atencao": 6}
TEXTO_RELACAO = {"sintese": 1200, "natureza": 400, "marcos": 300, "assuntos": 200, "pontos_atencao": 300}


class SemMaterial(ValueError):
    """Não há o que a IA ler (par sem itens, pessoa sem evidências)."""


def par(a: str, b: str) -> tuple[str, str]:
    if a == b:
        raise ValueError("Escolha duas pessoas diferentes.")
    x, y = sorted((a, b))
    return x, y


def montar_rede(
    conn: sqlite3.Connection,
    tz: str,
    *nos: str,
    juntar: Iterable[int] = (),
    contas: Mapping[int, str] | None = None,
) -> rd._Rede:
    """A rede do caso todo (sem os filtros da página): a análise é do par, não de um recorte. Com as contas juntadas
    dos aparelhos em ``juntar`` e dos que os ``nos`` pedem (``a:<fonte>``), e o estado escolhido de cada conta em
    ``contas`` (junta, separada, oculta)."""
    return rd._montar(conn, tz, None, 3, {*juntar, *rd.juntar_dos_nos(*nos)}, contas)


def _refs(itens) -> dict:
    return {k: n for n, k in enumerate(itens, 1)}


def _hash(bruto) -> str:
    return hashlib.sha256(json.dumps(bruto, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _limpo(v, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


_RE_AB = re.compile(r"\s*\((?:pessoa\s+)?[AB]\)", re.IGNORECASE)
_RE_REF = re.compile(r"\s*\[?\(?\brefs?\s+(\d+(?:\s*(?:,|e)\s*(?:ref\s+)?\d+)*)\]?\)?", re.IGNORECASE)


def _texto_limpo(v, ref) -> str:
    """Tira os rótulos "(A)"/"(B)" que o modelo repete e troca as "[ref N]" do texto por ``ref(N)``."""

    def troca(mt: re.Match) -> str:
        nums = [ref(int(n)) for n in re.findall(r"\d+", mt.group(1))]
        nums = [n for n in nums if n]
        return f" ({', '.join(nums)})" if nums else ""

    t = _RE_REF.sub(troca, _RE_AB.sub("", str(v or "")))
    return _limpo(t, 1500).replace(" ,", ",").replace(" .", ".")


@dataclass
class Resultado:
    chamadas: int = 0
    refs_invalidas: int = 0
    sem_fonte: int = 0
    reaproveitado: bool = False


def _gravar(conn, tabela: str, chave: dict, conteudo: dict, h: str, modelo: str, itens: int, res: Resultado) -> None:
    cols = list(chave)
    conn.execute(
        f"INSERT INTO {tabela}({', '.join(cols)}, conteudo, entrada_hash, modelo, prompt_versao, itens, "
        f"refs_invalidas, estado, gerado_em) VALUES ({', '.join('?' * len(cols))},?,?,?,?,?,?,'sugestao',?) "
        f"ON CONFLICT({', '.join(cols)}) DO UPDATE SET conteudo=excluded.conteudo, entrada_hash=excluded.entrada_hash, "
        "modelo=excluded.modelo, prompt_versao=excluded.prompt_versao, itens=excluded.itens, "
        "refs_invalidas=excluded.refs_invalidas, estado='sugestao', revisado_por=NULL, revisado_em=NULL, "
        "gerado_em=excluded.gerado_em",
        (
            *chave.values(),
            json.dumps(conteudo, ensure_ascii=False),
            h,
            modelo,
            PROMPT_VERSAO,
            itens,
            res.refs_invalidas,
            now_iso(),
        ),
    )
    conn.commit()
