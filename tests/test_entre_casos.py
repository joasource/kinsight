"""Comparação entre casos (``kinsight.entre_casos``): quem entra, força, o que fica oculto, provas e auditoria."""

from __future__ import annotations

import json
import shutil
import sqlite3
import stat

import pytest

from kinsight import entre_casos
from kinsight.casos import abrir_caso, arquivar_caso, atualizar_config, caso_bloqueado
from kinsight.db import INSTANCIA_VERSION, init_instancia
from kinsight.entre_casos import consulta, decisoes, visuais
from kinsight.entre_casos.forca import forca, peso
from tests import entre_casos_sintetico as s

COMUM, AGENDA = "552781112222", "552783334444"
TIT_ALFA = "552790000001"
CENTRAL = s.CENTRAL


@pytest.fixture
def cena(cfg, inst):
    consulta._cache.clear()
    return s.cenario(cfg, inst)


def _cruzar(inst, cena, quem="analista", **kw):
    return entre_casos.cruzar(inst, cena[quem], **{"limite": 500} | kw)


def _por_uso(r: dict) -> dict[str, dict]:
    return {k["uso"]: k for k in r["chaves"]}


def _sql(caso, sql: str, *params) -> None:
    conn = abrir_caso(caso)
    conn.execute(sql, params)
    conn.commit()
    conn.close()


def _auditoria(caso, prefixo="entre_casos_") -> list[dict]:
    conn = abrir_caso(caso)
    linhas = conn.execute("SELECT * FROM auditoria WHERE acao LIKE ? ORDER BY id", (prefixo + "%",)).fetchall()
    conn.close()
    return [dict(r) | {"d": json.loads(r["detalhes"])} for r in linhas]


# ─── força ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("a", "b", "esperado"),
    [
        (3, 3, "forte"),
        (3, 2, "forte"),
        (1, 3, "forte"),
        (3, 0, "fraca"),
        (2, 2, "media"),
        (2, 1, "fraca"),
        (1, 1, "fraca"),
        (2, 0, "fraca"),
    ],
)
def test_forca_do_par(a, b, esperado):
    assert forca(a, b) == forca(b, a) == esperado


def test_pesos():
    assert [peso("telefone", p) for p in ("titular", "conversa", "agenda", "pessoa_sugerida")] == [3, 2, 1, 0]
    assert (peso("cpf", "citado"), peso("telefone", "citado"), peso("link", "citado")) == (2, 1, 0)
    assert (peso("grupo", "grupo"), peso("grupo", "grupo", "grupo_grande")) == (3, 2)


def test_lista_de_cnpjs_pesa_pouco():
    """Só em lista, o CNPJ é fraco entre dois casos, mas forte se for do titular do outro lado."""
    lista = peso("cnpj", "citado", "lista")
    assert lista == 1 and peso("cnpj", "citado") == 2
    assert forca(lista, peso("cnpj", "citado")) == forca(lista, lista) == "fraca"
    assert forca(lista, peso("cnpj", "titular")) == "forte"
    assert "lista" not in consulta.OCULTAVEIS


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("telefone:(27) 98111-2222", [("telefone", COMUM)]),
        ("+55 27 98111-2222", [("telefone", COMUM)]),
        ("529.982.247-25", [("cpf", "52998224725")]),
        ("52998224725", [("cpf", "52998224725"), ("telefone", "555298224725")]),
        ("Alguem@Exemplo.COM", [("email", "alguem@exemplo.com")]),
        ("abc-1d23", [("placa", "ABC1D23")]),
        ("imei:35-693803-564380-9", [("imei", "35693803564380")]),
        ("356938035643809", [("imei", "35693803564380")]),
        ("ab" * 32, [("arquivo", "AB" * 32)]),
        (s.GRUPO, [("grupo", s.GRUPO)]),
        ("5527981112222@s.whatsapp.net", [("telefone", COMUM)]),
        ("https://exemplo.invalid/convite", [("link", "exemplo.invalid/convite")]),
    ],
)
def test_ler_chave(texto, esperado):
    assert entre_casos.ler_chave(texto) == esperado


def test_ler_chave_invalida():
    for texto in ("", "qualquer coisa", "cpf:123"):
        with pytest.raises(ValueError):
            entre_casos.ler_chave(texto)


# ─── cruzar ──────────────────────────────────────────────────────────────────


