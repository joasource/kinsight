"""Caso portátil (F2): o módulo Síntese da IA (fatos e linha do tempo sobre o recorte)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import SENTINELAS, _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture


def _dado(pasta: Path, chave: str) -> dict:
    texto = (pasta / "dados/sintese.js").read_text(encoding="utf-8")
    return json.loads(re.search(rf'^window\.K\.dados\["{re.escape(chave)}"\]=(.*);$', texto, re.M).group(1))


def test_sintese_so_do_recorte(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id")]
    fato0 = conn.execute("SELECT audio_id FROM fatos WHERE descricao = ?", (f"{SENTINELAS['fato']} 0",)).fetchone()[0]
    dentro = [i for i in ids if i != fato0]  # o item do primeiro fato sentinela fica de fora
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, recorte=Recorte(itens=dentro))
    pasta = Path(r["pasta"])
    fatos = _dado(pasta, "/sintese/fatos")
    descricoes = [f["descricao"] for f in fatos["itens"]]
    assert f"{SENTINELAS['fato']} 1" in descricoes and f"{SENTINELAS['fato']} 0" not in descricoes
    assert f"{SENTINELAS['fato']} 0" not in _texto_do_pacote(pasta)
    assert fatos["total"] == len(fatos["itens"]) and all(f["decidido_por"] is None for f in fatos["itens"])
    assert all(e["audio_id"] != fato0 for e in _dado(pasta, "/sintese/linha-do-tempo")["itens"])
    mapa = _dado(pasta, "/portatil/item-conversa/sintese")
    assert all(str(f["audio_id"]) in mapa for f in fatos["itens"] if f["conversa_id"])
    # nada de temas nem de fios do caso inteiro
    assert SENTINELAS["tema"] not in _texto_do_pacote(pasta) and SENTINELAS["fio"] not in _texto_do_pacote(pasta)


def test_sintese_exige_fatos_e_ia_so_na_linha(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    sem_fatos = [c for c in Recorte().camadas if c != "fatos"]
    with pytest.raises(ValueError, match="precisa da camada: fatos"):
        pt.gerar(
            conn,
            cc,
            tmp_path / "a",
            usuario="u",
            copiar=False,
            modulos=["conversas", "sintese"],
            recorte=Recorte(camadas=sem_fatos),
        )
    # sem pedido explícito, o módulo que precisa da camada é só deixado de fora
    r0 = pt.gerar(conn, cc, tmp_path / "a2", usuario="u", copiar=False, recorte=Recorte(camadas=sem_fatos))
    assert not (Path(r0["pasta"]) / "dados/sintese.js").exists()
    sem_ia = [c for c in Recorte().camadas if c not in ("ia", "comentarios")]
    r = pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=Recorte(camadas=sem_ia))
    pasta = Path(r["pasta"])
    assert all(e["tipo"] == "fato" for e in _dado(pasta, "/sintese/linha-do-tempo")["itens"])
    assert SENTINELAS["resumo"] not in _texto_do_pacote(pasta)


SENTINELA_DOSSIE = "SENTINELA-DOSSIE-DO-CASO-TODO"


def _texto_da_sintese(pasta: Path) -> str:
    """Só os arquivos da aba Síntese (o dossiê de cada conversa também vai no leitor, com a camada Dossiê)."""
    arquivos = [pasta / "dados/sintese.js", *sorted(pasta.glob("dados/sintese/*.js"))]
    return "\n".join(a.read_text("utf-8") for a in arquivos if a.exists())


def _manifesto(pasta: Path) -> dict:
    t = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    return json.loads(re.search(r'\["/portatil/manifesto"\]=(.*);\n', t).group(1))


@pytest.fixture
def do_caso_todo(com_ia):  # noqa: F811
    """Tema com itens, fio e dossiê (revisado por alguém) com texto sentinela: coisas que descrevem o caso inteiro."""
    conn, cc = com_ia
    itens = conn.execute(
        "SELECT a.id, a.conversa_id FROM audios a JOIN llm_itens l ON l.audio_id = a.id "
        "WHERE l.relevancia = 3 AND a.conversa_id IS NOT NULL ORDER BY a.id"
    ).fetchall()
    tema = conn.execute("SELECT id FROM temas WHERE nome = ?", (SENTINELAS["tema"],)).fetchone()[0]
    for it in itens[:3]:
        conn.execute("INSERT INTO tema_audios (tema_id, audio_id, similaridade) VALUES (?, ?, 0.9)", (tema, it["id"]))
    conn.execute(
        "UPDATE fios SET audio_inicio = ?, nota = 'NOTA-DO-ANALISTA', decidido_por = 'REVISOR-SENTINELA'",
        (itens[0]["id"],),
    )
    conteudo = {
        "sintese": [{"texto": SENTINELA_DOSSIE, "audios": [itens[0]["id"]]}],
        "pessoas": [],
        "cronologia": [],
        "pontos_atencao": [],
        "periodo": "p",
    }
    conn.execute(
        "INSERT OR REPLACE INTO dossies (conversa_id, conteudo, entrada_hash, modelo, itens, gerado_em, revisado_por, "
        "revisado_em, nota) VALUES (?, ?, 'h', 'm', 1, '2026-01-01T00:00:00Z', 'REVISOR-SENTINELA', "
        "'2026-01-02T00:00:00Z', 'NOTA-DO-DOSSIE')",
        (itens[0]["conversa_id"], json.dumps(conteudo)),
    )
    conn.commit()
    return conn, cc, itens


def test_temas_fios_e_dossies_so_no_pacote_do_caso_inteiro(do_caso_todo, visualizador, tmp_path):  # noqa: F811
    from tests.test_portatil import _verificar

    conn, cc, itens = do_caso_todo
    r = pt.gerar(conn, cc, tmp_path / "inteiro", usuario="u", copiar=False)
    pasta = Path(r["pasta"])
    assert _manifesto(pasta)["sintese_abas"] == ["dossies", "fatos", "tempo", "temas", "fios"]
    temas = _dado(pasta, "/sintese/temas")["itens"]
    assert [t["nome"] for t in temas] == [SENTINELAS["tema"]] and temas[0]["n_audios"] == 3
    detalhe = next(pasta.glob("dados/sintese/tema-*.js")).read_text(encoding="utf-8")
    assert detalhe.count('"similaridade"') == 3
    fios = _dado(pasta, "/sintese/fios")["itens"]
    assert fios and all(f["decidido_por"] is None and f["decidido_em"] is None for f in fios)
    chave = f"/sintese/dossies/{itens[0]['conversa_id']}"
    arquivo = pasta / f"dados/sintese/dossie-{itens[0]['conversa_id']}.js"
    dossie = json.loads(
        re.search(rf'^window\.K\.dados\["{re.escape(chave)}"\]=(.*);$', arquivo.read_text("utf-8"), re.M).group(1)
    )
    assert dossie["dossie"]["sintese"][0]["texto"] == SENTINELA_DOSSIE
    assert dossie["revisado_por"] == "analista" and dossie["desatualizado"] is None  # o nome de quem revisou não vai
    lista = _dado(pasta, "/sintese/dossies")["itens"]
    assert itens[0]["conversa_id"] in [d["conversa_id"] for d in lista]
    assert all(d["revisado_por"] in (None, "analista") for d in lista)
    tudo = _texto_da_sintese(pasta)
    assert (
        "REVISOR-SENTINELA" not in tudo and "NOTA-DO-ANALISTA" in tudo
    )  # a nota do analista vai com a camada de comentários
    assert "/sintese/temas/" in (pasta / "dados/sintese.js").read_text("utf-8")  # declarados para a página
    assert _verificar(pasta).returncode == 0


def test_temas_fios_e_dossies_dependem_das_camadas_e_do_recorte(do_caso_todo, visualizador, tmp_path):  # noqa: F811
    conn, cc, itens = do_caso_todo

    def gerar(nome, **kw):
        return Path(pt.gerar(conn, cc, tmp_path / nome, usuario="u", copiar=False, **kw)["pasta"])

    # sem a camada de IA: sem temas nem fios (o dossiê continua, pela camada própria); sem a nota do analista
    sem_ia = [c for c in Recorte().camadas if c not in ("ia", "comentarios")]
    p1 = gerar("a", recorte=Recorte(camadas=sem_ia))
    assert _manifesto(p1)["sintese_abas"] == ["dossies", "fatos", "tempo"]
    t1 = _texto_do_pacote(p1)
    assert SENTINELAS["tema"] not in t1 and SENTINELAS["fio"] not in t1 and "NOTA-DO-DOSSIE" not in t1
    # sem a camada de dossiê: sem dossiês
    p2 = gerar("b", recorte=Recorte(camadas=[c for c in Recorte().camadas if c != "dossie"]))
    assert "dossies" not in _manifesto(p2)["sintese_abas"] and SENTINELA_DOSSIE not in _texto_da_sintese(p2)
    # pacote parcial (recorte nas mensagens): nenhum dos três
    p3 = gerar("c", recorte=Recorte(itens=[i["id"] for i in itens]))
    assert _manifesto(p3)["sintese_abas"] == ["fatos", "tempo"]
    t3 = _texto_da_sintese(p3)
    for x in (SENTINELAS["tema"], SENTINELAS["fio"], SENTINELA_DOSSIE):
        assert x not in t3, x
    assert SENTINELAS["tema"] not in _texto_do_pacote(p3) and SENTINELAS["fio"] not in _texto_do_pacote(p3)
    assert not list(p3.glob("dados/sintese/*"))
    # conversas escolhidas também é pacote parcial
    p4 = gerar("d", conversas=[itens[0]["conversa_id"]])
    assert _manifesto(p4)["sintese_abas"] == ["fatos", "tempo"] and SENTINELA_DOSSIE not in _texto_da_sintese(p4)
