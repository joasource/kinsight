"""Várias fontes no mesmo caso: o que a fonte nova tem em comum com o caso (dados sintéticos)."""

from __future__ import annotations

import pytest

from kinsight import tarefas
from kinsight.casos import abrir_caso
from kinsight.db import now_iso
from kinsight.ingest.sobreposicao import chave_telefone
from kinsight.ingest.ufdr_ingestao import ingerir_ufdr, resumo_ufdr
from tests.ufdr_sintetico import CONTATO, GRUPO, SO_NO_OUTRO, TERCEIRO, TITULAR, gerar_ufdr, gerar_ufdr_contato


def _importar(conn, ufdr, pasta, rotulo=None):
    fid = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('ufdr', ?, ?, ?)",
        (rotulo, str(ufdr), now_iso()),
    ).lastrowid
    ingerir_ufdr(conn, ufdr, fonte_id=fid, pasta_midia=pasta, timezone="America/Sao_Paulo", gap_sessao_min=60)
    return fid


@pytest.fixture
def caso_um(conn, tmp_path):
    _importar(conn, gerar_ufdr(tmp_path / "u1"), tmp_path / "m1", "Celular do titular")
    return conn


def test_chave_telefone():
    # Com/sem DDI, com/sem o nono dígito (o WhatsApp às vezes omite no JID), pontuação.
    assert chave_telefone("5527999990104") == chave_telefone("552799990104") == chave_telefone("(27) 99999-0104")
    assert chave_telefone("5527999990104") != chave_telefone("5527999990105")
    assert chave_telefone("123") is None


def test_previa_sem_outras_fontes_nao_compara(conn, tmp_path):
    r = resumo_ufdr(gerar_ufdr(tmp_path / "u"), conn)
    assert r["sobreposicao"] is None and r["rotulo_obrigatorio"] is False


def test_previa_do_outro_aparelho(caso_um, tmp_path):
    r = resumo_ufdr(gerar_ufdr_contato(tmp_path / "u2"), caso_um)
    s = r["sobreposicao"]
    assert r["rotulo_obrigatorio"] is True
    assert [f["rotulo"] for f in s["fontes"]] == ["Celular do titular"]
    assert s["mesmo_aparelho"] == [] and s["contas_em_comum"] == []
    # Os dois titulares conversam: cada um aparece do outro lado.
    entre = {(e["sentido"], e["telefone"].replace(" ", "")) for e in s["entre_aparelhos"]}
    sentidos = {e[0] for e in entre}
    assert sentidos == {"titular_novo_no_caso", "titular_do_caso_na_fonte"}
    assert [g["jid"] for g in s["grupos_em_comum"]] == [GRUPO]
    # Terceiro: membro do grupo no caso; na fonte nova, conversa individual e agenda com outro nome.
    nums = {chave_telefone(n["telefone"]): n for n in s["numeros"]}
    t = nums[chave_telefone(TERCEIRO)]
    assert "Terceirão" in t["nomes_fonte"] and "Terceiro" in t["nomes_caso"]
    assert t["fonte"]["individual"] == 1 and t["fonte"]["contato"] and t["caso"]["grupos"] == 1
    assert chave_telefone(SO_NO_OUTRO) not in nums
    assert chave_telefone(TITULAR) not in nums and chave_telefone(CONTATO) not in nums  # titulares: à parte
    # Mesmas mensagens vistas dos dois lados (identificador do WhatsApp) e a mesma imagem (SHA-256).
    assert (s["mensagens"], s["mensagens_em_comum"]) == (7, 4)
    assert (s["arquivos"], s["arquivos_em_comum"]) == (1, 1)
    assert any("4 mensagens" in a for a in r["avisos"])
    assert caso_um.execute("SELECT count(*) FROM fontes").fetchone()[0] == 1  # nada gravado


def test_previa_de_nova_extracao_do_mesmo_aparelho(caso_um, tmp_path):
    r = resumo_ufdr(gerar_ufdr(tmp_path / "outra-pasta"), caso_um)
    s = r["sobreposicao"]
    assert [f["rotulo"] for f in s["mesmo_aparelho"]] == ["Celular do titular"]
    assert [c["numero"] for c in s["contas_em_comum"]] == [TITULAR]
    assert s["mensagens_em_comum"] == s["mensagens"]
    assert any("Mesmo aparelho" in a for a in r["avisos"])


def test_mesmo_arquivo_nao_compara_consigo(conn, tmp_path):
    ufdr = gerar_ufdr(tmp_path / "u")
    _importar(conn, ufdr, tmp_path / "m")
    conn.execute("UPDATE fontes SET tamanho = ?", (ufdr.stat().st_size,))
    r = resumo_ufdr(ufdr, conn)
    assert r["fonte_existente"] and r["sobreposicao"] is None and r["rotulo_obrigatorio"] is False


