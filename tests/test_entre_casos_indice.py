"""Índice de chaves do caso para o cruzamento entre casos (``kinsight.entre_casos``)."""

from __future__ import annotations

import json
import uuid

import pytest

from kinsight import entre_casos
from kinsight import identificadores as idf
from kinsight.casos import anexar_caso, atualizar_config, ler_config
from kinsight.db import get_meta, now_iso

A = "5527990000001"  # titular do aparelho A
B = "5527990000002"  # titular do aparelho B
C = "5527981112222"  # terceiro
GRUPO = "120363000000000001@g.us"
CPF = "52998224725"
IMEI = "356938035643809"
SHA = "ab" * 32
AUT = "Autorização sintética 1/2026"


def _inserir(conn, tabela: str, **dados) -> int:
    marcas = ",".join("?" * len(dados))
    return conn.execute(f"INSERT INTO {tabela}({','.join(dados)}) VALUES ({marcas})", list(dados.values())).lastrowid


def _fonte(conn, rotulo: str) -> int:
    return _inserir(conn, "fontes", tipo="ufdr", rotulo=rotulo, caminho=f"/x/{rotulo}", importado_em=now_iso())


def _conta(conn, numero: str, **mais) -> int:
    conn.execute("INSERT OR IGNORE INTO contas(numero) VALUES (?)", (numero,))
    for k, v in mais.items():
        conn.execute(f"UPDATE contas SET {k} = ? WHERE numero = ?", (v, numero))
    return conn.execute("SELECT id FROM contas WHERE numero = ?", (numero,)).fetchone()[0]


def _conversa(conn, conta: int, jid: str, tipo: str = "individual", numero: str | None = None, **mais) -> int:
    return _inserir(conn, "conversas", conta_id=conta, jid=jid, tipo=tipo, numero=numero, **mais)


def _item(conn, fonte: int, conversa: int, ts: int = 1_700_000_000, **mais) -> int:
    conta = conn.execute("SELECT conta_id FROM conversas WHERE id = ?", (conversa,)).fetchone()[0]
    dados = {"tipo": "texto", "ts_epoch": ts, "nome": "i", "conta_id": conta, "conversa_id": conversa} | mais
    return _inserir(conn, "audios", fonte_id=fonte, **dados)


@pytest.fixture
def cena(conn):
    fa, fb = _fonte(conn, "Celular A"), _fonte(conn, "Celular B")
    ka, kb = _conta(conn, A, email="Alvo@Exemplo.com"), _conta(conn, B)
    x: dict = {"fa": fa, "fb": fb, "ka": ka, "kb": kb}
    x["ac"] = _conversa(conn, ka, f"{C}@s.whatsapp.net", numero=C)
    x["ab"] = _conversa(conn, ka, f"{B}@s.whatsapp.net", numero=B)
    x["ba"] = _conversa(conn, kb, f"{A}@s.whatsapp.net", numero=A)
    x["ga"] = _conversa(conn, ka, GRUPO, tipo="grupo")
    x["cita"] = _item(conn, fa, x["ac"], texto="chama no (27) 98111-2222, CPF 529.982.247-25")
    x["orig"] = _item(conn, fa, x["ab"], ts=1_700_000_100, texto="oi")
    # B só tem a cópia da mensagem de A: o titular e a conta dele continuam no índice
    x["copia"] = _item(conn, fb, x["ba"], ts=1_700_000_100, texto="oi", duplicata_de=x["orig"])
    x["no_grupo"] = _item(conn, fa, x["ga"], ts=1_700_000_200, texto="no grupo")
    _inserir(conn, "aparelhos", fonte_id=fa, imei=IMEI)
    _inserir(
        conn, "conversa_membros", conversa_id=x["ga"], identificador=f"{C}@s.whatsapp.net", telefone=C, fonte_id=fa
    )
    cid = _inserir(conn, "contatos", fonte_id=fb, nome="Gordo")
    _inserir(conn, "contato_ids", contato_id=cid, tipo="telefone", valor=C, valor_norm=C)
    x["pessoa"] = _inserir(
        conn, "entidades", tipo="pessoa", nome="P", origem="analista", atualizado_em=now_iso(), criado_em=now_iso()
    )
    for tipo, vn, estado in (("documento", CPF, "confirmado"), ("placa", "abc1d23", "sugerido")):
        _inserir(conn, "entidade_ids", entidade_id=x["pessoa"], tipo=tipo, valor=vn, valor_norm=vn, origem="analista",
                 estado=estado)  # fmt: skip
    imp = _inserir(conn, "pix_importacoes", arquivo="p.csv", sha256="0", tamanho=1, registros=1, importado_em=now_iso())
    _inserir(conn, "pix_chaves", importacao_id=imp, chave="+5527981112222", tipo_chave="TELEFONE", cpf_cnpj=CPF,
             eventos="[]", bruto="{}")  # fmt: skip
    g = _inserir(
        conn,
        "fontes",
        tipo="google_telematico",
        caminho="/x/g",
        importado_em=now_iso(),
        parametros=json.dumps({"email": "conta@gmail.com", "conta": {"sms_recuperacao": "+5527981112222 [BR]"}}),
    )
    x["g"] = g
    conn.commit()
    idf.atualizar(conn)
    return conn, x


