"""Caso portátil (F3): o módulo Explorador (a tabela de itens do pacote, em colunas)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from kinsight.export.portatil import busca
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _lista_base, _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import SENTINELAS, _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture


def _tabela(pasta: Path) -> tuple[dict, dict[str, list]]:
    """A meta e as colunas de todos os blocos juntas."""

    def ler(arq: str, chave: str):
        t = (pasta / arq).read_text(encoding="utf-8")
        return json.loads(re.search(rf'^window\.K\.dados\["{re.escape(chave)}"\]=(.*);$', t, re.M).group(1))

    meta = ler("dados/explorador.js", "/portatil/explorador")
    colunas: dict[str, list] = {}
    for n in range(meta["blocos"]):
        for k, v in ler(f"dados/explorador/t{n}.js", f"/portatil/explorador/{n}").items():
            colunas.setdefault(k, []).extend(v)
    return meta, colunas


def test_uma_linha_por_item_do_pacote_em_ordem_de_data(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    pasta = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    meta, t = _tabela(pasta)
    man = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    n = int(re.search(r'"itens":(\d+)', man).group(1))
    assert meta["total"] == n == len(t["id"]) and len({*t["id"]}) == n  # cada item uma vez
    assert all(len(v) == n for v in t.values())  # todas as colunas do mesmo tamanho
    com_data = [x for x in t["ts"] if x]
    assert com_data == sorted(com_data) and t["ts"][: len(com_data)] == com_data  # por data; sem data no fim
    assert set(meta["conversas"]) >= {str(c) for c in t["conv"]}
    # a análise da IA (relevância 3 ou 1 na fixture) chega como a coluna `rel`; o texto do resumo não vai
    assert {r for r in t["rel"] if r is not None} == {1, 3}
    assert SENTINELAS["resumo"] not in (pasta / "dados/explorador/t0.js").read_text(encoding="utf-8")
    # o item abre no leitor: a conversa da linha é a do item no banco
    real = dict(conn.execute("SELECT id, conversa_id FROM audios").fetchall())
    assert all(real[i] == c for i, c in zip(t["id"], t["conv"], strict=True))
    assert _verificar(pasta).returncode == 0


def test_determinismo(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    a = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    b = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False)["pasta"])
    assert (a / "dados/explorador/t0.js").read_bytes() == (b / "dados/explorador/t0.js").read_bytes()


def test_recorte_tira_do_explorador_o_que_tirou_do_leitor(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    # só a conversa 1; um texto sentinela numa mensagem da conversa 3 não pode estar em arquivo nenhum
    conn.execute(
        "UPDATE audios SET texto = 'SENTINELA-EXPLORADOR-FORA' "
        "WHERE id = (SELECT min(id) FROM audios WHERE conversa_id = 3 AND tipo = 'texto')"
    )
    conn.commit()
    p = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False, conversas=[1])["pasta"])
    meta, t = _tabela(p)
    assert set(t["conv"]) == {1} and list(meta["conversas"]) == ["1"]
    assert "SENTINELA-EXPLORADOR-FORA" not in _texto_do_pacote(p)
    # recorte sem a camada da IA: a coluna `rel` fica vazia
    p2 = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=Recorte(camadas=[]))["pasta"])
    assert {r for r in _tabela(p2)[1]["rel"]} == {None}
    # sem o módulo, nada vai
    p3 = Path(pt.gerar(conn, cc, tmp_path / "c", usuario="u", copiar=False, modulos=["conversas"])["pasta"])
    assert not (p3 / "dados/explorador.js").exists() and not (p3 / "dados/explorador").exists()


def test_marcadores_so_com_a_camada(com_ia, visualizador, tmp_path):  # noqa: F811
    from kinsight import marcadores as mk

    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id = 1 ORDER BY id LIMIT 3")]
    mk.aplicar(conn, ids[:2], ["sentinela-marcador"], False, "ana")
    mk.aplicar(conn, ids[1:], ["outro"], False, "ana")
    conn.execute("UPDATE marcadores SET comentario = 'SENTINELA-COMENTARIO-DO-MARCADOR' WHERE nome = 'outro'")
    conn.commit()
    p = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    meta, t = _tabela(p)
    nomes = meta["marcadores"]
    info = dict(zip(nomes, meta["marcadores_info"], strict=True))  # cor e comentário de cada um, na ordem da lista
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", info["outro"]["cor"]) and info["outro"]["comentario"].startswith(
        "SENTINELA"
    )
    assert info["sentinela-marcador"]["comentario"] is None and meta["marcadores_paleta"]
    assert set(nomes) == {"sentinela-marcador", "outro"}
    por_item = dict(zip(t["id"], t["marc"], strict=True))
    assert {nomes[m] for m in por_item[ids[1]]} == {"sentinela-marcador", "outro"}  # um item, dois marcadores
    assert [nomes[m] for m in por_item[ids[0]]] == ["sentinela-marcador"] and por_item[ids[2]] == [nomes.index("outro")]
    # chip "Com marcador…": a lista leva marcador → itens da conversa (só do que o pacote levou)
    marcas = {c["id"]: c["marcas"] for c in _lista_base(p)["lista"]}
    assert marcas[1] == {"outro": 2, "sentinela-marcador": 2}
    # sem a camada, o nome do marcador não vai para arquivo nenhum
    r = Recorte(camadas=["transcricao", "ia", "triagem", "comentarios", "origem", "hashes"])
    p2 = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=r)["pasta"])
    meta2, t2 = _tabela(p2)
    assert all("marcas" not in c for c in _lista_base(p2)["lista"])  # sem a camada, a lista não traz marcas
    assert meta2["marcadores"] == [] and all(m == [] for m in t2["marc"])
    assert meta2["marcadores_info"] == [] and meta2["marcadores_paleta"] == []
    assert "sentinela-marcador" not in _texto_do_pacote(p2) and "SENTINELA-COMENTARIO" not in _texto_do_pacote(p2)


def test_galeria_so_com_arquivo_copiado(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    sem = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    meta0, t0 = _tabela(sem)
    assert meta0["com_midia"] == 0 and not any(t0["arq"])  # sem arquivos no pacote, sem miniatura
    com = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=True)["pasta"])
    meta, t = _tabela(com)
    arquivos = [a for a in t["arq"] if a]
    assert meta["com_midia"] == len(arquivos) > 0
    assert all((com / a).is_file() for a in arquivos)  # cada miniatura aponta para um arquivo que está no pacote
    assert _verificar(com).returncode == 0
    # recorte por conversa: a miniatura de outra conversa não está no pacote
    uma = Path(pt.gerar(conn, cc, tmp_path / "c", usuario="u", copiar=True, conversas=[1])["pasta"])
    _, t1 = _tabela(uma)
    assert all((uma / a).is_file() for a in t1["arq"] if a)
    assert {a for a in t1["arq"] if a} <= {a for a in t["arq"] if a}


# ─── Índice de busca por item (palavra → itens) ──────────────────────────────


def _indice_itens(pasta: Path) -> dict[str, list[int]]:
    """Todas as fatias de ``dados/busca-itens`` juntas: palavra → ids dos itens (já desfeita a diferença)."""
    todas: dict[str, list[int]] = {}
    for arq in sorted((pasta / "dados/busca-itens").glob("*.js")):
        m = re.search(r'^window\.K\.dados\["/portatil/busca-itens/([0-9a-f-]+)"\]=(.*);$', arq.read_text("utf-8"), re.M)
        assert m and m.group(1) == arq.stem  # o nome da fatia é a chave que o navegador pede
        for palavra, dif in json.loads(m.group(2)).items():
            assert busca.chave_prefixo(palavra) == arq.stem
            ids = [dif[0]]
            for d in dif[1:]:
                assert d > 0  # ordenado e sem repetição
                ids.append(ids[-1] + d)
            todas[palavra] = ids
    return todas


def test_indice_itens_em_diferenca_e_sem_resumo():
    ind = busca.IndiceItens()
    ind.conversa([{"id": 9, "texto": "Pagamento amanhã"}, {"id": 3, "transcricao": "pagamento hoje"}])
    ind.conversa([{"id": 12, "ia": {"resumo": "resumo único"}, "anexos": [{"extr": [{"texto": "Pagamento no OCR"}]}]}])
    s = ind.saida()
    assert s[busca.chave_prefixo("pagamento")]["pagamento"] == [3, 6, 3]  # 3, 9, 12 em diferença
    assert "unico" not in s.get(busca.chave_prefixo("unico"), {})  # resumo da IA fica de fora (B2)
    assert s[busca.chave_prefixo("ocr")]["ocr"] == [12]  # texto das mídias entra


def test_indice_itens_confere_com_os_itens_do_pacote(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    pasta = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    _, t = _tabela(pasta)
    indice = _indice_itens(pasta)
    no_pacote = set(t["id"])
    assert indice and all(set(ids) <= no_pacote for ids in indice.values())  # nada de item fora do pacote
    n = 0
    for r in conn.execute("SELECT id, texto, transcricao FROM audios").fetchall():
        if r["id"] not in no_pacote:
            continue
        for p in busca.palavras(" ".join(filter(None, (r["texto"], r["transcricao"])))):
            assert r["id"] in indice[p], (r["id"], p)
            n += 1
    assert n > 0
    # o resumo da IA (camada ia) está no leitor, mas não na busca por item
    assert busca.palavras(SENTINELAS["resumo"]) - set(indice), "palavra só do resumo não pode estar no índice"
    assert _verificar(pasta).returncode == 0


def test_indice_itens_recorte_determinismo_e_sem_modulo(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    conn.execute(
        "UPDATE audios SET texto = 'sentinelabuscaforadorecorte' "
        "WHERE id = (SELECT min(id) FROM audios WHERE conversa_id = 3 AND tipo = 'texto')"
    )
    conn.commit()
    a = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False, conversas=[1])["pasta"])
    b = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, conversas=[1])["pasta"])
    assert "sentinelabuscaforadorecorte" not in _indice_itens(a)
    assert "sentinelabuscaforadorecorte" not in "".join(p.read_text("utf-8") for p in a.rglob("*.js"))
    ja = sorted(p.relative_to(a).as_posix() for p in (a / "dados/busca-itens").glob("*.js"))
    jb = sorted(p.relative_to(b).as_posix() for p in (b / "dados/busca-itens").glob("*.js"))
    assert ja == jb and all((a / x).read_bytes() == (b / x).read_bytes() for x in ja)
    c = Path(pt.gerar(conn, cc, tmp_path / "c", usuario="u", copiar=False, modulos=["conversas"])["pasta"])
    assert not (c / "dados/busca-itens").exists()


FIXTURE_BUSCA = Path(__file__).parents[1] / "web/src/portatil/busca.fixture.json"
TEXTOS_BUSCA = [
    "Pagamento amanhã, não esqueça!",
    "joão.silva@exemplo.com.br",
    "CPF 111.222.333-96 e R$ 1.500,00",
    "Ç-4 x a  ÉÀÜ ñandú",
    "snake_case_com_underline e 12ab34",
    "日本語のテキスト 한국어",
    "Straße ǅ İstanbul",
    "x" * 41 + " ok",
]


def test_quebra_em_palavras_do_navegador_igual_a_do_python():
    """O navegador (web/src/portatil/buscaItens.ts, `quebrar` e `chavePrefixo`) refaz a quebra em palavras do
    exportador; os dois passam pelo mesmo arquivo. Regenere com REGERAR_FIXTURE=1 e confira o diff."""
    esperado = [
        {
            "texto": t,
            "palavras": sorted(busca.palavras(t)),
            "prefixos": sorted({busca.chave_prefixo(p) for p in busca.palavras(t)}),
        }
        for t in TEXTOS_BUSCA
    ]
    if os.environ.get("REGERAR_FIXTURE"):
        FIXTURE_BUSCA.write_text(json.dumps(esperado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert json.loads(FIXTURE_BUSCA.read_text(encoding="utf-8")) == esperado, "busca.fixture.json desatualizado"


# ─── Colunas de origem e conversa (filtros do 3b) ────────────────────────────


def _conversa(cid: int, itens: list[dict], **cab) -> dict:
    return {"id": cid, "nome": f"C{cid}", "itens": itens, **cab}


def test_colunas_de_origem_so_saem_quando_dao_o_que_filtrar():
    from kinsight.export.portatil.explorador import Tabela

    um = Tabela()  # um aparelho, uma conta, um tipo, um status: nada disso é faceta
    um.conversa(
        _conversa(
            1,
            [{"id": 1, "fonte": 7, "status": "Read"}, {"id": 2, "fonte": 7, "status": "Read"}],
            conta="A",
            tipo="grupo",
        )
    )
    meta, (b,) = um.saida({7: "Celular"})
    assert meta["fontes"] == meta["contas"] == meta["tconvs"] == meta["status"] == []
    assert not {"fonte", "conta", "tconv", "stm", "dup", "dur"} & set(b)  # nem a coluna sai

    varios = Tabela()
    varios.conversa(
        _conversa(
            1,
            [{"id": 1, "fonte": 7, "status": "Read", "duracao": 12.6}, {"id": 2, "fonte": 7, "repetido": 2}],
            conta="A",
            tipo="grupo",
        )
    )
    varios.conversa(_conversa(2, [{"id": 3, "fonte": 9, "status": "Sent"}], conta="B", tipo="individual"))
    assert varios.fontes() == [7, 9]
    meta, (b,) = varios.saida({7: "Celular", 9: "Celular"})  # dois aparelhos com o mesmo rótulo: o id desempata
    assert meta["fontes"] == ["Celular (#7)", "Celular (#9)"]
    assert (
        meta["contas"] == ["A", "B"]
        and meta["tconvs"] == ["grupo", "individual"]
        and meta["status"] == ["Read", "Sent"]
    )
    assert b["fonte"] == [0, 0, 1] and b["conta"] == [0, 0, 1] and b["tconv"] == [0, 0, 1]
    assert b["stm"] == [0, None, 1] and b["dup"] == [0, 1, 0] and b["dur"] == [13, None, None]


def test_colunas_de_origem_no_pacote_e_sem_rotulo_alheio(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id = 1 ORDER BY id LIMIT 3")]
    conn.execute("UPDATE audios SET duracao = 42, n_ocorrencias = 2 WHERE id = ?", (ids[0],))
    conn.commit()
    p = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    meta, t = _tabela(p)
    assert meta["fontes"] == []  # o caso sintético tem um aparelho só: sem faceta
    por_item = dict(zip(t["id"], zip(t["dup"], t["dur"], strict=True), strict=True))
    assert por_item[ids[0]] == (1, 42) and por_item[ids[1]] == (0, None)
    assert all(len(v) == meta["total"] for v in t.values())
    assert _verificar(p).returncode == 0


def test_colunas_de_ia_so_saem_quando_dao_o_que_filtrar():
    from kinsight.export.portatil.explorador import Tabela

    sem = Tabela()
    sem.conversa(_conversa(1, [{"id": 1, "ia": {"rel": 3, "cats": []}}, {"id": 2}]))
    meta, (b,) = sem.saida()
    assert meta["cats"] == meta["imgs"] == meta["triagens"] == [] and meta["com_voz"] == 0 and meta["analisados"] == 1
    assert not {"cats", "tri", "img", "vz"} & set(b)  # análise sem categoria, triagem, imagem nem voz: sem coluna

    com = Tabela()
    com.conversa(
        _conversa(
            1,
            [
                {
                    "id": 1,
                    "ia": {"rel": 3, "cats": ["armas", "drogas"], "triagem": "confirmado"},
                    "na_imagem": ["arma"],
                },
                {"id": 2, "ia": {"rel": 1, "cats": ["drogas"], "triagem": "descartado"}, "voz": {"confere": 0}},
                {"id": 3, "voz": {"confere": 1}},
            ],
        )
    )
    meta, (b,) = com.saida()
    assert (
        meta["cats"] == ["armas", "drogas"]
        and meta["imgs"] == ["arma"]
        and meta["triagens"] == ["confirmado", "descartado"]
    )
    assert meta["analisados"] == 2 and meta["com_voz"] == 2
    assert b["cats"] == [[0, 1], [1], []] and b["tri"] == [0, 1, None] and b["img"] == [[0], [], []]
    assert b["vz"] == [None, 2, 1]


def test_ia_no_pacote_so_com_a_camada(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT audio_id FROM llm_itens ORDER BY audio_id LIMIT 3")]
    conn.execute(
        "UPDATE llm_itens SET categorias = '[\"armas\"]', triagem = 'confirmado' WHERE audio_id = ?", (ids[0],)
    )
    anexo = conn.execute("SELECT id, audio_id FROM anexos ORDER BY id LIMIT 1").fetchone()
    conn.execute(
        "INSERT INTO midia_itens (audio_id, anexo_id, categoria) VALUES (?, ?, 'droga')",
        (anexo["audio_id"], anexo["id"]),
    )
    conn.execute(
        "INSERT INTO vozes (id, rotulo, criado_em, atualizado_em) VALUES (1, 'Voz 1', ?, ?)",
        ("2026-01-01T00:00:00Z",) * 2,
    )
    conn.execute("INSERT INTO voz_audios (audio_id, voz_id, confere_remetente) VALUES (?, 1, 0)", (ids[1],))
    conn.commit()
    p = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    meta, t = _tabela(p)
    linha = {i: n for n, i in enumerate(t["id"])}
    assert meta["cats"] == ["armas"] and meta["triagens"] == ["confirmado"] and meta["imgs"] == ["droga"]
    assert t["cats"][linha[ids[0]]] == [0] and t["tri"][linha[ids[0]]] == 0
    assert t["img"][linha[anexo["audio_id"]]] == [0] and t["vz"][linha[ids[1]]] == 2 and meta["com_voz"] == 1
    # sem a camada da IA nada disso vai; sem a triagem, só a decisão do analista some
    sem = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=Recorte(camadas=[]))["pasta"])
    m2, t2 = _tabela(sem)
    assert m2["cats"] == m2["imgs"] == m2["triagens"] == [] and m2["com_voz"] == 0 and m2["analisados"] == 0
    assert not {"cats", "tri", "img", "vz"} & set(t2)
    r = Recorte(camadas=["transcricao", "ia", "comentarios", "origem", "hashes"])
    sem_tri = Path(pt.gerar(conn, cc, tmp_path / "c", usuario="u", copiar=False, recorte=r)["pasta"])
    m3, t3 = _tabela(sem_tri)
    assert m3["triagens"] == [] and "tri" not in t3 and m3["cats"] == ["armas"] and m3["imgs"] == ["droga"]
    assert _verificar(p).returncode == 0


def test_marcadores_levam_cor_e_comentario_na_mesma_ordem_da_lista():
    from kinsight.export.portatil.explorador import Tabela

    t = Tabela()
    t.conversa(_conversa(1, [{"id": 1, "marcadores": ["B", "A"]}, {"id": 2, "marcadores": ["A"]}, {"id": 3}]))
    catalogo = {
        "A": {"cor": "#112233", "comentario": "nota"},
        "B": {"cor": "#445566", "comentario": None},
        "C": {"cor": "#000000"},
    }
    meta, (b,) = t.saida(marcadores=catalogo)
    assert meta["marcadores"] == ["B", "A"]  # a ordem do dicionário é a da primeira aparição
    assert meta["marcadores_info"] == [{"cor": "#445566", "comentario": None}, {"cor": "#112233", "comentario": "nota"}]
    assert b["marc"] == [[0, 1], [1], []]
    sem, _ = t.saida()  # sem a camada dos marcadores o catálogo não vem: nada de cor
    assert sem["marcadores_info"] == [{"cor": None, "comentario": None}, {"cor": None, "comentario": None}]


def test_colunas_de_revisao_e_midia_so_saem_quando_dao_o_que_filtrar():
    from kinsight.export.portatil.explorador import Tabela, estado_midia

    sem = Tabela()
    sem.conversa(
        _conversa(
            1,
            [
                {"id": 1, "st_transc": "ok", "tem_arquivo": True, "arquivo": "midia/1.opus"},
                {"id": 2, "st_transc": "ok", "anexos": [{"tem_arquivo": True, "arquivo": "midia/2_0.jpg"}]},
            ],
        )
    )
    meta, (b,) = sem.saida()
    assert meta["exts"] == meta["transcricoes"] == [] and meta["com_rev"] == meta["verificados"] == 0
    assert meta["midia_pacote"] is False  # tudo original: não há o que filtrar
    assert not {"ext", "mrel", "ver", "stt", "mid"} & set(b)

    com = Tabela()
    com.conversa(
        _conversa(
            1,
            [
                {
                    "id": 1,
                    "st_transc": "ok",
                    "rev": {"rel": 2, "verificado": True},
                    "anexos": [{"tem_arquivo": True, "arquivo": "m.jpg", "extr": [{"tipo": "ocr", "rotulo": "OCR"}]}],
                },
                {
                    "id": 2,
                    "st_transc": "vazia",
                    "rev": {"rel": 0},
                    "anexos": [
                        {"tem_arquivo": True, "so_miniatura": True, "extr": [{"tipo": "ocr", "rotulo": "OCR"}] * 2}
                    ],
                },
                {"id": 3, "tem_arquivo": True, "fora": "tipo"},
                {"id": 4},
            ],
        )
    )
    meta, (b,) = com.saida()
    assert meta["exts"] == ["OCR"] and meta["transcricoes"] == ["ok", "vazia"] and meta["midia_pacote"] is True
    assert meta["com_rev"] == 2 and meta["verificados"] == 1
    assert b["ext"] == [[0], [0], [], []]  # o mesmo tipo duas vezes no item conta uma
    assert b["mrel"] == [2, 0, None, None] and b["ver"] == [1, 0, 0, 0]
    assert b["stt"] == [0, 1, None, None] and b["mid"] == [1, 2, 3, None]
    assert meta["so_miniatura_backup"] == 0 and "smb" not in b  # sem miniatura de backup: sem coluna nem faceta
    bk = Tabela()
    bk.conversa(_conversa(1, [{"id": 1, "estado": "so_miniatura"}, {"id": 2, "estado": "Intact"}, {"id": 3}]))
    m2, (b2,) = bk.saida()
    assert m2["so_miniatura_backup"] == 1 and b2["smb"] == [1, 0, 0]
    assert (
        estado_midia({"anexos": [{"tem_arquivo": True, "fora": "tamanho"}, {"tem_arquivo": True, "arquivo": "x"}]}) == 1
    )


def test_revisao_no_pacote_so_com_a_camada_da_triagem(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT audio_id FROM llm_itens ORDER BY audio_id LIMIT 3")]
    conn.execute(
        "INSERT OR REPLACE INTO revisoes (audio_id, relevancia, verificado, usuario, atualizado_em) "
        "VALUES (?, 3, 1, 'u', '2026-01-01T00:00:00Z')",
        (ids[0],),
    )
    conn.execute("UPDATE audios SET status_transcricao = 'ok' WHERE id = ?", (ids[0],))
    conn.execute("UPDATE audios SET status_transcricao = 'vazia' WHERE id = ?", (ids[1],))
    conn.commit()
    p = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    meta, t = _tabela(p)
    linha = {i: n for n, i in enumerate(t["id"])}
    assert meta["com_rev"] == 1 and meta["verificados"] == 1 and {"ok", "vazia"} <= set(meta["transcricoes"])
    assert t["mrel"][linha[ids[0]]] == 3 and t["ver"][linha[ids[0]]] == 1
    r = Recorte(camadas=["transcricao", "ia", "comentarios", "origem", "hashes"])  # sem a triagem: sem a revisão
    q = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=r)["pasta"])
    m2, t2 = _tabela(q)
    assert m2["com_rev"] == m2["verificados"] == 0 and not {"mrel", "ver"} & set(t2)
    sem = Path(pt.gerar(conn, cc, tmp_path / "c", usuario="u", copiar=False, recorte=Recorte(camadas=[]))["pasta"])
    m3, t3 = _tabela(sem)
    assert m3["transcricoes"] == [] and "stt" not in t3  # sem a transcrição o estado dela não vai
    assert _verificar(p).returncode == 0


def test_pacote_tem_identificador_proprio_sem_o_nome_do_caso(com_ia, visualizador, tmp_path, monkeypatch):  # noqa: F811
    """As marcações de quem abre o pacote ficam no navegador por ``pacote_id``: um por geração, sem o nome do caso."""
    conn, cc = com_ia
    horas = iter(["2026-01-02T03:04:05Z"] * 100)
    monkeypatch.setattr("kinsight.export.portatil.fecho.now_iso", lambda: next(horas))
    a = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    igual = Path(pt.gerar(conn, cc, tmp_path / "a2", usuario="u", copiar=False)["pasta"])
    monkeypatch.setattr("kinsight.export.portatil.fecho.now_iso", lambda: "2026-01-02T03:04:06Z")
    b = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False)["pasta"])

    def ident(p: Path) -> str:
        t = (p / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
        return re.search(r'"pacote_id":\s*"([0-9a-f]{16})"', t).group(1)

    assert ident(a) == ident(igual)  # o mesmo pedido na mesma hora sai igual (o pacote é determinístico)
    assert ident(a) != ident(b)  # outra geração, outro pacote (as marcações de um não valem no outro)
    assert cc.nome.lower() not in ident(a)

    def caso_do(p: Path) -> str:
        t = (p / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
        return re.search(r'"caso_uid":\s*"([0-9a-f-]{36})"', t).group(1)

    assert caso_do(a) == caso_do(igual) == caso_do(b)  # o mesmo caso em todo pacote dele


def test_colunas_da_analise_igual_localizado_origem_copia_de_e_ids_das_fontes():
    """Etapa 8 da Análise igual: áudio localizado, de onde veio o item, de qual item ele é cópia (por id, dado pelo
    gerador) e o id do caso de cada fonte; cada coluna só sai quando algum item tem o dado."""
    from kinsight.export.portatil.explorador import Tabela

    t = Tabela()
    t.extras = {1: ("midia", None), 2: ("avulso", None), 3: (None, 1)}  # o 3 é cópia do 1
    t.conversa(_conversa(1, [{"id": 1, "fonte": 7, "tem_arquivo": True}, {"id": 2, "fonte": 7}]))
    t.conversa(_conversa(2, [{"id": 3, "fonte": 9}]))
    meta, (b,) = t.saida({7: "Celular", 9: "Outro"})
    assert b["loc"] == [1, 0, 0] and b["org"] == [0, 1, None] and b["dpd"] == [None, None, 1]
    assert meta["origens"] == ["midia", "avulso"]
    assert meta["fontes_ids"] == [7, 9] and meta["fontes"] == ["Celular", "Outro"]

    vazio = (
        Tabela()
    )  # nada disso no pacote: as colunas não saem, e a lista de origens existe vazia (marca o formato novo)
    vazio.conversa(_conversa(1, [{"id": 1}, {"id": 2}]))
    meta, (b,) = vazio.saida({})
    assert not {"loc", "org", "dpd"} & set(b)
    assert meta["origens"] == [] and meta["fontes_ids"] == []