def test_mesmo_arquivo_com_outra_fonte_compara_so_com_ela(caso_um, tmp_path):
    """Reimportação do mesmo UFDR num caso com outra fonte: a prévia compara só com a outra (antes contava as
    próprias mensagens, contas e números da fonte como "já no caso, vindas de outra fonte")."""
    ufdr = gerar_ufdr_contato(tmp_path / "u2")
    antes = resumo_ufdr(ufdr, caso_um)
    fid = _importar(caso_um, ufdr, tmp_path / "m2", "Celular do contato")
    caso_um.execute("UPDATE fontes SET tamanho = ? WHERE id = ?", (ufdr.stat().st_size, fid))
    depois = resumo_ufdr(ufdr, caso_um)
    assert depois["fonte_existente"]["id"] == fid
    assert depois["sobreposicao"] == antes["sobreposicao"]
    assert depois["sobreposicao"]["mensagens_em_comum"] == 4


def test_rotulo_obrigatorio_com_outra_fonte(cfg, inst, caso, tmp_path):
    conn = abrir_caso(caso)
    try:
        _importar(conn, gerar_ufdr(tmp_path / "u1"), tmp_path / "m1", "Celular 1")
        conn.commit()
        outro = str(gerar_ufdr_contato(tmp_path / "u2"))
        with pytest.raises(ValueError, match="rótulo"):
            tarefas.criar(inst, caso, conn, "importar_ufdr", {"ufdr": outro}, usuario="teste", origem="cli")
        t = tarefas.criar(
            inst, caso, conn, "importar_ufdr", {"ufdr": outro, "rotulo": "Celular 2"}, usuario="teste", origem="cli"
        )
    finally:
        conn.close()
    assert tarefas.executar(cfg, t["id"])["estado"] == "concluida"


# ─── Etapa 3: conversas ligadas e duplicatas ─────────────────────────────────


def _dup(conn, uid, fonte):
    return conn.execute("SELECT * FROM audios WHERE msg_uid = ? AND fonte_id = ?", (uid, fonte)).fetchone()


@pytest.fixture
def dois_aparelhos(caso_um, tmp_path):
    from kinsight.ingest.duplicatas import marcar_duplicatas

    _importar(caso_um, gerar_ufdr_contato(tmp_path / "u2"), tmp_path / "m2", "Celular do contato")
    return caso_um, marcar_duplicatas(caso_um)


def test_conversas_dos_dois_lados_ficam_ligadas(dois_aparelhos):
    conn, r = dois_aparelhos
    conv = {
        (c["conta"], c["jid"]): c
        for c in conn.execute("SELECT c.*, k.numero AS conta FROM conversas c JOIN contas k ON k.id = c.conta_id")
    }
    a, b = conv[(TITULAR, f"{CONTATO}@s.whatsapp.net")], conv[(CONTATO, f"{TITULAR}@s.whatsapp.net")]
    assert a["id"] != b["id"] and a["dialogo_id"] == b["dialogo_id"] == min(a["id"], b["id"])
    assert conv[(TITULAR, GRUPO)]["dialogo_id"] == conv[(CONTATO, GRUPO)]["dialogo_id"]
    assert conv[(CONTATO, f"{TERCEIRO}@s.whatsapp.net")]["dialogo_id"] is None  # só um lado no caso
    assert (r.dialogos, r.conversas_ligadas) == (2, 4)


def test_mesma_mensagem_nos_dois_aparelhos_conta_uma_vez(dois_aparelhos):
    conn, r = dois_aparelhos
    for uid in ("KEYTXT1", "KEYIMG", "KEYGRP1", "KEYGRP2"):
        principal, dup = _dup(conn, uid, 1), _dup(conn, uid, 2)
        assert principal["duplicata_de"] is None
        assert (dup["duplicata_de"], dup["duplicata_criterio"]) == (principal["id"], "msg_uid")
    assert _dup(conn, "KEYB1", 2)["duplicata_de"] is None
    assert r.por_uid == 4 and r.por_fonte == {2: 4}


def test_marcacao_idempotente_e_decisao_do_analista(dois_aparelhos):
    from kinsight.ingest.duplicatas import marcar_duplicatas

    conn, _r = dois_aparelhos
    antes = conn.execute("SELECT id, duplicata_de, duplicata_criterio FROM audios ORDER BY id").fetchall()
    marcar_duplicatas(conn)
    assert conn.execute("SELECT id, duplicata_de, duplicata_criterio FROM audios ORDER BY id").fetchall() == antes
    # O analista diz que não é a mesma mensagem: a decisão fica.
    conn.execute(
        "UPDATE audios SET duplicata_de = NULL, duplicata_criterio = 'analista_distinto' WHERE id = ?",
        (_dup(conn, "KEYGRP1", 2)["id"],),
    )
    marcar_duplicatas(conn)
    d = _dup(conn, "KEYGRP1", 2)
    assert d["duplicata_de"] is None and d["duplicata_criterio"] == "analista_distinto"