def test_cruzar(inst, cena):
    r = _cruzar(inst, cena)
    k = _por_uso(r)
    assert [c["slug"] for c in r["casos"]] == ["alfa", "beta"]
    assert k[f"telefone:{TIT_ALFA}"]["forca"] == "forte"  # titular de um na agenda do outro
    assert k[f"grupo:{s.GRUPO}"]["forca"] == "forte"
    assert (
        k[f"telefone:{COMUM}"]["forca"] == k["cpf:52998224725"]["forca"] == k[f"arquivo:{s.FOTO}"]["forca"] == "media"
    )
    # só agenda é fraca, link é sugestão, serviço e circulação ficam ocultos
    assert not {f"telefone:{AGENDA}", f"telefone:{CENTRAL}", f"arquivo:{s.ARQUIVO}"} & set(k)
    assert not [u for u in k if u.startswith("link:")]
    assert r["ocultos"] == {"servico": 0, "circulacao": 1}  # o número de central seria só fraca
    assert _cruzar(inst, cena, forca_min="fraca")["ocultos"] == {"servico": 1, "circulacao": 1}
    assert r["total"] == len(r["chaves"]) == r["totais"]["forte"] + r["totais"]["media"]
    assert r["totais"]["fraca"] == 1
    ordem = [(c["forca"], c["tipo"], c["chave"]) for c in r["chaves"]]
    assert [o[0] for o in ordem] == sorted((o[0] for o in ordem), key=["forte", "media", "fraca"].index)
    grupo = k[f"grupo:{s.GRUPO}"]["casos"]
    assert [c["gravado"] for c in grupo] == [["Grupo visto de alfa"], ["Grupo visto de beta"]]
    assert k[f"telefone:{COMUM}"]["casos"][0]["gravado"] == [s.COMUM]
    assert k[f"arquivo:{s.FOTO}"]["casos"][0]["gravado"] == ["foto.jpg"]
    assert k[f"telefone:{COMUM}"]["pares"] == [
        {"casos": ["alfa", "beta"], "forca": "media", "decisao": None, "nota": None}
    ]


def test_opcoes_e_filtros(inst, cena):
    k = _por_uso(_cruzar(inst, cena, forca_min="fraca"))
    assert k[f"telefone:{AGENDA}"]["forca"] == "fraca"
    r = _cruzar(inst, cena, incluir_circulacao=True, forca_min="fraca")
    assert {f"telefone:{CENTRAL}", f"arquivo:{s.ARQUIVO}"} <= set(_por_uso(r))
    assert r["ocultos"] == {"servico": 0, "circulacao": 0}
    k = _por_uso(_cruzar(inst, cena, forca_min="fraca", incluir_sugestoes=True))
    assert k["link:exemplo.invalid/convite"]["forca"] == "fraca"
    assert [c["uso"] for c in _cruzar(inst, cena, tipos=["cpf"])["chaves"]] == ["cpf:52998224725"]
    assert _cruzar(inst, cena, casos=["alfa"])["chaves"] == []
    so_totais = _cruzar(inst, cena, limite=0)
    assert so_totais["chaves"] == [] and so_totais["total"] > 0
    for errado in ({"tipos": ["nome"]}, {"forca_min": "altissima"}):
        with pytest.raises(ValueError):
            _cruzar(inst, cena, **errado)


def test_paginacao_deterministica(inst, cena):
    tudo = _cruzar(inst, cena, forca_min="fraca")["chaves"]
    consulta._cache.clear()
    paginas = []
    for offset in range(0, len(tudo), 2):
        paginas += _cruzar(inst, cena, forca_min="fraca", limite=2, offset=offset)["chaves"]
    assert paginas == tudo and len(tudo) > 4


def test_terceiro_caso_nao_muda_nada(inst, cena):
    def respostas():
        consulta._cache.clear()
        return (
            _cruzar(inst, cena, forca_min="fraca"),
            entre_casos.onde_aparece(inst, cena["analista"], s.COMUM),
            entre_casos.situacao_dos_casos(inst, cena["analista"]),
        )

    def erro(slug):
        with pytest.raises(Exception) as e:
            _cruzar(inst, cena, casos=["alfa", slug])
        return type(e.value), str(e.value).replace(slug, "X")

    com = respostas()
    assert erro("gama") == erro("nao-existe")
    assert "gama" not in json.dumps(com, ensure_ascii=False).casefold()
    inst.execute("DELETE FROM casos WHERE slug = 'gama'")
    inst.commit()
    assert respostas() == com


def test_cache_nao_vaza_entre_usuarios(inst, cena):
    admin = _cruzar(inst, cena, "admin")
    analista = _cruzar(inst, cena)
    assert [c["slug"] for c in admin["casos"]] == ["alfa", "beta", "gama"]
    assert [c["slug"] for c in analista["casos"]] == ["alfa", "beta"]
    assert all({c["slug"] for c in k["casos"]} <= {"alfa", "beta"} for k in analista["chaves"])
    assert _cruzar(inst, cena, "admin") == admin


