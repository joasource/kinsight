"""Gramática da busca (kinsight.busca): a tabela de casos é a mesma que o TypeScript confere (busca.test.ts)."""

import json
import sqlite3
from pathlib import Path

import pytest

from kinsight.busca import analisar, fts, fts_query

CASOS = json.loads((Path(__file__).parents[1] / "web/src/lib/busca.casos.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("caso", CASOS, ids=[c["q"] for c in CASOS])
def test_tabela_de_casos(caso):
    c = analisar(caso["q"])
    grupos = [
        {
            "mais": [{"palavras": list(t.palavras), "frase": t.frase} for t in g.mais],
            "menos": [{"palavras": list(t.palavras), "frase": t.frase} for t in g.menos],
        }
        for g in c.grupos
    ]
    assert grupos == caso["grupos"]
    assert c.ignorados == caso["ignorados"]
    assert fts(c) == caso["fts"]


def test_fts5_aceita_e_entende_cada_consulta():
    """A consulta gerada roda no FTS5 do banco e acha o que a gramática promete (acento, prefixo, NÃO, OU, frase)."""
    c = sqlite3.connect(":memory:")
    c.execute('CREATE VIRTUAL TABLE t USING fts5(x, tokenize="unicode61 remove_diacritics 2")')
    textos = [
        "pix pagamento",
        "pix boleto",
        "pix pagamento boleto",
        "transferência boleto",
        "João Silva pix",
        "vou entregar hoje",
    ]
    c.executemany("INSERT INTO t(rowid, x) VALUES (?, ?)", list(enumerate(textos, 1)))

    def achar(q):
        return [r[0] for r in c.execute("SELECT rowid FROM t WHERE t MATCH ? ORDER BY rowid", (fts_query(q),))]

    assert achar("pix NÃO boleto") == [1, 5]
    assert achar("pix -boleto -joão.silva") == [1]
    assert achar("pix OU transferencia NÃO boleto") == [1, 2, 3, 5]
    assert achar("joão.silva") == [5]
    assert achar('"vou entregar"') == [6]
    assert achar("entreg") == [6]
    assert fts_query("NÃO pix") is None