def test_nova_extracao_do_mesmo_aparelho(caso_um, tmp_path):
    from kinsight.ingest.duplicatas import marcar_duplicatas

    _importar(caso_um, gerar_ufdr(tmp_path / "u-de-novo"), tmp_path / "m2", "Celular do titular (2ª extração)")
    r = marcar_duplicatas(caso_um)
    n1, n2 = (caso_um.execute("SELECT count(*) FROM audios WHERE fonte_id = ?", (f,)).fetchone()[0] for f in (1, 2))
    assert n1 == n2
    # A mesma conta cai nas mesmas conversas; tudo que é igual vira duplicata (ligações e SMS, sem identificador,
    # pelo conteúdo no mesmo segundo).
    sobram = caso_um.execute("SELECT tipo, texto FROM audios WHERE fonte_id = 2 AND duplicata_de IS NULL").fetchall()
    assert [tuple(x) for x in sobram] == []
    assert r.por_horario > 0 and r.por_uid > 0
    assert caso_um.execute("SELECT count(*) FROM conversas WHERE dialogo_id IS NOT NULL").fetchone()[0] == 0


def test_iped_sem_identificador_casa_pelo_arquivo_e_horario(caso_um):
    from kinsight.ingest.duplicatas import marcar_duplicatas

    a = _dup(caso_um, "KEYAUDIO1", 1)
    fid = caso_um.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em) VALUES ('iped_csv', 'Backup', '/x.csv', ?)",
        (now_iso(),),
    ).lastrowid
    for iped_id, delta in ((1, 1800), (2, 3 * 3600)):  # meia hora depois (casa) e três horas depois (não)
        caso_um.execute(
            "INSERT INTO audios(fonte_id, iped_id, nome, sha256, tamanho, conta_id, conversa_id, ts_epoch, "
            "tipo) VALUES (?,?,?,?,?,?,?,?, 'audio')",
            (
                fid,
                iped_id,
                f"a{iped_id}.opus",
                a["sha256"],
                a["tamanho"],
                a["conta_id"],
                a["conversa_id"],
                a["ts_epoch"] + delta,
            ),
        )
    marcar_duplicatas(caso_um)
    rows = dict(caso_um.execute("SELECT iped_id, duplicata_de FROM audios WHERE fonte_id = ?", (fid,)).fetchall())
    assert rows == {1: a["id"], 2: None}


def test_migracao_para_v20(caso_um):
    from kinsight.db import SCHEMA_VERSION, init_db

    assert SCHEMA_VERSION >= 20
    caso_um.execute("UPDATE conversas SET dialogo_id = NULL")
    caso_um.execute("PRAGMA user_version = 19")
    caso_um.commit()
    init_db(caso_um)
    assert caso_um.execute("SELECT count(*) FROM conversas WHERE dialogo_id IS NOT NULL").fetchone()[0] == 0
    assert caso_um.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


# ─── Etapa 4: telas (API) ────────────────────────────────────────────────────


@pytest.fixture
def api_dois(dois_aparelhos, cfg, inst, caso):
    from fastapi.testclient import TestClient

    from kinsight.api.app import create_app
    from kinsight.auth import criar_usuario

    conn = dois_aparelhos[0]
    conn.commit()
    criar_usuario(inst, "admin", "senha-forte-123", "admin")
    with TestClient(create_app()) as c:
        c.headers.update({"X-Kinsight-Caso": caso.slug, "X-Kinsight": "1"})
        assert c.post("/api/auth/login", json={"login": "admin", "senha": "senha-forte-123"}).status_code == 200
        yield c, conn


def test_conversa_com_os_dois_lados_juntos(api_dois):
    c, conn = api_dois
    meu = _dup(conn, "KEYTXT1", 1)
    d = c.get(f"/api/conversas/{meu['conversa_id']}").json()
    assert len(d["dialogo"]) == 2 and not d["juntos"]
    assert all(i["fonte_id"] == 1 for i in d["audios"])
    j = c.get(f"/api/conversas/{meu['conversa_id']}", params={"juntos": True}).json()
    ids = {i["id"] for i in j["audios"]}
    # KEYTXT1 e KEYIMG uma vez (a principal); KEYB1, só do outro aparelho, entra.
    assert meu["id"] in ids and _dup(conn, "KEYTXT1", 2)["id"] not in ids
    b1 = next(i for i in j["audios"] if i["id"] == _dup(conn, "KEYB1", 2)["id"])
    assert b1["de_titular"] == 1  # enviada pelo titular desta conversa (visto do lado de cá)
    principal = next(i for i in j["audios"] if i["id"] == meu["id"])
    assert principal["tambem_fontes"] == [2]


def test_explorador_mostra_cada_mensagem_uma_vez(api_dois):
    c, conn = api_dois
    total = conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    dups = conn.execute("SELECT count(*) FROM audios WHERE duplicata_de IS NOT NULL").fetchone()[0]
    assert c.get("/api/audios", params={"limit": 1}).json()["total"] == total - dups
    assert c.get("/api/audios", params={"limit": 1, "duplicatas": "todas"}).json()["total"] == total
    assert c.get("/api/audios", params={"limit": 1, "duplicatas": "so"}).json()["total"] == dups
    # Só a fonte 2: as cópias aparecem (a principal está fora do recorte).
    n2 = conn.execute("SELECT count(*) FROM audios WHERE fonte_id = 2").fetchone()[0]
    assert c.get("/api/audios", params={"limit": 1, "fontes": "2"}).json()["total"] == n2
    f = {x["id"]: x for x in c.get("/api/fontes").json()}
    assert f[2]["duplicatas"] == dups and f[2]["conversas_ligadas"] == 2


