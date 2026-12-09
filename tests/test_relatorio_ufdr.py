"""Relatório de caso com mensagens (Etapa 7 do UFDR): itens citados com referência de origem (dados sintéticos)."""

from __future__ import annotations

import json
import re

import pytest
from openpyxl import load_workbook

from kinsight.casos import ler_config
from kinsight.entidades.resolucao import ConsultaIA
from kinsight.export import relatorio as rel
from kinsight.export.relatorio.coleta import coletar
from kinsight.ingest import sha256_arquivo
from kinsight.llm.provedores import Resposta
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import planejar
from kinsight.sintese import dossie, fatos, fios
from kinsight.sintese.base import conversas_com_material, material
from tests.test_mensagens_ia import OCR, FalsoMsgs, caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio import _texto_docx
from tests.test_sintese import IAFalsa, analisado  # noqa: F401 — fixture


class IAFalsaMsgs(IAFalsa):
    """Como a IAFalsa, mas lê as linhas de fatos com tipo e remetente ("· relevância 3 · mensagem · …: texto")."""

    def _gerar(self, mensagens, schema, nome_schema, **_):
        if nome_schema == "fatos":
            user = mensagens[-1]["content"]
            linhas = re.findall(r"\[ref (\d+)\] .*? · relevância \d · [^:]*: (.*)", user)
            dados = {
                "fatos": [
                    {
                        "tipo": "transacao",
                        "descricao": "Pagamento combinado",
                        "quando": "",
                        "valor": "",
                        "partes": [],
                        "ref": int(a),
                        "trecho": t[:10],
                    }
                    for a, t in linhas
                ]
            }
            return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=5, modelo="falso")
        return super()._gerar(mensagens, schema, nome_schema)


@pytest.fixture
def ufdr_sintetizado(caso_msgs):  # noqa: F811
    conn = caso_msgs
    Analisador(conn, FalsoMsgs(), ler_config(conn)).executar(planejar(conn))
    ia = ConsultaIA(conn, IAFalsaMsgs(), "sintese_ia")
    for cid in conversas_com_material(conn):
        m = material(conn, cid)
        fatos.extrair(conn, ia, m, "b")
        dossie.gerar(conn, ia, m, "b")
    fios.consolidar(conn)
    return conn, ler_config(conn).model_copy(update={"procedimento": "IP 0000/2026"})


def test_pacote_ufdr(ufdr_sintetizado, tmp_path):
    conn, cc = ufdr_sintetizado
    r = rel.gerar(conn, cc, "Caso UFDR", tmp_path, usuario="ana")
    pasta = tmp_path / r["nome"]
    assert r["mensagens"] and r["copias_divergentes"] == 0
    assert (pasta / "arquivos").is_dir() and not (pasta / "audios").exists()
    for ln in (pasta / "SHA256SUMS").read_text().splitlines():
        h, nome = ln.split("  ", 1)
        assert sha256_arquivo(pasta / nome) == h
    man = json.loads((pasta / "manifesto.json").read_text())
    assert "audios_copiados" not in man and man["itens_copiados"]
    assert all(c["confere"] for cs in man["itens_copiados"].values() for c in cs if c["sha256_copia"])
    assert man["aparelhos"] and {m["tipo"] for m in man["motores_extracao"]} >= {"ocr", "descricao"}
    por_tipo = man["conteudo"]["itens_citados_por_tipo"]
    assert por_tipo.get("texto") and por_tipo.get("imagem") and por_tipo.get("audio")
    apagada = conn.execute("SELECT id FROM audios WHERE msg_uid = 'KEYDEL'").fetchone()[0]
    assert apagada in coletar(conn, cc, "x").audios and man["conteudo"]["itens_apagados_citados"] == 1
    assert r["fatos"] >= 1

    texto = _texto_docx(pasta / "relatorio.docx")
    for trecho in (
        "Relatório de análise de mensagens e áudios",
        "Anexo I — Itens citados",
        "IP 0000/2026",
        "lidos do relatório de extração (UFDR)",
        "ID do item no relatório (UFDR)",
        "ID da mensagem no aplicativo",
        "KEYDEL",
        "msgstore.db",
        "[APAGADO — RECUPERADO]",
        "APAGADO (recuperado)",
        "titular da conta",
        "mensagem ENCAMINHADA",
        "Texto na imagem (OCR) (tesseract:5",
        OCR,
        "Descrição automática por IA",
        "não vale como citação",
        "No UFDR:",
        "hash confere com a extração",
        "Texto das mídias",
        "Aparelhos (dados do relatório de extração)",
        "sem item de apoio",
        "Vou entregar amanhã",
    ):
        assert trecho in texto, trecho
    for fora in ("extraídos pelo IPED", "não é identificado neste material", "Anexo I — Áudios citados"):
        assert fora not in texto, fora

    wb = load_workbook(pasta / "relatorio.xlsx")
    assert "Itens citados" in wb.sheetnames and "Áudios citados" not in wb.sheetnames
    ws = wb["Itens citados"]
    cab = [c.value for c in ws[1]]
    for col in (
        "tipo",
        "remetente",
        "apagado_recuperado",
        "id_item_ufdr",
        "id_mensagem_app",
        "lido_de",
        "fonte_sha256",
        "anexos",
        "copias",
        "conteudo",
        "descricao_por_ia_nao_citavel",
        "contexto_nao_citado",
    ):
        assert col in cab, col
    assert ws.max_row == r["audios_citados"] + 1
    assert "item" in [c.value for c in wb["Fatos"][1]]


