"""Busca semântica com modelo de embeddings simulado (dados sintéticos; nenhuma chamada de rede)."""

from __future__ import annotations

import json
import os
import re
import zlib

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from kinsight import semantica, tarefas
from kinsight.auth import criar_usuario
from kinsight.config import Embeddings
from kinsight.db import now_iso

# "Conceitos": palavras diferentes com o mesmo sentido caem na mesma dimensão.
CONCEITOS = [
    {"pix", "pagamento", "transferencia", "dinheiro", "deposito"},
    {"entregar", "encomenda", "levar", "buscar"},
    {"galpao", "reuniao", "deposito"},
]
DIM = 256


class Falso(semantica.ClienteEmbeddings):
    def __init__(self, cfg: Embeddings | None = None, timeout_s: float | None = None):
        self.cfg = cfg or Embeddings()
        self.chamadas: list[list[str]] = []

    def vetores(self, textos):
        self.chamadas.append(list(textos))
        m = np.zeros((len(textos), DIM), np.float32)
        for i, t in enumerate(textos):
            for w in re.findall(r"\w+", semantica_norm(t)):
                dims = [k for k, c in enumerate(CONCEITOS) if w in c] or [3 + zlib.crc32(w.encode()) % (DIM - 3)]
                for k in dims:
                    m[i, k] += 1
        n = np.linalg.norm(m, axis=1, keepdims=True)
        n[n == 0] = 1
        return m / n

    def fechar(self):
        pass


def semantica_norm(t: str) -> str:
    from kinsight.pipeline.analise import normalizar

    return normalizar(t)


def test_dividir_em_trechos():
    assert semantica.dividir("", 5, 1) == []
    assert semantica.dividir("uma frase curta", 5, 1) == [(0, 15)]
    texto = " ".join(f"p{i}" for i in range(12))
    partes = semantica.dividir(texto, 5, 2)
    trechos = [texto[a:b].split() for a, b in partes]
    assert trechos[0] == ["p0", "p1", "p2", "p3", "p4"]
    assert trechos[1][:2] == ["p3", "p4"]  # sobreposição de 2 palavras
    assert trechos[-1][-1] == "p11"  # cobre até o fim


def test_indexacao_incremental(banco):
    cli = Falso()
    r = semantica.indexar(banco, cli, cli.cfg)
    com_texto = banco.execute("SELECT count(*) FROM audios WHERE trim(coalesce(transcricao,'')) != ''").fetchone()[0]
    assert r["indexados"] == com_texto == r["total_indexado"]
    assert r["reaproveitados"] == 1  # "Fala, parceiro" aparece duas vezes: calcula uma
    assert semantica.situacao(banco, cli.cfg)["pendentes"] == 0
    assert semantica.indexar(banco, cli, cli.cfg)["indexados"] == 0
    # mudou uma transcrição: só ela é refeita
    banco.execute(
        "UPDATE audios SET transcricao = 'Deposito feito no banco' WHERE id = "
        "(SELECT id FROM audios WHERE transcricao = 'Pix feito')"
    )
    banco.commit()
    assert semantica.indexar(banco, cli, cli.cfg)["indexados"] == 1
    # outro tamanho de trecho: tudo é refeito
    assert semantica.situacao(banco, Embeddings(palavras_por_trecho=50))["pendentes"] == com_texto


def _id(conn, texto):
    return conn.execute("SELECT id FROM audios WHERE transcricao = ?", (texto,)).fetchone()[0]


def test_busca_por_significado_e_hibrida(banco):
    cli = Falso()
    semantica.indexar(banco, cli, cli.cfg)
    pix, recebi = _id(banco, "Pix feito"), _id(banco, "Recebi o pix")
    # nenhuma das palavras aparece nas transcrições, mas o sentido é o mesmo
    acertos = semantica.buscar(banco, cli, "transferência de dinheiro", "semantica")
    assert {a.audio_id for a in acertos[:2]} == {pix, recebi}
    assert acertos[0].similaridade > acertos[-1].similaridade and not acertos[0].por_palavras
    # o melhor trecho aponta para dentro da transcrição
    t = banco.execute("SELECT transcricao FROM audios WHERE id = ?", (acertos[0].audio_id,)).fetchone()[0]
    assert t[acertos[0].inicio : acertos[0].fim]
    # híbrida: quem também tem a palavra sobe e fica marcado
    h = semantica.buscar(banco, cli, "pix", "hibrida")
    assert {a.audio_id for a in h[:2]} == {pix, recebi} and all(a.por_palavras for a in h[:2])
    # filtros: só os ids permitidos
    assert [a.audio_id for a in semantica.buscar(banco, cli, "pix", "semantica", {recebi})] == [recebi]


def test_parecidos(banco):
    cli = Falso()
    semantica.indexar(banco, cli, cli.cfg)
    pix, recebi = _id(banco, "Pix feito"), _id(banco, "Recebi o pix")
    p = semantica.parecidos(banco, pix, cli.cfg.modelo, 5)
    assert p[0].audio_id == recebi and pix not in {a.audio_id for a in p}


def test_indice_vazio_e_endpoint_remoto(banco):
    with pytest.raises(semantica.IndiceVazio):
        semantica.buscar(banco, Falso(), "pix", "semantica")
    with pytest.raises(ValueError, match="só usa modelos locais"):
        semantica.ClienteEmbeddings(Embeddings(base_url="https://8.8.8.8"))


