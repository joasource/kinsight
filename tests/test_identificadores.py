"""Identificadores citados no texto, cruzados entre conversas e aparelhos (dados sintéticos)."""

from __future__ import annotations

import pytest

from kinsight import identificadores as idf
from kinsight.db import now_iso
from kinsight.identificadores.extrair import cnpj_valido, cpf_valido, extrair, luhn


def _tipos(texto: str) -> list[tuple[str, str]]:
    return [(a.tipo, a.valor_norm) for a in extrair(texto)]


# ─── Regras ───────────────────────────────────────────────────────────────────


def test_digitos_verificadores():
    assert cpf_valido("52998224725") and not cpf_valido("52998224724") and not cpf_valido("11111111111")
    assert cnpj_valido("11222333000181") and not cnpj_valido("11222333000180")
    assert luhn("490154203237518") and not luhn("490154203237519")


def test_telefone_em_varias_grafias_vira_a_mesma_chave():
    chaves = {
        v for t, v in _tipos("(27) 99999-0104 · 27 99999 0104 · +55 27 99999-0104 · 27999990104") if t == "telefone"
    }
    assert chaves == {"552799990104"}
    # wa.me traz o telefone dentro do link
    assert ("telefone", "552799990104") in _tipos("https://wa.me/5527999990104")


@pytest.mark.parametrize(
    "texto",
    [
        "R$ 1.234,56",
        "dia 12/03/2024 às 14:02",
        "2733221100",  # fixo colado: mais vezes conta/protocolo
        "boleto 23793.38128 60000.000000 00000.000000 1 99990000010000",
        "protocolo 202403121234567",
        "(20) 99999-0104",  # DDD que não existe
        "CPF 529.982.247-24",  # dígito errado
        "senha abc1234",  # placa em minúsculas sem contexto
        "490154203237518",  # IMEI sem a palavra IMEI perto
    ],
)
def test_falsos_positivos(texto):
    assert _tipos(texto) == []


@pytest.mark.parametrize(
    "texto",
    [
        "Selo Digital: 123456.ABC1234.56789 Consulte a autenticidade",
        "certidão: 123456. ABC1234. 56789",
        "123456.ABC1234,56789",
        "Selo Digital:\n12345 6.ABC1D23.56789",
        "Selo Digital: 123456. ABC1234. 008:",
        "Selo Digital: 123456.ABC1234\nEmolumentos: R$ 5,00",
        "selo 123456 ABC1234 56789",
    ],
)
def test_selo_de_cartorio_nao_e_placa(texto):
    assert "placa" not in {t for t, _ in _tipos(texto)}


@pytest.mark.parametrize(
    "texto",
    [
        "BA00123456, ABC1234, 65992",
        "BA00123456 ABC1234\n65992",
        "AIT 123456 - ABC1D23 - 7030",
        "1. ABC1234 liberado",
        "placa 1.ABC1234.56789",
        "Selo de vistoria do carro ABC1234",
    ],
)
def test_placa_entre_numeros_continua_placa(texto):
    assert [v for t, v in _tipos(texto) if t == "placa"] in (["ABC1234"], ["ABC1D23"])


def test_cada_tipo():
    t = (
        "fixo (27) 3322-1100 · CPF 529.982.247-25 · CNPJ 11.222.333/0001-81 · "
        "chave 123e4567-e89b-12d3-a456-426614174000 · Fulano.Tal@Gmail.com · placa ABC-1234 · carro abc1d23 · "
        "rastreio LB123456789BR · www.Exemplo.com.br/x · imei: 490154203237518"
    )
    assert _tipos(t) == [
        ("telefone", "552733221100"),
        ("cpf", "52998224725"),
        ("cnpj", "11222333000181"),
        ("chave_aleatoria", "123e4567-e89b-12d3-a456-426614174000"),
        ("email", "fulano.tal@gmail.com"),
        ("placa", "ABC1234"),
        ("placa", "ABC1D23"),
        ("rastreio", "LB123456789BR"),
        ("link", "exemplo.com.br/x"),
        ("imei", "490154203237518"),
    ]
    a = extrair("CPF 529.982.247-25.")[0]
    assert "CPF 529.982.247-25."[a.inicio : a.fim] == "529.982.247-25"