def _indice(conn) -> dict[tuple[str, str, str], dict]:
    return {(r["tipo"], r["chave"], r["papel"]): dict(r) for r in conn.execute("SELECT * FROM cruz_chaves")}


def _montar(conn) -> dict:
    conn.commit()
    entre_casos.montar(conn)
    return _indice(conn)


def test_cada_papel(cena):
    conn, _ = cena
    assert entre_casos.situacao(conn)["situacao"] == "sem_indice"
    i = _montar(conn)
    tel_a, tel_b, tel_c = "552790000001", "552790000002", "552781112222"  # sem o nono dígito
    esperado = {
        ("telefone", tel_a, "titular"),
        ("telefone", tel_b, "titular"),
        ("email", "alvo@exemplo.com", "titular"),
        ("imei", IMEI[:14], "aparelho"),
        ("grupo", GRUPO, "grupo"),
        ("telefone", tel_b, "conversa"),
        ("telefone", tel_c, "conversa"),
        ("cpf", CPF, "pessoa"),
        ("placa", "ABC1D23", "pessoa_sugerida"),
        ("telefone", tel_c, "pix"),
        ("cpf", CPF, "pix"),
        ("email", "conta@gmail.com", "conta_google"),
        ("telefone", tel_c, "conta_google"),
        ("telefone", tel_c, "citado"),
        ("cpf", CPF, "citado"),
        ("telefone", tel_c, "membro"),
        ("telefone", tel_c, "agenda"),
    }
    assert esperado <= set(i), esperado - set(i)
    conv = i[("telefone", tel_c, "conversa")]
    assert (conv["itens"], conv["conversas"], conv["primeira"], conv["sinal"]) == (1, 1, 1_700_000_000, None)
    assert i[("telefone", tel_c, "membro")]["conversas"] == 1
    # a conversa que só tem cópia não conta, mas o titular existe
    b = i[("telefone", tel_b, "titular")]
    assert (b["itens"], b["conversas"], b["primeira"]) == (0, 0, None)
    a = i[("telefone", tel_a, "titular")]
    assert (a["itens"], a["conversas"]) == (3, 3)
    # duplicata não conta: a conversa vista de B não tem item próprio
    assert ("telefone", tel_a, "conversa") not in i
    s = entre_casos.situacao(conn)
    assert s["situacao"] == "atualizado" and s["totais"]["linhas"] == len(i)
    estado = json.loads(get_meta(conn, "cruz_indice"))
    assert uuid.UUID(estado["uid"]) and estado["versao"] == entre_casos.VERSAO


