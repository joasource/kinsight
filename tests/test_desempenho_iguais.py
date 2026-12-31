"""Os atalhos de desempenho dão o mesmo resultado do caminho longo."""

import random
import sqlite3

from kinsight.cache_banco import CacheBanco
from kinsight.pipeline import conteudo
from kinsight.processamento import _agrupados
from kinsight.rede.base import MIN_TEXTO_ENCAMINHADO, MIN_TEXTO_REPASSE
from kinsight.rede.modelo import _chave_conteudo

PECAS = ["ok", "kkk", "bom", "dia", "é", "e\u0301", "ß", "ﬃ", "😀", "...", "1", "²", "-", "日本", "a.b", "\u00a0"]


def _lento(texto: str) -> bool:
    palavras = conteudo._norm(texto)
    if not palavras:
        return True
    if len(palavras) > conteudo.MAX_PALAVRAS_TRIVIAL or any(c.isdigit() for w in palavras for c in w):
        return False
    return all(w in conteudo._TRIVIAIS or conteudo._RISADA.match(w) for w in palavras)


def test_trivial_igual_ao_caminho_longo():
    sorteio = random.Random(1)
    for _ in range(20_000):
        texto = sorteio.choice([" ", "  ", "\n", ""]).join(sorteio.choices(PECAS, k=sorteio.randint(0, 30)))
        assert conteudo.trivial(texto) == _lento(texto), repr(texto)


def test_chave_do_repasse_nos_limites():
    for letra in ("a", "ß", "ﬃ"):
        for n in range(1, MIN_TEXTO_REPASSE + 3):
            for encaminhada in (0, 1):
                item = {"tipo": "texto", "sha256": None, "n_ocorrencias": 1, "encaminhada": encaminhada,
                        "texto": letra * n}  # fmt: skip
                t = (letra * n).casefold()
                vale = len(t) >= MIN_TEXTO_REPASSE or (encaminhada and len(t) >= MIN_TEXTO_ENCAMINHADO)
                assert _chave_conteudo(item) == (f"x:{t}" if vale else None), (letra, n, encaminhada)


def test_agrupados_mantem_a_ordem():
    fonte = {5: 2, 3: 1, 9: 2, 1: 1, 7: 3}
    escopo = _agrupados(list(fonte), fonte.get)
    for fontes in (None, frozenset({1}), frozenset({2}), frozenset({1, 3}), frozenset({8})):
        assert escopo(fontes) == [i for i in fonte if fontes is None or fonte[i] in fontes]


def test_contagens_guardadas_valem_ate_o_banco_mudar(tmp_path):
    caminho = tmp_path / "c.db"
    conn = sqlite3.connect(caminho)
    conn.execute("CREATE TABLE t(x)")
    conn.commit()
    cache, chamadas = CacheBanco(), []

    def contar(c):
        chamadas.append(1)
        return {"n": c.execute("SELECT count(*) FROM t").fetchone()[0]}

    primeiro = cache.guardado(conn, (), contar)
    primeiro["n"] = 99  # mexer no devolvido não estraga o guardado
    assert cache.guardado(conn, (), contar) == {"n": 0} and len(chamadas) == 1
    outra = sqlite3.connect(caminho)
    outra.execute("INSERT INTO t VALUES (1)")
    outra.commit()
    assert cache.guardado(conn, (), contar) == {"n": 1} and len(chamadas) == 2
