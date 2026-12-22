"""Contrato da API: toda rota GET responde num caso sintético com várias fontes, sem erro de servidor.

Os testes rodam em modo estrito (conftest): campo devolvido por uma rota e não declarado no modelo de resposta
vira erro 500 aqui, em vez de sumir calado da resposta em produção. Esta varredura chama todas as rotas GET
do contrato (web/openapi.json), com os parâmetros de caminho tirados do próprio caso.

``KINSIGHT_FOTO_CONTRATO=<arquivo.json>`` grava as respostas JSON, para comparar antes × depois de mexer
nos modelos (prova de que a resposta não mudou).
"""

from __future__ import annotations

import json
import os
import re
import socket
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.db import now_iso
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr
from tests.test_produtos_admin import cheio  # noqa: F401 — fixture
from tests.ufdr_sintetico import gerar_ufdr

CONTRATO = Path(__file__).resolve().parents[1] / "web" / "openapi.json"

# Parâmetro de caminho → tabela do caso de onde sai um id que existe (sem linha: id inexistente, espera 404).
TABELAS = {
    "audio_id": "audios",
    "conversa_id": "conversas",
    "anexo_id": "anexos",
    "foto_id": "fotos_perfil",
    "entidade_id": "entidades",
    "voz_id": "vozes",
    "rosto_id": "rostos",
    "grupo_id": "rosto_grupos",
    "busca_id": "rosto_buscas",
    "bloco_id": "analise_blocos",
    "tema_id": "temas",
    "amostra_id": "ref_amostras",
    "experimento_id": "ref_experimentos",
    "termo_id": "glossario",
}
FIXOS = {"tabela": "audios", "id_": "1", "n": "0", "seq": "0", "sha": "0" * 64, "op_id": "1", "arquivo": "x"}
# Arquivos, fluxos e o que fala com serviços de fora (LLM): fora da varredura.
FORA = {
    "/api/tarefas/{tid}/eventos",
    "/api/llm/perfis/{nome}/detectar",
}


@pytest.fixture
def api_rico(rico, cfg, inst, caso, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario

    def sem_rede(*_a, **_k):
        raise ConnectionRefusedError("rede desligada nos testes de contrato")

    monkeypatch.setattr(socket.socket, "connect", sem_rede)

    conn = rico
    ufdr = gerar_ufdr(tmp_path / "u1")
    fid = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', 'Celular', ?, ?)",
        (str(ufdr), now_iso()),
    ).lastrowid
    ingerir_ufdr(conn, ufdr, fonte_id=fid, pasta_midia=tmp_path / "m1", timezone="America/Sao_Paulo", gap_sessao_min=60)
    conn.commit()
    # Uma fonte do retorno da Apple (pasta de zips, sem itens) no caso: nenhuma rota pode supor que fonte é arquivo.
    from tests.apple_sintetico import gerar_retorno

    ta = tarefas.criar(
        inst,
        caso,
        conn,
        "importar_apple",
        {"pasta": str(gerar_retorno(tmp_path / "apple"))},
        usuario="admin",
        origem="cli",
    )
    assert tarefas.executar(cfg, ta["id"])["estado"] == "concluida"
    t = tarefas.criar(inst, caso, conn, "agrupar_vozes", {}, usuario="admin", origem="cli")
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app(despachar=False)) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        yield c, conn, inst, caso, t["id"]


def _valores(nome: str, esquema: dict, conn, inst, caso, tid: int) -> list[str]:
    if "enum" in esquema:
        return list(esquema["enum"])
    if nome in TABELAS:
        r = conn.execute(f"SELECT min(id) FROM {TABELAS[nome]}").fetchone()[0]
        return [str(r if r is not None else 999999)]
    if nome == "tid":
        return [str(tid)]
    if nome == "slug":
        return [caso.slug]
    if nome == "uid":
        return [str(inst.execute("SELECT min(id) FROM usuarios").fetchone()[0])]
    if nome == "chave":
        return ["todos-video", "todos-imagem", "todos-documento"]
    if nome == "numero":
        return [conn.execute("SELECT numero FROM contas ORDER BY id").fetchone()[0]]
    return [FIXOS.get(nome, "x")]