def test_fonte_fora_do_caso_nao_entra_por_nenhum_papel(cena):
    conn, x = cena
    conn.execute("UPDATE fontes SET fora_em = ? WHERE id IN (?, ?)", (now_iso(), x["fa"], x["g"]))
    papeis = {p for _, _, p in _montar(conn)}
    assert not papeis & {"aparelho", "grupo", "citado", "membro", "conta_google"}
    assert "agenda" in papeis  # a agenda é de B
    conn.execute("UPDATE fontes SET fora_em = ? WHERE id = ?", (now_iso(), x["fb"]))
    assert not {p for _, _, p in _montar(conn)} & {"titular", "conversa", "agenda"}


def test_arquivos(cena):
    conn, x = cena
    fa, ac = x["fa"], x["ac"]
    normal = _item(conn, fa, ac, tipo="imagem", sha256=SHA, tamanho=10)
    _inserir(conn, "anexos", audio_id=normal, seq=1, tipo="imagem", sha256=SHA, tamanho=10)
    _item(conn, fa, ac, tipo="figurinha", sha256="01" * 32, tamanho=10)
    _item(conn, fa, ac, tipo="imagem", sha256="02" * 32, tamanho=0)
    _item(conn, fa, ac, tipo="documento", sha256="03" * 32, tamanho=10, app="aparelho")
    _item(conn, fa, ac, tipo="video", sha256="04" * 32, tamanho=10, encaminhada=1)
    for conversa in (ac, x["ab"], x["ga"], x["ba"]):
        _item(conn, fa, conversa, tipo="audio", sha256="05" * 32, tamanho=10)
    mail = _item(conn, fa, ac, app="email")
    _inserir(conn, "anexos", audio_id=mail, seq=1, tipo="imagem", sha256="06" * 32, tamanho=10)
    _inserir(conn, "anexos", audio_id=mail, seq=2, tipo="documento", sha256="07" * 32, tamanho=10)
    _item(conn, fa, ac, tipo="imagem", sha256="08" * 32, tamanho=10, duplicata_de=normal)
    arq = {c: r for (t, c, _), r in _montar(conn).items() if t == "arquivo"}
    assert set(arq) == {s.upper() for s in (SHA, "04" * 32, "05" * 32, "07" * 32)}
    assert (arq[SHA.upper()]["itens"], arq[SHA.upper()]["sinal"]) == (1, None)
    assert arq[("04" * 32)]["sinal"] == "circulacao"
    assert (arq[("05" * 32)]["conversas"], arq[("05" * 32)]["sinal"]) == (4, "circulacao")


def test_servico_e_grupo_grande(cena):
    conn, x = cena
    sms = _conversa(conn, x["ka"], "Vivo", app="telefone")
    _item(conn, x["fa"], sms, app="telefone", remetente="Vivo", texto="ligue (27) 99999-0000")
    _item(conn, x["fa"], x["ac"], texto="atendimento (27) 3003-1234")
    for i in range(201):
        _inserir(conn, "conversa_membros", conversa_id=x["ga"], identificador=f"m{i}", fonte_id=x["fa"])
    conn.commit()
    idf.atualizar(conn)
    i = _montar(conn)
    assert i[("telefone", "552799990000", "citado")]["sinal"] == "servico"  # só em mensagem de serviço
    assert i[("telefone", "552730031234", "citado")]["sinal"] == "servico"  # prefixo de central
    assert i[("telefone", "552781112222", "citado")]["sinal"] is None
    assert i[("grupo", GRUPO, "grupo")]["sinal"] == "grupo_grande"


def _cnpj(n: int) -> str:
    """CNPJ sintético com os dígitos verificadores certos."""
    d = f"{n:08d}0001"
    for pesos in ((5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2), (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)):
        resto = sum(int(a) * p for a, p in zip(d, pesos, strict=True)) % 11
        d += str(0 if resto < 2 else 11 - resto)
    return d


def _formatado(c: str) -> str:
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"


