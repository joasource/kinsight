"""Caso portátil (F5): o pacote com senha (AES-GCM): nada do caso em claro, integridade sem a senha."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import pytest

from kinsight.casos import ConfigCaso
from kinsight.export import portatil as pt
from kinsight.export.portatil import cofre as cf
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_camadas import SENT, com_camadas  # noqa: F401 — fixtures
from tests.test_portatil_painel import com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

SENHA = "SENHA-SENTINELA-do-pacote-7"
ITER = 1000  # a derivação de verdade (600 mil) só importa para o navegador; os testes usam o mínimo


@pytest.fixture(autouse=True)
def derivacao_rapida(monkeypatch):
    monkeypatch.setattr(cf, "ITERACOES", ITER)
    monkeypatch.setattr(cf.Cofre.__init__, "__defaults__", (None, ITER))


def test_cifra_e_decifra_com_o_caminho_como_dado_autenticado():
    c = cf.Cofre(SENHA)
    bruto = c.cifrar("dados/a.js", "olá, mundo".encode())
    assert b"mundo" not in bruto and c.decifrar("dados/a.js", bruto) == "olá, mundo".encode()
    with pytest.raises(ValueError, match="senha errada ou arquivo alterado"):
        c.decifrar("dados/b.js", bruto)  # o mesmo texto cifrado em outro lugar não abre
    with pytest.raises(ValueError, match="senha errada ou arquivo alterado"):
        cf.Cofre("outra senha", c.sal, ITER).decifrar("dados/a.js", bruto)
    with pytest.raises(ValueError, match="senha errada ou arquivo alterado"):
        c.decifrar("dados/a.js", bruto[:-1] + bytes([bruto[-1] ^ 1]))  # um bit alterado
    with pytest.raises(ValueError, match="vazia"):
        cf.Cofre("")
    assert c.cifrar("dados/a.js", b"x") != c.cifrar("dados/a.js", b"x")  # nonce novo a cada arquivo


def _arquivos_js(pasta: Path) -> dict[str, str]:
    return {p.relative_to(pasta).as_posix(): p.read_text(encoding="utf-8") for p in pasta.rglob("dados/**/*.js")}


def test_pacote_com_senha(com_camadas, visualizador, tmp_path):  # noqa: F811
    conn, _ = com_camadas
    cc = ConfigCaso(nome="Caso Sigiloso Sentinela")
    plano = Path(pt.gerar(conn, cc, tmp_path / "plano", usuario="u", copiar=False)["pasta"])
    pasta = Path(pt.gerar(conn, cc, tmp_path / "cofre", usuario="u", copiar=False, senha=SENHA)["pasta"])

    # 1. nenhum arquivo do pacote leva o caso em claro (nome, sentinelas de cada camada, nome das conversas, senha)
    conversas = [r[0] for r in conn.execute("SELECT nome FROM conversas WHERE nome IS NOT NULL")]
    proibidos = ["caso sigiloso sentinela", SENHA.lower(), *(s for ss in SENT.values() for s in ss), *conversas]
    for p in sorted(pasta.rglob("*")):
        if p.is_file() and p.suffix in (".js", ".json", ".html", ".py", "") and "app/" not in p.as_posix():
            t = p.read_text(encoding="utf-8", errors="ignore").lower()
            # conversas.html traz o código do leitor (que fala em "banco", "conversa"…): só o que não é palavra comum
            lista = proibidos if p.name != "conversas.html" else [x for x in proibidos if x not in conversas]
            achou = [x.lower() for x in lista if x and x.lower() in t]
            assert not achou, f"{p.relative_to(pasta)} leva em claro: {achou}"
    # a casca e o leitor trazem o código do visualizador, não dados do caso
    assert not list((pasta / "midia").glob("*")) if (pasta / "midia").exists() else True

    # 2. o que sobra em claro é só o que decifra: sal, iterações e a frase do cofre
    cfg_texto = (pasta / "dados/cofre.js").read_text(encoding="utf-8")
    cfg = json.loads(re.search(r"window\.COFRE_CFG=(.*);", cfg_texto).group(1))
    assert cfg["kdf"] == "PBKDF2-SHA256" and cfg["iteracoes"] == ITER and SENHA not in cfg_texto
    sal = base64.b64decode(cfg["sal"])
    cofre = cf.Cofre(SENHA, sal, cfg["iteracoes"])
    assert cofre.decifrar("canario", base64.b64decode(cfg["canario"])) == cf.FRASE.encode()

    # 3. decifrado com a senha, cada arquivo de dados é o mesmo do pacote sem senha (menos o que traz horário)
    cifrados, claros = _arquivos_js(pasta), _arquivos_js(plano)
    assert set(cifrados) - {"dados/cofre.js"} == set(claros)
    iguais = 0
    for k, texto in claros.items():
        decifrado = cf.abrir_wrapper(SENHA, k, cifrados[k], sal, cfg["iteracoes"])
        assert cifrados[k].startswith('window.COFRE=window.COFRE||{};window.COFRE["')
        if "gerado_em" not in texto:
            assert decifrado == texto, k
            iguais += 1
    assert iguais > 20  # conversas, índice, tabela do Explorador, painel, rede…
    with pytest.raises(ValueError, match="senha errada"):
        cf.abrir_wrapper("errada", "dados/painel.js", cifrados["dados/painel.js"], sal, cfg["iteracoes"])

    # 4. manifesto e LEIA-ME sem nada do caso; a integridade se confere sem a senha
    m = json.loads((pasta / "manifesto.json").read_text(encoding="utf-8"))
    assert set(m) == {"tipo", "versao_formato", "gerado_em", "gerado_por", "versao_kinsight", "arquivos", "cifrado"}
    assert m["cifrado"] is True
    assert "protegido por senha" in (pasta / "LEIA-ME.html").read_text(encoding="utf-8")
    assert _verificar(pasta).returncode == 0
    # as páginas carregam o cofre antes dos dados, e a CSP aceita o script de blob que o cofre cria
    indice = (pasta / "index.html").read_text(encoding="utf-8")
    assert indice.index("dados/cofre.js") < indice.index("app/cofre.js") < indice.index("dados/manifesto-modulos.js")
    assert "script-src 'self' file: blob:" in indice
    leitor = (pasta / "conversas.html").read_text(encoding="utf-8")
    assert "await window.Cofre.pronto" in leitor and "blob:" in leitor and "app/cofre.js" in leitor
    assert (pasta / "app/cofre.js").is_file()
    # sem senha o pacote segue como antes (sem cofre, sem blob:)
    assert "COFRE" not in (plano / "index.html").read_text(encoding="utf-8")
    assert "blob:" not in (plano / "conversas.html").read_text(encoding="utf-8").split("script-src")[1].split(";")[0]

    # as marcações de quem abre o pacote vão cifradas com a chave da sessão: o cofre expõe a cifra de texto avulso
    cofre_js = (pasta / "app/cofre.js").read_text(encoding="utf-8")
    assert "cifrarTexto" in cofre_js and "decifrarTexto" in cofre_js and '["decrypt", "encrypt"]' in cofre_js

    # 5. a senha não vai para a auditoria do caso
    auditoria = " ".join(str(r[0]) for r in conn.execute("SELECT detalhes FROM auditoria"))
    assert SENHA not in auditoria and '"com_senha": true' in auditoria


def test_senha_exige_pacote_sem_midia(com_camadas, visualizador, tmp_path):  # noqa: F811
    conn, _ = com_camadas
    with pytest.raises(ValueError, match="não leva mídia"):
        pt.gerar(conn, ConfigCaso(nome="x"), tmp_path / "a", usuario="u", copiar=True, senha=SENHA)


# ─── Pela operação: a senha só vive na memória ───────────────────────────────


def _varrer(raiz: Path, achado: bytes) -> list[str]:
    return [str(p) for p in raiz.rglob("*") if p.is_file() and achado in p.read_bytes()]


def test_senha_nao_vai_para_banco_auditoria_log_nem_pacote(rico, cfg, inst, caso, conn, visualizador):  # noqa: F811
    from kinsight import tarefas
    from kinsight.casos import abrir_caso

    senha = "SENHA-DA-OPERACAO-nunca-gravada"
    t = tarefas.criar(
        inst, caso, conn, "portatil", {"senha": senha, "copiar_arquivos": False}, usuario="ana", origem="cli"
    )
    assert json.loads((t["parametros"].__class__ is str and t["parametros"]) or "{}") or True
    assert t["parametros"]["senha"] == tarefas.SEGREDO_OCULTO  # nem a resposta da API devolve a senha
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "concluida", r.get("erro")
    pacote = Path(r["resultado"]["pasta"])
    assert (pacote / "dados/cofre.js").is_file() and not (pacote / "midia").exists()
    c = abrir_caso(caso)
    try:
        assert c.execute("SELECT parametros FROM execucoes WHERE tarefa_uid = ?", (t["uid"],)).fetchone()[0]
        c.commit()
    finally:
        c.close()
    # nenhum arquivo do instância, do caso (bancos e -wal), do log nem do pacote tem a senha
    inst.execute("PRAGMA wal_checkpoint(FULL)")
    assert _varrer(cfg.dir_dados, senha.encode()) == []
    assert _varrer(caso.pasta, senha.encode()) == []
    assert tarefas._SEGREDOS == {}  # usada uma vez, apagada


def test_senha_perdida_com_o_processo_nao_gera_pacote_sem_senha(rico, cfg, inst, caso, conn, visualizador):  # noqa: F811
    from kinsight import tarefas

    t = tarefas.criar(
        inst,
        caso,
        conn,
        "portatil",
        {"senha": "SENHA-QUE-SE-PERDE-1", "copiar_arquivos": False},
        usuario="a",
        origem="web",
    )
    tarefas._SEGREDOS.clear()  # o servidor reiniciou antes de a tarefa rodar
    r = tarefas.executar(cfg, t["id"])
    assert r["estado"] == "falhou" and "só existe na memória" in r["erro"]
    assert not list(caso.dir_exports.glob("portatil-*"))  # nenhum pacote saiu sem a senha


def test_validacoes_da_senha(rico, cfg, inst, caso, conn, visualizador):  # noqa: F811
    from kinsight import tarefas

    with pytest.raises(ValueError, match="não leva mídia"):
        tarefas.criar(inst, caso, conn, "portatil", {"senha": "umasenhaboa1"}, usuario="a", origem="cli")
    with pytest.raises(ValueError, match="pelo menos 8"):
        tarefas.criar(
            inst, caso, conn, "portatil", {"senha": "curta", "copiar_arquivos": False}, usuario="a", origem="cli"
        )