def test_endereco_do_whatsapp_nao_e_email():
    assert _tipos("Missed call from Fulano (5528999990106@s.whatsapp.net)") == [("telefone", "552899990106")]
    assert _tipos("grupo 120363000000000003@g.us e 1234567890123@lid") == []
    assert _tipos("fulano@gmail.com") == [("email", "fulano@gmail.com")]


def test_formatado_como_cpf_nao_vira_telefone():
    # 11 dígitos colados podem ser os dois; com pontos e hífen de CPF, só CPF
    assert [t for t, _ in _tipos("27999990184")] == ["telefone"]  # CPF inválido
    assert [t for t, _ in _tipos("27999990183")] == ["telefone", "cpf"]  # CPF válido e celular: os dois
    assert [t for t, _ in _tipos("279.999.901-83")] == ["cpf"]


# ─── Caso ─────────────────────────────────────────────────────────────────────

N = [0]


def _fonte(conn, rotulo):
    return conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', ?, ?, ?)",
        (rotulo, f"/x/{rotulo}", now_iso()),
    ).lastrowid


def _conversa(conn, conta_num, jid, numero=None, tipo="individual"):
    conn.execute("INSERT OR IGNORE INTO contas(numero) VALUES (?)", (conta_num,))
    conta = conn.execute("SELECT id FROM contas WHERE numero = ?", (conta_num,)).fetchone()[0]
    conv = conn.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, numero) VALUES (?, ?, ?, ?)", (conta, jid, tipo, numero)
    ).lastrowid
    return conta, conv


def _item(conn, fonte, conta, conv, texto=None, transcricao=None, ts=1_700_000_000):
    N[0] += 1
    return conn.execute(
        "INSERT INTO audios(fonte_id, iped_id, nome, conta_id, conversa_id, ts_epoch, ts_local, ts_fonte, tipo, "
        "texto, transcricao, origem) VALUES (?,?,?,?,?,?,datetime(?, 'unixepoch'),'mensagem','texto',?,?,'midia')",
        (fonte, N[0], f"i{N[0]}", conta, conv, ts + N[0], ts + N[0], texto, transcricao),
    ).lastrowid


A = "5527990000001"  # titular do aparelho A
B = "5527990000002"  # titular do aparelho B
C = "5527981112222"  # terceiro: interlocutor de B, citado no A


@pytest.fixture
def cena(conn):
    fa, fb = _fonte(conn, "Celular A"), _fonte(conn, "Celular B")
    ka, ca = _conversa(conn, A, "x@s.whatsapp.net")
    kb, cb = _conversa(conn, B, f"{C}@s.whatsapp.net", numero=C)
    i = {
        "cita_c": _item(conn, fa, ka, ca, texto="chama o cara no (27) 98111-2222, CPF 529.982.247-25"),
        "audio": _item(conn, fa, ka, ca, transcricao="o número é 27 98111 2222"),
        "de_b": _item(conn, fb, kb, cb, texto="paga no pix 529.982.247-25"),
        "nada": _item(conn, fb, kb, cb, texto="bom dia"),
    }
    conn.execute("INSERT INTO nomes_fonte(chave, nome_fonte, origem_nome) VALUES (?, 'Gordo', 'agenda')", (C,))
    conn.commit()
    return conn, i


def test_atualizar_incremental_e_gatilho(cena):
    conn, i = cena
    s = idf.situacao(conn)
    assert s["com_texto"] == 4 and s["pendentes"] == 4
    r = idf.atualizar(conn)
    assert r["lidos_agora"] == 4 and r["pendentes"] == 0 and r["ocorrencias"] == 4
    assert idf.atualizar(conn)["lidos_agora"] == 0  # nada mudou
    # texto mudado volta a ser lido (gatilho) e a ocorrência antiga some
    conn.execute("UPDATE audios SET texto = 'sem nada' WHERE id = ?", (i["cita_c"],))
    conn.execute("UPDATE audios SET texto = texto WHERE id = ?", (i["de_b"],))  # mesmo texto: não volta
    assert idf.situacao(conn)["pendentes"] == 1
    assert idf.atualizar(conn)["ocorrencias"] == 2


