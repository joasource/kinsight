"""Retorno do Google no pacote do leitor (etapa 7, PR D1): citação, blocos, Live Photo e o limite de vídeo."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight.casos import ler_config
from kinsight.export import leitor as lt
from kinsight.export import portatil as pt
from kinsight.export.leitor import itens as li
from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.recorte import CAMADAS, Recorte
from kinsight.ingest import sha256_arquivo
from kinsight.ingest.google import acessos as acessos_google
from kinsight.ingest.google import interpretar, inventario
from kinsight.query import BASE_FROM, Filtros
from kinsight.tarefas.operacoes.entregas import ParamsPortatil
from tests import google_sintetico as s
from tests.apple_sintetico import heic_sintetico
from tests.test_google_dados import importar
from tests.test_portatil import visualizador  # noqa: F401 — fixture

VIDEO_GRANDE = b"\x00\x00\x00\x14ftypqt   vivo " + b"v" * (2 << 20)


@pytest.fixture(autouse=True)
def pdf_de_texto(monkeypatch):
    monkeypatch.setattr(inventario, "ler_pdf", lambda c: interpretar(Path(c).read_text(encoding="utf-8")))


@pytest.fixture
def importado(cfg, inst, caso, conn, tmp_path, monkeypatch):
    monkeypatch.setattr(s, "HEIC_LIVE", heic_sintetico())
    monkeypatch.setattr(s, "VIDEO_LIVE", VIDEO_GRANDE)  # acima de 1 MB, para o limite de vídeo
    membros = s.internos_dados() | s.internos_gmail() | s.internos_drive() | s.internos_backup()
    s.gerar_dados(tmp_path / "g", membros | s.internos_atividade() | s.internos_fotos())
    importar(cfg, inst, caso, conn, tmp_path / "g", demais="agora", fotos="agora", backup="agora")


def _conversas(conn) -> list[int]:
    return [r[0] for r in conn.execute("SELECT DISTINCT conversa_id FROM audios WHERE conversa_id IS NOT NULL")]


def _gerar(conn, tmp_path, recorte=None) -> tuple[Path, dict, dict]:
    r = lt.gerar(conn, ler_config(conn), tmp_path / "saida", usuario="ana", conversas=_conversas(conn), recorte=recorte)
    pasta = Path(r["pasta"])
    html = (pasta / "index.html").read_text(encoding="utf-8")
    dados = json.loads(re.search(r"window\.LEITOR = (.*?);</script>", html, re.S).group(1).replace("<\\/", "</"))
    return pasta, dados, r


def _gerar_acervo(conn, tmp_path, recorte=None) -> tuple[Path, dict, dict]:
    """Os acervos (Fotos, Drive, Atividade…) não vão no leitor exportado: o que eles têm (cópias, HEIC, Live Photo,
    citação do zip) sai pelo Caso portátil, que grava a conversa inteira em ``dados/conversas`` (aqui remontada no
    formato do leitor para as mesmas conferências)."""
    r = pt.gerar(
        conn, ler_config(conn), tmp_path / "saida", usuario="ana", conversas=_conversas(conn), recorte=recorte,
        modulos=["conversas", "explorador"],
    )  # fmt: skip
    pasta = Path(r["pasta"])
    conversas = {}
    for cid in rc.conversas_de_acervo(conn, _conversas(conn)):
        c = _dado(pasta, f"dados/conversas/{cid}.js", str(cid))
        c["itens"] = [
            i for n in range(c["blocos"]) for i in _dado(pasta, f"dados/conversas/{cid}-{n}.js", f"{cid}-{n}")
        ]
        conversas[str(cid)] = c
    return pasta, {"conversas": conversas}, r


def _itens(dados) -> list[tuple[dict, dict]]:
    return [(c, i) for c in dados["conversas"].values() for i in c["itens"]]


def test_citacao_blocos_e_hashes_dos_zips(importado, conn, tmp_path):
    _, dados, _ = _gerar(conn, tmp_path)
    produtos, blocos, vinculos = set(), set(), set()
    for c, it in _itens(dados):
        g = it["google"]
        produtos.add(g["produto"])
        zips = c["zips_google"]
        assert zips[str(g["externo"])]["nome"].startswith(s.PROTOCOLO) and len(zips[str(g["externo"])]["sha256"]) == 64
        interno = zips[str(g["interno"])]
        assert interno["sha512"] == interno["sha512_google"] and interno["confere"] == "confere"
        if g["produto"] == "Gmail":
            assert len(zips[str(g["mbox"])]["sha256"]) == 64
        det = it.get("det", {})
        blocos |= set(det)
        assert "ponto_sugerido" not in det.get("google_fotos", {})
        vinculos |= {a.get("vinculo") for a in it.get("anexos", [])}
    # e-mail e acervos (Fotos, Atividade, Drive) não vão no leitor exportado: saem pelo Caso portátil; só o backup do
    # WhatsApp no Drive é conversa
    assert produtos == {"Backup do WhatsApp no Google Drive"} and blocos == {"backup_google"}
    assert "live" not in vinculos
    # a tabela dos zips é da conversa, não da linha da lista (iria duas vezes na página)
    assert dados["lista"] and not any("zips_google" in linha for linha in dados["lista"])
    assert {f["tipo"] for f in dados["fontes"]} == {"google_telematico"}


@pytest.mark.usefixtures("visualizador")
def test_copias_dos_membros_e_heic_com_jpeg(importado, conn, tmp_path):
    pasta, dados, r = _gerar_acervo(conn, tmp_path)
    assert r["copias_divergentes"] == 0
    anexos = [a for _, i in _itens(dados) for a in i.get("anexos", []) if a.get("arquivo")]
    assert anexos
    for a in anexos:
        assert sha256_arquivo(pasta / a["arquivo"]).upper() == a["sha256"].upper(), a["nome"]
    (h,) = [a for a in anexos if a["fmt"] == "heic"]
    assert (pasta / h["exibicao"]).read_bytes()[:2] == b"\xff\xd8"


def test_ao_vivo_fica_igual_e_a_api_segue_o_contrato(api, importado, conn):
    for cid in _conversas(conn):
        c = lt.conversa(conn, cid, abrir=False)
        assert "zips_google" not in c
        for it in c["itens"]:
            assert "google" not in it and "det" not in it
            assert not any("vinculo" in a for a in it.get("anexos", []))
        assert api.get(f"/api/leitor/conversas/{cid}").status_code == 200


def test_recorte_sem_origem_e_sem_hashes(importado, conn, tmp_path):
    _, dados, _ = _gerar(conn, tmp_path / "a", Recorte(camadas=[x for x in CAMADAS if x != "origem"]))
    assert all("google" not in i and "det" not in i for _, i in _itens(dados))
    assert not any(c.get("zips_google") for c in dados["conversas"].values())
    _, dados, _ = _gerar(conn, tmp_path / "b", Recorte(camadas=[x for x in CAMADAS if x != "hashes"]))
    zips = [z for c in dados["conversas"].values() for z in c.get("zips_google", {}).values()]
    assert zips and all(set(z) == {"nome"} for z in zips)


@pytest.mark.usefixtures("visualizador")
def test_limite_de_video_alcanca_o_da_live_photo(importado, conn, tmp_path):
    recorte = Recorte(video_max_mb=1)
    previa = pt.previa(conn, _conversas(conn), recorte=recorte, modulos=["conversas", "explorador"])
    _, dados, _ = _gerar_acervo(conn, tmp_path, recorte)
    (live,) = [a for _, i in _itens(dados) for a in i.get("anexos", []) if a.get("vinculo") == "live"]
    assert live["fora"] == "tamanho" and not live.get("arquivo")
    assert previa["videos_fora"] == 1


@pytest.mark.usefixtures("visualizador")
def test_video_live_cita_o_zip_em_que_ele_esta(importado, conn, tmp_path):
    _, dados, _ = _gerar_acervo(conn, tmp_path)
    ((c, it, a),) = [(c, i, a) for c, i in _itens(dados) for a in i.get("anexos", []) if a.get("vinculo") == "live"]
    zips = c["zips_google"]
    foto, video = zips[str(it["google"]["interno"])], zips[str(a["google"]["interno"])]
    assert foto["nome"].endswith("_001.zip") and video["nome"].endswith("_002.zip")
    assert video["confere"] == "confere" and a["google"]["membro"].endswith("(1)")
    assert zips[str(a["google"]["externo"])]["nome"].startswith(s.PROTOCOLO)


def test_portatil_publica_quais_conversas_sao_acervo(importado, conn, visualizador, tmp_path):  # noqa: F811
    """O link `/conversas/<id>` do pacote vai para o Explorador nas conversas de acervo (o leitor não as tem)."""
    acervo = rc.conversas_de_acervo(conn, _conversas(conn))
    assert acervo
    pasta = _portatil(conn, tmp_path / "a", modulos=["conversas", "explorador"], midia="nenhuma")
    assert _dado(pasta, "dados/manifesto-modulos.js", "/portatil/manifesto")["conversas_acervo"] == acervo
    # sem o Explorador não há onde ver o acervo: nem entra no pacote, nem na lista
    pasta = _portatil(conn, tmp_path / "b", modulos=["conversas"], midia="nenhuma")
    assert _dado(pasta, "dados/manifesto-modulos.js", "/portatil/manifesto")["conversas_acervo"] == []


def test_portatil_leva_zips_fonte_e_fuso(importado, conn, visualizador, tmp_path):  # noqa: F811
    pasta = Path(pt.gerar(conn, ler_config(conn), tmp_path / "p", usuario="u", conversas=_conversas(conn))["pasta"])
    base = (pasta / "dados" / "leitor-base.js").read_text(encoding="utf-8")
    assert '"fuso":' in base and '"tipo":"google_telematico"' in base and "zips_google" not in base
    conversas = [p.read_text(encoding="utf-8") for p in sorted((pasta / "dados" / "conversas").glob("*.js"))]
    assert any('"zips_google":' in x for x in conversas)


def test_recorte_so_abre_os_arquivos_que_ficam(importado, conn, monkeypatch):
    """Num recorte pequeno de conversa grande, abrir a conversa inteira levava horas: só o que fica é aberto, e o
    resultado depois do recorte é o mesmo."""
    abertos: list = []
    original = li.sondar
    monkeypatch.setattr(li, "sondar", lambda ref: abertos.append(ref) or original(ref))
    cid, item = conn.execute(
        "SELECT a.conversa_id, a.id FROM audios a JOIN anexos x ON x.audio_id = a.id WHERE x.vinculo = 'live'"
    ).fetchone()
    recorte = Recorte(itens=[item])
    inteira = lt.conversa(conn, cid)
    todos = len(abertos)
    abertos.clear()
    so_o_item = lt.conversa(conn, cid, manter={item})
    n = conn.execute("SELECT count(*) FROM anexos WHERE audio_id = ?", (item,)).fetchone()[0]
    assert len(abertos) == n < todos
    assert rc.aplicar(so_o_item, [item], recorte) == rc.aplicar(inteira, [item], recorte)


def _dado(pasta: Path, arquivo: str, chave: str):
    texto = (pasta / arquivo).read_text(encoding="utf-8")
    return json.JSONDecoder().raw_decode(texto, texto.index(f'["{chave}"]=') + len(chave) + 5)[0]


def _portatil(conn, destino: Path, **kw) -> Path:
    r = pt.gerar(conn, ler_config(conn), destino, usuario="u", **kw)
    return Path(r["pasta"])


def _colunas(pasta: Path) -> tuple[dict, dict]:
    meta = _dado(pasta, "dados/explorador.js", "/portatil/explorador")
    assert meta["blocos"] == 1
    return meta, _dado(pasta, "dados/explorador/t0.js", "/portatil/explorador/0")


def test_portatil_colunas_dos_filtros_do_google_batem_com_o_servidor(importado, conn, visualizador, tmp_path):  # noqa: F811
    meta, col = _colunas(_portatil(conn, tmp_path))
    assert meta["com_det"]

    def servidor(**filtro) -> set[int]:
        onde, p = Filtros(**filtro).sql(ler_config(conn).timezone)
        return {r[0] for r in conn.execute(f"SELECT a.id {BASE_FROM} WHERE {onde}", p)} & set(col["id"])

    n = range(len(col["id"]))
    cats = [meta["cats_gmail"][k] if k is not None else None for k in col["cgm"]]
    enviado = [
        bool(col["tit"][i]) and meta["apps"][col["app"][i]] == "email" and meta["origens"][col["org"][i]] == "google"
        for i in n
    ]
    pessoais = {col["id"][i] for i in n if cats[i] == "Pessoal" or enviado[i]}
    assert pessoais == servidor(categoria_gmail=["Pessoal", "Enviados"]) != set()
    assert any(enviado)
    assert {col["id"][i] for i in n if col["comp"][i]} == servidor(compartilhado=True) != set()
    pesquisas = {
        col["id"][i] for i in n if col["ativ"][i] is not None and meta["atividades"][col["ativ"][i]] == "pesquisa"
    }
    assert pesquisas == servidor(atividade=["pesquisa"]) != set()
    assert {col["id"][i] for i in n if col["lug"][i]} == servidor(lugar_consultado=True) != set()


def test_portatil_sem_a_camada_origem_nao_tem_as_colunas_do_google(importado, conn, visualizador, tmp_path):  # noqa: F811
    recorte = Recorte(camadas=[x for x in CAMADAS if x != "origem"])
    pasta = _portatil(conn, tmp_path, recorte=recorte)
    meta, col = _colunas(pasta)
    assert not meta["com_det"] and not {"cgm", "comp", "ativ", "lug"} & set(col)
    acessos = _dado(pasta, "dados/acessos.js", "/portatil/acessos")
    assert acessos["linhas"] and all(a["arquivo"] is None for a in acessos["linhas"])


def test_portatil_acessos_seguem_o_recorte_e_a_caixa(importado, conn, visualizador, tmp_path):  # noqa: F811
    total = conn.execute("SELECT count(*) FROM acessos_conta").fetchone()[0]
    previa = pt.previa(conn, fuso=ler_config(conn).timezone)
    assert previa["acessos"] == total > 0

    pasta = _portatil(conn, tmp_path / "a")
    d = _dado(pasta, "dados/acessos.js", "/portatil/acessos")
    assert len(d["linhas"]) == total and d["ep"] == sorted(d["ep"])
    _, col = _colunas(pasta)
    assert all(a["item_id"] is None or a["item_id"] in col["id"] for a in d["linhas"])

    dia = d["linhas"][-1]["ts_local"][:10]
    so_o_dia = pt.previa(conn, recorte=Recorte(de=dia, ate=dia), fuso=ler_config(conn).timezone)
    esperado = sum(1 for a in d["linhas"] if a["ts_local"].startswith(dia))
    assert so_o_dia["acessos"] == (esperado if so_o_dia["itens"] else 0)

    sem = _portatil(conn, tmp_path / "b", acessos=False)
    assert not (sem / "dados" / "acessos.js").exists()
    assert "/portatil/acessos" not in (sem / "dados" / "cruzamento.js").read_text(encoding="utf-8")
    assert not pt.previa(conn, modulos=["conversas", "explorador"])["acessos"]  # sem Cruzamento não há onde mostrar


def test_portatil_acessos_nao_levam_a_ficha_de_fonte_fora_do_pacote(importado, conn):
    fontes = {r[0] for r in conn.execute("SELECT id FROM fontes")}
    assert acessos_google.aparelhos_por_id(conn, set()) == {}
    assert acessos_google.aparelhos_por_id(conn, fontes) == acessos_google.aparelhos_por_id(conn)


def test_portatil_com_senha_nao_deixa_ip_a_mostra(importado, conn, visualizador, tmp_path):  # noqa: F811
    ips = {r[0] for r in conn.execute("SELECT DISTINCT ip FROM acessos_conta")}
    pasta = _portatil(conn, tmp_path, senha="senha-comprida", midia="nenhuma")
    assert (pasta / "dados" / "acessos.js").exists()
    claro = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (pasta / "dados").rglob("*.js"))
    assert ips and not [ip for ip in ips if ip in claro]


@pytest.mark.parametrize(
    "pedido,leva",
    [
        ({}, True),
        ({"de": "2025-01-01"}, True),
        ({"marcadores": ["Prova"]}, False),
        ({"itens": [1]}, False),
        ({"marcadores": ["Prova"], "acessos": True}, True),
        ({"acessos": False}, False),
    ],
)
def test_acessos_vem_desligados_no_recorte_por_itens_ou_marcadores(pedido, leva):
    assert ParamsPortatil.model_validate(pedido).leva_acessos() is leva