def _chamadas(conn, inst, caso, tid: int):
    paths = json.loads(CONTRATO.read_text(encoding="utf-8"))["paths"]
    for path, ops in sorted(paths.items()):
        op = ops.get("get")
        if not op or path in FORA:
            continue
        params = [p for p in op.get("parameters", []) if p.get("required")]
        urls = [(path, {})]
        for p in params:
            vals = _valores(p["name"], p.get("schema", {}), conn, inst, caso, tid)
            novas = []
            for url, query in urls:
                for v in vals:
                    if p["in"] == "path":
                        novas.append((re.sub(r"{" + p["name"] + r"(:\w+)?}", v, url), query))
                    else:
                        novas.append((url, query | {p["name"]: v}))
            urls = novas
        yield path, urls


def test_todas_as_rotas_get_respondem(api_rico):
    c, conn, inst, caso, tid = api_rico
    foto, chamadas = {}, 0
    for _modelo, urls in _chamadas(conn, inst, caso, tid):
        for url, query in urls:
            r = c.get(url, params=query)  # erro de servidor (incl. campo fora do modelo) sobe como exceção
            chamadas += 1
            assert r.status_code < 500, (url, r.status_code, r.text[:300])
            if r.headers.get("content-type", "").startswith("application/json"):
                foto[url + ("?" + "&".join(f"{k}={v}" for k, v in query.items()) if query else "")] = [
                    r.status_code,
                    r.json(),
                ]
    assert chamadas > 100
    if destino := os.environ.get("KINSIGHT_FOTO_CONTRATO"):
        Path(destino).write_text(json.dumps(foto, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def test_modelos_de_resposta_com_nome_unico():
    """Dois modelos com o mesmo nome viram ``kinsight__api__...`` no contrato e quebram os apelidos de types.ts."""
    nomes = json.loads(CONTRATO.read_text(encoding="utf-8"))["components"]["schemas"]
    assert not [n for n in nomes if n.startswith("kinsight__api__respostas")]


def test_contrato_acoes_do_admin(api, cheio):  # noqa: F811
    """Ações do controle do admin pela API, uma de cada (os outros testes chamam as funções direto): a resposta de
    cada uma passa pelo modelo em modo estrito. O caso sintético não tem operações do admin para conferir."""
    c = cheio
    c.execute(
        "INSERT INTO avaliacoes_transcricao(nome, audio_id, estrato, versao_1, versao_2, ordem, criado_em) "
        "VALUES ('cega', 1, 'aleatorio', 'iped', 'w', 1, ?)",
        (now_iso(),),
    )
    c.commit()

    def ok(r):
        assert r.status_code == 200, r.text[:300]
        return r.json()

    um = lambda sql: c.execute(sql).fetchone()[0]  # noqa: E731
    ok(api.post("/api/admin/modo", json={"senha": "senha-forte-123", "motivo": "conferência do contrato"}))
    assert ok(api.post("/api/admin/modo/motivo", json={"motivo": "outro motivo"}))["motivo"] == "outro motivo"

    base = "/api/admin/acervo"
    conv1, conv5 = um("SELECT conversa_id FROM audios WHERE id=1"), um("SELECT conversa_id FROM audios WHERE id=5")
    assert ok(api.post(f"{base}/audios/marcacoes", json={"ids": [1, 2], "etiquetas": True}))["removidos"] == {
        "etiquetas": 2
    }
    assert ok(api.post(f"{base}/audios/mover", json={"ids": [1], "conversa_id": conv5}))["movidos"] == 1
    ok(api.post(f"{base}/participantes/5532922222222/numero", json={"novo": "+55 32 93333-3333"}))
    ok(api.post(f"{base}/transcricoes/versoes/w/apagar", json={}))
    ok(api.post(f"{base}/transcricoes/avaliacoes/cega/apagar", json={}))
    assert ok(api.post(f"{base}/conversas/{conv5}/fundir", json={"destino": conv1}))["movidos"] >= 1
    ok(api.post(f"{base}/participantes/5532933333333/apagar", json={}))
    conta = um("SELECT conta_id FROM audios WHERE conta_id IS NOT NULL")
    ok(api.post(f"{base}/contas/{conta}/apagar", json={}))
    ok(api.post(f"{base}/conversas/{um('SELECT conversa_id FROM audios')}/apagar", json={}))

    prod = "/api/admin/produtos"
    ok(api.post(f"{prod}/analises/1/apagar", json={"com_resultados": True}))
    ok(api.post(f"{prod}/sintese/zerar", json={}))
    ok(api.post(f"{prod}/vozes/zerar", json={"com_vetores": True}))
    ok(api.post(f"{prod}/rostos/zerar", json={}))
    ok(api.post(f"{prod}/decisoes/entidade_ids/reabrir", json={}))
    ok(api.post(f"{prod}/pix/importacoes/1/apagar", json={}))

    b = ok(api.post("/api/admin/backups", json={}))
    assert any(x["arquivo"] == b["arquivo"] and x["existe"] for x in ok(api.get("/api/admin/backups")))
    ok(api.post(f"/api/admin/backups/{b['arquivo']}/apagar", json={}))
    pend = ok(api.get("/api/admin/pendencias"))
    ok(api.post(f"/api/admin/pendencias/{pend[0]['id']}/resolver"))

    ops = ok(api.get("/api/admin/operacoes"))
    ok(api.get(f"/api/admin/operacoes/{ops[0]['id']}/conflitos"))
    ok(api.post(f"/api/admin/operacoes/{ops[0]['id']}/desfazer", json={"forcar": True}))
    ok(api.post(f"/api/admin/operacoes/{ops[1]['id']}/apagar-registro", json={}))
    assert ok(api.post("/api/admin/lixeira/esvaziar", json={}))["descartadas"] >= 1
    assert ok(api.post("/api/admin/auditoria/contar", json={}))["registros"] >= 1
    ok(api.post("/api/admin/auditoria/apagar", json={}))

    # Instância: uma operação (auditoria apagada), desfeita e com o registro apagado; a lixeira esvaziada.
    ok(api.post("/api/usuarios", json={"login": "novo.usuario", "senha": "senha-forte-456"}))
    ok(api.post("/api/admin/instancia/auditoria/apagar", json={"acao": "usuario_criar"}))
    op = ok(api.get("/api/admin/instancia/operacoes"))[0]
    ok(api.get(f"/api/admin/instancia/operacoes/{op['id']}"))
    ok(api.get(f"/api/admin/instancia/operacoes/{op['id']}/conflitos"))
    desfeita = ok(api.post(f"/api/admin/instancia/operacoes/{op['id']}/desfazer", json={}))
    ok(api.post(f"/api/admin/instancia/operacoes/{desfeita['operacao']}/apagar-registro", json={}))
    ok(api.post("/api/admin/instancia/lixeira/esvaziar", json={}))

    ok(api.post("/api/usuarios/minha-senha", json={"atual": "senha-forte-123", "nova": "outra-senha-forte-789"}))


def test_contrato_previas_de_importacao(api_rico, tmp_path):
    """A prévia de cada importação pela rota, conferida com o modelo da operação (modo estrito), num caso que já
    tem IPED e UFDR: a sobreposição com as outras fontes sai completa."""
    import sqlite3

    from tests.apple_sintetico import gerar_retorno
    from tests.ufdr_sintetico import gerar_ufdr_contato

    c, conn, *_ = api_rico
    fid = conn.execute("SELECT id FROM fontes WHERE tipo = 'ufdr'").fetchone()[0]
    base = tmp_path / "transcriptions.db"
    b = sqlite3.connect(base)
    b.execute("CREATE TABLE transcriptions(id TEXT PRIMARY KEY, text TEXT, score REAL)")
    b.execute("INSERT INTO transcriptions VALUES ('0', 'oi', 0.9)")
    b.commit()
    b.close()
    pedidos = [
        ("importar_ufdr", {"ufdr": str(gerar_ufdr_contato(tmp_path / "outro"))}),
        ("importar_ufdr", {"ufdr": str(conn.execute("SELECT caminho FROM fontes WHERE id = ?", (fid,)).fetchone()[0])}),
        ("importar_apple", {"pasta": str(gerar_retorno(tmp_path / "apple"))}),
        ("importar_transcricoes", {"fonte_id": fid, "base": str(base)}),
        ("importar_transcricoes", {"base": str(base)}),
        ("importar_fotos", {"fonte_id": fid}),
        ("completar_membros", {"fonte_id": fid}),
        ("completar_respostas", {"fonte_id": fid}),
        ("importar_arquivos_aparelho", {"fonte_id": fid}),
    ]
    for op, parametros in pedidos:
        r = c.post("/api/operacoes/previa", json={"operacao": op, "parametros": parametros})
        assert r.status_code == 200, (op, parametros, r.text)


def test_contrato_analise_e_entregas(api_rico, cfg, monkeypatch):
    """Prévias de análise, entregas, transcrição, vozes, mídia e rostos pela rota, e a análise e a identificação
    de pessoas como tarefa (IA simulada), conferidas com os modelos das operações (modo estrito)."""
    from kinsight.tarefas.operacoes.analise import llm, pessoas, rede, sintese
    from tests.test_llm import Falso

    # Cada operação procura o provedor no próprio módulo: troca-se em todos os que o usam.
    for modulo in (llm, pessoas, sintese, rede):
        monkeypatch.setattr(modulo, "provedor_da_analise", lambda p, c: Falso())
    c, conn, inst, caso, _ = api_rico
    for op, parametros in [
        ("analise_llm", {}),
        ("indexar_busca", {}),
        ("identificar_pessoas", {"usar_ia": False}),
        ("identificar_pessoas", {}),
        ("sintese", {}),
        ("sintese", {"temas": False}),
        ("relatorio", {}),
        ("leitor", {}),
        ("exportar_markdown", {}),
        ("exportar_markdown", {"destino": "ia_externa", "acervos": ["emails"]}),
        ("transcrever", {"escopo": "todos"}),
        ("adotar_transcricao", {"versao": "iped"}),
        ("agrupar_vozes", {}),
        ("extrair_midia", {"visao": True}),
        ("detectar_rostos", {}),
        ("agrupar_rostos", {}),
    ]:
        r = c.post("/api/operacoes/previa", json={"operacao": op, "parametros": parametros})
        assert r.status_code == 200, (op, parametros, r.text)
    for op, parametros in [("analise_llm", {"reanalisar": True}), ("identificar_pessoas", {"usar_ia": False})]:
        t = tarefas.criar(inst, caso, conn, op, parametros, usuario="admin", origem="cli")
        assert tarefas.executar(cfg, t["id"])["estado"] == "concluida", op


# Rotas JSON sem modelo de resposta, cada uma com o motivo.
SEM_CONTRATO: dict[tuple[str, str], str] = {}


def test_toda_operacao_tem_previa_e_resultado():
    """Operação nova declara ``Resultado`` e, se tem prévia, ``Previa`` (modelos em api/respostas/operacoes)."""
    from kinsight.tarefas.base import operacoes_disponiveis

    ops = operacoes_disponiveis()
    faltam = {op.nome for op in ops if op.Resultado is None or (op.tem_previa and op.Previa is None)}
    assert not faltam, f"Operações sem modelo de prévia ou resultado: {sorted(faltam)}"
    assert not [op.nome for op in ops if op.Previa is not None and not op.tem_previa]


def test_toda_rota_json_tem_contrato():
    """Rota nova que devolve JSON precisa de ``**contrato(Modelo)`` (ou entrar em SEM_CONTRATO com o motivo).
    Arquivos e fluxos (``-> FileResponse``, ``StreamingResponse``…) ficam de fora pelo tipo de retorno."""
    import importlib
    import pkgutil
    import typing

    from fastapi.routing import APIRoute
    from starlette.responses import Response

    from kinsight.api import routes
    from kinsight.api.app import create_app

    rotas = [r for r in create_app(despachar=False).router.routes if isinstance(r, APIRoute)]  # saúde, sobre
    for m in pkgutil.iter_modules(routes.__path__):
        rotas += [r for r in importlib.import_module(f"kinsight.api.routes.{m.name}").router.routes]
    faltam, isentas = [], set()
    for r in rotas:
        if not isinstance(r, APIRoute) or not r.include_in_schema:
            continue
        retorno = typing.get_type_hints(r.endpoint).get("return")
        if isinstance(retorno, type) and issubclass(retorno, Response):
            continue
        for metodo in r.methods:
            if (metodo, r.path) in SEM_CONTRATO:
                isentas.add((metodo, r.path))
            elif 200 not in r.responses and r.response_model in (None, dict, list[dict]):
                faltam.append(f"{metodo} {r.path}")
    assert not faltam, f"Rotas JSON sem contrato: {faltam}"
    assert isentas == set(SEM_CONTRATO), "SEM_CONTRATO tem rota que não existe mais ou já tem contrato"