def test_lista_de_conversas_por_fonte(api_dois):
    c, conn = api_dois
    todas = c.get("/api/conversas").json()
    for fid in (1, 2):
        so = c.get("/api/conversas", params={"fonte": fid}).json()
        esperado = {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT conversa_id, count(*) FROM audios WHERE fonte_id = ? GROUP BY conversa_id", (fid,)
            )
        }
        # só as conversas com itens do aparelho, contando só os dele
        assert {x["id"]: x["n"] for x in so} == esperado
        assert len(so) < len(todas)
    contas = c.get("/api/meta").json()["contas"]
    assert all(ct["fontes"] for ct in contas if ct["n"])
    assert {f for ct in contas for f in ct["fontes"]} == {1, 2}


def test_numeros_dos_filtros_contam_como_a_lista(api_dois):
    c, conn = api_dois
    meta = c.get("/api/meta").json()
    lista = c.get("/api/audios", params={"limit": 1}).json()["total"]
    assert meta["total"] == lista < conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    for tipo, n in meta["tipos_item"].items():
        assert c.get("/api/audios", params={"limit": 1, "itens": tipo}).json()["total"] == n, tipo
    assert sum(meta["conteudos"].values()) == sum(ct["n"] for ct in meta["contas"]) == lista
    # a conta cujos itens são todos cópias continua entre as opções
    assert len(meta["contas"]) == conn.execute("SELECT count(DISTINCT conta_id) FROM audios").fetchone()[0]


# ─── Cruzamento entre as fontes ──────────────────────────────────────────────


def test_cruzamento(dois_aparelhos):
    from kinsight.cruzamento import cruzamento

    conn, _r = dois_aparelhos
    c = cruzamento(conn)
    assert c["varias"] and [f["rotulo"] for f in c["fontes"]] == ["Celular do titular", "Celular do contato"]
    assert [t["numero"] for t in c["fontes"][1]["titulares"]] == [CONTATO]
    (d,) = c["entre_aparelhos"]
    lados = {lado["conta"]: lado for lado in d["lados"]}
    assert d["comuns"] == 2  # KEYTXT1 e KEYIMG, vistas dos dois lados
    assert lados[CONTATO]["so_neste"] == 1  # KEYB1 só no aparelho do contato
    assert lados[TITULAR]["so_neste"] >= 3  # áudios, apagada… só no do titular
    (g,) = c["grupos"]
    assert g["jid"] == GRUPO and g["nome"] == "Grupo da obra" and g["comuns"] == 2
    (n,) = [x for x in c["numeros"] if chave_telefone(x["numero"]) == chave_telefone(TERCEIRO)]
    assert set(n["por_fonte"]) == {1, 2}
    assert n["por_fonte"][1]["grupos"] == 1 and n["por_fonte"][2]["contato"]
    assert "Terceirão" in n["por_fonte"][2]["nomes"]
    assert all(chave_telefone(x["numero"]) != chave_telefone(SO_NO_OUTRO) for x in c["numeros"])
    assert c["arquivos_total"] == 0  # a imagem igual é a mesma mensagem (duplicata)
    assert c["duplicatas"] == {"msg_uid": 4}


def test_cruzamento_uma_fonte(caso_um):
    from kinsight.cruzamento import cruzamento

    assert cruzamento(caso_um)["varias"] is False


def test_relatorio_com_duas_fontes(dois_aparelhos, tmp_path):
    from docx import Document

    from kinsight.casos import ConfigCaso
    from kinsight.export.relatorio.coleta import coletar
    from kinsight.export.relatorio.documento import Relatorio

    conn, _r = dois_aparelhos
    d = coletar(conn, ConfigCaso(nome="Caso teste"), "caso-teste")
    assert d.cruzamento and d.cruzamento["varias"] and d.numeros["duplicatas"] == 4
    destino = Relatorio(d).tecnico(tmp_path / "r.docx", gerado_por="teste", parametros={})
    texto = "\n".join(p.text for p in Document(destino).paragraphs)
    assert "Cruzamento entre as fontes" in texto and "duplicata" in texto


def test_mesma_conta_nao_vira_outro_lado(caso_um):
    """Duas conversas da mesma conta com o mesmo interlocutor (JID e telefone) não são dois aparelhos; contas sem
    telefone (telefone:aparelho:<IMEI>) não viram número."""
    from kinsight.ingest.duplicatas import ligar_dialogos

    conta = caso_um.execute("SELECT id FROM contas WHERE numero = ?", (TITULAR,)).fetchone()[0]
    caso_um.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, numero) VALUES (?, ?, 'individual', ?)",
        (conta, f"tel:{CONTATO}", CONTATO),
    )
    imei = caso_um.execute(
        "INSERT INTO contas(numero, app) VALUES ('telefone:aparelho:359999999999999', 'telefone')"
    ).lastrowid
    caso_um.execute(
        "INSERT INTO conversas(conta_id, jid, tipo, numero) VALUES (?, 'tel:359999999999999', "
        "'individual', '359999999999999')",
        (imei,),
    )
    assert ligar_dialogos(caso_um) == (0, 0)