def test_sem_autorizacao_antigo_ausente_e_arquivado(cfg, inst, cena):
    alfa, beta, gama = (cena[n][0] for n in s.TITULAR)
    conn = abrir_caso(gama)
    atualizar_config(inst, gama, conn, {"autorizacao_entre_casos": None}, "admin")
    conn.close()
    r = _cruzar(inst, cena, "admin")
    assert r["fora"]["sem_autorizacao"] == [{"slug": "gama", "nome": "Gama"}]
    assert [c["slug"] for c in r["casos"]] == ["alfa", "beta"]
    r = _cruzar(inst, cena, "admin", dispensar_autorizacao=True)  # só o token admin do MCP usa
    assert [c["slug"] for c in r["casos"]] == ["alfa", "beta", "gama"]

    # versão antiga: fica de fora como sem índice e não é migrado
    conn = sqlite3.connect(beta.db_path)
    conn.execute("PRAGMA user_version = 47")
    conn.commit()
    conn.close()
    antes = len(_auditoria_crua(beta))
    r = _cruzar(inst, cena, "admin")
    assert [c["slug"] for c in r["fora"]["sem_indice"]] == ["beta"] and r["chaves"] == []
    conn = sqlite3.connect(beta.db_path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 47
    conn.close()
    assert not list(beta.pasta.glob("*.bak"))
    assert len(_auditoria_crua(beta)) == antes  # caso que não participa não é escrito

    shutil.move(alfa.pasta, alfa.pasta.with_name("sumiu"))
    r = _cruzar(inst, cena, "admin")
    assert [c["slug"] for c in r["fora"]["indisponivel"]] == ["alfa"] and r["chaves"] == []
    shutil.move(alfa.pasta.with_name("sumiu"), alfa.pasta)
    with caso_bloqueado(alfa.id):  # mudando de pasta
        assert [c["slug"] for c in _cruzar(inst, cena, "admin")["fora"]["indisponivel"]] == ["alfa"]

    arquivar_caso(inst, "gama")
    assert [c["slug"] for c in entre_casos.situacao_dos_casos(inst, cena["admin"])] == ["alfa", "beta"]


def _auditoria_crua(caso) -> list:
    conn = sqlite3.connect(caso.db_path)
    linhas = conn.execute("SELECT 1 FROM auditoria WHERE acao LIKE 'entre_casos_%'").fetchall()
    conn.close()
    return linhas


def test_ignorado(inst, cena):
    decisoes.ignorar(inst, "(27) 98111-2222", "comércio", "admin")
    assert f"telefone:{COMUM}" not in _por_uso(_cruzar(inst, cena))
    [k] = entre_casos.onde_aparece(inst, cena["analista"], f"telefone:{s.COMUM}")["chaves"]
    assert k["ignorado"] and k["forca"] is None and "comércio" not in json.dumps(k, ensure_ascii=False)
    assert [i["chave"] for i in decisoes.ignorados(inst)] == [COMUM]
    decisoes.deixar_de_ignorar(inst, f"telefone:{COMUM}", "admin")
    assert f"telefone:{COMUM}" in _por_uso(_cruzar(inst, cena))
    with pytest.raises(LookupError):
        decisoes.deixar_de_ignorar(inst, f"telefone:{COMUM}", "admin")


def test_descartar_um_par_entre_tres(inst, cena):
    uso = f"telefone:{COMUM}"
    decisoes.decidir(inst, cena["admin"], ["beta", "alfa"], uso, "descartado", "homônimo de gama")
    k = _por_uso(_cruzar(inst, cena, "admin"))[uso]
    assert [p["casos"] for p in k["pares"]] == [["alfa", "gama"], ["beta", "gama"]]
    assert [c["slug"] for c in k["casos"]] == ["alfa", "beta", "gama"]
    assert uso not in _por_uso(_cruzar(inst, cena))  # quem só vê os dois não vê mais
    [detalhe] = entre_casos.onde_aparece(inst, cena["analista"], uso)["chaves"]
    assert detalhe["forca"] is None and detalhe["pares"][0]["decisao"] == "descartado"
    for nome in ("alfa", "beta"):
        linha = _auditoria(cena[nome][0], "entre_casos_decisao")[0]
        texto = json.dumps(linha, ensure_ascii=False).casefold()
        outro = "beta" if nome == "alfa" else "alfa"
        assert outro not in texto and "gama" not in texto and "homônimo" not in texto
    decisoes.decidir(inst, cena["admin"], ["alfa", "beta"], uso, None)
    assert len(_por_uso(_cruzar(inst, cena))[uso]["pares"]) == 1
    decisoes.decidir(inst, cena["analista"], ["alfa", "beta"], uso, "confirmado", "é o mesmo")
    assert _por_uso(_cruzar(inst, cena))[uso]["pares"][0]["decisao"] == "confirmado"


def test_descartados(inst, cena):
    uso = f"telefone:{COMUM}"
    decisoes.decidir(inst, cena["analista"], ["beta", "alfa"], uso, "descartado", "homônimo")
    [d] = decisoes.descartados(inst, cena["analista"])
    assert (d["tipo"], d["chave"], d["nota"]) == ("telefone", COMUM, "homônimo")
    assert [c["slug"] for c in d["casos"]] == ["alfa", "beta"] and d["decidido_por"] == cena["analista"]["login"]
    assert d["pode_desfazer"] is True
    # quem não acessa os dois casos não fica sabendo; quem só lê vê, mas não desfaz
    assert decisoes.descartados(inst, cena["leitora"]) == [d | {"pode_desfazer": False}]
    inst.execute("DELETE FROM acessos_caso WHERE usuario_id = ?", (cena["leitora"]["id"],))
    assert decisoes.descartados(inst, cena["leitora"]) == []
    # confirmar no lugar, ou desfazer, tira da lista
    decisoes.decidir(inst, cena["analista"], ["alfa", "beta"], uso, "confirmado")
    assert decisoes.descartados(inst, cena["analista"]) == []


def test_decisao_recusas(inst, cena):
    with pytest.raises(PermissionError):
        decisoes.decidir(inst, cena["leitora"], ["alfa", "beta"], f"telefone:{COMUM}", "confirmado")
    with pytest.raises(Exception, match="não está no cruzamento"):
        decisoes.decidir(inst, cena["analista"], ["alfa", "beta"], "cpf:11144477735", "confirmado")
    with pytest.raises(Exception, match="Caso não encontrado"):
        decisoes.decidir(inst, cena["analista"], ["alfa", "gama"], f"telefone:{COMUM}", "confirmado")
    with pytest.raises(ValueError, match="dois casos"):
        decisoes.decidir(inst, cena["analista"], ["alfa", "alfa"], f"telefone:{COMUM}", "confirmado")


# ─── provas ──────────────────────────────────────────────────────────────────


def _papeis(k: dict, slug: str) -> dict:
    return {p["papel"]: p for c in k["casos"] if c["slug"] == slug for p in c["papeis"]}


def test_provas(inst, cena):
    onde = lambda texto, **kw: entre_casos.onde_aparece(inst, cena["analista"], texto, **kw)["chaves"]  # noqa: E731
    [k] = onde("529.982.247-25")
    v = _papeis(k, "alfa")["citado"]["provas"][0]
    assert v["item"] == cena["alfa"][1]["cita"] and "529.982.247-25" in v["trecho"]
    assert v["fonte"] == {"id": cena["alfa"][1]["fonte"], "rotulo": "Celular alfa", "sha256": s.SHA_FONTE["alfa"]}
    assert v["quando"] and v["origem"] and v["link"] == f"/analise?audio={v['item']}&caso=alfa"

    [k] = onde(f"telefone:{s.TITULAR['alfa']}")
    assert k["forca"] == "forte"
    titular, agenda = _papeis(k, "alfa")["titular"], _papeis(k, "beta")["agenda"]
    assert titular["vivo"] and titular["provas"][0]["item"] and "conta" in titular["provas"][0]["registro"]
    assert agenda["provas"][0]["item"] is None and "Alvo Alfa" in agenda["provas"][0]["registro"]

    [k] = onde(s.FOTO)
    v = _papeis(k, "beta")["arquivo"]["provas"][0]
    assert (v["sha256"], v["item"]) == (s.FOTO, cena["beta"][1][s.FOTO])
    assert v["origem"]["caminho"] == "files/beta/CDCD.jpg"

    [k] = onde(s.GRUPO, provas=1)
    assert len(_papeis(k, "alfa")["grupo"]["provas"]) == 1
    [k] = onde(s.GRUPO, provas=0)
    assert _papeis(k, "alfa")["grupo"]["vivo"] is None and k["forca"] == "forte"
    r = entre_casos.onde_aparece(inst, cena["analista"], "cpf:11144477735")
    assert r["chaves"] == [] and r["consultadas"] == ["cpf:11144477735"]
    # serviço aparece na consulta direta, com o sinal; sugestão só quando pedida
    [k] = onde(CENTRAL)
    assert _papeis(k, "alfa")["citado"]["sinal"] == "servico"
    assert onde(s.LINK) == [] and onde(s.LINK, incluir_sugestoes=True)[0]["forca"] == "fraca"


def test_provas_de_membro_pix_aparelho_pessoa_e_conta(cfg, inst, cena):
    alfa, x = cena["alfa"]
    conn = abrir_caso(alfa)
    s.inserir(conn, "aparelhos", fonte_id=x["fonte"], imei="356938035643809", modelo="M1")
    s.inserir(conn, "conversa_membros", conversa_id=x["grupo"], identificador="m1", telefone=s.AGENDA,
              fonte_id=x["fonte"])  # fmt: skip
    p = s.inserir(conn, "entidades", tipo="pessoa", nome="Fulana", origem="analista", atualizado_em="x", criado_em="x")
    for tipo, v, estado in (("telefone", s.AGENDA, "confirmado"), ("placa", "abc1d23", "sugerido")):
        s.inserir(conn, "entidade_ids", entidade_id=p, tipo=tipo, valor=v, valor_norm=v, origem="analista",
                  estado=estado)  # fmt: skip
    imp = s.inserir(conn, "pix_importacoes", arquivo="p.csv", sha256="0", tamanho=1, registros=1, importado_em="x")
    s.inserir(conn, "pix_chaves", importacao_id=imp, chave="+5527983334444", tipo_chave="TELEFONE", nome="Beltrano",
              eventos="[]", bruto="{}")  # fmt: skip
    conn.commit()
    conn.close()
    s.indexar(alfa)
    onde = lambda texto, **kw: entre_casos.onde_aparece(inst, cena["analista"], texto, **kw)["chaves"][0]  # noqa: E731
    papeis = _papeis(onde(f"telefone:{s.AGENDA}"), "alfa")
    assert {"agenda", "membro", "pessoa", "pix"} <= set(papeis) and all(v["vivo"] for v in papeis.values())
    assert "Fulana" in papeis["pessoa"]["provas"][0]["registro"]
    assert "Beltrano" in papeis["pix"]["provas"][0]["registro"]
    assert _papeis(onde("imei:356938035643809"), "alfa")["aparelho"]["vivo"]
    sugerida = _papeis(onde("abc1d23", incluir_sugestoes=True), "alfa")["pessoa_sugerida"]
    assert sugerida["vivo"] and "Fulana" not in json.dumps(sugerida, ensure_ascii=False)


def test_fonte_fora_depois_de_indexar_nao_da_prova(inst, cena):
    beta, x = cena["beta"]
    _sql(beta, "UPDATE fontes SET fora_em = '2026-01-01T00:00:00Z' WHERE id = ?", x["fonte"])
    r = entre_casos.onde_aparece(inst, cena["analista"], f"telefone:{s.COMUM}")
    assert [c["desatualizado"] for c in r["casos"]] == [False, True]
    [k] = r["chaves"]
    bloco = k["casos"][1]
    assert bloco["slug"] == "beta" and bloco["aviso"] == consulta.SEM_PROVA
    assert all(p["vivo"] is False and p["provas"] == [] for p in bloco["papeis"])
    assert k["forca"] is None and k["pares"] == []
    assert _cruzar(inst, cena)["casos"][1]["desatualizado"]  # o índice velho ainda entra no cruzamento


def test_descarte_no_caso_tira_a_prova(inst, cena):
    _sql(
        cena["beta"][0],
        "INSERT INTO identificadores_decisoes VALUES ('cpf', '52998224725', 'descartado', NULL, 'x', 'agora')",
    )
    [k] = entre_casos.onde_aparece(inst, cena["analista"], "cpf:52998224725")["chaves"]
    assert k["casos"][1]["aviso"] == consulta.SEM_PROVA


def test_mesma_extracao(inst, cena):
    assert _cruzar(inst, cena)["pares_mesma_extracao"] == []
    beta, x = cena["beta"]
    _sql(beta, "UPDATE fontes SET sha256 = ? WHERE id = ?", s.SHA_FONTE["alfa"], x["fonte"])
    assert _cruzar(inst, cena)["pares_mesma_extracao"] == [
        {"casos": ["alfa", "beta"], "motivos": ["mesmo arquivo de extração"]}
    ]


# ─── auditoria ───────────────────────────────────────────────────────────────


def test_auditoria_so_com_o_que_saiu_do_caso(inst, cena):
    alfa, beta, gama = (cena[n][0] for n in s.TITULAR)
    _cruzar(inst, cena)
    entre_casos.onde_aparece(inst, cena["analista"], "cpf:111.444.777-35")  # não existe em caso nenhum
    entre_casos.onde_aparece(inst, cena["analista"], f"telefone:{s.TITULAR['beta']}", acao="mcp_onde", extra={"t": 7})
    a, b = _auditoria(alfa), _auditoria(beta)
    assert [x["acao"] for x in a] == ["entre_casos_cruzar", "entre_casos_chave"]
    assert [x["d"]["consulta"] for x in a] == [x["d"]["consulta"] for x in b]
    assert a[1]["d"]["chaves"] == []
    for outro, linhas in (("beta", a), ("alfa", b)):
        texto = json.dumps([x["detalhes"] for x in linhas], ensure_ascii=False).casefold()
        assert outro not in texto and "gama" not in texto and "11144477735" not in texto and "111.444" not in texto
    assert s.TITULAR["beta"][-8:] not in json.dumps([x["detalhes"] for x in a])  # o titular de beta não está em alfa
    [m] = _auditoria(beta, "mcp_onde")
    assert m["d"]["t"] == 7 and m["d"]["itens"] and _auditoria(alfa, "mcp_onde")[0]["d"]["chaves"] == []
    assert not _auditoria(gama)
    geral = inst.execute("SELECT detalhes FROM auditoria WHERE acao = 'entre_casos_chave'").fetchone()[0]
    assert "111.444.777-35" in geral and json.loads(geral)["casos"] == ["alfa", "beta"]


def test_le_com_o_caso_fechado_e_com_o_caso_aberto(inst, cena):
    fechado = _cruzar(inst, cena)  # nenhuma conexão aberta (sem -wal nem -shm)
    conn = abrir_caso(cena["alfa"][0])  # como o servidor, gravando
    conn.execute("UPDATE meta SET valor = valor WHERE chave = 'criado_em'")
    consulta._cache.clear()
    with pytest.raises(Exception, match="auditoria"):
        _cruzar_travado(inst, cena, conn)
    conn.commit()
    assert _cruzar(inst, cena)["chaves"] == fechado["chaves"]
    conn.close()


def _cruzar_travado(inst, cena, conn):
    """Caso ocupado gravando: a leitura funciona, mas sem conseguir registrar nada é entregue."""
    from kinsight.entre_casos import auditoria

    original = auditoria.connect

    def curta(caminho):
        c = original(caminho)
        c.execute("PRAGMA busy_timeout = 50")
        return c

    auditoria.connect = curta
    try:
        return _cruzar(inst, cena)
    finally:
        auditoria.connect = original


# ─── instância ───────────────────────────────────────────────────────────────


def test_instancia_v5_migra_para_v6_com_copia(cfg, inst, cena):
    inst.executescript("DROP TABLE cruz_ignorados; DROP TABLE cruz_decisoes; PRAGMA user_version = 5;")
    usuarios = inst.execute("SELECT count(*) FROM usuarios").fetchone()[0]
    init_instancia(inst)
    init_instancia(inst)  # idempotente
    assert INSTANCIA_VERSION == 6 == inst.execute("PRAGMA user_version").fetchone()[0]
    [bak] = cfg.instancia_db.parent.glob("instancia.v5-*.bak")
    assert stat.S_IMODE(bak.stat().st_mode) == 0o600
    copia = sqlite3.connect(bak)
    assert copia.execute("SELECT count(*) FROM usuarios").fetchone()[0] == usuarios
    assert not copia.execute("SELECT 1 FROM sqlite_master WHERE name = 'cruz_decisoes'").fetchone()
    copia.close()
    assert decisoes.ignorados(inst) == []


def test_decisao_some_com_o_caso(inst, cena):
    decisoes.decidir(inst, cena["admin"], ["alfa", "beta"], f"telefone:{COMUM}", "confirmado")
    inst.execute("DELETE FROM casos WHERE slug = 'beta'")
    inst.commit()
    assert not inst.execute("SELECT 1 FROM cruz_decisoes").fetchone()


# ─── filtros da mesa ─────────────────────────────────────────────────────────


def _usos(r: dict) -> list[str]:
    return [c["uso"] for c in r["chaves"]]


def _mesa(inst, cena, **kw):
    """Os três casos, com todas as forças e uma confirmação, para os filtros terem o que separar."""
    return _cruzar(inst, cena, "admin", **{"forcas": ["forte", "media", "fraca"]} | kw)


def test_facetas_contam_o_que_o_filtro_daria(inst, cena):
    decisoes.decidir(inst, cena["admin"], ["alfa", "beta"], f"telefone:{COMUM}", "confirmado")
    base = {"tipos": ["telefone", "cpf", "grupo"], "papeis": ["conversa", "citado", "grupo"], "forcas": ["media"]}
    f = _mesa(inst, cena, facetas=True, **base)["facetas"]
    for campo, argumento in (("tipos", "tipos"), ("forcas", "forcas"), ("papeis", "papeis")):
        assert f[campo]
        for v in f[campo]:
            assert _mesa(inst, cena, **base | {argumento: [v["valor"]]})["total"] == v["n"], (campo, v)
    assert [v["valor"] for v in f["forcas"]] == ["forte", "media", "fraca"]
    assert [v["valor"] for v in f["decisoes"]] == ["sem_decisao", "confirmado"]
    for v in f["decisoes"]:
        assert _mesa(inst, cena, **base, decisao=v["valor"])["total"] == v["n"]
    assert "facetas" not in _mesa(inst, cena)


def test_filtros_novos_e_foco(inst, cena):
    tudo = _mesa(inst, cena)
    assert _usos(tudo) == _usos(_cruzar(inst, cena, "admin", forca_min="fraca"))
    # a lista exata de forças substitui o mínimo
    r = _mesa(inst, cena, forcas=["fraca"], forca_min="forte")
    assert {c["forca"] for c in r["chaves"]} == {"fraca"} and r["total"] == r["totais"]["fraca"]
    assert r["totais"] == tudo["totais"]
    r = _mesa(inst, cena, papeis=["agenda"])
    assert r["chaves"] and all(
        any(p["papel"] == "agenda" for k in c["casos"] for p in k["papeis"]) for c in r["chaves"]
    )
    decisoes.decidir(inst, cena["admin"], ["alfa", "beta"], f"telefone:{COMUM}", "confirmado")
    assert _usos(_mesa(inst, cena, decisao="confirmado")) == [f"telefone:{COMUM}"]
    assert f"telefone:{COMUM}" not in _usos(_mesa(inst, cena, decisao="sem_decisao"))
    # foco: só o que o caso tem com algum par não descartado, sem tirar os outros casos da chave
    decisoes.decidir(inst, cena["admin"], ["alfa", "beta"], f"telefone:{COMUM}", "descartado")
    decisoes.decidir(inst, cena["admin"], ["alfa", "gama"], f"telefone:{COMUM}", "descartado")
    assert f"telefone:{COMUM}" not in _usos(_mesa(inst, cena, foco="alfa"))
    [c] = [c for c in _mesa(inst, cena, foco="beta")["chaves"] if c["uso"] == f"telefone:{COMUM}"]
    assert [k["slug"] for k in c["casos"]] == ["beta", "gama"]
    r = _cruzar(inst, cena, foco="gama", facetas=True)  # quem não participa não traz nada
    assert r["total"] == 0 and r["chaves"] == [] and r["facetas"]["tipos"] == []


def test_ordenacao(inst, cena):
    padrao = _usos(_mesa(inst, cena))
    assert _usos(_mesa(inst, cena, ordenar="forca", direcao="desc")) == padrao
    forcas = [c["forca"] for c in _mesa(inst, cena, direcao="asc")["chaves"]]
    assert forcas == sorted(forcas, key=consulta.FORCAS.index)
    tipos = [(c["tipo"], c["chave"]) for c in _mesa(inst, cena, ordenar="tipo")["chaves"]]
    assert tipos == sorted(tipos)
    # empate continua por (tipo, chave) também no sentido contrário
    inverso = [(c["tipo"], c["chave"]) for c in _mesa(inst, cena, ordenar="tipo", direcao="desc")["chaves"]]
    assert inverso == sorted(sorted(tipos, key=lambda x: x[1]), key=lambda x: x[0], reverse=True)
    for direcao in ("asc", "desc"):
        for campo in ("primeira", "ultima"):
            r = _mesa(inst, cena, ordenar=campo, direcao=direcao)
            datas = []
            for c in r["chaves"]:
                v = [p[campo] for k in c["casos"] for p in k["papeis"] if p[campo] is not None]
                datas.append((min if campo == "primeira" else max)(v) if v else None)
            com = [d for d in datas if d is not None]
            assert datas == com + [None] * (len(datas) - len(com)) and len(com) < len(datas)
            assert com == sorted(com, reverse=direcao == "desc")
    casos = [len(c["casos"]) for c in _mesa(inst, cena, ordenar="casos")["chaves"]]
    assert casos == sorted(casos, reverse=True)
    itens = [
        sum(p["itens"] for k in c["casos"] for p in k["papeis"]) for c in _mesa(inst, cena, ordenar="itens")["chaves"]
    ]
    assert itens == sorted(itens, reverse=True)


def test_sem_os_filtros_novos_nada_muda(inst, cena):
    antes = _cruzar(inst, cena)
    consulta._cache.clear()
    _mesa(inst, cena, papeis=["conversa"], ordenar="dado", facetas=True)
    assert _cruzar(inst, cena) == antes
    assert len(_auditoria(cena["alfa"][0], "entre_casos_cruzar")) == 3  # uma linha por chamada
    linhas = inst.execute("SELECT detalhes FROM auditoria WHERE acao = 'entre_casos_cruzar' ORDER BY id")
    filtros = [json.loads(r[0])["filtros"] for r in linhas]
    assert filtros[0] == filtros[-1] and not {"forcas", "papeis", "ordenar"} & set(filtros[0])
    assert filtros[1]["papeis"] == ["conversa"] and filtros[1]["ordenar"] == "dado"


def test_mudar_filtro_nao_varre_de_novo(inst, cena, monkeypatch):
    vezes = []
    original = consulta._examinar_chaves
    monkeypatch.setattr(consulta, "_examinar_chaves", lambda *a: vezes.append(1) or original(*a))
    for kw in ({}, {"tipos": ["cpf"]}, {"forcas": ["fraca"]}, {"papeis": ["agenda"]}, {"decisao": "confirmado"}):
        _cruzar(inst, cena, facetas=True, **kw)
    for kw in ({"foco": "alfa"}, {"ordenar": "dado"}, {"forca_min": "forte"}, {"offset": 2, "limite": 1}):
        _cruzar(inst, cena, **kw)
    assert len(vezes) == 1
    _cruzar(inst, cena, incluir_sugestoes=True)
    assert len(vezes) == 2


def test_todo_papel_tem_lugar_nos_filtros():
    from kinsight.entre_casos.forca import _PESOS, PAPEIS

    assert set(PAPEIS) == set(_PESOS) | {"citado"} and len(PAPEIS) == len(set(PAPEIS))


# ─── matriz e período ────────────────────────────────────────────────────────


def _circula_so_no_gama(cena) -> None:
    gama = cena["gama"][0]
    _sql(gama, "UPDATE audios SET encaminhada = 1 WHERE sha256 = ?", s.FOTO)
    s.indexar(gama)


def test_matriz_e_o_total_de_cada_par_sozinho(inst, cena):
    _circula_so_no_gama(cena)
    decisoes.decidir(inst, cena["admin"], ["alfa", "beta"], f"telefone:{COMUM}", "confirmado")
    decisoes.decidir(inst, cena["admin"], ["alfa", "gama"], "cpf:52998224725", "descartado")
    todas = ["forte", "media", "fraca"]
    filtros = [
        {},
        {"forcas": todas},
        {"forcas": ["fraca"]},
        {"forca_min": "forte"},
        {"forcas": todas, "incluir_circulacao": True},
        {"forcas": todas, "incluir_sugestoes": True},
        {"forcas": todas, "incluir_circulacao": True, "incluir_sugestoes": True},
        {"tipos": ["cpf", "arquivo", "telefone"]},
        {"forcas": todas, "papeis": ["agenda"]},
        {"papeis": ["conversa", "arquivo"]},
        {"decisao": "confirmado"},
        {"decisao": "sem_decisao"},
        {"forcas": todas, "foco": "beta"},
    ]
    for f in filtros:
        r = _cruzar(inst, cena, "admin", facetas=True, **f)
        matriz = {tuple(m["casos"]): m for m in r["matriz"]}
        assert [list(p) for p in matriz] == sorted(list(p) for p in matriz), f
        foco = f.get("foco")
        sem_foco = {k: v for k, v in f.items() if k != "foco"}
        for par in (("alfa", "beta"), ("alfa", "gama"), ("beta", "gama")):
            if foco and foco not in par:
                assert par not in matriz, (f, par)
                continue
            sozinho = _cruzar(inst, cena, "admin", casos=list(par), **sem_foco)
            m = matriz.get(par, {"n": 0, "tipos": []})
            assert m["n"] == sozinho["total"], (f, par)
            tipos = [c["tipo"] for c in sozinho["chaves"]]
            assert {t["valor"]: t["n"] for t in m["tipos"]} == {t: tipos.count(t) for t in tipos}, (f, par)
            assert sum(t["n"] for t in m["tipos"]) == m["n"]


def test_matriz_conta_no_par_o_que_o_conjunto_oculta(inst, cena):
    _circula_so_no_gama(cena)
    r = _cruzar(inst, cena, "admin", facetas=True, tipos=["arquivo"])
    assert f"arquivo:{s.FOTO}" not in _usos(r) and r["total"] == 0
    um = {"n": 1, "tipos": [{"valor": "arquivo", "n": 1}]}
    # a foto, que circula no gama, aparece no par sem ele; o outro arquivo, que circula no alfa, no par sem o alfa
    assert r["matriz"] == [{"casos": ["alfa", "beta"]} | um, {"casos": ["beta", "gama"]} | um]


def test_matriz_e_periodo_so_com_facetas(inst, cena, monkeypatch):
    vezes = []
    original = consulta._examinar_chaves
    monkeypatch.setattr(consulta, "_examinar_chaves", lambda *a: vezes.append(1) or original(*a))
    assert not {"matriz", "periodo", "facetas"} & set(_cruzar(inst, cena))
    r = _cruzar(inst, cena, facetas=True)  # o que a primeira chamada guardou já traz os pares
    assert [m["casos"] for m in r["matriz"]] == [["alfa", "beta"]] and r["matriz"][0]["n"] == r["total"]
    assert _cruzar(inst, cena, facetas=True, tipos=["cpf"])["matriz"][0]["n"] == 1
    assert len(vezes) == 1
    p = r["periodo"]
    assert p["primeira"] == 1_700_000_000 and p["inicio"] < p["fim"] and p["ultima"] >= p["primeira"]
    # o período é o do resultado inteiro, não o da página
    assert _cruzar(inst, cena, facetas=True, limite=1)["periodo"] == p
    assert _cruzar(inst, cena, casos=["alfa"], facetas=True)["matriz"] == []


def _achado(primeira: int | None, ultima: int | None) -> consulta.Achado:
    return consulta.Achado("cpf", "x", 1, frozenset(), 0, frozenset(), False, primeira, ultima)


def test_periodo():
    nada = {"inicio": None, "fim": None, "primeira": None, "ultima": None}
    assert consulta._periodo([]) == consulta._periodo([_achado(None, None)]) == nada
    dia = 86_400
    um = consulta._periodo([_achado(10 * dia, 10 * dia), _achado(None, None)])
    assert um == {"inicio": 9 * dia, "fim": 11 * dia, "primeira": 10 * dia, "ultima": 10 * dia}
    # 101 datas: 2% de cada ponta (duas) ficam de fora do eixo, mas continuam nos extremos
    muitas = [_achado(n * dia, (n + 1) * dia) for n in range(1000, 1099)]
    absurdas = [_achado(0, 0), _achado(5000 * dia, 5000 * dia)]
    p = consulta._periodo(muitas + absurdas)
    assert (p["primeira"], p["ultima"]) == (0, 5000 * dia)
    assert (p["inicio"], p["fim"]) == (1001 * dia, 1098 * dia)


def test_visuais_e_miniatura(inst, cena):
    foto = f"arquivo:{s.FOTO}"
    alfa, ids = cena["alfa"]
    item = ids[s.FOTO]

    def provas(chave=foto):
        consulta._cache.clear()
        [k] = entre_casos.onde_aparece(inst, cena["analista"], chave)["chaves"]
        return k["casos"][0]["papeis"][0]["provas"]

    def miniaturas():
        consulta._cache.clear()
        return [c["miniatura"] for c in _por_uso(_cruzar(inst, cena))[foto]["casos"]]

    conn = abrir_caso(alfa)
    assert miniaturas() == [None, None] and provas()[0]["visuais"] == []

    def anexo(seq, tipo, sha, arquivo="/x/a", **mais):
        return s.inserir(conn, "anexos", audio_id=item, seq=seq, tipo=tipo, sha256=sha, arquivo_local=arquivo, **mais)

    anexo(0, "imagem", s.FOTO, None)  # sem os bytes
    outro = anexo(1, "documento", "EE" * 32, mime="application/pdf")
    anexo(2, "audio", "EF" * 32)
    da_chave = anexo(3, "figurinha", s.FOTO.lower())  # o hash como a fonte trouxe
    conn.commit()
    # o anexo da chave vem primeiro
    assert provas()[0]["visuais"] == [da_chave, outro] and miniaturas() == [da_chave, None]
    [cpf] = provas(f"cpf:{s.CPF}")
    assert cpf["visuais"] == []
    assert all(v["visuais"] == [] for v in provas(f"telefone:{s.AGENDA}"))  # registro
    so_cpf = _por_uso(_cruzar(inst, cena))[f"cpf:{s.CPF}"]
    assert [c["miniatura"] for c in so_cpf["casos"]] == [None, None]

    conn.execute("UPDATE fontes SET fora_em = '2024-01-01T00:00:00Z'")
    conn.commit()
    assert visuais.dos_arquivos(conn, [s.FOTO]) == {}
    conn.close()
