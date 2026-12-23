"""MCP: grupos de voz e de rosto (inclusive não confirmados). Grupos gravados direto no banco, dados sintéticos."""

from __future__ import annotations

import json

import pytest

from kinsight import entidades as ent
from kinsight.casos import abrir_caso
from kinsight.mcp import analise as fa
from kinsight.mcp import biometria as fb
from kinsight.mcp import ferramentas as f
from kinsight.mcp.nucleo import ErroFerramenta
from tests.test_mcp import _auditoria, _autorizar, _ctx, _rpc, mcp_ok  # noqa: F401  (fixture)

AGORA = "2026-04-01T00:00:00Z"


class Montagem:
    def __init__(self, caso):
        self.c = abrir_caso(caso)
        self.base = self.c.execute(
            "SELECT fonte_id, conta_id, conversa_id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id LIMIT 1"
        ).fetchone()
        self.n = 0

    def sql(self, texto: str, *p) -> int:
        cur = self.c.execute(texto, p)
        self.c.commit()
        return cur.lastrowid

    def item(self, tipo="audio", conversa=None, fonte=None, duplicata_de=None, texto="trecho sintetico", rem=None):
        self.n += 1
        campo = "transcricao" if tipo == "audio" else "texto"
        return self.sql(
            f"INSERT INTO audios (fonte_id, conta_id, conversa_id, tipo, ts_utc, ts_epoch, {campo}, remetente, "
            "sha256, path, nome, duplicata_de) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            fonte or self.base["fonte_id"], self.base["conta_id"], conversa or self.base["conversa_id"], tipo,
            f"2026-04-02T10:{self.n:02d}:00Z", 1775123000 + self.n * 60, texto, rem, f"{5000 + self.n:064x}",
            f"bio/{self.n}", f"bio{self.n}", duplicata_de,
        )  # fmt: skip

    def pessoa(self, nome: str, estado: str = "ativa") -> int:
        eid = ent.criar(self.c, "pessoa", nome, usuario="ana")
        self.sql("UPDATE entidades SET estado = ? WHERE id = ?", estado, eid)
        return eid

    def voz(self, itens=(), *, estado="sem_identidade", entidade=None, rotulo=None) -> int:
        vid = self.sql(
            "INSERT INTO vozes (rotulo, estado, entidade_id, criado_em, atualizado_em) VALUES ('', ?, ?, ?, ?)",
            estado, entidade, AGORA, AGORA,
        )  # fmt: skip
        self.sql("UPDATE vozes SET rotulo = ? WHERE id = ?", rotulo or f"Voz {vid}", vid)
        for aid in itens:
            self.fala(vid, aid)
        return vid

    def fala(self, voz_id: int, audio_id: int, sim=0.8, fixo=0, confere=None) -> None:
        self.sql(
            "INSERT INTO voz_audios (audio_id, voz_id, similaridade, fixo, confere_remetente) VALUES (?,?,?,?,?)",
            audio_id, voz_id, sim, fixo, confere,
        )  # fmt: skip

    def grupo(self, *, estado="sem_identidade", entidade=None, rotulo=None) -> int:
        gid = self.sql(
            "INSERT INTO rosto_grupos (rotulo, estado, entidade_id, criado_em, atualizado_em) VALUES ('', ?, ?, ?, ?)",
            estado, entidade, AGORA, AGORA,
        )  # fmt: skip
        self.sql("UPDATE rosto_grupos SET rotulo = ? WHERE id = ?", rotulo or f"Rosto {gid}", gid)
        return gid

    def rosto(self, grupo_id, item=None, *, foto=None, sim=0.71, fixo=0, marca=None, tipo="imagem", tempo=None) -> int:
        """Um rosto num anexo novo do item (ou numa foto de perfil), já no grupo."""
        self.n += 1
        arq = self.sql(
            "INSERT INTO rosto_arquivos (sha256, motor, tipo, status, n_rostos, criado_em) VALUES (?,?,?,'ok',1,?)",
            f"{9000 + self.n:064x}", "falso:1", tipo, AGORA,
        )  # fmt: skip
        if foto:
            fid = self.sql(
                "INSERT INTO fotos_perfil (fonte_id, app, chave, sha256, arquivo_local) VALUES (?,?,?,?,?)",
                self.base["fonte_id"], "whatsapp", foto, f"{8000 + self.n:064x}", "/sintetico/foto.jpg",
            )  # fmt: skip
            self.sql("INSERT INTO rosto_origens (arquivo_id, foto_id) VALUES (?,?)", arq, fid)
        else:
            xid = self.sql(
                "INSERT INTO anexos (audio_id, seq, tipo) VALUES (?, (SELECT coalesce(max(seq), 0) + 1 FROM anexos "
                "WHERE audio_id = ?), ?)",
                item, item, tipo,
            )  # fmt: skip
            self.sql("INSERT INTO rosto_origens (arquivo_id, anexo_id) VALUES (?,?)", arq, xid)
        intervalo = (tempo, tempo - 2, tempo + 6) if tempo is not None else (None, None, None)
        rid = self.sql(
            "INSERT INTO rostos (arquivo_id, seq, tempo, inicio, fim, caixa, qualidade, vetor, recorte, marca) "
            "VALUES (?,1,?,?,?,'[0,0,1,1]','boa',?,'midia/rostos/sintetico.jpg',?)",
            arq, *intervalo, b"\x00" * 8, marca,
        )  # fmt: skip
        self.sql(
            "INSERT INTO rosto_membros (rosto_id, grupo_id, similaridade, fixo) VALUES (?,?,?,?)",
            rid, grupo_id, None if fixo else sim, fixo,
        )  # fmt: skip
        return rid

    def fonte_fora(self) -> int:
        cols = ", ".join(r[1] for r in self.c.execute("PRAGMA table_info(fontes)") if r[1] != "id")
        fid = self.sql(f"INSERT INTO fontes ({cols}) SELECT {cols} FROM fontes WHERE id = ?", self.base["fonte_id"])
        self.sql("UPDATE fontes SET fora_em = ? WHERE id = ?", AGORA, fid)
        return fid