def test_cnpj_de_banco_e_lista_de_cnpjs(cena):
    conn, x = cena
    banco = "00000000000191"  # Banco do Brasil
    lista20 = [_cnpj(90_000_000 + i) for i in range(20)]
    lista19 = [_cnpj(91_000_000 + i) for i in range(19)]
    for cnpjs in ([banco, *lista20], lista19):
        _item(conn, x["fa"], x["ac"], texto="rede credenciada: " + "; ".join(map(_formatado, cnpjs)))
    _item(conn, x["fa"], x["ab"], texto=f"nota para {_formatado(lista20[1])}")
    conn.commit()
    idf.atualizar(conn)
    i = _montar(conn)
    sinal = lambda c: i[("cnpj", c, "citado")]["sinal"]  # noqa: E731
    assert sinal(banco) == "servico"  # banco vale como serviço mesmo dentro de lista
    assert sinal(lista20[0]) == "lista"
    assert sinal(lista20[1]) is None  # também numa mensagem comum
    assert sinal(lista19[0]) is None


def test_telefone_com_e_sem_o_nono_digito_e_grupo_local(cena):
    conn, x = cena
    antiga = _conversa(conn, x["kb"], "552781112222@s.whatsapp.net", numero="552781112222")
    _item(conn, x["fb"], antiga)
    local = _conversa(conn, x["kb"], "17", tipo="grupo", app="sms")  # id local do aparelho: não cruza casos
    _item(conn, x["fb"], local)
    i = _montar(conn)
    r = i[("telefone", "552781112222", "conversa")]
    assert (r["itens"], r["conversas"]) == (2, 2)
    assert [c for t, c, _ in i if t == "grupo"] == [GRUPO]


def test_descartado_tira_so_o_citado(cena):
    conn, _ = cena
    idf.decidir(conn, "cpf", CPF, "descartado", None, "analista")
    papeis = {p for t, c, p in _montar(conn) if c == CPF}
    assert papeis == {"pessoa", "pix"}


def test_entidade_inativa(cena):
    conn, x = cena
    conn.execute("UPDATE entidades SET estado = 'descartada' WHERE id = ?", (x["pessoa"],))
    assert not {p for _, _, p in _montar(conn)} & {"pessoa", "pessoa_sugerida"}


@pytest.mark.parametrize(
    "mudanca",
    [
        "UPDATE fontes SET fora_em = '2026-01-01T00:00:00Z' WHERE rotulo = 'Celular B'",
        "DELETE FROM audios WHERE texto = 'no grupo'",
        "UPDATE audios SET texto = 'outro texto' WHERE texto = 'no grupo'",
        "UPDATE audios SET duplicata_de = NULL",
        "DELETE FROM contatos",
        "DELETE FROM conversa_membros",
        "DELETE FROM pix_chaves",
        "INSERT INTO identificadores_decisoes VALUES ('cpf', '1', 'descartado', NULL, 'x', '2026-01-01T00:00:00Z')",
        "UPDATE entidade_ids SET estado = 'rejeitado'",
        "INSERT INTO execucoes(tipo, iniciado_em) VALUES ('importar_fotos', '2026-01-01T00:00:00Z')",
    ],
)
def test_indice_envelhece(cena, mudanca):
    conn, _ = cena
    _montar(conn)
    conn.execute("INSERT INTO execucoes(tipo, iniciado_em) VALUES ('indexar_cruzamento', '2026-01-01T00:00:00Z')")
    assert entre_casos.situacao(conn)["situacao"] == "atualizado"
    conn.execute(mudanca)
    assert entre_casos.situacao(conn)["situacao"] == "desatualizado"