def test_contexto_e_referencia(ufdr_sintetizado):
    conn, cc = ufdr_sintetizado
    d = coletar(conn, cc, "x")
    assert d.mensagens
    img = next(a for a in d.audios.values() if a["tipo"] == "imagem")
    rotulos = [b["rotulo"] for b in img["conteudo"]]
    assert "Texto na imagem (OCR)" in rotulos and "Descrição automática por IA" in rotulos
    assert next(b for b in img["conteudo"] if b.get("ia"))["motor"] == "ollama:visao"
    ref = dict(img["origem_ref"])
    assert ref["SHA-256 da fonte"] and ref["ID do item no relatório (UFDR)"] != "—"
    assert img["anexos"] and img["anexos"][0]["membro"]
    # Contexto: vizinhos da mesma conversa, sem o próprio item, no máximo 3 de cada lado.
    com_ctx = [a for a in d.audios.values() if a["contexto"]["antes"] or a["contexto"]["depois"]]
    assert com_ctx
    for a in com_ctx:
        lados = a["contexto"]["antes"] + a["contexto"]["depois"]
        assert len(a["contexto"]["antes"]) <= 3 and len(a["contexto"]["depois"]) <= 3
        assert a["id"] not in {c["id"] for c in lados}
        assert all(
            conn.execute("SELECT conversa_id FROM audios WHERE id = ?", (c["id"],)).fetchone()[0] == a["conversa_id"]
            for c in lados
        )


def test_prompts_da_sintese(ufdr_sintetizado):
    conn, _ = ufdr_sintetizado
    m = material(conn, conversas_com_material(conn)[0])
    assert m.mensagens
    msgs = dossie._pedido(m, m.itens, "b", None)
    assert msgs[0]["content"] == dossie.SISTEMA_MSG.format(briefing="b") and "## Itens relevantes" in msgs[1]["content"]
    assert fatos.mensagens(m, m.itens, "b")[0]["content"] == fatos.SISTEMA_MSG.format(briefing="b")


def test_prompts_da_sintese_iped_nao_mudam(analisado):  # noqa: F811
    mi = material(analisado, conversas_com_material(analisado)[0])
    assert not mi.mensagens
    assert dossie._pedido(mi, mi.itens, "b", None)[0]["content"] == dossie.SISTEMA.format(briefing="b")
    assert fatos.mensagens(mi, mi.itens, "b")[0]["content"] == fatos.SISTEMA.format(briefing="b")


def test_previa_ufdr(ufdr_sintetizado):
    from kinsight.tarefas.operacoes.entregas import GerarRelatorio, ParamsRelatorio

    conn, cc = ufdr_sintetizado
    pv = GerarRelatorio().prever(ParamsRelatorio(), conn, cc)
    assert pv["mensagens"] and pv["por_tipo"]["imagem"] >= 1 and pv["arquivos"] >= 1 and pv["apagados"] >= 1