@pytest.fixture
def bio(mcp_ok):  # noqa: F811
    cfg, inst, caso, token = mcp_ok
    m = Montagem(caso)
    yield m, _ctx(cfg, inst, token), caso
    m.c.close()


def _tudo(ctx, caso, itens: list[int], conversa: int, **kw) -> str:
    """A saída de todas as ferramentas que falam de voz e rosto, num texto só."""
    saidas = [fb.listar_vozes(ctx, caso.slug, **kw), fb.listar_rostos(ctx, caso.slug, **kw)]
    for v in saidas[0]["vozes"]:
        saidas.append(fb.listar_vozes(ctx, caso.slug, voz=v["voz"], **kw))
    for r in saidas[1]["rostos"]:
        saidas.append(fb.listar_rostos(ctx, caso.slug, rosto=r["rosto"], **kw))
    if not kw:
        for compacto in (False, True):
            saidas.append(f.buscar_itens(ctx, caso.slug, "sintetico", limite=50, compacto=compacto))
        saidas.append(f.ler_conversa(ctx, caso.slug, conversa))
        saidas += [f.ler_item(ctx, caso.slug, i) for i in itens]
        saidas.append(fa.resumo_analise(ctx, caso.slug))
    return json.dumps(saidas, ensure_ascii=False)


