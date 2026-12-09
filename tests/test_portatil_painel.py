"""Caso portátil (F2): o módulo Painel. Lista branca de chaves, camadas e recorte, conferidos no pacote gerado."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight.db import now_iso
from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _tudo, visualizador  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

SENTINELAS = {
    "fio": "SENTINELA-FIO-DO-CASO-TODO",
    "tema": "SENTINELA-TEMA-DO-CASO-TODO",
    "pix": "SENTINELA-PIX-DO-CASO-TODO",
    "resumo": "SENTINELA-RESUMO-DA-IA",
    "fato": "SENTINELA-FATO-DA-IA",
}


@pytest.fixture
def com_ia(ufdr_sintetizado):  # noqa: F811
    """O caso sintético com análise da IA, fatos e blocos do caso inteiro (fios, temas, PIX) com texto sentinela."""
    conn, cc = ufdr_sintetizado
    itens = conn.execute(
        "SELECT id, conversa_id FROM audios WHERE conversa_id IS NOT NULL AND coalesce(tipo, '') != 'sistema' "
        "ORDER BY id"
    ).fetchall()
    agora = now_iso()
    for n, it in enumerate(itens):
        conn.execute(
            "INSERT OR REPLACE INTO llm_itens (audio_id, relevancia, categorias, resumo, atualizado_em) "
            "VALUES (?, ?, '[]', ?, ?)",
            (it["id"], 3 if n % 2 == 0 else 1, f"{SENTINELAS['resumo']} {it['id']}", agora),
        )
        if n < 3:
            conn.execute(
                "INSERT INTO fatos (chave, tipo, descricao, valor, valor_num, conversa_id, audio_id, estado, "
                "criado_em) VALUES (?, 'transacao', ?, 'R$ 5.000', 5000, ?, ?, 'sugerido', ?)",
                (f"k{n}", f"{SENTINELAS['fato']} {n}", it["conversa_id"], it["id"], agora),
            )
    conn.execute(
        "INSERT INTO fios (conversa_id, texto, texto_norm, situacao, estado, atualizado_em) "
        "VALUES (?, ?, ?, 'aberto', 'acompanhar', ?)",
        (itens[0]["conversa_id"], SENTINELAS["fio"], SENTINELAS["fio"], agora),
    )
    conn.execute(
        "INSERT INTO temas (nome, descricao, n_audios, criado_em) VALUES (?, 'x', 3, ?)", (SENTINELAS["tema"], agora)
    )
    imp = conn.execute(
        "INSERT INTO pix_importacoes (arquivo, sha256, registros, importado_em) VALUES ('p.csv', 'ab', 1, ?)", (agora,)
    ).lastrowid
    conn.execute(
        "INSERT INTO pix_chaves (importacao_id, chave, nome, eventos, bruto) VALUES (?, ?, ?, '[]', '{}')",
        (imp, SENTINELAS["pix"], SENTINELAS["pix"]),
    )
    conn.commit()
    return conn, cc


def _painel(pasta: Path) -> dict[str, object]:
    texto = (pasta / "dados/painel.js").read_text(encoding="utf-8")
    return {json.loads(k): json.loads(v) for k, v in re.findall(r'^window\.K\.dados\[("[^"]+")\]=(.*);$', texto, re.M)}


def _texto_do_pacote(pasta: Path) -> str:
    arquivos = _tudo(pasta).items()
    return "\n".join(b.decode("utf-8", "ignore") for k, b in arquivos if k.endswith((".js", ".html", ".json")))


def test_painel_lista_branca_e_totais(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, modulos=["conversas", "painel"])
    pasta = Path(r["pasta"])
    d = _painel(pasta)
    assert {k for k in d if k.startswith("/stats/painel/")} == {
        f"/stats/painel/{a}" for a in ("visao", "tempo", "comunicacao", "conteudo", "dinheiro")
    }
    # blocos do caso inteiro: saem vazios, e o texto deles não existe em nenhum arquivo do pacote
    assert d["/stats/painel/visao"]["fios"] == []
    assert d["/stats/painel/conteudo"]["temas"] == [] and d["/stats/painel/conteudo"]["dossies"]["gerados"] == 0
    assert d["/stats/painel/dinheiro"]["pix"]["contas"] == [] and d["/stats/painel/dinheiro"]["pix"]["chaves"] == 0
    tudo = _texto_do_pacote(pasta)
    for k in ("fio", "tema", "pix"):
        assert SENTINELAS[k] not in tudo, k
    # com as camadas, a IA e os fatos aparecem (senão o teste das camadas abaixo não provaria nada)
    assert SENTINELAS["resumo"] in tudo and SENTINELAS["fato"] in tudo
    assert d["/stats/painel/dinheiro"]["totais"]["fatos"] >= 3
    # totais do Painel = itens do pacote (por tipo, sem o filtro de avisos do aplicativo)
    visao = d["/stats/painel/visao"]
    assert sum(t["n"] for t in visao["por_tipo"]) == r["itens"]
    man = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    assert "painel" in man["modulos"]
    # os links dos blocos para itens têm a conversa que o leitor abre
    mapa = d["/portatil/item-conversa/painel"]
    assert mapa and all(str(x["id"]) in mapa for x in visao["destaques"])
    assert all(str(x["audio_id"]) in mapa for x in visao["fatos"])


def test_painel_sem_camadas_de_ia(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    camadas = [c for c in Recorte().camadas if c not in ("ia", "fatos", "triagem", "dossie", "memoria")]
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(camadas=camadas))
    pasta = Path(r["pasta"])
    d = _painel(pasta)
    assert {k for k in d if k.startswith("/stats/painel/")} == {
        f"/stats/painel/{a}" for a in ("visao", "tempo", "comunicacao")
    }
    tudo = _texto_do_pacote(pasta)
    assert SENTINELAS["resumo"] not in tudo and SENTINELAS["fato"] not in tudo
    visao = d["/stats/painel/visao"]
    assert visao["destaques"] == [] and visao["fatos"] == [] and visao["resumo"]["analisados"] == 0
    assert all(p["categoria"] is None for p in d["/stats/painel/tempo"]["picos"])
    assert all(c["rel_media"] is None for c in d["/stats/painel/comunicacao"]["conversas"])
    base = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    man = json.loads(re.search(r'\["/portatil/manifesto"\]=(.*);\n', base).group(1))
    assert man["painel_abas"] == ["visao", "tempo", "comunicacao"]


def test_painel_so_com_fatos(com_ia, visualizador, tmp_path):  # noqa: F811
    """Sem IA mas com fatos: Dinheiro leva os fatos e nada das menções nem das categorias da IA."""
    conn, cc = com_ia
    camadas = [c for c in Recorte().camadas if c not in ("ia", "triagem")]
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(camadas=camadas))
    d = _painel(Path(r["pasta"]))
    assert "/stats/painel/conteudo" not in d and "/stats/painel/dinheiro" in d
    din = d["/stats/painel/dinheiro"]
    assert din["totais"]["fatos"] >= 3 and din["mencoes"] == {"valor": [], "conta_financeira": []}
    assert din["categorias"] == []


def test_painel_recalculado_sobre_o_recorte(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = [x[0] for x in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id")]
    dentro = ids[: len(ids) // 2]
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(itens=dentro))
    d = _painel(Path(r["pasta"]))
    assert r["itens"] == len(dentro)
    assert sum(t["n"] for t in d["/stats/painel/visao"]["por_tipo"]) == len(dentro)