def test_lista_cruza_aparelhos_e_liga(cena):
    conn, _ = cena
    idf.atualizar(conn)
    r = idf.listar(conn)
    por = {(x["tipo"], x["valor_norm"]): x for x in r["identificadores"]}
    cpf = por[("cpf", "52998224725")]
    assert (cpf["itens"], cpf["conversas"], cpf["fontes"]) == (2, 2, 2) and cpf["exibir"] == "529.982.247-25"
    tel = por[("telefone", "552781112222")]
    assert (tel["itens"], tel["fontes"]) == (2, 1)
    rotulos = [g["rotulo"] for g in tel["ligacoes"]]
    assert rotulos == ["conversa individual em Celular B", "“Gordo” na agenda"]
    # o que está em dois aparelhos vem primeiro
    assert r["identificadores"][0]["tipo"] == "cpf"
    assert [x["tipo"] for x in idf.listar(conn, min_fontes=2)["identificadores"]] == ["cpf"]
    assert [x["tipo"] for x in idf.listar(conn, q="98111")["identificadores"]] == ["telefone"]
    assert idf.listar(conn, ligados=True)["total"] == 1


def test_sistema_fora_e_servico_oculto(cena):
    conn, i = cena
    fb = conn.execute("SELECT fonte_id, conta_id FROM audios WHERE id = ?", (i["de_b"],)).fetchone()
    _, canal = _conversa(conn, B, "120363000000000003@newsletter", tipo="outro")
    _, sms = _conversa(conn, B, "Vivo(smsfp)")
    sis = _item(conn, fb[0], fb[1], canal, texto="X added (5527977776666@s.whatsapp.net)")
    conn.execute("UPDATE audios SET tipo = 'sistema' WHERE id = ?", (sis,))
    _item(conn, fb[0], fb[1], canal, texto="receita em https://receiteria.com.br/bolo")
    v = _item(conn, fb[0], fb[1], sms, texto="saldo em http://app.vivo/recarga")
    conn.execute("UPDATE audios SET app = 'telefone', remetente = 'Vivo' WHERE id = ?", (v,))
    conn.commit()
    idf.atualizar(conn)
    assert conn.execute("SELECT count(*) FROM identificadores WHERE audio_id = ?", (sis,)).fetchone()[0] == 0
    r = idf.listar(conn)
    assert r["ocultos_servico"] == 2 and all(x["tipo"] != "link" for x in r["identificadores"])
    links = idf.listar(conn, servico=True, tipos=["link"])["identificadores"]
    assert sorted(x["valor_norm"] for x in links) == ["app.vivo/recarga", "receiteria.com.br/bolo"]
    assert all(x["so_servico"] for x in links)


def test_fonte_fora_do_caso_nao_conta(cena):
    conn, _ = cena
    idf.atualizar(conn)
    conn.execute("UPDATE fontes SET fora_em = ? WHERE rotulo = 'Celular B'", (now_iso(),))
    cpf = next(x for x in idf.listar(conn)["identificadores"] if x["tipo"] == "cpf")
    assert cpf["fontes"] == 1


def test_decisao(cena):
    conn, _ = cena
    idf.atualizar(conn)
    idf.decidir(conn, "cpf", "52998224725", "confirmado", " do alvo ", "analista")
    assert [x["valor_norm"] for x in idf.listar(conn, decisao="confirmado")["identificadores"]] == ["52998224725"]
    assert idf.listar(conn, decisao="pendente")["total"] == 1
    assert [x["nota"] for x in idf.confirmados(conn)] == ["do alvo"]
    idf.decidir(conn, "cpf", "52998224725", None, None, "analista")
    assert idf.confirmados(conn) == []
    with pytest.raises(ValueError):
        idf.decidir(conn, "cpf", "1", "talvez", None, "analista")