def test_nao_confirmado_sai_sem_nome_e_confirmado_so_com_pessoa_ativa(bio):
    m, ctx, caso = bio
    esperado = {}
    for chave, estado_grupo, estado_pessoa in (
        ("solto", "sem_identidade", None),
        ("certo", "confirmada", "ativa"),
        ("descartada", "confirmada", "descartada"),
        ("sugerida", "confirmada", "sugerida"),
    ):
        eid = m.pessoa(f"Pessoa Sintetica {chave}", estado_pessoa) if estado_pessoa else None
        aid, img = m.item(), m.item("imagem")
        vid = m.voz([aid], estado=estado_grupo, entidade=eid)
        gid = m.grupo(estado=estado_grupo, entidade=eid)
        m.rosto(gid, img)
        esperado[chave] = (vid, gid, aid, img, eid)
    vozes = {v["voz"]: v for v in fb.listar_vozes(ctx, caso.slug)["vozes"]}
    rostos = {r["rosto"]: r for r in fb.listar_rostos(ctx, caso.slug)["rostos"]}
    for chave, (vid, gid, aid, img, eid) in esperado.items():
        um = f.ler_item(ctx, caso.slug, aid, contexto=0)["markdown"]
        foto = f.ler_item(ctx, caso.slug, img, contexto=0)
        assert vozes[vid]["rotulo"] == f"Voz {vid}" and rostos[gid]["rotulo"] == f"Rosto {gid}"
        if chave == "certo":
            assert vozes[vid]["pessoa"] == rostos[gid]["pessoa"] == "Pessoa Sintetica certo"
            assert vozes[vid]["entidade_id"] == eid and vozes[vid]["situacao"] == "confirmada pelo analista"
            assert "Pessoa Sintetica certo (voz confirmada pelo analista" in um
            assert (
                f"Pessoa Sintetica certo (Rosto {gid}, confirmado pelo analista; semelhança 0,71)" in foto["markdown"]
            )
        else:
            for saiu in (vozes[vid], rostos[gid]):
                assert (
                    saiu["situacao"] == "sem pessoa confirmada" and "pessoa" not in saiu and "entidade_id" not in saiu
                )
            assert f"Voz {vid} (voz #{vid} sem pessoa confirmada" in um
            assert f"Rostos: Rosto {gid} (sem pessoa confirmada" in foto["markdown"]
        assert "aviso_rosto" in foto
    # confirmadas primeiro; o filtro por pessoa só casa com nome que pode sair
    certo = esperado["certo"]
    assert fb.listar_vozes(ctx, caso.slug)["vozes"][0]["voz"] == certo[0]
    assert [v["voz"] for v in fb.listar_vozes(ctx, caso.slug, confirmadas=True)["vozes"]] == [certo[0]]
    assert len(fb.listar_rostos(ctx, caso.slug, confirmados=False)["rostos"]) == 3
    assert [r["rosto"] for r in fb.listar_rostos(ctx, caso.slug, entidade_id=certo[4])["rostos"]] == [certo[1]]
    assert fb.listar_vozes(ctx, caso.slug, entidade_id=esperado["sugerida"][4])["total"] == 0


def _sentinelas(m) -> dict:
    """Nomes que não podem sair sem a flag, cada um num lugar onde o banco guarda nome."""
    solta = m.pessoa("SENTINELA-SEM-CONFIRMAR")
    sugerida = m.pessoa("SENTINELA-SUGERIDA", "sugerida")
    apagada = m.pessoa("SENTINELA-APAGADA", "descartada")
    aid, img = m.item(), m.item("imagem")
    vid = m.voz([aid], entidade=solta, rotulo="SENTINELA-ROTULO-VOZ")
    gid = m.grupo(entidade=solta, rotulo="SENTINELA-ROTULO-ROSTO")
    rid = m.rosto(gid, img)
    conv = m.base["conversa_id"]
    for eid, estado, just in (
        (sugerida, "sugerida", "SENTINELA-JUST-VOZ"),
        (apagada, "sugerida", "SENTINELA-APAGADA-JUST"),
        (None, "rejeitada", "SENTINELA-REJEITADA"),
    ):
        m.sql(
            "INSERT INTO voz_sugestoes (voz_id, tipo, entidade_id, conversa_id, justificativa, estado, criado_em) "
            "VALUES (?, 'contato', ?, ?, ?, ?, ?)",
            vid, eid, conv, just, estado, AGORA,
        )  # fmt: skip
    for nome, eid, estado, just in (
        ("SENTINELA-SUG-ROSTO", None, "sugerida", "SENTINELA-JUST-ROSTO"),
        ("SENTINELA-APAGADA-NOME", apagada, "sugerida", "SENTINELA-APAGADA-JUST2"),
        ("SENTINELA-REJEITADA-NOME", None, "rejeitada", "SENTINELA-REJEITADA-JUST"),
        ("SENTINELA-ACEITA", None, "aceita", "SENTINELA-ACEITA-JUST"),
    ):
        m.sql(
            "INSERT INTO rosto_sugestoes (grupo_id, tipo, nome, entidade_id, rosto_id, justificativa, estado, "
            "criado_em) VALUES (?, 'voz', ?, ?, ?, ?, ?, ?)",
            gid, nome, eid, rid, just, estado, AGORA,
        )  # fmt: skip
    return {"voz": vid, "rosto": gid, "itens": [aid, img], "conversa": conv}


