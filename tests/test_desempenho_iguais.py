"""Os atalhos de desempenho dão o mesmo resultado do caminho longo."""

import random
import sqlite3

import networkx as nx

from kinsight.api.routes import rede as rota_rede
from kinsight.cache_banco import CacheBanco
from kinsight.pipeline import conteudo
from kinsight.processamento import _agrupados
from kinsight.rede import montagem
from kinsight.rede.base import MIN_TEXTO_ENCAMINHADO, MIN_TEXTO_REPASSE, Identidades
from kinsight.rede.modelo import _chave_conteudo, _chave_previa
from kinsight.rede.montagem import _passagens
from kinsight.rede.saida import _brandes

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


def test_intermediacao_igual_a_do_networkx():
    for semente, n, p, k in (
        (1, 40, 0.1, None),
        (2, 300, 0.02, None),
        (3, 80, 0.05, 20),
        (4, 60, 0.0, 10),
        (5, 3, 1.0, 3),
    ):
        g = nx.gnp_random_graph(n, p, seed=semente)
        g = nx.relabel_nodes(g, {i: f"t:{i}" for i in g})
        assert _brandes(g, k) == nx.betweenness_centrality(g, k=k, seed=0), (semente, n, p, k)


def test_passagens_iguais_as_da_chave_completa():
    sorteio = random.Random(3)
    comecos = ["x" * 70, "palavra " * 12, " " * 250 + "y" * 70, "a \u00a0\n" * 80]
    itens = []
    for i in range(1500):
        texto = sorteio.choice(comecos)[: sorteio.choice([10, 20, 59, 60, 61, 400])]
        texto += sorteio.choice(["", " fim", " outro fim", "\x00", "  "])
        itens.append({"id": i, "tipo": "texto", "sha256": None, "n_ocorrencias": 1,
                      "encaminhada": sorteio.randint(0, 1), "texto": texto})  # fmt: skip
    completas, previas = {}, []
    for it in itens:
        if chave := _chave_conteudo(it):
            completas.setdefault(chave, []).append(it["id"])
        previa = _chave_previa(it)
        assert (previa is None) == (chave is None)
        if previa:
            previas.append((previa, it, it["id"]))
    repetidas = [(k, v) for k, v in completas.items() if len(v) > 1]
    assert repetidas and [(k, v) for k, v in _passagens(previas).items() if len(v) > 1] == repetidas


def test_gravacao_de_fora_no_meio_nao_fica_escondida(tmp_path, monkeypatch):
    caminho = tmp_path / "c.db"
    conn, outra = sqlite3.connect(caminho), sqlite3.connect(caminho)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE t(x)")
    conn.commit()
    original = montagem._impressao

    def gravar(valor):
        conn.execute("INSERT INTO t VALUES (?)", (valor,))

    monkeypatch.setattr(montagem, "_cache", type(montagem._cache)())
    montagem._cache[(original(conn), "a")] = rede = object()
    assert montagem.gravar_mantendo_rede(conn, lambda: gravar(1))
    assert montagem._cache == {(original(conn), "a"): rede}

    chamadas = []

    def com_intruso(c):
        chamadas.append(1)
        if len(chamadas) == 2:  # entre a gravação e a leitura da impressão nova
            outra.execute("INSERT INTO t VALUES (2)")
            outra.commit()
        return original(c)

    monkeypatch.setattr(montagem, "_impressao", com_intruso)
    assert not montagem.gravar_mantendo_rede(conn, lambda: gravar(3))
    assert (original(conn), "a") not in montagem._cache


def test_no_ja_resolvido_fica_lembrado(conn):
    ident = Identidades.carregar(conn)
    no = ident.no("5511900000000@s.whatsapp.net", "whatsapp")
    assert ident._memo == {("5511900000000@s.whatsapp.net", "whatsapp"): no}


def test_resposta_pronta_igual_a_do_contrato(api, monkeypatch):
    estrita = api.get("/api/rede")
    monkeypatch.setattr(rota_rede, "ESTRITO", False)
    for aceita in ("gzip", "identity"):
        pronta = api.get("/api/rede", headers={"Accept-Encoding": aceita})
        assert (pronta.status_code, pronta.json()) == (200, estrita.json())
        assert pronta.headers.get("content-encoding", "identity") == aceita
    assert api.get("/api/rede").content == pronta.content  # a segunda sai do que ficou guardado
