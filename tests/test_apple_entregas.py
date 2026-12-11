"""Etapa 7 da Apple: leitor e pacote do leitor com HEIC, pacote do caso, Integridade (zips presentes e conferidos)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.casos import ler_config
from kinsight.export import leitor as lt
from kinsight.ingest import sha256_arquivo
from tests.apple_sintetico import gerar_fotos, gerar_retorno
from tests.test_portatil import visualizador  # noqa: F401 — fixture

pytest.importorskip("pillow_heif")


def _rodar(cfg, inst, caso, conn, nome="importar_apple", **params):
    t = tarefas.criar(inst, caso, conn, nome, params, usuario="teste", origem="cli")
    return tarefas.executar(cfg, t["id"])


@pytest.fixture
def apple(cfg, inst, caso, conn, tmp_path):
    pasta = gerar_retorno(tmp_path / "r")
    bytes_ = gerar_fotos(pasta)
    t = _rodar(cfg, inst, caso, conn, pasta=str(pasta))
    assert t["estado"] == "concluida", t
    return pasta, bytes_


def _anexo_heic(conn) -> int:
    return conn.execute(
        "SELECT x.id FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE a.app = 'fotos_icloud' "
        "AND a.nome = 'IMG_0001.HEIC'"
    ).fetchone()[0]


def test_leitor_marca_o_heic_pelo_conteudo(apple, conn):
    cid = conn.execute("SELECT conversa_id FROM audios WHERE app = 'fotos_icloud' LIMIT 1").fetchone()[0]
    c = lt.conversa(conn, cid)
    fmts = {a["nome"]: a["fmt"] for i in c["itens"] for a in i.get("anexos", [])}
    assert fmts["IMG_0001.HEIC"] == "heic" and fmts["foto.jpg"] == "jpeg"
    assert fmts["IMG_0001.MOV"] == "mp4"  # o vídeo tem a mesma caixa ftyp, com outra marca


def test_pacote_leva_o_original_e_a_copia_jpeg(apple, conn, visualizador, tmp_path):  # noqa: F811
    """Fotos do iCloud são acervo: não vão no leitor exportado, e sim no Caso portátil (módulos Conversas e Análise)."""
    from kinsight.api.respostas import conferir
    from kinsight.api.respostas.operacoes.entregas import ResultadoPortatil
    from kinsight.export import portatil as pt
    from tests.test_google_leitor import _dado

    _, b = apple
    cid = conn.execute("SELECT conversa_id FROM audios WHERE app = 'fotos_icloud' LIMIT 1").fetchone()[0]
    with pytest.raises(ValueError, match="Nenhuma conversa"):
        lt.gerar(conn, ler_config(conn), tmp_path / "leitor", usuario="ana", conversas=[cid])
    r = pt.gerar(
        conn, ler_config(conn), tmp_path / "saida", usuario="ana", conversas=[cid], modulos=["conversas", "explorador"]
    )
    conferir(ResultadoPortatil, r)  # o contrato do resultado da operação (extra = forbid) conhece os campos novos
    pasta = Path(r["pasta"])
    conv = _dado(pasta, f"dados/conversas/{cid}.js", str(cid))
    itens_ = [i for n in range(conv["blocos"]) for i in _dado(pasta, f"dados/conversas/{cid}-{n}.js", f"{cid}-{n}")]
    anexos = [a for i in itens_ for a in i.get("anexos", [])]
    (h,) = [a for a in anexos if a["nome"] == "IMG_0001.HEIC"]
    assert h["fmt"] == "heic" and h["arquivo"].endswith(".heic") and h["exibicao"].endswith(".navegador.jpg")
    assert (pasta / h["arquivo"]).read_bytes() == b["heic"]  # o original, intacto
    assert (pasta / h["exibicao"]).read_bytes()[:2] == b"\xff\xd8"
    man = json.loads((pasta / "manifesto.json").read_text())
    assert man["conteudo"]["fotos_heic_com_copia_jpeg"] == 1
    assert man["copias"][f"imagem:{h['id']}"]["sha256_copia"] == sha256_arquivo(pasta / h["exibicao"])
    assert r["copias_divergentes"] == 0
    for linha in (pasta / "SHA256SUMS").read_text().splitlines():
        sha, nome = linha.split("  ", 1)
        assert sha256_arquivo(pasta / nome) == sha


# ─── Pacote do caso com retorno da Apple ─────────────────────────────────────


def _empacotar(cfg, inst, caso, conn, tmp_path):
    (tmp_path / "p").mkdir(exist_ok=True)
    t = _rodar(cfg, inst, caso, conn, "empacotar_caso", motivo="levar ao cartório", destino=str(tmp_path / "p"))
    assert t["estado"] == "concluida", t["erro"]
    return t["resultado"]


def _importar(cfg, inst, arquivo, tmp_path, **extra):
    from kinsight.casos import abrir_caso, criar_caso_para_pacote, obter_caso

    (tmp_path / "destino").mkdir(exist_ok=True)
    novo = criar_caso_para_pacote(cfg, inst, arquivo, pasta_mae=tmp_path / "destino", usuario="admin")
    c = abrir_caso(novo)
    try:
        t = _rodar(cfg, inst, novo, c, "importar_pacote_caso", arquivo=arquivo, motivo="recebido", **extra)
    finally:
        c.close()
    return obter_caso(inst, novo.slug), t


def test_pacote_registra_os_zips_e_nao_os_leva(apple, cfg, inst, caso, conn, tmp_path):
    import zipfile

    from kinsight.export import pacote_caso as pc

    pv = pc.previa(conn, caso.pasta)
    z = pc.zips_do_caso(conn)
    assert pv["zips"] == len(z) > 0 and pv["zips_bytes"] == sum(x["tamanho"] for x in z)
    r = _empacotar(cfg, inst, caso, conn, tmp_path)
    assert r["zips"] == len(z)
    with zipfile.ZipFile(r["arquivo"]) as zf:
        assert not [n for n in zf.namelist() if n.endswith(".zip")]  # 122 GB não se duplicam
    meta = pc.ler_pacote(r["arquivo"])
    assert {m["zip_nome"]: (m["tamanho"], m["sha256"]) for m in meta["zips"]} == {
        x["zip_nome"]: (x["tamanho"], x["sha256"]) for x in z
    }


def test_importar_em_outro_computador_acha_os_zips_por_nome_e_tamanho(apple, cfg, inst, caso, conn, tmp_path):
    from kinsight.anexos_io import abrir_anexo
    from kinsight.casos import abrir_caso

    pasta, b = apple
    r = _empacotar(cfg, inst, caso, conn, tmp_path)
    n_zips = r["zips"]
    # "Outro computador": os zips estão noutro lugar (com subpasta) e há um homônimo de tamanho diferente.
    novo_lugar = tmp_path / "hd-novo" / "retorno"
    novo_lugar.parent.mkdir()
    pasta.rename(novo_lugar)
    (tmp_path / "lixo").mkdir()
    (tmp_path / "lixo" / next(p.name for p in novo_lugar.glob("*CLOUDPHOTO*300.zip"))).write_bytes(b"outro arquivo")

    # Sem informar a pasta: o caso abre, mas diz quais zips faltam.
    novo, t = _importar(cfg, inst, r["arquivo"], tmp_path)
    assert t["estado"] == "concluida", t["erro"]
    assert t["resultado"]["zips"] == n_zips and t["resultado"]["zips_localizados"] == 0
    assert t["resultado"]["zips_faltando"]

    # Informando a pasta: achados por nome + tamanho (o homônimo de outro tamanho não serve).
    novo, t = _importar(cfg, inst, r["arquivo"], tmp_path, pasta_zips=str(tmp_path / "hd-novo"))
    res = t["resultado"]
    assert t["estado"] == "concluida", t["erro"]
    assert (res["zips"], res["zips_localizados"], res["zips_nao_localizados"]) == (n_zips, n_zips, 0)
    c = abrir_caso(novo)
    try:
        for (cam,) in c.execute("SELECT zip_caminho FROM fonte_arquivos"):
            assert cam.startswith(str(novo_lugar)) and Path(cam).is_file()
        assert c.execute("SELECT caminho FROM fontes WHERE tipo = 'apple_telematico'").fetchone()[0] == str(novo_lugar)
        xid = _anexo_heic(c)
        with abrir_anexo(c, xid) as f:
            assert f.read() == b["heic"]  # os bytes da foto saem do zip no lugar novo
    finally:
        c.close()


# ─── Integridade e custódia ──────────────────────────────────────────────────


def test_itens_da_apple_contam_como_conferidos(apple, conn):
    from kinsight.stats import painel as pn

    assert conn.execute("SELECT count(*) FROM anexos WHERE hash_ok IS NULL AND sha256 IS NOT NULL").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM audios WHERE sha256 IS NOT NULL AND hash_ok IS NOT 1").fetchone()[0] == 0
    h = pn.custodia(conn, [], admin=False)["hashes"]
    assert h["anexos"]["conferem"] > 0 and h["anexos"]["divergem"] == 0 and h["anexos"]["sem_hash"] == 0


def test_integridade_confere_os_zips(apple, conn):
    from kinsight.api.respostas.painel import PainelCustodia
    from kinsight.stats import painel as pn

    pasta, _ = apple
    d = pn.custodia(conn, [], admin=False)
    PainelCustodia.model_validate(d)  # contrato estrito (extra = forbid)
    (z,) = d["zips"]
    assert z["total"] == z["presentes"] > 0 and not z["problemas"] and z["conferido_em"]  # SHA-256 da importação
    mudar, sumir = sorted(pasta.glob("*.zip"))[:2]
    with open(mudar, "ab") as f:
        f.write(b"x")  # o zip mudou de tamanho depois da importação
    sumir.rename(sumir.with_suffix(".sumiu"))
    (z,) = pn.custodia(conn, [], admin=False)["zips"]
    assert (z["ausentes"], z["tamanho_alterado"], z["presentes"]) == (1, 1, z["total"] - 2)
    assert f"{sumir.name} (ausente)" in z["problemas"] and f"{mudar.name} (tamanho diferente)" in z["problemas"]


def test_zips_da_apple_no_relatorio(apple, cfg, inst, caso, conn):
    from kinsight.casos import ler_config
    from kinsight.export.relatorio import coleta

    conn.execute("INSERT INTO marcadores(nome, cor) VALUES ('m', '#ff0000')")
    conn.execute("INSERT INTO audio_tags(audio_id, tag) SELECT min(id), 'm' FROM audios")
    conn.commit()
    d = coleta.coletar(conn, ler_config(conn, caso.nome), caso=caso.nome, marcadores=["m"])
    (f,) = d.arquivos_entregues
    assert f["tipo"] == "apple_telematico" and f["externos"] and not f["internos"]
    assert "+icloud" not in next(iter(d.audios.values()))["conta_nome"]
    assert d.zips[0]["tipo"] == "Apple" and d.zips[0]["presentes"] == d.zips[0]["total"]