def test_nenhum_nome_sugerido_ou_rotulo_sai_sem_pedir(bio):
    m, ctx, caso = bio
    s = _sentinelas(m)
    assert "SENTINELA" not in _tudo(ctx, caso, s["itens"], s["conversa"])
    for chamada in (
        lambda: f.buscar_itens(ctx, caso.slug, voz=999),
        lambda: f.buscar_itens(ctx, caso.slug, rosto=999),
        lambda: fb.listar_vozes(ctx, caso.slug, voz=999),
        lambda: fb.listar_rostos(ctx, caso.slug, rosto=999),
    ):
        with pytest.raises(ErroFerramenta, match=r"(Voz 999 não encontrada|Rosto 999 não encontrado)\.$"):
            chamada()


def test_com_a_flag_a_sugestao_sai_separada_e_rotulada(bio):
    m, ctx, caso = bio
    s = _sentinelas(m)
    r = fb.listar_vozes(ctx, caso.slug, voz=s["voz"], incluir_sugestoes=True)
    voz = r["vozes"][0]
    assert "NÃO confirmam" in r["aviso_sugestao"] and voz["situacao"] == "sem pessoa confirmada"
    assert voz["rotulo"] == f"Voz {s['voz']}" and "pessoa" not in voz
    assert voz["rotulo_do_analista"].startswith("SENTINELA-ROTULO-VOZ (") and "não confirma" in str(voz)
    assert [x.get("nome") for x in voz["identidade_sugerida"]] == ["SENTINELA-SUGERIDA", None]
    assert all(x["origem"] == fb.ORIGEM_SUGESTAO for x in voz["identidade_sugerida"])
    rosto = fb.listar_rostos(ctx, caso.slug, incluir_sugestoes=True)["rostos"][0]
    assert [x.get("nome") for x in rosto["identidade_sugerida"]] == ["SENTINELA-SUG-ROSTO", None]
    texto = _tudo(ctx, caso, s["itens"], s["conversa"], incluir_sugestoes=True)
    assert "SENTINELA-APAGADA" not in texto and "SENTINELA-REJEITADA" not in texto
    assert "SENTINELA-ACEITA" not in texto
    # base toda em fonte fora do caso: a sugestão some (o grupo continua por causa de outro item)
    fora = m.fonte_fora()
    m.fala(s["voz"], m.item())
    m.rosto(s["rosto"], m.item("imagem"))
    m.sql("UPDATE audios SET fonte_id = ? WHERE id IN (?, ?)", fora, *s["itens"])
    vazia = m.sql("INSERT INTO conversas (conta_id, jid, tipo) VALUES (?, 'vazia@x', 'individual')", m.base["conta_id"])
    m.sql("UPDATE voz_sugestoes SET conversa_id = ?", vazia)
    assert "identidade_sugerida" not in fb.listar_vozes(ctx, caso.slug, incluir_sugestoes=True)["vozes"][0]
    assert "identidade_sugerida" not in fb.listar_rostos(ctx, caso.slug, incluir_sugestoes=True)["rostos"][0]


