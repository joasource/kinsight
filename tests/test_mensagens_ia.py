"""IA com texto (Etapa 6): mensagens, mídias e remetentes na análise, na síntese e na busca (dados sintéticos)."""

from __future__ import annotations

import hashlib
import json
import re

import pytest

from kinsight.casos import Categoria, ler_config
from kinsight.config import PerfilLLM
from kinsight.llm.provedores import Provedor, Resposta
from kinsight.midia import Registro, atualizar_busca, gravar
from kinsight.pipeline.analise import Analisador
from kinsight.pipeline.blocos import planejar
from kinsight.pipeline.conteudo import com_mensagens, trivial
from kinsight.pipeline.prompt import mensagem_bloco, mensagem_sistema
from tests.test_ufdr import _importar
from tests.ufdr_sintetico import gerar_ufdr

OCR = "Comprovante Pix R$ 5.000,00 para Fulano de Tal"
DESCRICAO = "Uma mão segura um maço de cédulas presas por elástico"


@pytest.fixture
def caso_msgs(conn, tmp_path):
    """UFDR sintético + transcrições dos áudios + OCR e descrição por IA da imagem."""
    _importar(conn, gerar_ufdr(tmp_path / "u"), tmp_path / "m")
    conn.execute(
        "UPDATE audios SET transcricao = 'Vou entregar o dinheiro no galpão amanhã cedo', "
        "status_transcricao = 'ok' WHERE id = 3"
    )
    conn.execute(
        "UPDATE audios SET transcricao = 'áudio que o titular só repassou', status_transcricao = 'ok' WHERE id = 4"
    )
    anexo = conn.execute("SELECT id FROM anexos WHERE audio_id = 5").fetchone()[0]
    gravar(conn, anexo, Registro("ocr", "tesseract:5", "ok", OCR))
    gravar(conn, anexo, Registro("descricao", "ollama:visao", "ok", DESCRICAO))
    conn.execute("UPDATE extracoes SET em_uso = 1")
    atualizar_busca(conn)
    conn.execute("UPDATE conversas SET rotulo = 'Contato X' WHERE numero = '5527911111111'")
    conn.commit()
    return conn


def _itens(plano):
    return {i.audio_id: i for c in plano.conversas for b in c.blocos for i in b}


def test_mensagem_trivial():
    for t in ("ok", "Oi, tudo bem?", "kkkkkk", "Bom dia!!", "🙏🙏", "", "tá bom, valeu", "hahaha"):
        assert trivial(t), t
    for t in ("Seu código é 1234", "manda o peixe", "cadê o dinheiro", "Pangaré", "ok 500"):
        assert not trivial(t), t


def test_prompt_de_caso_sem_mensagens_nao_muda():
    """Casos do IPED (só áudios) montam exatamente o mesmo pedido de antes: respostas já obtidas valem."""
    cats = [Categoria(chave="drogas", descricao="Entorpecentes")]
    h = lambda s: hashlib.sha256(s.encode()).hexdigest()  # noqa: E731
    assert h(mensagem_sistema("briefing x", cats)) == "02b69864203a792f02126eb7aee93600eee3abcfae50eabe5330ac19a7f6c337"
    assert (
        h(mensagem_sistema("briefing x", cats, True))
        == "8373aaa8136e93ef9c19032be0398998d9ee3fc8119a4b46cc7b43fbec577986"
    )
    its = [
        {
            "ref": 1,
            "data": "2022-01-01 10:00",
            "duracao": 12.4,
            "texto": "oi tudo bem",
            "duvidosa": True,
            "falante": "Fulano",
        },
        {
            "ref": 2,
            "data": "2022-01-01 10:01",
            "duracao": None,
            "texto": "manda o peixe",
            "duvidosa": False,
            "falante": None,
        },
    ]
    assert (
        h(mensagem_bloco("cab", {"resumo": "r", "pessoas": [], "fios_abertos": []}, its))
        == "63aa9f0c05b4f288b728523cef1aece18347088aaff1b15c6e1edfc46e8acb70"
    )
    novo = mensagem_sistema("briefing x", cats, com_mensagens=True)
    assert "Descrição automática (IA)" in novo and "encaminhado" in novo and "cada áudio" not in novo
    # 3.1: a descrição da imagem conta para relevância e categorias, sem virar citação.
    assert "conta como evidência do conteúdo da mídia" in novo and 'comece por "Imagem mostra"' in novo
    assert "nunca a \ncite" not in novo and 'nunca a cite em "trechos"' in novo