def test_nova_extracao_nao_inventa_numeros_em_comum(caso_um, tmp_path):
    from kinsight.cruzamento import cruzamento
    from kinsight.ingest.duplicatas import marcar_duplicatas

    ufdr = gerar_ufdr(tmp_path / "u-de-novo")
    r = resumo_ufdr(ufdr, caso_um)
    assert r["sobreposicao"]["numeros_em_comum"] == 0 and r["sobreposicao"]["entre_aparelhos"] == []
    _importar(caso_um, ufdr, tmp_path / "m2", "2ª extração")
    caso_um.execute("INSERT OR REPLACE INTO aparelhos(fonte_id, imei) SELECT 2, imei FROM aparelhos WHERE fonte_id = 1")
    marcar_duplicatas(caso_um)
    c = cruzamento(caso_um)
    assert c["numeros_total"] == 0 and c["arquivos_total"] == 0


# ─── Contas diferentes no mesmo aparelho (cenas montadas direto no banco) ────

N1, N2, N3 = "5527900000101", "5527900000102", "5527900000103"
GRUPO_1, GRUPO_2 = "120363000000000101@g.us", "120363000000000102@g.us"


def _cena_fontes(conn, imeis: dict[int, str]):
    for fonte, imei in imeis.items():
        conn.execute(
            "INSERT INTO fontes(id, tipo, rotulo, caminho, importado_em) VALUES (?, 'ufdr', ?, ?, ?)",
            (fonte, f"Celular {fonte}", f"/x/{fonte}.ufdr", now_iso()),
        )
        conn.execute("INSERT INTO aparelhos(fonte_id, imei) VALUES (?, ?)", (fonte, imei))
    for numero in (N1, N2, N3):
        conn.execute("INSERT INTO contas(numero) VALUES (?)", (numero,))


def _cena_conversa(conn, numero_conta: str, jid: str, fonte: int, *, nome=None, tipo="texto", **item) -> int:
    """Conversa da conta (criada na primeira vez) com mais um item daquela fonte."""
    conta = conn.execute("SELECT id FROM contas WHERE numero = ?", (numero_conta,)).fetchone()[0]
    achada = conn.execute("SELECT id FROM conversas WHERE conta_id = ? AND jid = ?", (conta, jid)).fetchone()
    grupo = jid.endswith("@g.us")
    cid = (
        achada[0]
        if achada
        else conn.execute(
            "INSERT INTO conversas(conta_id, jid, tipo, nome, numero) VALUES (?, ?, ?, ?, ?)",
            (conta, jid, "grupo" if grupo else "individual", nome, None if grupo else jid.split("@")[0]),
        ).lastrowid
    )
    n = conn.execute("SELECT coalesce(max(id), 0) + 1 FROM audios").fetchone()[0]
    campos = {"id": n, "fonte_id": fonte, "iped_id": n, "nome": f"item{n}", "conta_id": conta, "conversa_id": cid}
    campos |= {"tipo": tipo, "texto": f"texto {n}", "origem": "midia"} | item
    conn.execute(
        f"INSERT INTO audios({', '.join(campos)}) VALUES ({', '.join('?' * len(campos))})", list(campos.values())
    )
    return cid


def _ligar(conn):
    from kinsight.ingest.duplicatas import ligar_dialogos

    ligar_dialogos(conn)
    conn.commit()


def test_duas_contas_no_mesmo_aparelho_nao_cruzam(conn, tmp_path):
    from docx import Document

    from kinsight.casos import ConfigCaso
    from kinsight.cruzamento import cruzamento
    from kinsight.export.relatorio.coleta import coletar
    from kinsight.export.relatorio.documento import Relatorio

    _cena_fontes(conn, {1: "111", 2: "222"})
    for n in (N1, N2):
        _cena_conversa(conn, n, GRUPO_1, 1, nome="Grupo de um celular só")
        _cena_conversa(conn, n, GRUPO_2, 1, nome="Grupo dos dois celulares")
    _cena_conversa(conn, N3, GRUPO_2, 2, nome="Grupo dos dois celulares")
    _cena_conversa(conn, N1, f"{N2}@s.whatsapp.net", 1)
    _cena_conversa(conn, N2, f"{N1}@s.whatsapp.net", 1)
    _ligar(conn)
    ligadas = conn.execute("SELECT count(*) FROM conversas WHERE dialogo_id IS NOT NULL").fetchone()[0]
    c = cruzamento(conn)
    assert c == cruzamento(conn)
    assert c["entre_aparelhos"] == []
    assert [(g["nome"], g["fontes"]) for g in c["grupos"]] == [("Grupo dos dois celulares", [1, 2])]
    grupo, individual = sorted(c["mesmo_aparelho"], key=lambda d: "nome" not in d)
    assert grupo["nome"] == "Grupo de um celular só" and grupo["jid"] == GRUPO_1 and grupo["fontes"] == [1]
    assert "nome" not in individual and len(individual["lados"]) == 2
    assert conn.execute("SELECT count(*) FROM conversas WHERE dialogo_id IS NOT NULL").fetchone()[0] == ligadas == 7

    destino = Relatorio(coletar(conn, ConfigCaso(nome="Teste"), "teste")).tecnico(
        tmp_path / "r.docx", gerado_por="teste", parametros={}
    )
    # só a tabela do cruzamento: o relatório lista as conversas em outras
    (tabela_cruz,) = [tb for tb in Document(destino).tables if any(c.text == "Só neste lado" for c in tb.rows[0].cells)]
    celulas = "\n".join(c.text for linha in tabela_cruz.rows for c in linha.cells)
    assert "Grupo dos dois celulares" in celulas and "Grupo de um celular só" not in celulas