def test_grupo_juntado_leva_ao_destino_e_ciclo_nao_trava(bio):
    m, ctx, caso = bio
    aid, img = m.item(), m.item("imagem")
    destino, velha = m.voz([aid]), m.voz(estado="fundida")
    m.sql("UPDATE vozes SET fundida_em = ? WHERE id = ?", destino, velha)
    gd, gv = m.grupo(), m.grupo(estado="fundida")
    m.sql("UPDATE rosto_grupos SET fundido_em = ? WHERE id = ?", gd, gv)
    m.rosto(gd, img)
    assert [v["voz"] for v in fb.listar_vozes(ctx, caso.slug)["vozes"]] == [destino]
    r = fb.listar_vozes(ctx, caso.slug, voz=velha)
    assert r["vozes"][0]["voz"] == destino and r["grupo"]["pedida"] == velha and r["grupo"]["usada"] == destino
    assert fb.listar_rostos(ctx, caso.slug, rosto=gv)["grupo"]["usado"] == gd
    b = f.buscar_itens(ctx, caso.slug, voz=velha)
    assert [i["id"] for i in b["itens"]] == [aid] and b["grupo"]["voz"]["usada"] == destino
    assert f.buscar_itens(ctx, caso.slug, rosto=gv)["grupo"]["rosto"]["usado"] == gd
    assert "grupo" not in f.buscar_itens(ctx, caso.slug, voz=destino)
    a, b2 = m.voz(estado="fundida"), m.voz(estado="fundida")
    m.sql("UPDATE vozes SET fundida_em = ? WHERE id = ?", b2, a)
    m.sql("UPDATE vozes SET fundida_em = ? WHERE id = ?", a, b2)
    with pytest.raises(ErroFerramenta, match=f"Voz {a} não encontrada"):
        f.buscar_itens(ctx, caso.slug, voz=a)


def test_marcas_do_analista(bio):
    m, ctx, caso = bio
    eid = m.pessoa("Pessoa Sintetica Menor")
    gid = m.grupo(estado="confirmada", entidade=eid, rotulo="SENTINELA-ROTULO")
    a, b, c = m.item("imagem"), m.item("imagem"), m.item("imagem")
    rid = m.rosto(gid, a, marca="menor")
    m.rosto(gid, foto="5527900000001@s.whatsapp.net")
    # recolocados no grupo sem tirar a marca: continuam sem contar
    m.rosto(gid, b, marca="nao_e_rosto")
    m.rosto(gid, c, marca="irrelevante")
    m.sql(
        "INSERT INTO rosto_sugestoes (grupo_id, tipo, nome, rosto_id, justificativa, criado_em) "
        "VALUES (?, 'voz', 'SENTINELA-SUG', ?, 'SENTINELA-JUST', ?)",
        gid, rid, AGORA,
    )  # fmt: skip
    for flag in (False, True):
        r = fb.listar_rostos(ctx, caso.slug, rosto=gid, incluir_sugestoes=flag)
        g = r["rostos"][0]
        assert g["itens"] == 1 and g["n_rostos"] == 2 and g["tem_menor"] is True
        # a marca "menor" só informa: nome, sugestões e fotos de perfil saem como nos demais grupos
        assert g["pessoa"] == "Pessoa Sintetica Menor" and g["entidade_id"] == eid and len(g["fotos_perfil"]) == 1
        assert ("identidade_sugerida" in g) == flag and ("rotulo_do_analista" in g) == flag
        assert ("SENTINELA" in json.dumps(r)) == flag
    assert fb.listar_rostos(ctx, caso.slug, entidade_id=eid)["total"] == 1
    achados = f.buscar_itens(ctx, caso.slug, rosto=gid)
    assert [i["id"] for i in achados["itens"]] == [a] and achados["itens"][0]["rostos"][0]["menor"] is True
    assert achados["itens"][0]["rostos"][0]["pessoa"] == "Pessoa Sintetica Menor"
    linha = f.ler_item(ctx, caso.slug, a, contexto=0)["markdown"]
    assert f"Pessoa Sintetica Menor (Rosto {gid}, confirmado pelo analista; marcado pelo analista como menor" in linha
    for fora in (b, c):
        assert "Rostos:" not in f.ler_item(ctx, caso.slug, fora, contexto=0)["markdown"]


