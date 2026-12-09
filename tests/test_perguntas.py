"""Pergunte à IA no leitor (kinsight.perguntas): material, modos, refs, seguimento, API e permissões (IA simulada)."""

from __future__ import annotations

import json
import re
import time

import pytest

from kinsight import perguntas as pg
from kinsight.config import PerfilLLM
from kinsight.entidades.resolucao import ConsultaIA
from kinsight.llm.provedores import Provedor, Resposta
from kinsight.perguntas import selecao as sel
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_ufdr import api_ufdr, importado  # noqa: F401 — fixture
from tests.usuarios import usuario

INEXISTENTE = 9999


class IAFalsa(Provedor):
    """Cita a primeira ref recebida e uma inexistente; na junção, junta as refs dos parciais."""

    def __init__(self, janela: int = 16384, saida: int = 2000):
        super().__init__(
            "falso",
            PerfilLLM(
                tipo="openai_compat",
                base_url="http://127.0.0.1:1",
                modelo="falso",
                context_window=janela,
                max_tokens_saida=saida,
            ),
        )
        self.pedidos: list[list[dict]] = []

    def _gerar(self, mensagens, schema, nome_schema, **_):
        self.pedidos.append(mensagens)
        if mensagens[0]["content"] == pg.SISTEMA_CONFERENCIA:
            dados = {"conflitos": []}
            return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=5, modelo="falso")
        user = mensagens[-1]["content"]
        refs = list(dict.fromkeys(int(x) for x in re.findall(r"ref (\d+)", user)))
        dados = {
            "encontrou": True,
            "paragrafos": [
                {"texto": f"O dinheiro é entregue no galpão [ref {refs[0]}].", "refs": [refs[0], INEXISTENTE]},
                {"texto": "Sem apoio.", "refs": []},
            ],
        }
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=5, modelo="falso")


def _conversa(conn) -> str:
    return str(conn.execute("SELECT conversa_id FROM audios WHERE id = 3").fetchone()[0])


def test_material_tem_todos_os_itens_com_conteudo(caso_msgs):  # noqa: F811
    alvo = _conversa(caso_msgs)
    m = pg.material(caso_msgs, alvo)
    ids = [ln.item_id for ln in m.linhas]
    assert 3 in ids and list(m.refs().values()) == list(range(1, len(ids) + 1))
    texto = {ln.item_id: ln.texto for ln in m.linhas}
    assert "galpão" in texto[3] and "· de " in texto[3]
    with pytest.raises(KeyError):
        pg.material(caso_msgs, "999999")
    with pytest.raises(KeyError):
        pg.material(caso_msgs, "abc")


def test_inteira_valida_refs_e_grava(caso_msgs):  # noqa: F811
    conn, alvo, prov = caso_msgs, _conversa(caso_msgs), IAFalsa()
    pid = pg.criar(conn, alvo, "Onde o dinheiro é entregue?", prov.perfil, autor="ana", perfil_nome="falso")
    assert pg.obter(conn, pid)["modo"] == "inteira"
    pg.executar(conn, ConsultaIA(conn, prov, "sintese_ia", reusar=False), pid)
    p = pg.obter(conn, pid)
    assert p["estado"] == "pronta" and p["refs_invalidas"] == 1 and p["chamadas"] == 1
    assert (p["tokens_entrada"], p["tokens_saida"]) == (10, 5) and p["segundos"] >= 0 and p["busca"] is None
    par = p["resposta"]["paragrafos"]
    m = pg.material(conn, alvo)
    primeiro = m.linhas[0].item_id
    assert par[0]["itens"] == [primeiro] and f"(#{primeiro})" in par[0]["texto"] and "[ref" not in par[0]["texto"]
    assert par[1]["sem_fonte"] and p["itens_lidos"] == len(m.linhas)
    # O pedido traz a pergunta e o briefing vai no sistema.
    assert "Onde o dinheiro é entregue?" in prov.pedidos[0][-1]["content"]
    # Seguimento: a anterior vai no pedido (só o texto).
    pid2 = pg.criar(conn, alvo, "E quando?", prov.perfil, autor="ana", anterior_id=pid)
    pg.executar(conn, ConsultaIA(conn, prov, "sintese_ia", reusar=False), pid2)
    assert "Perguntas anteriores" in prov.pedidos[-1][-1]["content"]
    assert "Onde o dinheiro é entregue?" in prov.pedidos[-1][-1]["content"]
    with pytest.raises(ValueError):
        pg.criar(conn, "todos-imagem", "x" * 10, prov.perfil, autor="ana", anterior_id=pid)
    # Apagar leva junto o registro das chamadas ao modelo.
    assert conn.execute("SELECT count(*) FROM sintese_ia WHERE chave LIKE ?", (f"pergunta|{pid}%",)).fetchone()[0]
    feito = pg.apagar(conn, pid)
    assert feito["pergunta"] == "Onde o dinheiro é entregue?"
    assert not conn.execute("SELECT count(*) FROM sintese_ia WHERE chave LIKE ?", (f"pergunta|{pid}|%",)).fetchone()[0]
    assert pg.obter(conn, pid2)["anterior_id"] is None


