"""Caso portátil, módulo E-mails (etapa 7 do leitor de e-mails): o pacote "só e-mails", o corte em Conversas e o
recorte aplicado às caixas, à lista e aos fios. Só dados sintéticos."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from kinsight.export.portatil.modulos import escolhidos
from tests.test_apple_anexos_email import PDF, PNG, lido  # noqa: F401 — fixture
from tests.test_emails_ufdr import _importar, importado  # noqa: F401 — fixture
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _lista_base, _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_midia import com_minis, midias  # noqa: F401 — fixtures
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado as importado_ufdr  # noqa: F401 — fixture
from tests.ufdr_sintetico import gerar_ufdr_emails


def _js(pasta: Path, arq: str) -> dict:
    """As chaves de ``window.K.dados[...]=...;`` de um arquivo de dados."""
    t = (pasta / arq).read_text(encoding="utf-8")
    return {json.loads(k): json.loads(v) for k, v in re.findall(r'window\.K\.dados\[("[^"]+")\]=(.*);\n', t)}


def _gerar(importado, tmp_path, **kw):  # noqa: F811
    conn, _fid, _res, _ufdr, _ = importado
    from kinsight.casos import ConfigCaso

    kw.setdefault("modulos", ["emails"])
    kw.setdefault("midia", "nenhuma")
    r = pt.gerar(conn, ConfigCaso(nome="Caso"), tmp_path / "saida", usuario="u", **kw)
    return conn, Path(r["pasta"]), r


def test_modulo_emails_sozinho_e_regras():
    assert "emails" in [m.chave for m in pt.MODULOS if m.pronto]
    assert {m.chave for m in escolhidos(["emails"])} == {"emails", "integridade"}  # "só e-mails": escolha de módulos
    with pytest.raises(ValueError, match="Conversas"):
        escolhidos(["emails", "pessoas"])


def test_pacote_so_de_emails_nao_sai_vazio(importado, visualizador, tmp_path):  # noqa: F811
    _, pasta, r = _gerar(importado, tmp_path)
    assert r["emails"] == 5 and r["conversas"] == 0 and r["emails_html"] >= 1
    assert not (pasta / "conversas.html").exists()
    dados = _js(pasta, "dados/emails.js")
    assert dados["/emails/caixas"]["total"] == 5
    assert (pasta / "dados/emails/lista.js").is_file()
    lista = _js(pasta, "dados/emails/lista.js")["/portatil/emails"]["itens"]
    assert lista and all("b" in f for f in lista)
    assert {f["assunto"] for f in lista} >= {"Proposta comercial", "Comunicado interno"}
    bloco = _js(pasta, "dados/emails/b0.js")["/portatil/emails/bloco/0"]
    fio = next(iter(bloco.values()))
    assert fio["mensagens"] and all(m["eml"] is None for m in fio["mensagens"])  # o UFDR não tem original
    assert _verificar(pasta).returncode == 0


def test_emails_saem_de_conversas_so_com_o_modulo(importado, visualizador, tmp_path):  # noqa: F811
    _, pasta, _ = _gerar(importado, tmp_path / "a", modulos=["conversas", "emails"])
    assert _lista_base(pasta)["frag"]["ids"] == []  # as conversas de e-mail não vão para o leitor
    _, sem, r = _gerar(importado, tmp_path / "b", modulos=["conversas"])
    assert len(_lista_base(sem)["frag"]["ids"]) >= 1 and r["emails"] == 0  # sem o módulo, ficam onde estavam


def test_recorte_respeitado_nas_caixas_e_nos_fios(importado, visualizador, tmp_path):  # noqa: F811
    conn, *_ = importado
    um = conn.execute("SELECT item_id FROM emails ORDER BY item_id LIMIT 1").fetchone()[0]
    _, pasta, r = _gerar(importado, tmp_path, recorte=Recorte(itens=[um], camadas=[]))
    assert r["emails"] == 1
    assert _js(pasta, "dados/emails.js")["/emails/caixas"]["total"] == 1
    todos = "".join(p.read_text(encoding="utf-8") for p in (pasta / "dados").rglob("*.js"))
    outros = [x[0] for x in conn.execute("SELECT nome FROM audios WHERE app = 'email' AND id != ?", (um,))]
    assert outros and not any(f'"{n}"' in todos for n in outros if n)


def test_html_original_vai_por_padrao_e_fora_dos_blocos(importado, visualizador, tmp_path):  # noqa: F811
    """A busca do pacote lê todos os blocos de fios: o HTML (que pode passar de 1 GB) vai em arquivos à parte."""
    _, com, r1 = _gerar(importado, tmp_path / "a")
    _, sem, r0 = _gerar(importado, tmp_path / "b", emails_html=False)
    assert r0["emails_html"] == 0 and r1["emails_html"] >= 1
    texto = (com / "dados/emails/h0.js").read_text(encoding="utf-8")
    assert "original:" in texto and "<script" not in texto
    assert "original:" not in (com / "dados/emails/b0.js").read_text(encoding="utf-8")
    assert "dados/emails/h0.js" in (com / "dados/emails.js").read_text(encoding="utf-8")
    assert not list(sem.glob("dados/emails/h*.js"))


def test_previa_conta_os_emails(importado, visualizador):  # noqa: F811
    conn, *_ = importado
    p = pt.previa(conn, modulos=["emails"])
    assert p["emails"] == 5 and any("e-mail(s) vão no módulo E-mails" in a for a in p["avisos"])
    sem = pt.previa(conn, modulos=["conversas"])
    assert sem["emails"] == 0 and sem["emails_no_recorte"] == 5


def test_sem_email_no_recorte_o_modulo_nao_entra(importado, visualizador, tmp_path):  # noqa: F811
    conn, *_ = importado
    from kinsight.casos import ConfigCaso

    # o recorte pede uma data em que não há e-mail: o módulo sai e, sem mais nada, não há pacote
    r = Recorte(de="1999-01-01", ate="1999-01-02", camadas=[])
    assert any("módulo E-mails não entra" in a for a in pt.previa(conn, modulos=["emails"], recorte=r)["avisos"])
    with pytest.raises(ValueError, match="Nenhum e-mail"):
        pt.gerar(conn, ConfigCaso(nome="Caso"), tmp_path / "x", usuario="u", modulos=["emails"], recorte=r)


def test_leia_me_conta_os_emails(importado, visualizador, tmp_path):  # noqa: F811
    _, pasta, _ = _gerar(importado, tmp_path)
    texto = (pasta / "LEIA-ME.html").read_text(encoding="utf-8")
    assert "5 e-mail(s) abrem em <b>E-mails</b>" in texto and ".eml em <code>emails/</code>" in texto
    assert "Sem a página de conversas" in texto


def test_analise_ainda_abre_o_item_do_email(importado, visualizador, tmp_path):  # noqa: F811
    """Com o Explorador, a Análise lê o item completo nos arquivos da conversa: os de e-mail seguem gravados, mas a
    lista do leitor não os traz."""
    _, pasta, _ = _gerar(importado, tmp_path, modulos=["emails", "explorador"])
    assert _lista_base(pasta)["frag"]["ids"] == []
    assert list((pasta / "dados" / "conversas").glob("*.js"))


def test_so_emails_num_caso_com_conversas_nao_leva_mais_nada(midias, visualizador, com_minis, tmp_path):  # noqa: F811
    conn, cc = midias
    _importar(conn, gerar_ufdr_emails(tmp_path / "u"), tmp_path / "midia-emails")
    assert pt.previa(conn, modulos=["conversas"], midia="originais")["arquivos"] > 0  # o caso tem mídia
    p = pt.previa(conn, modulos=["emails"], midia="originais")
    assert (p["itens"], p["arquivos"], p["emails"]) == (0, 0, 5)
    r = pt.gerar(conn, cc, tmp_path / "s", usuario="u", modulos=["emails"], midia="originais")
    pasta = Path(r["pasta"])
    assert (r["itens"], r["conversas"], r["emails"]) == (0, 0, 5)
    # a única mídia é a dos anexos de e-mail: nada das conversas
    assert r["arquivos_copiados"] == r["emails_anexos"] == len(list(pasta.glob("midia/*")))
    assert not list(pasta.glob("dados/conversas/*"))
    assert not any(
        "só as mídias" in x for x in json.loads((pasta / "manifesto.json").read_text())["recorte"]["descricao"]
    )


def _mensagens(pasta: Path) -> list[dict]:
    saida = []
    for arq in sorted(pasta.glob("dados/emails/b*.js")):
        for dados in _js(pasta, arq.relative_to(pasta).as_posix()).values():
            saida += [m for chave, f in dados.items() if not chave.startswith("original:") for m in f["mensagens"]]
    return saida


def _gerar_apple(conn, caso, tmp_path, **kw):
    from kinsight.casos import ler_config

    kw.setdefault("modulos", ["emails"])
    r = pt.gerar(conn, ler_config(conn, caso.slug), tmp_path, usuario="u", **kw)
    return Path(r["pasta"]), r


def test_anexos_e_eml_vao_por_padrao_e_conferidos(lido, conn, caso, visualizador, tmp_path):  # noqa: F811
    pasta, r = _gerar_apple(conn, caso, tmp_path / "a")
    msgs = _mensagens(pasta)
    anexos = [a for m in msgs for a in m["anexos"] if a["tem_arquivo"]]
    assert anexos and r["emails_anexos"] == len(anexos)
    copiados = [(pasta / a["arquivo"]).read_bytes() for a in anexos]
    assert PDF in copiados and PNG in copiados
    com_eml = [m for m in msgs if m["eml"]]
    assert com_eml and r["emails_eml"] == len(com_eml)
    for m in com_eml:
        assert hashlib.sha256((pasta / m["eml"]).read_bytes()).hexdigest().lower() == m["sha256"].lower()
    assert _verificar(pasta).returncode == 0
    p = pt.previa(conn, modulos=["emails"])
    assert (p["emails_anexos"], p["emails_eml"]) == (r["emails_anexos"], r["emails_eml"])
    sem = pt.previa(conn, modulos=["emails"], emails_eml=False)
    reais = sum((pasta / m["eml"]).stat().st_size for m in com_eml)
    assert p["bytes_midia"] - sem["bytes_midia"] == reais  # a estimativa de espaço conta o .eml


def _duplicar(conn, tabela: str, chave: str, valor: int, **trocas) -> int:
    linha = dict(conn.execute(f"SELECT * FROM {tabela} WHERE {chave} = ?", (valor,)).fetchone())
    linha.pop("id", None)
    linha |= trocas
    colunas, marcas = ", ".join(linha), ", ".join("?" * len(linha))
    return conn.execute(f"INSERT INTO {tabela} ({colunas}) VALUES ({marcas})", list(linha.values())).lastrowid


def test_copia_em_outra_conta_leva_o_proprio_eml(lido, conn, caso, visualizador, tmp_path):  # noqa: F811
    """E-mail recebido em duas contas virava uma mensagem e só o .eml da primeira ia."""
    a = conn.execute("SELECT item_id FROM emails WHERE so_cabecalho = 0 ORDER BY item_id LIMIT 1").fetchone()[0]
    outra = conn.execute("INSERT INTO contas (numero, app) VALUES ('icloud:outra', 'email')").lastrowid
    conn.execute("UPDATE audios SET msg_uid = '<mesmo@teste>' WHERE id = ?", (a,))
    b = _duplicar(conn, "audios", "id", a, conta_id=outra, origem_id="copia-na-outra-conta")
    _duplicar(conn, "emails", "item_id", a, item_id=b)
    conn.commit()
    pasta, r = _gerar_apple(conn, caso, tmp_path / "e")
    msg = next(m for m in _mensagens(pasta) if len(m["copias"]) == 2)
    assert sorted(c["eml"] for c in msg["copias"]) == sorted(f"emails/{i}.eml" for i in (a, b))
    assert all((pasta / c["eml"]).is_file() for c in msg["copias"])
    assert r["emails_eml"] == pt.previa(conn, modulos=["emails"])["emails_eml"] == len(list(pasta.glob("emails/*.eml")))


def test_anexos_e_eml_desligados(lido, conn, caso, visualizador, tmp_path):  # noqa: F811
    pasta, r = _gerar_apple(conn, caso, tmp_path / "b", emails_anexos=False, emails_eml=False)
    msgs = _mensagens(pasta)
    assert (r["emails_anexos"], r["emails_eml"]) == (0, 0)
    assert not any(a["tem_arquivo"] for m in msgs for a in m["anexos"]) and not any(m["eml"] for m in msgs)
    assert not list(pasta.glob("midia/*")) and not list(pasta.glob("emails/*"))


def test_pacote_com_senha_nao_deixa_anexo_nem_eml_a_mostra(lido, conn, caso, visualizador, tmp_path):  # noqa: F811
    pasta, r = _gerar_apple(conn, caso, tmp_path / "c", senha="segredo-123", midia="nenhuma")
    assert (r["emails_anexos"], r["emails_eml"]) == (0, 0)
    assert not list(pasta.glob("midia/*")) and not list(pasta.glob("emails/*"))


def test_anexo_que_o_navegador_executaria_vai_com_nome_inerte():
    from kinsight.export.leitor.pacote import sufixo_inerte

    assert sufixo_inerte(".pdf") == ".pdf" and sufixo_inerte(".html") == ".html.txt"
    assert sufixo_inerte(".svg") == ".svg.txt" and sufixo_inerte(".exe") == ".exe.bin"
    assert sufixo_inerte("") == ".bin" and sufixo_inerte(".a b#c") == ".bin"


def test_anexo_sem_extensao_e_nomeado_pelo_conteudo(tmp_path):
    from kinsight.export.leitor.pacote import _nomear_pelo_conteudo

    for nome, mime, conteudo, esperado in (
        ("1_0.bin", None, PNG, "1_0.png"),
        ("2_0.bin", "text/plain", PDF, "2_0.pdf"),  # a assinatura vale mais que o declarado
        ("3_0.bin", "application/octet-stream", b"x", "3_0.bin"),
        ("4_0.bin", "text/plain", b"\r\nOla", "4_0.txt"),
        ("5_0.bin", "message/delivery-status", b"Content-Type: text/plain", "5_0.txt"),
        ("6_0.bin", "multipart/mixed", b"Content-Type: x", "6_0.txt"),
        ("7_0.bin", "text/plain", b"AC\x00\x01", "7_0.bin"),
    ):
        (tmp_path / nome).write_bytes(conteudo)
        cp = {"arquivo": nome}
        _nomear_pelo_conteudo(tmp_path, cp, mime)
        assert cp["arquivo"] == esperado and (tmp_path / esperado).read_bytes() == conteudo


def test_previa_do_ufdr_nao_conta_eml(importado, conn):  # noqa: F811
    assert pt.previa(conn, modulos=["emails"])["emails_eml"] == 0


def test_analise_do_pacote_abre_o_mesmo_arquivo_do_anexo(lido, conn, caso, visualizador, tmp_path):  # noqa: F811
    """Com o Explorador, o item de e-mail abre pela Análise: o arquivo da conversa aponta para a cópia do anexo."""
    pasta, _ = _gerar_apple(conn, caso, tmp_path / "d", modulos=["explorador", "emails"])
    gravado = "".join(p.read_text(encoding="utf-8") for p in sorted(pasta.glob("dados/conversas/*.js")))
    copias = {a["arquivo"] for m in _mensagens(pasta) for a in m["anexos"] if a["arquivo"]}
    assert copias and all(c in gravado for c in copias)


def test_marcadores_levam_os_ids_dos_emails_e_somem_sem_a_camada(importado, visualizador, tmp_path):  # noqa: F811
    """Quem abre o pacote pode adotar um marcador do analista no navegador: a cópia leva todos os itens dele, e-mails
    inclusive (o cabeçalho do leitor só conta os das conversas). Sem a camada Marcadores, nada disso existe."""
    from kinsight import marcadores as mk
    from kinsight.export.leitor import recorte as rc

    conn, *_ = importado
    ids = [r[0] for r in conn.execute("SELECT item_id FROM emails ORDER BY item_id")]
    mk.aplicar(conn, ids[:2], ["tema-a"], False, "ana")
    mk.aplicar(conn, ids[1:3], ["tema-b"], False, "ana")
    conn.commit()
    _, pasta, _ = _gerar(importado, tmp_path / "com", modulos=["conversas", "emails"])
    esperado = {"tema-a": sorted(ids[:2]), "tema-b": sorted(ids[1:3])}
    base = _lista_base(pasta)
    assert base["marcadores_email"] == esperado
    por = {m["nome"]: m["itens"] for m in _js(pasta, "dados/emails.js")["/portatil/emails/marcadores"]["marcadores"]}
    assert por == esperado  # os dois leitores copiam o mesmo conjunto
    # camada desligada: nem o nome nem os ids vão para o pacote
    sem = [c for c in rc.TODAS if c != "marcadores"]
    _, pasta2, _ = _gerar(importado, tmp_path / "sem", modulos=["conversas", "emails"], recorte=Recorte(camadas=sem))
    assert _lista_base(pasta2)["marcadores_email"] == {}
    assert _js(pasta2, "dados/emails.js")["/portatil/emails/marcadores"]["marcadores"] == []


def test_marcadores_do_leitor_e_do_explorador_dao_o_mesmo_conjunto_de_itens(importado, visualizador, tmp_path):  # noqa: F811
    """Paridade Análise × Leitor: para cada marcador, itens do cabeçalho + e-mails = linhas do Explorador com ele."""
    from kinsight import marcadores as mk
    from tests.test_portatil_explorador import _tabela

    conn, *_ = importado
    ids = [r[0] for r in conn.execute("SELECT item_id FROM emails ORDER BY item_id")]
    mk.aplicar(conn, ids[:2], ["tema-a"], False, "ana")
    conn.commit()
    _, pasta, _ = _gerar(importado, tmp_path, modulos=["conversas", "emails", "explorador"])
    base = _lista_base(pasta)
    meta, t = _tabela(pasta)
    for i, nome in enumerate(meta["marcadores"]):
        explorador = {id_ for id_, m in zip(t["id"], t["marc"], strict=True) if i in m}
        leitor = {x for m in base["marcadores"] if m["nome"] == nome for x in m["itens"]} | set(
            base["marcadores_email"].get(nome, [])
        )
        assert leitor == explorador and explorador