def test_fonte_fora_e_duplicata_nao_contam_e_a_lista_bate_com_a_busca(bio):
    m, ctx, caso = bio
    fora = m.fonte_fora()
    vid, gid = m.voz(), m.grupo()
    bons = [m.item(), m.item()]
    imagens = [m.item("imagem"), m.item("video")]
    for aid in [*bons, m.item(fonte=fora), m.item(duplicata_de=bons[0])]:
        m.fala(vid, aid)
    for aid, tipo in (
        (imagens[0], "imagem"),
        (imagens[1], "video"),
        (m.item("imagem", fonte=fora), "imagem"),
        (m.item("imagem", duplicata_de=imagens[0]), "imagem"),
    ):
        m.rosto(gid, aid, tipo=tipo)
    voz = fb.listar_vozes(ctx, caso.slug)["vozes"][0]
    assert voz["itens"] == f.buscar_itens(ctx, caso.slug, voz=vid)["total"] == 2
    rosto = fb.listar_rostos(ctx, caso.slug)["rostos"][0]
    assert rosto["itens"] == f.buscar_itens(ctx, caso.slug, rosto=gid)["total"] == 2
    assert (rosto["fotos"], rosto["videos"], rosto["n_rostos"]) == (1, 1, 2)
    # a cópia cuja principal é de fonte fora passa a contar, na lista e na busca
    m.sql("UPDATE audios SET fonte_id = ? WHERE id = ?", fora, bons[0])
    n = fb.listar_vozes(ctx, caso.slug)["vozes"][0]["itens"]
    assert n == f.buscar_itens(ctx, caso.slug, voz=vid)["total"] == 2
    # grupo sem nada visível não aparece
    m.sql("UPDATE audios SET fonte_id = ?", fora)
    assert fb.listar_vozes(ctx, caso.slug)["total"] == 0 and fb.listar_rostos(ctx, caso.slug)["total"] == 0


def test_filtros_combinados(bio, monkeypatch):
    m, ctx, caso = bio
    outra = m.c.execute("SELECT id FROM conversas WHERE id != ? ORDER BY id", (m.base["conversa_id"],)).fetchone()
    outra = outra[0] if outra else m.sql(
        "INSERT INTO conversas (conta_id, jid, tipo) VALUES (?, 'sintetica@x', 'individual')", m.base["conta_id"]
    )  # fmt: skip
    a, b = m.item(texto="palavra unica"), m.item(conversa=outra, texto="outra coisa")
    video = m.item("video")
    vid, gid = m.voz([a, b, video]), m.grupo()
    m.rosto(gid, video, tipo="video", tempo=12)
    outro_grupo = m.grupo()
    m.rosto(outro_grupo, m.item("imagem"))

    def ids(**kw):
        return [i["id"] for i in f.buscar_itens(ctx, caso.slug, **kw)["itens"]]

    assert ids(voz=vid) == [a, b, video]
    assert ids(voz=vid, conversa_id=outra) == [b]
    assert ids(voz=vid, consulta="palavra") == [a]
    assert ids(voz=vid, rosto=gid) == [video]
    assert f.buscar_itens(ctx, caso.slug, voz=vid, rosto=outro_grupo)["total"] == 0
    so = f.buscar_itens(ctx, caso.slug, voz=vid, limite=0, agrupar_por_conversa=True)
    assert so["total"] == 3 and so["itens"] == [] and sum(c["ocorrencias"] for c in so["por_conversa"]) == 3
    vazio = f.buscar_itens(ctx, caso.slug, voz=vid, rosto=outro_grupo, limite=0, agrupar_por_conversa=True)
    assert vazio["total"] == 0 and vazio["por_conversa"] == []
    detalhe = fb.listar_vozes(ctx, caso.slug, voz=vid)["vozes"][0]
    assert detalhe["total_conversas"] == 2 and [c["itens"] for c in detalhe["por_conversa"]] == [2, 1]
    assert fb.listar_vozes(ctx, caso.slug, conversa_id=outra)["vozes"][0]["itens"] == 3
    assert fb.listar_rostos(ctx, caso.slug, conversa_id=outra)["total"] == 0
    # na busca por significado o conjunto vazio tem de chegar como "nenhum", nunca como "todos"
    vistos = []
    monkeypatch.setattr(
        "kinsight.semantica.buscar", lambda conn, cli, t, modo, permitidos: vistos.append(permitidos) or []
    )
    f.buscar_itens(ctx, caso.slug, "x", modo="semantica", voz=vid, rosto=outro_grupo)
    assert vistos == [set()]
    params = json.loads(_auditoria(caso, "mcp_buscar_itens")[-1]["detalhes"])["parametros"]
    assert params["voz"] == vid and params["grupos"] == {"voz": vid, "rosto": outro_grupo}