def test_trechos_quando_nao_cabe(caso_msgs):  # noqa: F811
    conn, alvo = caso_msgs, _conversa(caso_msgs)
    m = pg.material(conn, alvo)
    vazio = pg.tokens_pedido(pg.pedido(m, [], "O que falam do galpão?", None))
    cheio = pg.tokens_pedido(pg.pedido(m, m.linhas, "O que falam do galpão?", None))
    prov = IAFalsa(janela=2000 + 512 + (vazio + cheio) // 2, saida=2000)  # cabe só uma parte
    assert not pg.cabe_inteira(m, prov.perfil, "galpão")
    sel = pg.trechos(m, [3], 80)
    assert 3 in [ln.item_id for ln in sel] and len(sel) < len(m.linhas)
    # O que sobra do orçamento vai para itens espalhados (do começo ao fim), além do achado e dos vizinhos.
    grande = pg.trechos(m, [3], m.tokens() - 1)
    assert len(grande) == len(m.linhas) - 1 and sorted(pg._espalhados(5)) == list(range(5))
    assert pg.por_palavras(conn, "onde fica o galpão?", {ln.item_id for ln in m.linhas})[0] == 3
    pid = pg.criar(conn, alvo, "O que falam do galpão?", prov.perfil, autor="ana")
    assert pg.obter(conn, pid)["modo"] == "trechos"
    pg.executar(conn, ConsultaIA(conn, prov, "sintese_ia", reusar=False), pid)
    p = pg.obter(conn, pid)
    assert p["estado"] == "pronta", p["erro"]
    assert p["itens_lidos"] < p["itens_total"] and "os mais ligados à pergunta" in prov.pedidos[0][-1]["content"]
    assert p["busca"] == "palavras"  # sem índice de significado


def test_busca_por_significado_que_falha_fica_registrada(caso_msgs, monkeypatch):  # noqa: F811
    from kinsight import semantica

    class Cliente:
        def __init__(self, *a):
            pass

        def fechar(self):
            pass

    def falha(*a, **k):
        raise semantica.ErroEmbeddings("tempo esgotado")

    def vazio(*a, **k):
        raise semantica.IndiceVazio("sem índice")

    monkeypatch.setattr(semantica, "ClienteEmbeddings", Cliente)
    monkeypatch.setattr(semantica, "buscar", falha)
    assert pg.por_significado(caso_msgs, object(), "galpão", {3}) == ([], "significado_falhou")
    monkeypatch.setattr(semantica, "buscar", vazio)
    assert pg.por_significado(caso_msgs, object(), "galpão", {3}) == ([], "palavras")
    assert pg.por_significado(caso_msgs, None, "galpão", {3}) == ([], "palavras")


def test_migracao_preenche_o_custo_das_respostas_antigas(caso_msgs):  # noqa: F811
    from kinsight.db.migracoes import _custo_perguntas

    conn, alvo, prov = caso_msgs, _conversa(caso_msgs), IAFalsa()
    pid = pg.criar(conn, alvo, "Onde o dinheiro é entregue?", prov.perfil, autor="ana")
    pg.executar(conn, ConsultaIA(conn, prov, "sintese_ia", reusar=False), pid)
    conn.execute(
        "UPDATE perguntas_ia SET criada_em = '2026-10-01T10:00:00Z', respondida_em = '2026-10-01T10:01:30Z' "
        "WHERE id = ?",
        (pid,),
    )
    for col in ("tokens_entrada", "tokens_saida", "segundos", "busca"):
        conn.execute(f"ALTER TABLE perguntas_ia DROP COLUMN {col}")
    _custo_perguntas(conn)
    p = pg.obter(conn, pid)
    assert (p["tokens_entrada"], p["tokens_saida"], p["segundos"], p["busca"]) == (10, 5, 90.0, None)


def test_previa_estima_o_tempo_pela_mediana_do_caso(caso_msgs):  # noqa: F811
    conn, alvo, prov = caso_msgs, _conversa(caso_msgs), IAFalsa()
    assert pg.previa(conn, alvo, prov.perfil)["segundos_chamada"] == pg.SEGUNDOS_CHAMADA
    conn.execute(
        "INSERT INTO sintese_ia(chave, entrada_hash, modelo, pedido, duracao_s, criado_em) VALUES "
        "('pergunta|1', 'a', 'falso', '[]', 20, 'x'), ('pergunta|2|1', 'b', 'falso', '[]', 40, 'x'), "
        "('pergunta|3', 'c', 'outro', '[]', 100, 'x'), ('fatos|1|0', 'd', 'falso', '[]', 500, 'x')"
    )
    assert pg.previa(conn, alvo, prov.perfil)["segundos_chamada"] == 30
    assert pg.segundos_chamada(conn, "sem-perguntas") == 40
    # uma chamada que esperou o Ollama travado não infla a estimativa
    conn.execute(
        "INSERT INTO sintese_ia(chave, entrada_hash, modelo, pedido, duracao_s, criado_em) VALUES "
        "('pergunta|4', 'e', 'falso', '[]', 25, 'x'), ('pergunta|5', 'f', 'falso', '[]', 443, 'x')"
    )
    assert pg.segundos_chamada(conn, "falso") == 32.5  # 20, 25, 40, 443 (a média daria 132)


def test_varredura_em_lotes_e_juncao(caso_msgs, monkeypatch):  # noqa: F811
    conn, alvo, prov = caso_msgs, _conversa(caso_msgs), IAFalsa()
    monkeypatch.setattr(sel, "TOKENS_LOTE", 40)
    monkeypatch.setattr(sel, "lote_na_janela", lambda perfil, base: base)
    n = len(pg.lotes(pg.material(conn, alvo), prov.perfil))
    assert n > 1
    pid = pg.criar(conn, alvo, "Onde é a entrega?", prov.perfil, autor="ana", varrer=True)
    assert pg.obter(conn, pid)["total"] == n + 1
    pg.executar(conn, ConsultaIA(conn, prov, "sintese_ia", reusar=False), pid)
    p = pg.obter(conn, pid)
    assert p["estado"] == "pronta" and p["modo"] == "varredura" and p["feito"] == p["total"] == n + 1
    # um só parágrafo com item de apoio: não há o que conferir, então lotes + junção
    assert p["chamadas"] == n + 1 and "Respostas parciais" in prov.pedidos[-1][-1]["content"]


class IADivergente(IAFalsa):
    """Lotes: um parágrafo com a primeira ref do lote, um com ref de fora do lote e um sem ref ("não há menção").
    Junção: uma divergência com as refs dos parciais e um parágrafo com ref que não veio nos parciais."""

    def _gerar(self, mensagens, schema, nome_schema, **_):
        self.pedidos.append(mensagens)
        user = mensagens[-1]["content"]
        refs = list(dict.fromkeys(int(x) for x in re.findall(r"ref (\d+)", user)))
        if "Respostas parciais" in user:
            nao_veio = next(n for n in range(1, 99) if n not in refs)
            dados = {
                "encontrou": True,
                "paragrafos": [
                    {"texto": "A parte 1 diz galpão; a parte 2 diz posto.", "refs": refs, "divergencia": True},
                    {"texto": "Inventado na junção.", "refs": [nao_veio], "divergencia": False},
                ],
            }
        else:
            dados = {
                "encontrou": True,
                "paragrafos": [
                    {"texto": "A entrega é no galpão.", "refs": [refs[0]]},
                    {"texto": "Citou item de fora.", "refs": [INEXISTENTE]},
                    {"texto": "Não há menção a pagamento nesta parte.", "refs": []},
                ],
            }
        return Resposta(texto=json.dumps(dados), dados=dados, tokens_entrada=10, tokens_saida=5, modelo="falso")


def test_juncao_marca_divergencia_e_so_cita_o_que_veio_dos_parciais(caso_msgs, monkeypatch):  # noqa: F811
    conn, alvo, prov = caso_msgs, _conversa(caso_msgs), IADivergente()
    monkeypatch.setattr(sel, "TOKENS_LOTE", 40)
    monkeypatch.setattr(sel, "lote_na_janela", lambda perfil, base: base)
    n = len(pg.lotes(pg.material(conn, alvo), prov.perfil))
    pid = pg.criar(conn, alvo, "Onde é a entrega?", prov.perfil, autor="ana", varrer=True)
    pg.executar(conn, ConsultaIA(conn, prov, "sintese_ia", reusar=False), pid)
    p = pg.obter(conn, pid)
    juncao = prov.pedidos[-1][-1]["content"]
    # o parcial leva só o parágrafo apoiado em item do lote: a ausência e a ref de fora não chegam à junção
    assert "galpão" in juncao and "Citou item de fora" not in juncao and "Não há menção" not in juncao
    assert "Divergências" in prov.pedidos[-1][0]["content"]
    div, inventado = p["resposta"]["paragrafos"]
    assert div["divergencia"] is True and div["itens"] and not div.get("sem_fonte")
    assert inventado.get("sem_fonte") and not inventado["itens"] and "divergencia" not in inventado
    assert p["refs_invalidas"] == n + 1  # uma de fora em cada lote + a inventada na junção
    assert pg.texto_para_nota(p).count("[Divergência entre partes da conversa]") == 1


def test_parcial_descarta_o_que_nao_tem_apoio_no_lote():
    d = {"paragrafos": [{"texto": "X [ref 2].", "refs": [2, 7]}, {"texto": "Nada aqui.", "refs": []}]}
    texto, fora = pg._parcial(1, "jan", d, {1, 2, 3})
    assert texto == "## Parte 1 (jan)\n- X. (ref 2)" and fora == 1
    assert pg._parcial(1, "jan", {"paragrafos": [{"texto": "Nada.", "refs": [9]}]}, {1}) == (None, 1)
    t, _ = pg._parcial(2, "fev", {"paragrafos": [{"texto": "A ou B.", "refs": [1], "divergencia": True}]}, {1})
    assert "[Divergência entre partes da conversa] A ou B. (ref 1)" in t


def test_validar_juncao_limpa_marca_e_tira_versao_repetida(caso_msgs):  # noqa: F811
    m = pg.material(caso_msgs, _conversa(caso_msgs))
    dados = {
        "encontrou": True,
        "paragrafos": [
            {"texto": "Marcos já pagou.", "refs": [1], "divergencia": False},  # só uma versão: sai
            {"texto": "Entrega no galpão.", "refs": [1, 3], "divergencia": False},  # tem item fora da divergência
            {
                "texto": "divergencia: true; parte 1 diz que pagou; parte 2, que não.",
                "refs": [1, 2],
                "divergencia": True,
            },
        ],
    }
    r, inval = pg.validar(dados, m, permitidas={1, 2, 3})
    textos = [x["texto"] for x in r["paragrafos"]]
    assert textos == ["Entrega no galpão.", "Parte 1 diz que pagou; parte 2, que não."] and inval == 0
    assert r["paragrafos"][1]["divergencia"] is True


def test_conferencia_marca_pares_e_poe_lado_a_lado():
    paras = [
        {"texto": "Pagou em 12/03.", "itens": [76]},
        {"texto": "Entrega no galpão.", "itens": [77]},
        {"texto": "Sem apoio.", "itens": [], "sem_fonte": True},
        {"texto": "Não pagou em 20/03.", "itens": [79]},
    ]
    pedidos = []

    def ia(chave, msgs, esquema, nome):
        pedidos.append(msgs)
        return {"conflitos": [{"a": 4, "b": 1, "motivo": "pagou × não pagou"}, {"a": 3, "b": 9, "motivo": "inválido"}]}

    r = pg.conferir_divergencias(ia, paras, "Pagou?", "pergunta|1")
    assert [x["texto"] for x in r] == ["Pagou em 12/03.", "Não pagou em 20/03.", "Entrega no galpão.", "Sem apoio."]
    assert [bool(x.get("divergencia")) for x in r] == [True, True, False, False]
    assert "Sem apoio" not in pedidos[0][-1]["content"]  # sem item de apoio fica fora da conferência
    assert pg.conferir_divergencias(lambda *a: {"conflitos": []}, paras, "?", "k") == paras


def test_datas_no_texto():
    assert pg.datas_no_texto("Em 03/05/2026 pagou; em 3/5 e 10/05/26.") == [
        ("03/05/2026", (3, 5, 2026)),
        ("3/5", (3, 5, None)),
        ("10/05/26", (10, 5, 2026)),
    ]
    assert pg.datas_no_texto("dia 2026-05-03 e 1º de junho, 3 de maio de 2026") == [
        ("2026-05-03", (3, 5, 2026)),
        ("1º de junho", (1, 6, None)),
        ("3 de maio de 2026", (3, 5, 2026)),
    ]
    assert pg.datas_no_texto("R$ 1.500,00 às 14:22, 3.5 km, 45/13, v1.2.3 (#123)") == []


def test_conferir_datas_marca_so_a_que_nao_bate():
    m = pg.Material("1", "c", "cab")
    m.linhas = [
        pg.Linha(10, "2026-05-03T14:22:00", "03/05/2026 14:22 · de A · mensagem: pago dia 10/05"),
        pg.Linha(11, "2026-05-12T09:00:00", "12/05/2026 09:00 · de B · mensagem: ok"),
        pg.Linha(12, None, "data desconhecida · mensagem: x"),
        pg.Linha(13, "2026-05-03T10:00:00", "03/05/2026 10:00 · de B · mensagem: quer até dia 10"),
    ]
    paras = [
        {"texto": "Em 03/05/2026 combinam (#10).", "itens": [10]},  # dia do item
        {"texto": "O pagamento seria em 10/05.", "itens": [10]},  # escrita no texto do item
        {"texto": "Em 05/03/2026 combinam.", "itens": [10]},  # dia e mês trocados
        {"texto": "Em 3 de maio de 2025 e 12/05/2026.", "itens": [10, 11]},  # ano errado; a outra bate
        {"texto": "Em 20/05 nada.", "itens": [], "sem_fonte": True},  # sem item: fora
        {"texto": "Em 01/06/2026.", "itens": [12]},  # item sem data
        {"texto": "Em 15/05/2026 ninguém fala.", "itens": [11]},  # data da pergunta
        {"texto": "Pagar até o dia 10/05.", "itens": [13]},  # "até dia 10" no item de 03/05
        {"texto": "Pagar até 10/07.", "itens": [13]},  # mês longe demais
    ]
    r = pg.conferir_datas(paras, m, "O que houve em 15/05/2026?")
    assert [x.get("data_conferir") for x in r] == [
        None,
        None,
        {"datas": ["05/03/2026"], "itens": ["03/05/2026"]},
        {"datas": ["3 de maio de 2025"], "itens": ["03/05/2026", "12/05/2026"]},
        None,
        {"datas": ["01/06/2026"], "itens": []},
        None,
        None,
        {"datas": ["10/07"], "itens": ["03/05/2026"]},
    ]
    assert pg.aviso_data(r[2]) == "Data 05/03/2026 não bate com a data dos itens citados (03/05/2026), confira."
    assert pg.aviso_data(r[5]) == "Data 01/06/2026 não bate com a data dos itens citados, confira."
    assert "[Data 05/03/2026 não bate" in pg.texto_para_nota({"pergunta": "?", "resposta": {"paragrafos": r}})


def test_pedido_leva_datas_no_formato_da_resposta(caso_msgs):  # noqa: F811
    m = pg.material(caso_msgs, _conversa(caso_msgs))
    assert all(re.match(r"(\d\d/\d\d/\d{4} \d\d:\d\d|data desconhecida) ", ln.texto) for ln in m.linhas)


def test_lote_da_varredura_cabe_na_janela_pequena():
    pequeno, normal = IAFalsa(janela=2600, saida=1200).perfil, IAFalsa(janela=16384, saida=6000).perfil
    assert pg.tokens_lote(normal) >= pg.TOKENS_LOTE * 0.95
    assert pg.tokens_lote(pequeno) < pg.TOKENS_LOTE
    assert pg.tokens_lote(pequeno) * 3.2 / 2.7 < pg.limite_pedido(pequeno)
    assert pg.tokens_lote(normal, reserva=8000) < pg.tokens_lote(normal)  # pergunta e histórico longos


def test_cancelar_varredura(caso_msgs, monkeypatch):  # noqa: F811
    conn, alvo, prov = caso_msgs, _conversa(caso_msgs), IAFalsa()
    monkeypatch.setattr(sel, "TOKENS_LOTE", 40)
    monkeypatch.setattr(sel, "lote_na_janela", lambda perfil, base: base)
    pid = pg.criar(conn, alvo, "Onde é a entrega?", prov.perfil, autor="ana", varrer=True)
    pg.cancelar(conn, pid)
    pg.executar(conn, ConsultaIA(conn, prov, "sintese_ia", reusar=False), pid)
    assert pg.obter(conn, pid)["estado"] == "cancelada" and not prov.pedidos


def test_orfa_vira_falha(caso_msgs):  # noqa: F811
    conn, alvo = caso_msgs, _conversa(caso_msgs)
    pid = pg.criar(conn, alvo, "Pergunta qualquer?", IAFalsa().perfil, autor="ana")
    assert pg.obter(conn, pid)["estado"] == "pensando"  # este processo vai responder
    conn.execute("UPDATE perguntas_ia SET pid = 999999999 WHERE id = ?", (pid,))  # processo que já terminou
    conn.commit()
    assert pg.obter(conn, pid)["estado"] == "falhou"  # ninguém neste processo a responde
    assert "reiniciado" in pg.obter(conn, pid)["erro"]


def _esperar(c, pid):
    for _ in range(100):
        p = c.get(f"/api/perguntas/{pid}").json()
        if p["estado"] != "pensando":
            return p
        time.sleep(0.05)
    raise AssertionError("a pergunta não terminou")


def test_api_perguntar_nota_apagar_e_permissoes(api_ufdr, inst, caso, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.tarefas.operacoes import analise

    c, conn = api_ufdr
    monkeypatch.setattr(analise, "provedor_da_analise", lambda p, cfg: IAFalsa())
    alvo = str(conn.execute("SELECT id FROM conversas WHERE tipo = 'individual' LIMIT 1").fetchone()[0])
    pr = c.get("/api/perguntas/previa", params={"alvo": alvo}).json()
    assert pr["itens"] > 0 and pr["cabe_inteira"]
    r = c.post("/api/perguntas", json={"alvo": alvo, "pergunta": "Quem fala com quem?"})
    assert r.status_code == 200, r.text
    p = _esperar(c, r.json()["id"])
    assert p["estado"] == "pronta" and p["autor"] == "admin", p
    assert p["tokens_entrada"] == 10 and p["segundos"] is not None and pr["segundos_chamada"] > 0
    lst = c.get("/api/perguntas", params={"alvo": alvo}).json()
    assert lst["pode_perguntar"] and lst["pode_apagar"] and [x["id"] for x in lst["perguntas"]] == [p["id"]]
    assert c.post(f"/api/perguntas/{p['id']}/nota").json() == {"ok": True}
    notas = conn.execute("SELECT notas FROM conversas WHERE id = ?", (int(alvo),)).fetchone()[0]
    assert "Quem fala com quem?" in notas and "gerado por IA" in notas
    # O leitor ao vivo e o pacote trazem as respostas prontas.
    d = c.get(f"/api/leitor/conversas/{alvo}").json()
    assert [x["id"] for x in d["perguntas"]] == [p["id"]]
    assert d["perguntas"][0]["chamadas"] == 1 and "tokens_entrada" not in d["perguntas"][0]  # tokens fora do leitor
    acoes = [r[0] for r in conn.execute("SELECT acao FROM auditoria WHERE acao LIKE 'pergunta_ia%' ORDER BY id")]
    assert acoes == ["pergunta_ia", "pergunta_ia_nota"]

    # Usuário com leitura: vê, não pergunta; com escrita: pergunta, não apaga.
    usuario(inst, "leitor", caso, "leitura")
    usuario(inst, "escritor", caso, "escrita")
    for login, pode in (("leitor", False), ("escritor", True)):
        with TestClient(create_app()) as u:
            u.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
            assert u.post("/api/auth/login", json={"login": login, "senha": "senha-forte-123"}).status_code == 200
            lst = u.get("/api/perguntas", params={"alvo": alvo}).json()
            assert lst["pode_perguntar"] is pode and not lst["pode_apagar"]
            # Os tokens gastos só para o admin; itens lidos e tempo para todos.
            vista = u.get(f"/api/perguntas/{p['id']}").json()
            assert vista.get("tokens_entrada") is None and lst["perguntas"][0].get("tokens_entrada") is None
            assert vista["segundos"] is not None
            r = u.post("/api/perguntas", json={"alvo": alvo, "pergunta": "Outra pergunta?"})
            assert r.status_code == (200 if pode else 403)
            if pode:
                _esperar(u, r.json()["id"])
            assert u.post(f"/api/perguntas/{p['id']}/apagar", json={"motivo": "teste"}).status_code == 403

    # Só o admin apaga, com motivo na auditoria.
    assert c.post(f"/api/perguntas/{p['id']}/apagar", json={"motivo": "x"}).status_code == 422
    assert c.post(f"/api/perguntas/{p['id']}/apagar", json={"motivo": "pergunta errada"}).json() == {"ok": True}
    assert c.get(f"/api/perguntas/{p['id']}").status_code == 404
    det = json.loads(conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'pergunta_ia_apagar'").fetchone()[0])
    assert det["motivo"] == "pergunta errada" and det["pergunta"] == "Quem fala com quem?"


def test_pacote_leva_as_respostas_so_com_a_camada(caso_msgs, tmp_path):  # noqa: F811
    from kinsight.casos import ler_config
    from kinsight.export import leitor as lt
    from kinsight.export.leitor.recorte import TODAS, Recorte
    from tests.test_leitor_recorte import _dados

    conn, alvo, prov = caso_msgs, _conversa(caso_msgs), IAFalsa()
    pid = pg.criar(conn, alvo, "Onde o dinheiro é entregue?", prov.perfil, autor="ana")
    pg.executar(conn, ConsultaIA(conn, prov, "sintese_ia", reusar=False), pid)
    cc = ler_config(conn, "Caso Teste")
    com = lt.gerar(conn, cc, tmp_path / "a", usuario="a", conversas=[int(alvo)], copiar=False)
    _, d = _dados(com)
    assert [p["pergunta"] for p in d["conversas"][alvo]["perguntas"]] == ["Onde o dinheiro é entregue?"]
    assert "perguntas" not in d["lista"][0]
    sem = Recorte(camadas=[c for c in TODAS if c != "perguntas"])
    html, d = _dados(lt.gerar(conn, cc, tmp_path / "b", usuario="a", conversas=[int(alvo)], copiar=False, recorte=sem))
    assert d["conversas"][alvo]["perguntas"] == [] and "Onde o dinheiro é entregue?" not in html
    assert "sem perguntas à IA" in " ".join(d["recorte"]["descricao"])


def test_cli_perguntar(caso_msgs, caso, monkeypatch):  # noqa: F811
    from typer.testing import CliRunner

    from kinsight.cli import app
    from kinsight.tarefas.operacoes import analise

    monkeypatch.setattr(analise, "provedor_da_analise", lambda p, cfg: IAFalsa())
    alvo = _conversa(caso_msgs)
    r = CliRunner().invoke(
        app, ["perguntar", "Onde é a entrega?", "--conversa", alvo, "-C", caso.slug], env={"COLUMNS": "250"}
    )
    assert r.exit_code == 0, r.output
    assert "O dinheiro é entregue no galpão" in r.output and "sem item de apoio" in r.output
    r = CliRunner().invoke(app, ["perguntar", "Quem paga?", "--conversa", "999999", "-C", caso.slug])
    assert r.exit_code != 0 and "não encontrada" in r.output


def test_achados_funde_as_buscas():
    ordem = pg.achados([1, 2, 3], [4, 2])
    assert ordem[0] == 2  # achado pelas duas buscas vem primeiro
    assert set(ordem) == {1, 2, 3, 4}
    assert len(pg.achados(list(range(100)), list(range(100, 200)))) == pg.MAX_ACHADOS
    assert pg.achados([], []) == []
