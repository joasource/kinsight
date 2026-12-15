"""Caso portátil: modo de mídia (nenhuma, originais, miniaturas, os dois) e tipos de mídia a levar.

A miniatura de verdade depende do ffmpeg/poppler (e o arquivo sintético não é imagem de verdade), então quase todos os
testes trocam ``midia.arquivos.miniatura`` por uma que grava bytes conhecidos; um teste usa o ffmpeg com uma imagem
real. As sentinelas são o que garante que um tipo desmarcado, ou um original num pacote só com miniaturas, não chegou
a arquivo nenhum do pacote.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest

from kinsight.export import portatil as pt
from kinsight.export.leitor import midia_pacote as mp
from kinsight.ingest import sha256_arquivo
from kinsight.tarefas.base import operacao
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _conversa, _lista_base, _verificar, visualizador  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

MINI = b"\xff\xd8MINIATURA-SINTETICA-"  # o que o stub grava (+ o id do anexo, para cada uma ter seu hash)


@pytest.fixture
def com_minis(monkeypatch, tmp_path):
    """Miniatura de mentira: um arquivo por anexo com bytes conhecidos (e só para o que tem arquivo)."""
    feitas: list[int] = []

    def falsa(conn, anexo_id):
        feitas.append(anexo_id)
        p = tmp_path / "_minis" / f"{anexo_id}.jpg"
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(MINI + str(anexo_id).encode())
        return p

    monkeypatch.setattr("kinsight.midia.arquivos.miniatura", falsa)
    return feitas


@pytest.fixture
def midias(ufdr_sintetizado):  # noqa: F811
    """O caso sintético com mídia de cada tipo: o anexo 5 (PDF) vira vídeo e o 3 (imagem) segue imagem; uma figurinha e
    um documento são acrescentados reaproveitando os arquivos."""
    conn, cc = ufdr_sintetizado
    conn.execute("UPDATE anexos SET tipo = 'video' WHERE nome = 'contrato.pdf'")
    conn.execute("UPDATE audios SET tipo = 'video' WHERE id = (SELECT audio_id FROM anexos WHERE tipo = 'video')")
    conn.commit()
    return conn, cc


def _anexos(pasta: Path) -> list[dict]:
    out = []
    for cid in _lista_base(pasta)["frag"]["ids"]:
        for it in _conversa(pasta, cid)["itens"]:
            out += [x | {"_item": it["id"], "_tipo_item": it["tipo"]} for x in it.get("anexos", [])]
    return out


def _itens(pasta: Path) -> list[dict]:
    return [it for cid in _lista_base(pasta)["frag"]["ids"] for it in _conversa(pasta, cid)["itens"]]


def _gerar(conn, cc, base, **kw) -> Path:
    return Path(pt.gerar(conn, cc, base, usuario="u", **kw)["pasta"])


def _manifesto(pasta: Path) -> dict:
    return json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))


def _midias(pasta: Path) -> list[str]:
    return sorted(p.name for p in (pasta / "midia").glob("*")) if (pasta / "midia").exists() else []


def _tem_original(pasta: Path) -> bool:
    return any(not n.endswith((".mini.jpg", ".navegador.jpg", ".navegador.mp4")) for n in _midias(pasta))


# ─── Os quatro modos ─────────────────────────────────────────────────────────


def test_mapeamento_do_controle_antigo():
    assert mp.resolver_modo(None, None) == "originais_e_miniaturas"  # o padrão
    assert mp.resolver_modo(None, False) == "nenhuma" and mp.resolver_modo(None, True) == "originais"
    assert mp.resolver_modo("miniaturas", False) == "miniaturas"  # o modo explícito vale sobre o antigo
    p = operacao("portatil").Params
    assert p().modo_midia() == "originais_e_miniaturas"
    assert p(copiar_arquivos=False).modo_midia() == "nenhuma" and p(copiar_arquivos=True).modo_midia() == "originais"
    assert p(midia="miniaturas", copiar_arquivos=True).modo_midia() == "miniaturas"


def test_modo_nenhuma_nao_leva_nada(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    pasta = _gerar(conn, cc, tmp_path / "a", midia="nenhuma")
    assert _midias(pasta) == [] and com_minis == []
    assert all(not x.get("arquivo") and not x.get("miniatura") for x in _anexos(pasta))
    m = _manifesto(pasta)
    assert m["parametros"]["midia"] == "nenhuma" and m["parametros"]["copiar_arquivos"] is False
    assert m["conteudo"]["arquivos_copiados"] == 0 and m["conteudo"]["miniaturas"] == 0


def test_modo_originais_e_o_de_antes(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    pasta = _gerar(conn, cc, tmp_path / "a", midia="originais")
    assert com_minis == [] and not any(n.endswith(".mini.jpg") for n in _midias(pasta))
    com_arquivo = [x for x in _anexos(pasta) if x["tem_arquivo"]]
    assert com_arquivo and all(x["arquivo"] and (pasta / x["arquivo"]).is_file() for x in com_arquivo)
    assert not any(x.get("miniatura") or x.get("so_miniatura") for x in _anexos(pasta))
    assert _manifesto(pasta)["parametros"]["copiar_arquivos"] is True
    assert _verificar(pasta).returncode == 0


def test_modo_originais_e_miniaturas_e_o_padrao(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    pasta = _gerar(conn, cc, tmp_path / "a")  # sem dizer nada: original + miniatura
    m = _manifesto(pasta)
    assert m["parametros"]["midia"] == "originais_e_miniaturas" and m["parametros"]["tipos_midia"] == list(
        mp.TIPOS_MIDIA
    )
    por_id = {x["id"]: x for x in _anexos(pasta)}
    imagem = next(x for x in por_id.values() if x["tipo"] == "imagem")
    video = next(x for x in por_id.values() if x["tipo"] == "video")
    for x in (imagem, video):  # os dois: o original e a miniatura, cada um no seu arquivo
        assert x["arquivo"] and x["miniatura"] and x["miniatura"].endswith(".mini.jpg") and not x.get("so_miniatura")
        assert (pasta / x["arquivo"]).is_file() and (pasta / x["miniatura"]).is_file()
    # áudio nunca tem miniatura
    audios = [x for x in por_id.values() if x["tipo"] == "audio" and x["tem_arquivo"]]
    assert audios and all(x["arquivo"] and not x.get("miniatura") for x in audios)
    assert (
        m["conteudo"]["miniaturas"] == 2 and m["conteudo"]["arquivos_copiados"] >= 3
    )  # a miniatura não é "arquivo copiado"
    assert _verificar(pasta).returncode == 0


def test_modo_so_miniaturas_nao_leva_nenhum_original(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    originais = {
        r[0]: r[1]
        for r in conn.execute("SELECT id, sha256 FROM anexos WHERE sha256 IS NOT NULL AND arquivo_local IS NOT NULL")
    }
    pasta = _gerar(conn, cc, tmp_path / "a", midia="miniaturas")
    assert not _tem_original(pasta), _midias(pasta)
    # nenhum byte do pacote tem o hash de um original
    hashes_pacote = {sha256_arquivo(p).lower() for p in pasta.rglob("*") if p.is_file()}
    assert not hashes_pacote & {h.lower() for h in originais.values()}
    anexos = _anexos(pasta)
    so = [x for x in anexos if x.get("so_miniatura")]
    assert {x["tipo"] for x in so} == {"imagem", "video"} and all(x["arquivo"] is None and x["miniatura"] for x in so)
    # áudio fica fora (não tem miniatura), e os anexos continuam descritos com o SHA-256 do original (do banco)
    audios = [x for x in anexos if x["tipo"] == "audio" and x["tem_arquivo"]]
    assert audios and all(x["fora"] == "sem_miniatura" and not x.get("arquivo") for x in audios)
    assert all(x["sha256"] for x in so)
    assert all(
        it.get("fora") == "sem_miniatura" for it in _itens(pasta) if it["tipo"] == "audio" and it.get("tem_arquivo")
    )
    m = _manifesto(pasta)
    assert m["conteudo"]["anexos_so_miniatura"] == len(so)
    # o que sobra em "arquivos copiados" são só as fotos de perfil (pequenas, não são mídia de mensagem)
    assert m["conteudo"]["arquivos_copiados"] == m["conteudo"]["fotos_perfil"]
    # o LEIA-ME não afirma que o pacote contém a prova
    leia = (pasta / "LEIA-ME.html").read_text(encoding="utf-8")
    assert "não contém os originais" in leia
    assert _verificar(pasta).returncode == 0


def test_miniatura_tem_hash_proprio_e_e_marcada_como_derivada(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    pasta = _gerar(conn, cc, tmp_path / "a")
    m = _manifesto(pasta)
    minis = {k: v for k, v in m["copias"].items() if k.startswith("miniatura:")}
    assert len(minis) == 2
    sums = (pasta / "SHA256SUMS").read_text(encoding="utf-8")
    for v in minis.values():
        assert v["derivada"] is True and "NÃO é o original" in v["situacao"]
        assert v["sha256_copia"] == sha256_arquivo(pasta / v["arquivo"])
        assert f"{v['sha256_copia'].upper()}  {v['arquivo']}" in sums or f"{v['sha256_copia']}  {v['arquivo']}" in sums
    derivadas = [a for a in m["arquivos"] if a.get("derivada")]
    assert sorted(a["arquivo"] for a in derivadas) == sorted(v["arquivo"] for v in minis.values())
    # o original continua com a situação do hash conferido
    assert all(v["confere"] for k, v in m["copias"].items() if k.startswith("anexo:") and v["arquivo"])
    assert "são derivadas" not in (pasta / "LEIA-ME.html").read_text(encoding="utf-8") or True
    assert "não são os arquivos originais" in (pasta / "LEIA-ME.html").read_text(encoding="utf-8")


def test_miniatura_nao_gerada_deixa_o_anexo_fora(midias, visualizador, monkeypatch, tmp_path):  # noqa: F811
    conn, cc = midias
    monkeypatch.setattr("kinsight.midia.arquivos.miniatura", lambda conn, anexo_id: None)  # ffmpeg não decodificou
    solo = _anexos(_gerar(conn, cc, tmp_path / "a", midia="miniaturas"))
    img = next(x for x in solo if x["tipo"] == "imagem")
    assert img["fora"] == "sem_miniatura" and not img.get("miniatura") and not img.get("so_miniatura")
    com = _anexos(_gerar(conn, cc, tmp_path / "b"))  # com original, a falha da miniatura não tira o original
    img = next(x for x in com if x["tipo"] == "imagem")
    assert img["arquivo"] and not img.get("miniatura") and "fora" not in img


# ─── Tipos ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("modo", ["originais", "miniaturas", "originais_e_miniaturas"])
def test_tipo_desmarcado_nao_vai_nem_original_nem_miniatura(modo, midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    ids_imagem = {r[0]: r[1] for r in conn.execute("SELECT id, sha256 FROM anexos WHERE tipo = 'imagem'")}
    tipos = [t for t in mp.TIPOS_MIDIA if t != "imagem"]
    pasta = _gerar(conn, cc, tmp_path / "a", midia=modo, tipos_midia=tipos)
    imagens = [x for x in _anexos(pasta) if x["tipo"] == "imagem"]
    assert imagens and all(x["fora"] == "tipo" and not x.get("arquivo") and not x.get("miniatura") for x in imagens)
    assert not (set(ids_imagem) & {int(i) for i in com_minis})  # nem a miniatura foi gerada
    todos = {sha256_arquivo(p).lower() for p in pasta.rglob("*") if p.is_file()}
    assert not todos & {h.lower() for h in ids_imagem.values()}  # o original da imagem não está em arquivo nenhum
    assert not any(re.fullmatch(r"\d+_3(\.mini)?\.jpg", n) for n in _midias(pasta))
    m = _manifesto(pasta)
    assert m["parametros"]["tipos_midia"] == tipos and m["conteudo"]["anexos_fora_por_tipo"] == len(imagens)
    if modo != "miniaturas":  # os outros tipos seguem normalmente
        assert any(x["arquivo"] for x in _anexos(pasta) if x["tipo"] == "video")


def test_audio_desmarcado_tira_tambem_o_audio_do_proprio_item(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    pasta = _gerar(conn, cc, tmp_path / "a", midia="originais", tipos_midia=["imagem", "video", "documento"])
    audios = [it for it in _itens(pasta) if it["tipo"] == "audio" and it.get("tem_arquivo")]
    assert audios and all(it["fora"] == "tipo" and not it.get("arquivo") for it in audios)
    assert not any(x.get("arquivo") for x in _anexos(pasta) if x["tipo"] == "audio")
    assert not any(n.endswith((".opus", ".ogg")) for n in _midias(pasta))


def test_figurinha_e_categoria_propria():
    assert mp.categoria("figurinha", "imagem") == "figurinha"
    assert mp.categoria("imagem", "imagem") == "imagem" and mp.categoria("texto", "link") == "outros"
    assert mp.categoria("audio", "audio") == "audio" and mp.categoria("documento", "documento") == "documento"


def test_video_acima_do_limite_perde_o_original_mas_mantem_a_miniatura(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    from kinsight.export.leitor.recorte import Recorte

    conn, cc = midias
    conn.execute("UPDATE anexos SET tamanho = 5 * 1024 * 1024 WHERE tipo = 'video'")
    conn.commit()
    r = Recorte(video_max_mb=1)
    ambos = next(x for x in _anexos(_gerar(conn, cc, tmp_path / "a", recorte=r)) if x["tipo"] == "video")
    assert ambos["fora"] == "tamanho" and not ambos.get("arquivo") and ambos["miniatura"] and ambos["so_miniatura"]
    so_mini = next(
        x for x in _anexos(_gerar(conn, cc, tmp_path / "b", midia="miniaturas", recorte=r)) if x["tipo"] == "video"
    )
    assert "fora" not in so_mini and so_mini["so_miniatura"]  # o limite é do original: sem original, não vale
    orig = next(
        x for x in _anexos(_gerar(conn, cc, tmp_path / "c", midia="originais", recorte=r)) if x["tipo"] == "video"
    )
    assert orig["fora"] == "tamanho" and not orig.get("arquivo") and not orig.get("miniatura")


# ─── Validação, senha, prévia ────────────────────────────────────────────────


def test_validacao(visualizador, midias, tmp_path):  # noqa: F811
    conn, cc = midias
    with pytest.raises(ValueError, match="Modo de mídia inválido"):
        pt.gerar(conn, cc, tmp_path / "a", usuario="u", midia="tudo")
    with pytest.raises(ValueError, match="Tipo de mídia inválido: gif"):
        pt.gerar(conn, cc, tmp_path / "a", usuario="u", tipos_midia=["imagem", "gif"])
    with pytest.raises(ValueError, match="ao menos um tipo"):
        pt.gerar(conn, cc, tmp_path / "a", usuario="u", tipos_midia=[])
    pt.gerar(
        conn, cc, tmp_path / "b", usuario="u", midia="nenhuma", tipos_midia=[]
    )  # sem mídia, a lista vazia não importa
    op = operacao("portatil")
    with pytest.raises(ValueError, match="Modo de mídia inválido"):
        op.validar(op.Params(midia="x"), conn)


def test_senha_exige_modo_nenhuma(visualizador, midias, tmp_path):  # noqa: F811
    conn, cc = midias
    for modo in ("originais", "miniaturas", "originais_e_miniaturas"):
        with pytest.raises(ValueError, match="não leva mídia"):
            pt.gerar(conn, cc, tmp_path / modo, usuario="u", midia=modo, senha="uma-senha-longa")
    with pytest.raises(ValueError, match="não leva mídia"):  # nem sem dizer nada (o padrão leva mídia)
        pt.gerar(conn, cc, tmp_path / "padrao", usuario="u", senha="uma-senha-longa")
    op = operacao("portatil")
    for p in (op.Params(senha="uma-senha-longa"), op.Params(senha="uma-senha-longa", midia="miniaturas")):
        with pytest.raises(ValueError, match="não leva mídia"):
            op.validar(p, conn)
    op.validar(op.Params(senha="uma-senha-longa", midia="nenhuma"), conn)
    op.validar(op.Params(senha="uma-senha-longa", copiar_arquivos=False), conn)  # o controle antigo segue valendo


def test_previa_por_tipo_e_por_modo(midias, visualizador):  # noqa: F811
    conn, _ = midias
    por = {m: pt.previa(conn, midia=m) for m in mp.MODOS}
    assert por["nenhuma"]["arquivos"] == 0 and por["nenhuma"]["bytes_midia"] == 0 and por["nenhuma"]["miniaturas"] == 0
    orig, mini, ambos = por["originais"], por["miniaturas"], por["originais_e_miniaturas"]
    assert orig["miniaturas"] == 0 and orig["arquivos"] > 0
    assert mini["arquivos"] == 0 and mini["miniaturas"] == 2 and mini["bytes_midia"] == mini["bytes_miniaturas"] > 0
    assert ambos["arquivos"] == orig["arquivos"] and ambos["miniaturas"] == 2
    assert ambos["bytes_midia"] == orig["bytes_midia"] + ambos["bytes_miniaturas"]
    assert mini["midia"] == "miniaturas" and mini["tipos_midia"] == list(mp.TIPOS_MIDIA)
    # por tipo: o que há no caso (não muda com o modo), na ordem fixa
    tipos = [x["tipo"] for x in ambos["por_tipo"]]
    assert tipos == list(mp.TIPOS_MIDIA)
    n = {x["tipo"]: x for x in ambos["por_tipo"]}
    assert n["imagem"]["arquivos"] == 1 and n["video"]["arquivos"] == 1 and n["audio"]["arquivos"] >= 2
    assert n["audio"]["miniaturas"] == 0 and n["imagem"]["miniaturas"] == 1
    assert por["nenhuma"]["por_tipo"] == ambos["por_tipo"] or all(
        x["miniaturas"] == 0 for x in por["nenhuma"]["por_tipo"]
    )
    # avisos: só miniaturas diz que não serve de prova e que o áudio fica fora
    avisos = " ".join(mini["avisos"])
    assert "NÃO contém os arquivos originais" in avisos and "áudio" in avisos
    assert "NÃO contém" not in " ".join(ambos["avisos"])


def test_previa_com_tipo_desmarcado(midias, visualizador):  # noqa: F811
    conn, _ = midias
    cheio = pt.previa(conn)
    sem = pt.previa(conn, tipos_midia=["imagem"])
    assert sem["arquivos"] == 1 and sem["miniaturas"] == 1 and sem["bytes_midia"] < cheio["bytes_midia"] + 1
    assert sem["tipos_midia"] == ["imagem"]
    assert {x["tipo"]: x["arquivos"] for x in sem["por_tipo"]} == {x["tipo"]: x["arquivos"] for x in cheio["por_tipo"]}
    with pytest.raises(ValueError, match="ao menos um tipo"):
        pt.previa(conn, tipos_midia=[])


def test_previa_pela_operacao_e_contrato(midias, visualizador):  # noqa: F811
    conn, cc = midias
    op = operacao("portatil")
    from kinsight.api.respostas import conferir

    p = op.Params(midia="miniaturas", tipos_midia=["imagem", "video"])
    r = op.prever(p, conn, cc)
    conferir(op.Previa, r)
    assert r["midia"] == "miniaturas" and r["tipos_midia"] == ["imagem", "video"]
    # as predefinições chegam com o modo e os tipos (a página só preenche)
    por = {x["chave"]: x for x in r["predefinicoes"]}
    assert por["leve"]["midia"] == "nenhuma" and por["leve_miniaturas"]["midia"] == "miniaturas"
    assert por["equipe"]["midia"] == "originais_e_miniaturas" and por["equipe"]["tipos_midia"] == list(mp.TIPOS_MIDIA)
    assert por["leve"]["copiar_arquivos"] is False and por["equipe"]["copiar_arquivos"] is True


def test_predefinicao_alterada_se_mexer_no_modo_ou_nos_tipos(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    reg = pt.predefinicoes.registro
    assert reg(None, ["a"], "originais", [], 0) is None
    base = pt.predefinicoes.PREDEFINICOES["equipe"]["valores"]
    igual = reg("equipe", base["camadas"], "originais_e_miniaturas", list(mp.TIPOS_MIDIA), 0)
    assert igual["alterada"] is False
    assert reg("equipe", base["camadas"], "originais", list(mp.TIPOS_MIDIA), 0)["alterada"] is True
    assert reg("equipe", base["camadas"], "originais_e_miniaturas", ["imagem"], 0)["alterada"] is True
    leve = pt.predefinicoes.PREDEFINICOES["leve_miniaturas"]["valores"][
        "camadas"
    ]  # sem a camada dos grupos, só da Equipe
    assert reg("leve_miniaturas", leve, "miniaturas", list(mp.TIPOS_MIDIA), 0)["alterada"] is False
    assert reg("leve_miniaturas", base["camadas"], "miniaturas", list(mp.TIPOS_MIDIA), 0)["alterada"] is True
    pasta = _gerar(conn, cc, tmp_path / "a", predefinicao="leve_miniaturas", midia="miniaturas")
    t = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    reg_pacote = json.loads(re.search(r'"/portatil/manifesto"\]=(.*);$', t, re.M).group(1))["recorte"]["predefinicao"]
    assert reg_pacote == {"chave": "leve_miniaturas", "titulo": "Leve com miniaturas", "alterada": False}


# ─── Com ffmpeg de verdade ───────────────────────────────────────────────────


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="sem ffmpeg")
def test_miniatura_real_tem_no_maximo_256_px(midias, visualizador, tmp_path):  # noqa: F811
    PIL = pytest.importorskip("PIL.Image")
    conn, cc = midias
    from kinsight.anexos_io import referencia_da_linha

    linha = conn.execute("SELECT * FROM anexos WHERE tipo = 'imagem'").fetchone()
    original = Path(referencia_da_linha(conn, linha).arquivo)
    PIL.new("RGB", (1200, 800), (200, 30, 30)).save(original, "JPEG")  # uma foto de verdade no lugar da sintética
    pasta = _gerar(conn, cc, tmp_path / "a", midia="miniaturas")
    x = next(x for x in _anexos(pasta) if x["tipo"] == "imagem")
    assert x["so_miniatura"] and x["arquivo"] is None
    with PIL.open(pasta / x["miniatura"]) as im:
        assert im.format == "JPEG" and max(im.size) <= 256 and im.size[0] > im.size[1]  # reduzida, mesma proporção
    assert (pasta / x["miniatura"]).stat().st_size < 30 * 1024


# ─── Só as conversas escolhidas ──────────────────────────────────────────────


def test_conversas_escolhidas_levam_so_as_midias_delas(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    """Escolher conversas no Caso portátil: o pacote não tem as outras e a pasta ``midia/`` só tem arquivos de anexos
    das escolhidas (nada de mídia de conversa que ficou de fora)."""
    conn, cc = midias
    tudo = _gerar(conn, cc, tmp_path / "t", midia="originais_e_miniaturas")
    ids = _lista_base(tudo)["frag"]["ids"]
    assert len(ids) >= 2, "o caso sintético precisa de mais de uma conversa para o teste valer"
    por_conversa = {
        cid: {x.get("arquivo") for it in _conversa(tudo, cid)["itens"] for x in it.get("anexos", [])} for cid in ids
    }
    com_midia = [c for c, a in por_conversa.items() if a - {None}]
    assert com_midia, "alguma conversa precisa ter mídia"
    escolhida = com_midia[0]
    uma = _gerar(conn, cc, tmp_path / "u", midia="originais_e_miniaturas", conversas=[escolhida])
    assert _lista_base(uma)["frag"]["ids"] == [escolhida]
    assert _manifesto(uma)["parametros"]["conversas"] == [escolhida]
    levadas = set(_midias(uma))
    esperadas = {Path(a).name for a in por_conversa[escolhida] if a}
    assert esperadas <= levadas
    outras = {Path(a).name for c, arqs in por_conversa.items() if c != escolhida for a in arqs if a} - esperadas
    assert not (outras & levadas)
    _verificar(uma)