def test_sinais_da_voz(bio):
    m, ctx, caso = bio
    diverge, confere, sem, posto = m.item(), m.item(), m.item(), m.item()
    vid = m.voz()
    for aid, kw in (
        (diverge, {"confere": 0, "sim": 0.83}),
        (confere, {"confere": 1}),
        (sem, {"confere": None}),
        (posto, {"fixo": 1, "sim": None}),
    ):
        m.fala(vid, aid, **kw)
    por_id = {i["id"]: i["falante_voz"] for i in f.buscar_itens(ctx, caso.slug, voz=vid)["itens"]}
    assert "semelhança com o grupo 0,83" in por_id[diverge] and "ATENÇÃO" in por_id[diverge]
    assert "ATENÇÃO" not in por_id[confere] + por_id[sem] + por_id[posto]
    assert "confere" not in por_id[confere]
    assert "posto no grupo pelo analista" in por_id[posto] and "semelhança com" not in por_id[posto]
    assert fb.listar_vozes(ctx, caso.slug)["vozes"][0]["divergem_do_remetente"] == 1


def test_linha_de_rostos_video_varios_e_limite(bio):
    m, ctx, caso = bio
    video, cheio = m.item("video"), m.item("imagem")
    g1, g2 = m.grupo(), m.grupo()
    m.rosto(g1, video, tipo="video", tempo=12)
    m.rosto(g2, video, fixo=1)
    for _ in range(12):
        m.rosto(m.grupo(), cheio)
    um = next(i for i in f.buscar_itens(ctx, caso.slug, rosto=g1)["itens"])
    assert um["rostos"][0] | {"anexo_id": 0} == {
        "rosto": g1, "semelhanca": 0.71, "anexo_id": 0, "instante": "00:12", "de": "00:10", "ate": "00:18",
    }  # fmt: skip
    assert um["rostos"][1]["semelhanca"] is None and um["rostos"][1]["posto_pelo_analista"] is True
    md = f.ler_item(ctx, caso.slug, video, contexto=0)["markdown"]
    assert (
        f"  Rostos: Rosto {g1} (sem pessoa confirmada; semelhança 0,71; vídeo em 00:12, de 00:10 a 00:18); "
        f"Rosto {g2} (sem pessoa confirmada; posto no grupo pelo analista)"
    ) in md
    todos = f.buscar_itens(ctx, caso.slug, "sintetico", limite=50)["itens"]
    muitos = next(i for i in todos if i["id"] == cheio)
    assert len(muitos["rostos"]) == 10 and muitos["rostos_omitidos"] == 2
    compacto = f.buscar_itens(ctx, caso.slug, "sintetico", limite=50, compacto=True)["itens"]
    linha = next(i for i in compacto if i["id"] == cheio)["rostos"]
    assert isinstance(linha, str) and linha.endswith("; e mais 2")
    conversa = f.ler_conversa(ctx, caso.slug, m.base["conversa_id"])
    assert "  Rostos: " in conversa["markdown"] and "perícia" in conversa["aviso_rosto"]