def test_caso_iped_nao_tem_mensagens(banco):
    assert not com_mensagens(banco)
    assert not planejar(banco).com_mensagens


def test_plano_com_mensagens(caso_msgs):
    p = planejar(caso_msgs)
    assert p.com_mensagens
    its = _itens(p)
    # Classificados: textos não triviais, áudios transcritos, a imagem (legenda + OCR + descrição) e o documento
    # com legenda. "oi" e "Oi, tudo bem?" são triviais; o áudio 7 não tem transcrição; ligações e avisos, contexto.
    assert {2, 3, 4, 5, 6, 8, 9, 12, 15} <= set(its)
    assert not {1, 7, 10, 11, 13, 14} & set(its)
    assert p.por_tipo["texto"] >= 4 and p.por_tipo["audio"] == 2 and p.por_tipo["imagem"] == 1
    assert its[2].de == "titular da conta"
    assert its[3].de == "Contato X (+55 (27) 91111-1111)"
    assert its[4].encaminhada
    assert its[12].de == "titular da conta"
    assert "de Amigo · mensagem" in its[12].contexto[0]  # id do Messenger não é telefone
    img = its[5]
    assert img.partes == [("Legenda", "foto do local"), ("Texto na imagem (OCR)", OCR)]
    assert img.descricao == DESCRICAO
    assert DESCRICAO not in img.texto and OCR in img.texto  # a descrição não é texto citável
    # O aviso de criptografia não entra; o que vem depois do último item classificado também não.
    ctx = [linha for i in its.values() for linha in i.contexto]
    assert not any("criptografia" in linha for linha in ctx)
    assert p.contexto == len(ctx)
    limitado = planejar(caso_msgs, limite_itens=3)
    assert limitado.itens == 3


def test_pedido_com_mensagens(caso_msgs):
    # Áudio sem transcrição no meio da conversa: vira linha de contexto antes do item seguinte.
    caso_msgs.execute("UPDATE audios SET transcricao = NULL WHERE id = 3")
    p = planejar(caso_msgs)
    cp = next(c for c in p.conversas if c.conversa_id == 1)
    b = cp.blocos[0]
    itens = [
        {
            "ref": i + 1,
            "data": "d",
            "duracao": it.duracao,
            "texto": it.texto,
            "duvidosa": it.duvidosa,
            "falante": None,
            "tipo": it.tipo,
            "de": it.de,
            "encaminhada": it.encaminhada,
            "partes": it.partes,
            "descricao": it.descricao,
            "contexto": it.contexto,
        }
        for i, it in enumerate(b)
    ]
    txt = mensagem_bloco(cp.cabecalho, {}, itens)
    assert "· mensagem · enviado por titular da conta: Vou entregar amanhã" in txt
    assert "(encaminhado)" in txt and "[ref 2]" in txt
    assert "  Texto na imagem (OCR): " + OCR in txt
    assert f"  Descrição automática (IA; o que a imagem mostra, não cite): {DESCRICAO}" in txt
    assert re.search(r"^· .* · de Contato X \(\+55 \(27\) 91111-1111\) · áudio sem transcrição\n\[ref 2\]", txt, re.M)


class FalsoMsgs(Provedor):
    """Relevância 3 para tudo; cita o começo do texto, e na imagem uma frase do OCR e uma da descrição."""

    def __init__(self):
        super().__init__("falso", PerfilLLM(tipo="openai_compat", base_url="http://127.0.0.1:1", modelo="falso"))
        self.chamadas: list[str] = []

    def _gerar(self, mensagens, schema, nome_schema, **_):
        user = mensagens[-1]["content"]
        self.chamadas.append(user)
        itens = []
        for ref, resto in re.findall(r"^\[ref (\d+)\] (.*)$", user, re.M):
            if " · imagem" in resto:
                trechos = ["Comprovante Pix R$ 5.000,00", "maço de cédulas presas por elástico"]
            else:
                trechos = [resto.rsplit(": ", 1)[-1][:15]]
            itens.append(
                {
                    "ref": int(ref),
                    "relevancia": 3,
                    "categorias": [],
                    "resumo": "x",
                    "trechos": trechos,
                    "entidades": [{"tipo": "valor", "valor": "R$ 5.000,00"}],
                }
            )
        dados = {"itens": itens, "memoria": {"resumo": "", "pessoas": [], "fios_abertos": []}}
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=10, modelo="falso")