def test_duas_extracoes_do_mesmo_imei_sao_um_aparelho(conn):
    from kinsight.cruzamento import cruzamento

    _cena_fontes(conn, {1: "111", 2: "111"})
    _cena_conversa(conn, N1, GRUPO_1, 1)
    _cena_conversa(conn, N2, GRUPO_1, 2)
    _ligar(conn)
    c = cruzamento(conn)
    assert c["grupos"] == [] and [d["fontes"] for d in c["mesmo_aparelho"]] == [[1, 2]]


def test_lado_so_com_aviso_de_sistema(conn):
    """O aviso de sistema prova que o aparelho tem o grupo; no pacote, o lado sem item é tirado antes da conta."""
    from kinsight.cruzamento import cruzamento
    from kinsight.export.portatil.itens_pacote import tabela

    _cena_fontes(conn, {1: "111", 2: "222"})
    _cena_conversa(conn, N1, GRUPO_1, 1)
    _cena_conversa(conn, N2, GRUPO_1, 1)
    _cena_conversa(conn, N3, GRUPO_1, 2, tipo="sistema")
    _ligar(conn)
    c = cruzamento(conn)
    assert [g["fontes"] for g in c["grupos"]] == [[1, 2]] and "mesmo_aparelho" not in c
    with tabela(conn, [r[0] for r in conn.execute("SELECT id FROM audios")]):
        p = cruzamento(conn, pacote=True)
    assert p["grupos"] == [] and [d["fontes"] for d in p["mesmo_aparelho"]] == [[1]]


def test_ocorrencias_do_arquivo_seguem_a_contagem(conn):
    from kinsight.cruzamento import cruzamento

    _cena_fontes(conn, {1: "111", 2: "222"})
    sha = "a" * 64
    valido = [_cena_conversa(conn, N1, GRUPO_1, 1, tipo="imagem", sha256=sha)]
    valido.append(_cena_conversa(conn, N2, GRUPO_2, 2, tipo="imagem", sha256=sha))
    # nada disto conta como ocorrência
    _cena_conversa(conn, N1, GRUPO_1, 1, tipo="figurinha", sha256=sha)
    _cena_conversa(conn, N1, GRUPO_1, 1, tipo="imagem", sha256=sha, app="aparelho")
    _cena_conversa(conn, N1, GRUPO_1, 1, tipo="imagem", sha256=sha, tamanho=0)
    conn.commit()
    (a,) = cruzamento(conn)["arquivos"]
    assert [i["conversa_id"] for i in a["itens"]] == valido


def test_so_neste_lado_separa_o_periodo_comum(conn):
    from kinsight.cruzamento import cruzamento

    _cena_fontes(conn, {1: "111", 2: "222"})
    # o outro aparelho cobre de 100 a 200; o aviso de sistema em 500 não estica o período
    for ts in (100, 200):
        _cena_conversa(conn, N3, GRUPO_1, 2, ts_epoch=ts)
    _cena_conversa(conn, N3, GRUPO_1, 2, ts_epoch=500, tipo="sistema")
    for ts in (50, 150, 200, 300, None):
        _cena_conversa(conn, N1, GRUPO_1, 1, ts_epoch=ts)
    _ligar(conn)
    (g,) = cruzamento(conn)["grupos"]
    lados = {lado["conta"]: lado for lado in g["lados"]}
    assert (lados[N1]["so_neste"], lados[N1]["so_no_periodo"]) == (5, 2)  # 150 e 200
    # 100 e 200 cabem no período do primeiro aparelho (50 a 300)
    assert (lados[N3]["so_neste"], lados[N3]["so_no_periodo"]) == (2, 2)