def test_foto_de_perfil_nao_vira_item_nem_leva_telefone(bio):
    m, ctx, caso = bio
    gid = m.grupo()
    m.rosto(gid, foto="5527900000002@s.whatsapp.net")
    g = fb.listar_rostos(ctx, caso.slug, rosto=gid)["rostos"][0]
    assert g["itens"] == 0 and g["n_fotos_perfil"] == 1 and "uso" not in g and g["primeiro"] is None
    assert set(g["fotos_perfil"][0]) == {"foto_id", "sha256"}
    assert "5527900000002" not in json.dumps(g) and "90000" not in json.dumps(g["fotos_perfil"][0]["foto_id"])
    assert f.buscar_itens(ctx, caso.slug, rosto=gid)["total"] == 0


def _chaves(x) -> set[str]:
    if isinstance(x, dict):
        return set(x) | {k for v in x.values() for k in _chaves(v)}
    return {k for v in x for k in _chaves(v)} if isinstance(x, list) else set()


def test_nunca_sai_biometria_nem_caminho(bio):
    m, ctx, caso = bio
    s = _sentinelas(m)
    m.rosto(s["rosto"], foto="5527900000003@s.whatsapp.net")
    for kw in ({}, {"incluir_sugestoes": True}):
        texto = _tudo(ctx, caso, s["itens"], s["conversa"], **kw)
        proibidas = {"centro", "vetor", "pontos", "recorte", "quadro", "arquivo_local", "caixa"}
        assert not proibidas & _chaves(json.loads(texto))
        assert "midia/rostos" not in texto and "/sintetico/" not in texto


def test_paginacao_por_tamanho_e_saida_estavel(bio):
    m, ctx, caso = bio
    for _ in range(25):
        m.voz([m.item()])
    inteira = fb.listar_vozes(ctx, caso.slug, limite=100)
    assert inteira["total"] == 25 and inteira["proximo_offset"] is None and not inteira["truncado"]
    assert inteira == fb.listar_vozes(ctx, caso.slug, limite=100)
    ctx.cfg.mcp.max_caracteres = 2000
    vistos, offset = [], 0
    while offset is not None:
        r = fb.listar_vozes(ctx, caso.slug, limite=100, offset=offset)
        assert r["vozes"] and r["truncado"] == (r["proximo_offset"] is not None)
        vistos += [v["voz"] for v in r["vozes"]]
        offset = r["proximo_offset"]
    assert vistos == [v["voz"] for v in inteira["vozes"]]


def test_caso_sem_agrupamento_avisa(bio):
    _m, ctx, caso = bio
    assert "não agrupadas" in fb.listar_vozes(ctx, caso.slug)["status"]
    assert "não agrupados" in fb.listar_rostos(ctx, caso.slug)["status"]


def test_autorizacao_auditoria_protocolo_e_pacote_para_ia(bio, mcp_ok):  # noqa: F811
    from kinsight.api.app import create_app
    from kinsight.export.markdown.pacote import _blocos
    from kinsight.export.markdown.selecao import ParamsMarkdown
    from kinsight.mcp.barreira import Recusa
    from kinsight.pipeline.conteudo import Remetentes

    m, ctx, caso = bio
    img = m.item("imagem")
    gid = m.grupo()
    m.rosto(gid, img)
    fb.listar_rostos(ctx, caso.slug)
    detalhes = json.loads(_auditoria(caso, "mcp_listar_rostos")[-1]["detalhes"])
    assert detalhes["parametros"]["grupos"] == [gid] and detalhes["n_itens"] == 0
    cid = m.base["conversa_id"]
    blocos, _, _ = _blocos(
        m.c, ParamsMarkdown(conversas=[cid]), "America/Sao_Paulo", {"id": cid, "categoria": "conversa"}, Remetentes(m.c)
    )
    assert any(b.id == img for b in blocos) and not any("Rostos:" in b.texto for b in blocos)
    from fastapi.testclient import TestClient

    with TestClient(create_app()) as c:
        nomes = {t["name"] for t in _rpc(c, mcp_ok[3], "tools/list").json()["result"]["tools"]}
    assert {"listar_vozes", "listar_rostos"} <= nomes
    _autorizar(caso, None)
    for ferramenta in (fb.listar_vozes, fb.listar_rostos):
        with pytest.raises(Recusa):
            ferramenta(ctx, caso.slug)
    assert len(_auditoria(caso, "mcp_recusado")) == 2