def test_analise_com_mensagens(caso_msgs):
    cc = ler_config(caso_msgs)
    prov = FalsoMsgs()
    an = Analisador(caso_msgs, prov, cc)
    s = an.executar(planejar(caso_msgs))
    assert s.itens_faltando == 0 and s.blocos_falha == 0
    assert "Descrição automática (IA)" in an.sistema
    a = caso_msgs.execute("SELECT prompt_versao FROM analises WHERE id = ?", (an.analise_id,)).fetchone()
    assert a[0] == "3.5"
    # Apetrechos do tráfico contam mesmo com o material "não identificado" (balança com 4,00 g ficava relevância 1).
    assert "balança de precisão" in an.sistema and '"não identificado" sobre' in an.sistema
    assert "não diga marca nem modelo de arma" in an.sistema and "simulacro também" in an.sistema
    assert "haxixe" in an.sistema and "filme plástico" in an.sistema
    # Texto de mensagem: citação conferida contra o corpo da mensagem.
    r = caso_msgs.execute("SELECT trechos, trechos_ok FROM llm_itens WHERE audio_id = 2").fetchone()
    assert r["trechos_ok"] == 1
    # Imagem: a frase do OCR confere; a da descrição por IA não vale e fica marcada.
    r = caso_msgs.execute("SELECT trechos, trechos_ok FROM llm_itens WHERE audio_id = 5").fetchone()
    t = json.loads(r["trechos"])
    assert t[0]["confere"] == 1 and t[1]["confere"] == 0 and t[1]["descricao_ia"] == 1
    assert r["trechos_ok"] == 0
    assert caso_msgs.execute("SELECT confere FROM mencoes WHERE audio_id = 5").fetchone()[0] == 1
    # Mensagens triviais e ligações não são classificadas.
    assert caso_msgs.execute("SELECT count(*) FROM llm_itens WHERE audio_id IN (1, 10, 11, 13, 14)").fetchone()[0] == 0
    # Segunda execução: tudo reaproveitado.
    prov2 = FalsoMsgs()
    s2 = Analisador(caso_msgs, prov2, cc).executar(planejar(caso_msgs))
    assert prov2.chamadas == [] and s2.blocos_cache == s2.blocos


def test_sintese_com_mensagens(caso_msgs):
    from kinsight.sintese.base import _falante, material

    Analisador(caso_msgs, FalsoMsgs(), ler_config(caso_msgs)).executar(planejar(caso_msgs))
    m = material(caso_msgs, 1)
    por_id = {i.audio_id: i for i in m.itens}
    assert por_id[2].texto == "Vou entregar amanhã"
    assert por_id[2].origem == "mensagem · enviado por titular da conta"
    assert por_id[4].origem.endswith("(encaminhado)")
    assert OCR in por_id[5].texto and DESCRICAO not in por_id[5].texto
    assert por_id[5].trechos == ["Comprovante Pix R$ 5.000,00"]  # a da descrição fica de fora
    assert "enviado por Contato X" in _falante(por_id[3])


def test_busca_por_significado_inclui_mensagens(caso_msgs):
    from kinsight.semantica import textos_indexaveis

    ids = dict(textos_indexaveis(caso_msgs))
    assert ids[2] == "Vou entregar amanhã" and ids[3].startswith("Vou entregar o dinheiro")
    legenda = caso_msgs.execute("SELECT texto FROM audios WHERE id = 5").fetchone()[0].strip()
    assert ids[5].startswith(legenda)  # o trecho achado na legenda aponta para o texto do item
    assert OCR in ids[5] and DESCRICAO in ids[5]  # e o que a IA lê da imagem também é achado
    assert not {1, 10, 11, 13, 14} & set(ids)  # aviso, triviais e ligações