def test_periodo_comum_ignora_outra_conta_do_mesmo_aparelho(conn):
    from kinsight.cruzamento import cruzamento

    _cena_fontes(conn, {1: "111", 2: "222"})
    for ts in (100, 200):
        _cena_conversa(conn, N1, GRUPO_1, 1, ts_epoch=ts)
        _cena_conversa(conn, N2, GRUPO_1, 1, ts_epoch=ts + 1)
    _cena_conversa(conn, N3, GRUPO_1, 2, ts_epoch=900)
    _ligar(conn)
    (g,) = cruzamento(conn)["grupos"]
    assert [lado["so_no_periodo"] for lado in g["lados"]] == [0, 0, 0]


def _cena_de_tres(conn, imeis):
    _cena_fontes(conn, imeis)
    sha = "b" * 64
    terceiro, outro = "5527944444444@s.whatsapp.net", "5527933333333@s.whatsapp.net"
    for numero, fonte in ((N1, 1), (N2, 2), (N3, 3)):
        _cena_conversa(conn, numero, GRUPO_1, fonte)
        _cena_conversa(conn, numero, terceiro, fonte)
    _cena_conversa(conn, N1, outro, 1, tipo="imagem", sha256=sha)
    _cena_conversa(conn, N2, outro, 2, tipo="imagem", sha256=sha)
    _cena_conversa(conn, N1, GRUPO_2, 1)
    _cena_conversa(conn, N2, GRUPO_2, 2)
    _cena_conversa(conn, N1, f"{N2}@s.whatsapp.net", 1)
    _cena_conversa(conn, N2, f"{N1}@s.whatsapp.net", 2)
    _ligar(conn)


def test_pares_de_fontes_batem_com_as_listas(conn, monkeypatch):
    from kinsight import cruzamento as modulo
    from kinsight.export.portatil.itens_pacote import tabela

    _cena_de_tres(conn, {1: "111", 2: "222", 3: "333"})
    c = modulo.cruzamento(conn)
    assert [(p["a"], p["b"]) for p in c["pares"]] == [(1, 2), (1, 3), (2, 3)]
    for p in c["pares"]:
        ab = {p["a"], p["b"]}
        numeros = [n for n in c["numeros"] if ab <= set(n["por_fonte"])]
        assert p["numeros"] == len(numeros)
        assert p["numeros_com_conversa"] == sum(1 for n in numeros if all(n["por_fonte"][f]["conversas"] for f in ab))
        for chave, lista in (("grupos", "grupos"), ("entre", "entre_aparelhos")):
            assert p[chave] == sum(1 for d in c[lista] if ab <= set(d["fontes"]))
        assert p["arquivos"] == sum(1 for a in c["arquivos"] if ab <= {i["fonte_id"] for i in a["itens"]})
    um = c["pares"][0]
    assert (um["numeros"], um["numeros_com_conversa"], um["grupos"], um["entre"], um["arquivos"]) == (2, 2, 2, 1, 1)
    with tabela(conn, [r[0] for r in conn.execute("SELECT id FROM audios")]):
        # (as fontes da cena não têm a contagem gravada, que o caso lê da tabela e o pacote conta)
        assert modulo.cruzamento(conn, pacote=True) | {"fontes": None} == c | {"fontes": None}
    # os cortes das listas não mexem na contagem
    monkeypatch.setattr(modulo, "LIMITE_NUMEROS", 1)
    monkeypatch.setattr(modulo, "LIMITE_ARQUIVOS", 0)
    cortado = modulo.cruzamento(conn)
    assert len(cortado["numeros"]) == 1 and cortado["arquivos"] == [] and cortado["pares"] == c["pares"]


def test_pares_so_entre_aparelhos_diferentes(conn):
    from kinsight.cruzamento import cruzamento

    _cena_de_tres(conn, {1: "111", 2: "222", 3: "111"})
    assert "pares" not in cruzamento(conn)  # dois aparelhos: não há mapa
    conn.execute(
        "INSERT INTO fontes(id, tipo, rotulo, caminho, importado_em) VALUES (4, 'ufdr', 'C4', '/x/4', ?)", (now_iso(),)
    )
    conn.commit()
    assert [(p["a"], p["b"]) for p in cruzamento(conn)["pares"]] == [(1, 2), (1, 4), (2, 3), (2, 4), (3, 4)]


def _periodo_do_mes(mes: str) -> dict:
    import calendar

    ano, m = map(int, mes.split("-"))
    return {"de": f"{mes}-01", "ate": f"{mes}-{calendar.monthrange(ano, m)[1]:02d}"}