def test_indexacao_roda_junto_com_analise(cfg, inst, caso, conn):
    """Operações não exclusivas (análise, índice) rodam juntas; as exclusivas continuam sozinhas."""
    inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, origem, pid, criado_em) "
        "VALUES ('x', ?, 'analise_llm', 'análise', '{}', 'executando', 'cli', ?, ?)",
        (caso.id, os.getpid(), now_iso()),
    )
    inst.commit()
    t = tarefas.criar(inst, caso, conn, "reprocessar", {}, usuario="t", origem="web")
    with pytest.raises(tarefas.Ocupado):
        tarefas.executar(cfg, t["id"])
    tarefas.cancelar(inst, t["id"])
    semantica_ok = tarefas.criar(inst, caso, conn, "indexar_busca", {}, usuario="t", origem="web")
    r = tarefas.executar(cfg, semantica_ok["id"])  # sem transcrições no caso: termina sem chamar o modelo
    assert r["estado"] == "concluida", r["erro"]
    assert r["resultado"]["indexados"] == 0


@pytest.fixture
def client(banco, cfg, inst, caso, monkeypatch):
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    monkeypatch.setattr(semantica, "ClienteEmbeddings", Falso)
    from kinsight.api.app import create_app

    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug})
        r = c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}, headers={"X-Kinsight": "1"})
        assert r.status_code == 200, r.text
        yield c


def test_api_busca_semantica(client, banco):
    r = client.get("/api/audios", params={"q": "dinheiro", "modo": "semantica"})
    assert r.status_code == 409 and "indexação" in r.json()["detail"]
    assert client.get("/api/audios/1/parecidos").json()["indice"] is False
    semantica.indexar(banco, Falso(), Embeddings())
    assert client.get("/api/llm/busca").json()["pendentes"] == 0
    d = client.get("/api/audios", params={"q": "dinheiro", "modo": "semantica", "limit": 2}).json()
    assert d["total"] > 2 and len(d["itens"]) == 2
    assert {i["transcricao"] for i in d["itens"]} == {"Pix feito", "Recebi o pix"}
    assert d["itens"][0]["busca"]["por_significado"] and d["itens"][0]["busca"]["similaridade"] > 0
    # os demais filtros continuam valendo
    conta = d["itens"][0]["conta_id"]
    f = client.get("/api/audios", params={"q": "dinheiro", "modo": "hibrida", "contas": str(conta)}).json()
    assert f["itens"] and all(i["conta_id"] == conta for i in f["itens"])
    # busca exata continua a de antes (palavras)
    assert client.get("/api/audios", params={"q": "dinheiro"}).json()["total"] == 0
    pix = d["itens"][0]["id"]
    par = client.get(f"/api/audios/{pix}/parecidos").json()
    assert par["indice"] and par["itens"][0]["transcricao"] in {"Pix feito", "Recebi o pix"}


def test_trecho_no_que_a_ia_leu_da_midia_fica_sem_recorte():
    from kinsight.api.routes.audios import _busca

    legenda = {"transcricao": None, "texto": "legenda curta"}
    assert _busca(semantica.Acerto(1, 0.9, 30, 60), legenda)["inicio"] is None  # caiu no OCR/descrição
    assert _busca(semantica.Acerto(1, 0.9, 0, 60), legenda)["fim"] == len("legenda curta")


def test_consulta_com_tempo_curto_e_aviso_de_fila(monkeypatch):
    """O vetor de uma pergunta não espera o tempo da indexação: com a fila do Ollama presa, segue sem o significado."""
    import httpx

    cli = semantica.ClienteEmbeddings(Embeddings(), semantica.TEMPO_CONSULTA_S)
    assert cli._http.timeout.read == semantica.TEMPO_CONSULTA_S
    assert semantica.ClienteEmbeddings(Embeddings())._http.timeout.read == Embeddings().timeout_s

    def preso(*a, **k):
        raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(cli._http, "post", preso)
    with pytest.raises(semantica.ErroEmbeddings, match="não respondeu em 30 s"):
        cli.vetores(["pix"])


def test_por_palavras_filtra_permitidos_antes_do_corte(monkeypatch):
    """Com o corte em MAX_FTS aplicado antes do filtro, quem tinha filtro estreito ficava sem acertos."""
    import sqlite3

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE audios_fts USING fts5(transcricao, texto, midia)")
    for i in range(1, 11):
        conn.execute("INSERT INTO audios_fts(rowid, texto) VALUES (?, ?)", (i, "galpão " * i))
    monkeypatch.setattr(semantica, "MAX_FTS", 3)
    # os 3 melhores são 10, 9 e 8; o único permitido (1) só aparece depois do corte antigo
    assert semantica.por_palavras(conn, "galpão", {1}) == [1]
    assert len(semantica.por_palavras(conn, "galpão", None)) == 3


def test_palavra_enorme_nao_passa_do_teto():
    texto = "a " + "x" * 9000 + " b"
    partes = semantica.dividir(texto, 200, 40)
    assert [b - a for a, b in partes] == [4000, 4000, len(texto) - 8000]


def test_lote_recusado_por_tamanho_e_dividido_e_o_texto_grande_cortado():
    enviados = []

    def responder(pedido):
        textos = json.loads(pedido.content)["input"]
        if any(len(t) > 1000 for t in textos):
            return httpx.Response(413, text='{"error":"the input length exceeds the context length"}')
        enviados.extend(textos)
        return httpx.Response(200, json={"embeddings": [[float(len(t)), 1.0] for t in textos]})

    cli = semantica.ClienteEmbeddings(Embeddings())
    cli._http = httpx.Client(transport=httpx.MockTransport(responder))
    vetores = cli.vetores(["curto", "y" * 3000, "outro"])
    assert vetores.shape == (3, 2)
    assert [len(t) for t in enviados] == [5, 750, 5]
