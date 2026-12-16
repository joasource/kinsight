"""Caso portátil (F1): o pacote que abre sem servidor: casca, leitor fragmentado por conversa, busca, verificar.py."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from kinsight.export.portatil import busca, escrita, pagina
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

HTML_FALSO = (
    "<!doctype html><html><head><title>Caso portátil</title>"
    '<script defer src="./app/portatil.js"></script></head><body><div id="root"></div></body></html>'
)


@pytest.fixture
def visualizador(tmp_path, monkeypatch):
    """O visualizador compilado (npm run build) não existe no job Python do CI: um de mentira basta."""
    web = tmp_path / "_web"
    (web / "app").mkdir(parents=True)
    (web / "portatil.html").write_text(HTML_FALSO, encoding="utf-8")
    (web / "app" / "portatil.js").write_text("/* visualizador */\n", encoding="utf-8")
    monkeypatch.setattr(pagina, "PASTA_WEB", web)
    return web


def _tudo(pasta: Path) -> dict[str, bytes]:
    return {p.relative_to(pasta).as_posix(): p.read_bytes() for p in sorted(pasta.rglob("*")) if p.is_file()}


def _verificar(pasta: Path):
    return subprocess.run([sys.executable, str(pasta / "verificar.py"), str(pasta)], capture_output=True, text=True)


def _lista_base(pasta: Path) -> dict:
    t = (pasta / "dados" / "leitor-base.js").read_text(encoding="utf-8")
    return json.loads(re.fullmatch(r"window\.LEITOR=(.*);\n", t, re.S).group(1))


def _conversa(pasta: Path, cid: int) -> dict:
    cab_t = (pasta / f"dados/conversas/{cid}.js").read_text(encoding="utf-8")
    cab = json.loads(re.fullmatch(r'.*?\.c\["\d+"\]=(.*);\n', cab_t, re.S).group(1))
    itens = []
    for n in range(cab["blocos"]):
        t = (pasta / f"dados/conversas/{cid}-{n}.js").read_text(encoding="utf-8")
        itens += json.loads(re.fullmatch(r'.*?\.b\["[\d-]+"\]=(.*);\n', t, re.S).group(1))
    return {**cab, "itens": itens}


# ─── Módulos ─────────────────────────────────────────────────────────────────


def test_modulos(monkeypatch):
    pronto = [m.chave for m in pt.MODULOS if m.pronto]
    assert pronto[:5] == ["conversas", "integridade", "painel", "pessoas", "identificadores"]
    assert {"financeiro", "sintese", "contatos", "explorador", "rede", "cruzamento"} <= set(pronto)
    assert [m.chave for m in pt.escolhidos(None)] == pronto  # sem pedido: todos os prontos
    assert [m.chave for m in pt.escolhidos(["conversas"])] == ["conversas", "integridade"]  # o fixo vem sempre
    assert [m.chave for m in pt.escolhidos(["explorador"])] == ["integridade", "explorador"]  # sem Conversas: só mídias
    with pytest.raises(ValueError, match="Explorador"):  # sem Conversas, o Explorador é a única porta para as mídias
        pt.escolhidos(["integridade"])
    with pytest.raises(ValueError, match="desconhecido"):
        pt.escolhidos(["xyz"])
    assert {"cruzamento", "biometria"} <= set(pronto)  # com a F4 completa não resta módulo "em breve"
    futuro = pt.modulos.Modulo("futuro", "Módulo do futuro", "x", "F9")  # a mensagem do módulo que ainda não existe
    monkeypatch.setattr(pt.modulos, "POR_CHAVE", pt.modulos.POR_CHAVE | {"futuro": futuro})
    with pytest.raises(ValueError, match=r"Ainda não disponível.*Módulo do futuro"):
        pt.escolhidos(["conversas", "pessoas", "futuro"])


# ─── Escrita e busca (unidade) ───────────────────────────────────────────────


def test_literal_nao_fecha_o_script():
    ruim = {"t": "</script><!--<script>alert(1)</script>", "l": "a b c"}
    texto = escrita.literal(ruim)
    assert "<" not in texto and " " not in texto and " " not in texto
    assert json.loads(texto) == ruim  # o literal volta ao original


def test_busca_normaliza_como_o_leitor():
    assert busca.palavras("Ação, não! Ç-4 x") == {"acao", "nao"}  # 1 caractere não conta; sem acento, minúscula
    assert busca.chave_prefixo("ação") == "61-e7"  # 'a' e 'ç' em hexadecimal: nome de arquivo só em ASCII
    assert busca.chave_prefixo(busca.sem_acento("ação")) == "61-63"
    ind = busca.Indice()
    ind.conversa(7, [{"id": 1, "texto": "pagamento amanhã"}, {"id": 2, "texto": "pagamento hoje"}])
    ind.conversa(9, [{"id": 5, "transcricao": "Pagamento feito", "ia": {"resumo": "resumo único"}}])
    fatia = ind.saida()[busca.chave_prefixo("pagamento")]
    assert fatia["pagamento"] == [7, 1, 9, 5]  # uma entrada por conversa, com o primeiro item
    assert ind.saida()[busca.chave_prefixo("unico")]["unico"] == [9, 5]


# ─── O pacote ────────────────────────────────────────────────────────────────


def test_pacote_completo(ufdr_sintetizado, visualizador, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    pv = pt.previa(conn)
    assert (
        pv["conversas"] >= 1
        and pv["itens"] >= 1
        and [m["chave"] for m in pv["modulos"]][:2] == ["conversas", "integridade"]
    )
    r = pt.gerar(conn, cc, tmp_path / "saida", usuario="analista")
    pasta = Path(r["pasta"])
    assert pasta.name.startswith(pt.PREFIXO) and r["conversas"] == pv["conversas"] and r["itens"] == pv["itens"]
    # o leitor lê as marcações de quem abre o pacote pela chave do pacote: mesmo pacote_id e caso_uid do manifesto
    base = _lista_base(pasta)
    assert base["levar_marcas"] is True  # Levar/Trazer marcas em Gerenciar marcadores, dentro do leitor
    man = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    assert f'"pacote_id":"{base["pacote_id"]}"' in man.replace(
        " ", ""
    ) and f'"caso_uid":"{base["caso_uid"]}"' in man.replace(" ", "")
    for f in (
        "index.html",
        "conversas.html",
        "LEIA-ME.html",
        "verificar.py",
        "servir.py",
        "SHA256SUMS",
        "manifesto.json",
        "app/portatil.js",
        "dados/manifesto-modulos.js",
        "dados/leitor-base.js",
    ):
        assert (pasta / f).is_file(), f

    # a casca: CSP sem 'unsafe-inline' nos scripts e o dado antes do visualizador
    index = (pasta / "index.html").read_text(encoding="utf-8")
    assert "script-src 'self' file:" in index and "connect-src 'none'" in index and "default-src 'none'" in index
    assert index.index("dados/manifesto-modulos.js") < index.index("app/portatil.js")
    # o leitor: código por hash, dados de fora
    leitor = (pasta / "conversas.html").read_text(encoding="utf-8")
    assert 'src="dados/leitor-base.js"' in leitor and "script-src file: 'sha256-" in leitor
    assert "window.LEITOR =" not in leitor  # os dados NÃO vão embutidos

    base = _lista_base(pasta)
    assert base["modo"] == "pacote"
    assert len(base["lista"]) == r["conversas"] and set(base["frag"]["ids"]) == {c["id"] for c in base["lista"]}
    assert all("itens" not in c and "membros" not in c for c in base["lista"])  # a lista é leve
    total = 0
    for cid in base["frag"]["ids"]:
        c = _conversa(pasta, cid)
        total += len(c["itens"])
        copiados = [a["arquivo"] for i in c["itens"] for a in i.get("anexos", []) if a.get("arquivo")]
        assert all((pasta / a).is_file() for a in copiados)
    assert total == r["itens"]

    # SHA256SUMS confere, e o verificar.py (só biblioteca padrão) também
    ok = _verificar(pasta)
    assert ok.returncode == 0 and "Pacote íntegro" in ok.stdout and r["manifesto_sha256"] in ok.stdout
    man = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    assert man["tipo"] == "caso_portatil_kinsight" and man["versao_formato"] == pt.VERSAO_FORMATO
    assert "SHA256SUMS" not in {a["arquivo"] for a in man["arquivos"]}
    aud = conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'portatil_pacote'").fetchone()[0]
    assert r["manifesto_sha256"] in aud
    assert pt.listar(tmp_path / "saida")[0]["nome"] == pasta.name

    # um byte alterado, um arquivo a menos e um a mais: o verificar.py acusa os três
    alvo = pasta / "dados/leitor-base.js"
    original = alvo.read_bytes()
    alvo.write_bytes(original + b" ")
    assert "ALTERADO  dados/leitor-base.js" in _verificar(pasta).stdout and _verificar(pasta).returncode == 1
    alvo.write_bytes(original)
    (pasta / "LEIA-ME.html").rename(pasta / "x.html")
    (pasta / "extra.txt").write_text("a")
    saida = _verificar(pasta).stdout
    assert "FALTA     LEIA-ME.html" in saida and "SOBRA     extra.txt" in saida and "SOBRA     x.html" in saida


def test_pacote_deterministico(ufdr_sintetizado, visualizador, tmp_path, monkeypatch):  # noqa: F811
    conn, cc = ufdr_sintetizado
    monkeypatch.setattr("kinsight.export.portatil.fecho.now_iso", lambda: "2026-01-02T03:04:05Z")
    a = pt.gerar(conn, cc, tmp_path / "a", usuario="u", nome="portatil-teste")
    b = pt.gerar(conn, cc, tmp_path / "b", usuario="u", nome="portatil-teste")
    assert a["manifesto_sha256"] == b["manifesto_sha256"]
    assert _tudo(Path(a["pasta"])) == _tudo(Path(b["pasta"]))


def test_nada_fora_do_recorte(ufdr_sintetizado, visualizador, tmp_path):  # noqa: F811
    """O que não está no recorte não existe em arquivo nenhum do pacote (nem no índice, nem na forma normalizada)."""
    conn, cc = ufdr_sintetizado
    linhas = conn.execute(
        "SELECT id, conversa_id, texto, transcricao FROM audios WHERE conversa_id IS NOT NULL "
        "AND (coalesce(texto, '') != '' OR coalesce(transcricao, '') != '') ORDER BY id"
    ).fetchall()
    assert len(linhas) >= 4
    dentro = linhas[: len(linhas) // 2]
    fora = linhas[len(linhas) // 2 :]
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", recorte=Recorte(itens=[x["id"] for x in dentro]))
    pasta = Path(r["pasta"])
    ids_pacote = {i["id"] for cid in _lista_base(pasta)["frag"]["ids"] for i in _conversa(pasta, cid)["itens"]}
    assert ids_pacote == {x["id"] for x in dentro}

    def texto(x):
        return " ".join(filter(None, (x["texto"], x["transcricao"])))

    palavras_dentro = set().union(*(busca.palavras(texto(x)) for x in dentro))
    so_fora = set().union(*(busca.palavras(texto(x)) for x in fora)) - palavras_dentro
    assert so_fora, "o caso sintético precisa ter palavras só nas mensagens de fora"
    indice = "".join(p.read_text(encoding="utf-8") for p in (pasta / "dados/busca").glob("*.js"))
    for p in so_fora:
        assert f'"{p}":' not in indice, p
    tudo = "\n".join(
        b.decode("utf-8", "ignore") for k, b in _tudo(pasta).items() if k.endswith((".js", ".html", ".json"))
    )
    normal = busca.sem_acento(tudo)
    for x in fora:
        frase = texto(x).strip()
        if len(frase) >= 8:
            assert frase not in tudo and busca.sem_acento(frase) not in normal, frase


def test_sem_visualizador_compilado(ufdr_sintetizado, tmp_path, monkeypatch):  # noqa: F811
    conn, cc = ufdr_sintetizado
    monkeypatch.setattr(pagina, "PASTA_WEB", tmp_path / "nao-existe")
    with pytest.raises(ValueError, match="build-web"):
        pt.gerar(conn, cc, tmp_path, usuario="u")
    assert not list(tmp_path.glob("portatil-*"))  # falhou antes de criar a pasta


def test_recorte_vazio_e_previa(ufdr_sintetizado, visualizador, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    r = Recorte(de="1999-01-01", ate="1999-01-02")
    assert pt.previa(conn, None, r)["itens"] == 0 and pt.previa(conn, None, r)["avisos"]
    with pytest.raises(ValueError, match="dentro do recorte"):
        pt.gerar(conn, cc, tmp_path, usuario="u", recorte=r)


def test_aviso_de_tamanho_e_conversa_grande(ufdr_sintetizado, monkeypatch):  # noqa: F811
    conn, _cc = ufdr_sintetizado
    monkeypatch.setattr("kinsight.export.portatil.estimativa.AVISO_TAMANHO_GB", 0)
    monkeypatch.setattr("kinsight.export.portatil.estimativa.CONVERSA_GRANDE", 1)
    avisos = " ".join(pt.previa(conn)["avisos"])
    assert "GB" in avisos and "mais de 1 itens" in avisos
    assert pt.previa(conn, copiar=False)["bytes_midia"] == 0


def test_conversa_em_varios_blocos(ufdr_sintetizado, visualizador, tmp_path, monkeypatch):  # noqa: F811
    conn, cc = ufdr_sintetizado
    monkeypatch.setattr("kinsight.export.portatil.conversas.BLOCO_ITENS", 2)
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False)
    pasta = Path(r["pasta"])
    grande = max(_lista_base(pasta)["frag"]["ids"], key=lambda cid: len(_conversa(pasta, cid)["itens"]))
    cab = _conversa(pasta, grande)
    assert cab["blocos"] == -(-len(cab["itens"]) // 2) and cab["blocos"] >= 2
    assert (pasta / f"dados/conversas/{grande}-{cab['blocos'] - 1}.js").is_file()


# ─── Rotas: listar e baixar (contrato estrito: o manifesto tem campos que o modelo precisa conhecer) ─────────


def test_rotas_listar_e_baixar(api, caso, conn, visualizador):
    from kinsight.casos import ler_config, pasta_saida

    cc = ler_config(conn, caso.nome)
    assert api.get("/api/portatil/pacotes").json() == {"itens": []}
    r = pt.gerar(conn, cc, pasta_saida(caso, cc), usuario="analista", copiar=False)
    itens = api.get("/api/portatil/pacotes")
    assert itens.status_code == 200, itens.text
    (p,) = itens.json()["itens"]
    assert p["nome"] == Path(r["pasta"]).name and p["manifesto_sha256"] == r["manifesto_sha256"]
    assert p["conteudo"]["itens"] == r["itens"]
    z = api.get(f"/api/portatil/pacotes/{p['nome']}.zip")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert api.get("/api/portatil/pacotes/portatil-nao-existe.zip").status_code == 404
    assert api.get("/api/portatil/pacotes/..%2Fcaso.zip").status_code == 404