def test_funil_do_cabecalho_conta_como_marcar_o_valor(api_dois):
    """Página Análise, funil da tabela: conversa, remetente e mês contam o que aparece ao marcar só aquele valor,
    inclusive com as cópias de outra fonte (a principal some do recorte ao marcar a conversa do outro aparelho)."""
    c, _conn = api_dois
    campos = "conversas,remetentes,mes"
    for base in ({}, {"fontes": "2"}, {"duplicatas": "todas"}, {"itens": "texto"}):
        r = c.get("/api/audios/facetas", params={**base, "campos": campos})
        assert r.status_code == 200, r.text
        saida = r.json()["campos"]
        assert saida["conversas"] and saida["remetentes"] and saida["mes"], base
        assert all(x["rotulo"] for x in saida["conversas"] + saida["remetentes"])
        for nome in ("conversas", "remetentes", "mes"):
            for x in saida[nome]:
                marcar = _periodo_do_mes(x["valor"]) if nome == "mes" else {nome: x["valor"]}
                total = c.get("/api/audios", params={**base, **marcar, "limit": 1}).json()["total"]
                assert x["n"] == total, (base, nome, x)
    # a contagem não depende do próprio filtro
    uma = c.get("/api/audios/facetas", params={"campos": campos}).json()["campos"]
    conv = uma["conversas"][0]["valor"]
    com = c.get("/api/audios/facetas", params={"campos": campos, "conversas": conv}).json()["campos"]
    assert com["conversas"] == uma["conversas"]
    assert any(x["valor"] == "titular" for x in uma["remetentes"])
    # busca pelo nome
    alvo = uma["remetentes"][-1]
    achados = c.get("/api/audios/facetas", params={"campos": "remetentes", "busca": alvo["rotulo"][:4]}).json()
    assert alvo in achados["campos"]["remetentes"]


def test_detalhe_traz_respostas_e_outras_fontes(api_dois):
    """Página Análise, relacionamentos: a mensagem citada, as que respondem e a mesma mensagem nas outras fontes
    (vista da principal e da cópia); fonte deixada fora do caso some da lista."""
    c, conn = api_dois
    texto, audio = _dup(conn, "KEYTXT1", 1), _dup(conn, "KEYAUDIO1", 1)
    d = c.get(f"/api/audios/{audio['id']}").json()
    assert d["resposta_a"]["id"] == texto["id"] and d["respondido_por"] == []
    t = c.get(f"/api/audios/{texto['id']}").json()
    assert t["resposta_a"] is None and [x["id"] for x in t["respondido_por"]] == [audio["id"]]
    copia = _dup(conn, "KEYTXT1", 2)
    assert [x["id"] for x in t["outras_fontes"]] == [copia["id"]]
    assert [x["id"] for x in c.get(f"/api/audios/{copia['id']}").json()["outras_fontes"]] == [texto["id"]]
    # os relacionados vêm com os anexos (a Análise abre a mídia deles pelo menu)
    conn.execute("INSERT INTO anexos(audio_id, seq, tipo, nome) VALUES (?,?,?,?)", (copia["id"], 1, "imagem", "x.jpg"))
    conn.commit()
    t = c.get(f"/api/audios/{texto['id']}").json()
    assert [n["nome"] for n in t["outras_fontes"][0]["anexos"]] == ["x.jpg"]
    assert "anexos" in t["respondido_por"][0]
    conn.execute("UPDATE fontes SET fora_em = '2026-01-01' WHERE id = 2")
    conn.commit()
    assert c.get(f"/api/audios/{texto['id']}").json()["outras_fontes"] == []


def test_marcar_duplicatas_usa_o_indice_do_horario(caso_um, tmp_path):
    """A consulta "mesmo conteúdo no mesmo segundo" tem de procurar pelo horário: com o índice do tipo ela comparava
    cada item com todos os do mesmo tipo da outra fonte (com duas fontes grandes, horas de conta)."""
    from kinsight.ingest.duplicatas import marcar_duplicatas

    conn = caso_um
    _importar(conn, gerar_ufdr(tmp_path / "u2"), tmp_path / "m2", "Celular 2")
    visto: list[str] = []
    conn.set_trace_callback(visto.append)
    try:
        marcar_duplicatas(conn)
    finally:
        conn.set_trace_callback(None)
    sql = next(s for s in visto if "BETWEEN a.ts_epoch" in s)
    plano = " ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sql))
    assert "SEARCH b USING INDEX ix_audios_ts" in plano


def test_copia_de_outra_fonte_conta_uma_vez(dois_aparelhos):
    """O texto do relatório diz que a mesma mensagem conta uma vez: vale para todos os números dele. Apagada em
    qualquer das fontes continua apagada. No painel de marcadores do leitor, o total é o da lista."""
    from kinsight import marcadores as mk
    from kinsight.casos import ConfigCaso
    from kinsight.export.leitor.consulta import itens_dos_marcadores
    from kinsight.export.relatorio.coleta import coletar

    conn, _r = dois_aparelhos
    cc = ConfigCaso(nome="Caso teste")
    antes = coletar(conn, cc, "x").numeros
    pares = conn.execute(
        "SELECT id, duplicata_de FROM audios WHERE duplicata_de IS NOT NULL AND deleted = 0 ORDER BY id LIMIT 2"
    ).fetchall()
    (copia, principal), (so_copia, _) = pares
    conn.execute("UPDATE audios SET deleted = 1 WHERE id IN (?,?,?)", (copia, principal, so_copia))
    depois = coletar(conn, cc, "x").numeros
    assert depois["apagados"] - antes["apagados"] == 2
    assert depois["com_remetente"] <= depois["itens"]

    mk.aplicar(conn, [copia, principal], ["pix"], False, "ana")
    (m,) = itens_dos_marcadores(conn)
    assert m["n"] == len(m["itens"]) == 1
