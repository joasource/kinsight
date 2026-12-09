"""Leituras do caso inteiro memorizadas durante a geração em lote (``instantaneo``): mesma saída, e nada fica depois."""

from __future__ import annotations

from kinsight.export.leitor import conversa, lista
from kinsight.export.leitor.compartilhado import compartilhar, instantaneo
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture


def test_mesma_saida_dentro_e_fora(ufdr_sintetizado):  # noqa: F811
    conn, _ = ufdr_sintetizado
    ids = [c["id"] for c in lista(conn)]
    fora = {i: conversa(conn, i) for i in ids}
    with instantaneo(conn):
        dentro = {i: conversa(conn, i) for i in ids}
        assert lista(conn) == lista(conn)
    assert dentro == fora and ids


def test_le_uma_vez_e_esquece_ao_sair(ufdr_sintetizado):  # noqa: F811
    conn, _ = ufdr_sintetizado
    chamadas: list[int] = []

    def ler() -> int:
        chamadas.append(1)
        return len(chamadas)

    assert (compartilhar(conn, "x", ler), compartilhar(conn, "x", ler)) == (1, 2)  # fora: lê de novo, como sempre
    chamadas.clear()
    with instantaneo(conn):
        with instantaneo(conn):  # aninhado: o mais externo vale
            assert compartilhar(conn, "x", ler) == 1
        assert compartilhar(conn, "x", ler) == 1  # saiu o interno, a memória continua
    assert len(chamadas) == 1
    assert compartilhar(conn, "x", ler) == 2  # saiu o externo: nada ficou


def test_excecao_nao_deixa_memoria_velha(ufdr_sintetizado):  # noqa: F811
    conn, _ = ufdr_sintetizado
    try:
        with instantaneo(conn):
            compartilhar(conn, "x", lambda: "velho")
            raise RuntimeError("falhou no meio")
    except RuntimeError:
        pass
    assert compartilhar(conn, "x", lambda: "novo") == "novo"