def test_do_item_e_filtro(cena):
    conn, i = cena
    idf.atualizar(conn)
    d = idf.do_item(conn, i["cita_c"])
    assert [(x["tipo"], x["fontes"]) for x in d["identificadores"]] == [("telefone", 1), ("cpf", 2)]
    assert d["itens"] == [i["audio"], i["de_b"]]
    assert d["marcas"][i["de_b"]] == "CPF 529.982.247-25"
    from kinsight.query import Filtros

    w, p = Filtros(identificador="cpf:52998224725").sql("America/Sao_Paulo")
    ids = [
        r[0]
        for r in conn.execute(
            f"SELECT a.id FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id "
            f"LEFT JOIN revisoes r ON r.audio_id = a.id LEFT JOIN llm_itens l ON "
            f"l.audio_id = a.id WHERE {w}",
            p,
        )
    ]
    assert sorted(ids) == sorted([i["cita_c"], i["de_b"]])


def test_api(cena, api):
    conn, i = cena
    idf.atualizar(conn)
    r = api.get("/api/identificadores", params={"min_fontes": 2})
    assert r.status_code == 200, r.text
    assert [x["exibir"] for x in r.json()["identificadores"]] == ["529.982.247-25"]
    d = api.get(f"/api/identificadores/item/{i['cita_c']}").json()
    assert d["lido"] and [x["id"] for x in d["itens"]] == [i["audio"], i["de_b"]]
    assert (
        api.post(
            "/api/identificadores/decisao", json={"tipo": "cpf", "valor_norm": "52998224725", "decisao": "confirmado"}
        ).status_code
        == 200
    )
    assert api.get("/api/identificadores", params={"decisao": "confirmado"}).json()["total"] == 1
    assert (
        api.post("/api/identificadores/decisao", json={"tipo": "xyz", "valor_norm": "1", "decisao": None}).status_code
        == 422
    )
    n = api.get("/api/audios", params={"identificador": "cpf:52998224725", "limit": 5}).json()["total"]
    assert n == 2


class _Ctx:
    """O mínimo do Contexto de uma tarefa para o ajudante ler_identificadores."""

    def __init__(self, conn, cancelar=False):
        self.conn, self.cancelar, self.logs = conn, cancelar, []

    def etapa(self, *_a, **_k):
        pass

    def progresso(self, *_a, **_k):
        from kinsight.tarefas.base import Cancelada

        if self.cancelar:
            raise Cancelada()

    def log(self, msg, *_a):
        self.logs.append(msg)


def test_leitura_no_fim_das_tarefas_que_mudam_o_texto(cena):
    """Transcrição adotada e texto das mídias mudam o texto em uso: as tarefas leem de novo no fim (por fonte na
    Central), e cancelar a tarefa durante a leitura cancela de verdade (não vira "ficou pendente")."""
    from kinsight.tarefas.base import Cancelada
    from kinsight.tarefas.operacoes.comum import ler_identificadores

    conn, i = cena
    pf = idf.situacao_por_fonte(conn)
    assert sum(f["pendentes"] for f in pf.values()) == 4 and all(f["lidos"] == 0 for f in pf.values())
    with pytest.raises(Cancelada):
        ler_identificadores(_Ctx(conn, cancelar=True))
    assert idf.situacao(conn)["pendentes"] == 0  # o lote lido antes do cancelamento fica gravado
    conn.execute("UPDATE audios SET midia = 'placa ABC1D23' WHERE id = ?", (i["nada"],))
    assert idf.situacao_por_fonte(conn)[2]["pendentes"] == 1
    ctx = _Ctx(conn)
    ler_identificadores(ctx)
    assert ctx.logs
    assert ("placa", "ABC1D23") in {(r[0], r[1]) for r in conn.execute("SELECT tipo, valor_norm FROM identificadores")}
    ctx = _Ctx(conn)
    ler_identificadores(ctx)  # nada mudou: não enche o registro da tarefa
    assert ctx.logs == []
