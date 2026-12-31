"""Caso portátil (B1): os grupos de rosto e de voz (camada ``biometria_grupos``) — as páginas Rostos e Vozes sobre o
pacote. Só com a camada; nunca o vetor, o centro, quem decidiu, as buscas nem o rosto marcado; o recorte segue a
mídia."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import TODAS, Recorte
from kinsight.export.portatil import biometria_grupos as bg
from kinsight.export.portatil import predefinicoes
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_biometria import (  # noqa: F401 — fixture
    SENT_BUSCA,
    SENT_DECIDIU,
    SENT_SEM_IDENTIDADE,
    SENT_SUGESTAO,
    com_biometria,
)
from tests.test_portatil_painel import _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

COM = Recorte(camadas=[*TODAS, "biometria_grupos"])


def _chaves(pasta: Path) -> dict[str, object]:
    """Toda resposta gravada pelo módulo (arquivo principal e fatias), por chave."""
    out: dict[str, object] = {}
    for f in sorted((pasta / "dados").glob("*.js")):
        if f.name.startswith(("biometria-grupos", "rostos-", "vozes-")):
            for k, v in re.findall(r'^window\.K\.dados\["(.*?)"\]=(.*);$', f.read_text(encoding="utf-8"), re.M):
                out[k] = json.loads(v)
    return out


def _gerar(conn, cc, destino, **kw) -> Path:
    return Path(pt.gerar(conn, cc, destino, usuario="u", recorte=kw.pop("recorte", COM), **kw)["pasta"])


def test_camada_so_do_portatil():
    assert "biometria_grupos" not in TODAS and "biometria_grupos" in Recorte(camadas=["biometria_grupos"]).camadas
    assert "biometria_grupos" in predefinicoes.PREDEFINICOES["equipe"]["valores"]["camadas"]
    for k, p in predefinicoes.PREDEFINICOES.items():
        assert ("biometria_grupos" in p["valores"]["camadas"]) == (k == "equipe"), k  # só a Equipe a leva


def test_sem_a_camada_nao_ha_grupos(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, _ = com_biometria
    pasta = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u")["pasta"])
    assert not list((pasta / "dados").glob("biometria-grupos*")) and not list((pasta / "dados").glob("rostos-*"))
    assert SENT_SEM_IDENTIDADE not in _texto_do_pacote(pasta)
    m = json.loads(
        re.search(r'"/portatil/manifesto"\]=(.*);$', (pasta / "dados/manifesto-modulos.js").read_text(), re.M).group(1)
    )
    assert not {x["chave"] for x in m["modulos"] if x["presente"]} & {"rostos", "vozes"}


def test_grupos_de_rosto_e_de_voz(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, x = com_biometria
    pasta = _gerar(conn, cc, tmp_path / "b")
    d = _chaves(pasta)
    grupos = d["/rostos/grupos"]
    rotulos = {g["rotulo"]: g for g in grupos["itens"]}
    assert set(rotulos) == {"Rosto 1", SENT_SEM_IDENTIDADE}  # inclusive o sem identidade, que agora vai (IA)
    r1 = rotulos["Rosto 1"]
    assert r1["entidade"] == "Fulano de Tal" and r1["estado"] == "confirmada" and r1["alvo"]
    assert r1["n_rostos"] == 2  # o "menor" não conta nem vai; o rosto do anexo sem cópia conta
    assert r1["decidido_por"] is None and r1["decidido_em"] is None
    assert grupos["grupos"] == 2 and grupos["confirmados"] == 1 and grupos["com_grupo"] == 3
    # o detalhe do grupo vem sob demanda e só lista o rosto que tem recorte copiado
    det = d[f"/rostos/grupos/{r1['id']}"]
    assert [r["id"] for r in det["rostos"]] == [x["f1"][0]] and det["capa_id"] == x["f1"][0]
    assert det["rostos"][0]["marcado_por"] is None and det["rostos"][0]["tem_quadro"] is False
    assert [c["conversa_id"] for c in det["conversas"]]  # a conversa do item
    arquivos = d["/portatil/rostos-arquivos"]
    assert list(arquivos) == [str(x["f1"][0])] and (pasta / arquivos[str(x["f1"][0])]).is_file()
    assert [p.name for p in (pasta / "rostos").iterdir()] == [Path(arquivos[str(x["f1"][0])]).name]
    # os rostos do anexo (a caixa sobre a imagem) só do anexo do pacote; sem rosto marcado
    anexo = [k for k in d if k.startswith("/rostos/anexo/")]
    assert anexo and all(r["marca"] is None for k in anexo for r in d[k]["rostos"])
    # vozes
    vozes = {v["rotulo"]: v for v in d["/vozes"]["itens"]}
    assert set(vozes) == {"Voz 1", "Voz 2", "Voz 3"} and vozes["Voz 1"]["n_audios"] == 2
    assert d["/vozes"]["fortes"] == 0 and d["/vozes"]["validacao"] == [] and d["/vozes"]["remetentes"] is None
    dv = d[f"/vozes/{vozes['Voz 1']['id']}"]
    assert len(dv["audios"]) == 2 and dv["retirados"] == [] and dv["remetentes"] == [] and dv["decidido_por"] is None
    assert d[f"/vozes/audio/{x['audios'][0]}"]["falante"]["rotulo"] == "Voz 1"
    assert d["/vozes/fortes"] == {"itens": []}
    # o que nunca vai
    texto = _texto_do_pacote(pasta)
    for proibido in (SENT_DECIDIU, SENT_BUSCA):
        assert proibido not in texto
    assert SENT_SUGESTAO in texto  # a sugestão vai (rotulada como IA pelo aviso da página)
    principal = (pasta / "dados/biometria-grupos.js").read_text(encoding="utf-8")
    assert not re.search(r"vetor\b|centro\b|\"decidido_por\":\"", principal)
    m = json.loads(re.search(r'"biometria_grupos":(\{[^}]*\})', texto).group(1))
    assert m == {
        "grupos_rosto": 2,
        "rostos": 3,
        "grupos_voz": 3,
        "audios_com_voz": 4,
        "recortes": 1,
        "busca_ao_vivo": True,
    }
    assert _verificar(pasta).returncode == 0  # o recorte e as fatias entram no SHA256SUMS


def test_sem_arquivos_nao_ha_recorte(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, _ = com_biometria
    pasta = _gerar(conn, cc, tmp_path / "c", copiar=False)
    d = _chaves(pasta)
    assert not (pasta / "rostos").exists() and d["/portatil/rostos-arquivos"] == {}
    assert all(
        not v["rostos"] for k, v in d.items() if re.fullmatch(r"/rostos/grupos/\d+", k)
    )  # nada de imagem quebrada
    assert {g["rotulo"] for g in d["/rostos/grupos"]["itens"]} == {"Rosto 1", SENT_SEM_IDENTIDADE}
    assert _verificar(pasta).returncode == 0


def test_recorte_que_nao_confere_nao_vai(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, x = com_biometria
    from kinsight.midia import pasta_do_caso

    caminho = conn.execute("SELECT recorte FROM rostos WHERE id = ?", (x["f1"][0],)).fetchone()[0]
    (pasta_do_caso(conn) / caminho).write_bytes(b"alterado depois do exame")
    pasta = _gerar(conn, cc, tmp_path / "d")
    assert _chaves(pasta)["/portatil/rostos-arquivos"] == {}


def test_pacote_parcial_so_com_o_que_tem_dentro(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, x = com_biometria
    pasta = _gerar(conn, cc, tmp_path / "e", conversas=[x["conversa"]])
    d = _chaves(pasta)
    ids = {r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id = ?", (x["conversa"],))}
    for v in d["/vozes"]["itens"]:
        for a in d[f"/vozes/{v['id']}"]["audios"]:
            assert a["id"] in ids
    assert all(k.split("/")[-1].isdigit() for k in d if k.startswith("/vozes/audio/"))
    assert {int(k.rsplit("/", 1)[1]) for k in d if k.startswith("/vozes/audio/")} <= ids


def test_modulos_separados(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, _ = com_biometria
    pasta = _gerar(conn, cc, tmp_path / "f", modulos=["conversas", "rostos"])
    d = _chaves(pasta)
    assert "/rostos/grupos" in d and "/vozes" not in d and not list((pasta / "dados").glob("vozes-*"))


def test_exige_a_camada_da_ia(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, _ = com_biometria
    sem_ia = [c for c in COM.camadas if c not in ("ia", "comentarios")]
    with pytest.raises(ValueError, match="precisa da camada: ia"):
        pt.gerar(
            conn,
            cc,
            tmp_path / "g",
            usuario="u",
            copiar=False,
            modulos=["conversas", "rostos"],
            recorte=Recorte(camadas=sem_ia),
        )


def test_fatias_estaveis():
    arq, carga = bg._fatiar({"/b": 1, "/a": 2, "/c": 3}, 2, "x")
    assert arq == {"dados/x-0.js": {"/a": 2, "/b": 1}, "dados/x-1.js": {"/c": 3}} and carga["/b"] == "dados/x-0.js"


def test_vetores_ficam_ao_lado_do_pacote_e_a_busca_funciona(com_biometria, visualizador, tmp_path):  # noqa: F811
    import http.client
    import threading

    from kinsight.export.portatil import servir_pacote as sv
    from kinsight.export.portatil import vetores_pacote as vp

    conn, cc, _ = com_biometria
    pasta = _gerar(conn, cc, tmp_path / "v")
    arq = vp.caminho_do(pasta)
    assert arq.is_file() and arq.parent == pasta.parent
    # o arquivo de vetores nunca entra no pacote nem na lista de integridade
    assert not list(pasta.rglob("*.vetores")) and "vetores" not in (pasta / "SHA256SUMS").read_text(encoding="utf-8")
    v = vp.ler(arq)
    assert v["rosto"] and len(v["vetores"]) == len(v["rosto"]) * v["dim"]
    ref = v["rosto"][0]

    log = sv.Auditoria(tmp_path / "auditoria.log")
    srv, token = sv.criar_servidor(pasta, 0, log)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    porta = srv.server_address[1]

    def pedir(metodo, caminho, corpo=None, cabecalhos=None):
        c = http.client.HTTPConnection("127.0.0.1", porta, timeout=5)
        cab = {"Host": f"127.0.0.1:{porta}", "Cookie": f"{sv.COOKIE}={token}", **(cabecalhos or {})}
        c.request(metodo, caminho, body=None if corpo is None else json.dumps(corpo), headers=cab)
        r = c.getresponse()
        return r.status, r.read()

    try:
        st, b = pedir("GET", "/api/portatil/capacidades")
        assert st == 200 and json.loads(b)["busca_rosto"] is True
        pedido = {"rosto_id": ref, "minimo": 0.2, "motivo": "teste"}
        assert pedir("POST", "/api/portatil/buscar-rostos", pedido)[0] == 403  # sem o cabeçalho X-Kinsight
        st, b = pedir("POST", "/api/portatil/buscar-rostos", pedido, {"X-Kinsight": "1"})
        assert st == 200
        res = json.loads(b)["resultados"]
        assert all(r["rosto_id"] != ref for r in res)  # o próprio rosto não volta
        assert res == sorted(res, key=lambda r: (-r["similaridade"], r["rosto_id"], r["anexo_id"]))
        assert {"rosto_id", "anexo_id", "item_id", "grupo_id", "similaridade"} == set(res[0]) if res else True
        assert (
            pedir("POST", "/api/portatil/buscar-rostos", {"rosto_id": 999999, "minimo": 0.3}, {"X-Kinsight": "1"})[0]
            == 404
        )
        assert pedir("POST", "/api/portatil/buscar-rostos", {"minimo": 0.3}, {"X-Kinsight": "1"})[0] == 422
        # a página servida libera só o próprio servidor; o arquivo em disco continua fechado
        assert "connect-src 'none'" in (pasta / "index.html").read_text(encoding="utf-8")
        assert b"connect-src 'self'" in pedir("GET", "/index.html")[1]
    finally:
        srv.shutdown()
        srv.server_close()
    linhas = [x for x in (tmp_path / "auditoria.log").read_text(encoding="utf-8").splitlines() if "busca-rosto" in x]
    assert len(linhas) == 1 and "teste" in linhas[0] and token not in linhas[0]


def test_sem_vetores_nao_ha_busca(tmp_path):
    import http.client
    import threading

    from kinsight.export.portatil import servir_pacote as sv

    pasta = tmp_path / "p"
    pasta.mkdir()
    (pasta / "index.html").write_text("<html></html>", encoding="utf-8")
    srv, token = sv.criar_servidor(pasta, 0, None)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        c.request("GET", "/api/portatil/capacidades", headers={"Cookie": f"{sv.COOKIE}={token}"})
        assert json.loads(c.getresponse().read())["busca_rosto"] is False
    finally:
        srv.shutdown()
        srv.server_close()


def test_voz_no_pacote_parcial_sem_sugestao_nem_conta_de_fora(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, _, _ = com_biometria
    voz = conn.execute("SELECT voz_id, audio_id FROM voz_audios ORDER BY audio_id LIMIT 1").fetchone()
    conn.execute(
        "INSERT INTO voz_sugestoes(voz_id, tipo, telefone, apoio, total, justificativa, criado_em) "
        "VALUES (?, 'titular', '5511999990000', 7, 9, 'SENTINELA-APOIO-DE-FORA', '2024-01-01T00:00:00Z')",
        (voz["voz_id"],),
    )
    conn.execute("INSERT OR REPLACE INTO revisoes(audio_id, relevancia) VALUES (?, 3)", (voz["audio_id"],))
    itens = [voz["audio_id"]]
    nomes: dict[int, str] = {}

    def vozes(**kw):
        arquivos, _, _ = bg.gerar(conn, itens, tmp_path, None, nomes, ("vozes",), **kw)
        return {k: v for dados in arquivos.values() for k, v in dados.items()}[f"/vozes/{voz['voz_id']}"]

    inteiro = vozes()
    assert inteiro["sugestoes"] and inteiro["audios"][0]["relevancia"] == 3
    parcial = vozes(parcial=True, triagem=False)
    assert parcial["sugestoes"] == [] and parcial["audios"][0]["relevancia"] != 3
    assert "SENTINELA-APOIO-DE-FORA" not in json.dumps(parcial)