def test_gerar_saida_nao_envelhece(cena):
    from kinsight.entre_casos.indice import _SO_SAIDA
    from kinsight.tarefas import operacoes  # noqa: F401  (registra)
    from kinsight.tarefas.base import REGISTRO

    conn, _ = cena
    _montar(conn)
    assert set(_SO_SAIDA) <= set(REGISTRO)  # nome trocado deixaria de valer em silêncio
    conn.executemany(
        "INSERT INTO execucoes(tipo, iniciado_em) VALUES (?, '2026-01-01T00:00:00Z')", [(o,) for o in _SO_SAIDA]
    )
    assert entre_casos.situacao(conn)["situacao"] == "atualizado"


def test_situacao_nao_migra_o_caso(cfg, inst, caso, conn):
    from typer.testing import CliRunner

    from kinsight.cli import app

    conn.execute("DROP TABLE cruz_chaves")
    conn.execute("PRAGMA user_version = 47")
    conn.commit()
    r = CliRunner().invoke(app, ["entre-casos", "situacao", "--json"])
    assert r.exit_code == 0, r.output
    assert [x["situacao"] for x in json.loads(r.output)] == ["sem_indice"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 47
    assert not list(caso.pasta.glob("*.bak"))


def test_duas_execucoes_dao_a_mesma_saida(cena):
    conn, _ = cena
    linhas = lambda: [tuple(r) for r in conn.execute("SELECT * FROM cruz_chaves ORDER BY tipo, chave, papel")]  # noqa: E731
    _montar(conn)
    antes, uid = linhas(), json.loads(get_meta(conn, "cruz_indice"))["uid"]
    _montar(conn)
    assert linhas() == antes and json.loads(get_meta(conn, "cruz_indice"))["uid"] == uid
    assert not conn.execute("SELECT 1 FROM sqlite_temp_master WHERE name LIKE 'cruz_%'").fetchone()


def test_falha_no_meio_mantem_o_indice_anterior(cena):
    conn, _ = cena
    antes = _montar(conn)

    def parar(feito, total):
        if feito == 3:
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        entre_casos.montar(conn, parar)
    assert _indice(conn) == antes and not conn.in_transaction


def test_operacao_e_cli(cfg, inst, caso, cena):
    from typer.testing import CliRunner

    from kinsight.cli import app

    conn, _ = cena
    conn.execute("DELETE FROM identificadores_lidos")
    conn.commit()
    cli = CliRunner()
    r = cli.invoke(app, ["entre-casos", "indexar", "--caso", caso.slug])
    assert r.exit_code == 0, r.output
    assert conn.execute("SELECT count(*) FROM identificadores_lidos").fetchone()[0] > 0  # leu antes de montar
    r = cli.invoke(app, ["entre-casos", "situacao", "--json"])
    assert r.exit_code == 0, r.output
    [linha] = json.loads(r.output)
    assert (linha["caso"], linha["situacao"], linha["autorizado"]) == (caso.slug, "atualizado", False)


def test_autorizacao_some_no_anexar_e_no_pacote(cfg, inst, caso, conn, tmp_path):
    from kinsight.casos import criar_caso_para_pacote
    from kinsight.export.pacote_caso import empacotar, importar

    atualizar_config(inst, caso, conn, {"autorizacao_entre_casos": AUT}, "admin")
    assert ler_config(conn).autorizacao_entre_casos == AUT
    assert conn.execute("SELECT 1 FROM auditoria WHERE detalhes LIKE '%autorizacao_entre_casos%'").fetchone()
    zip_ = empacotar(conn, caso, tmp_path / "saida")["arquivo"]
    novo = criar_caso_para_pacote(cfg, inst, zip_)
    from kinsight.casos import abrir_caso

    destino = abrir_caso(novo)
    importar(destino, novo.pasta, zip_)
    assert ler_config(destino).autorizacao_entre_casos is None
    destino.close()

    inst.execute("DELETE FROM casos WHERE id = ?", (caso.id,))
    inst.commit()
    conn.commit()
    anexado = anexar_caso(inst, caso.pasta, usuario="admin")
    outra = abrir_caso(anexado)
    assert ler_config(outra).autorizacao_entre_casos is None
    outra.close()
