"""Retorno de dados cadastrais do Google (etapa 1, leitura): nomes com IMEI e Preserved, carta com os hashes, pasta-mãe
com um ofício por subpasta, consultas e o registro por ofício (v46) na ``importar_google``."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.ingest.google import analisar_interno, conta, interpretar_carta, inventario, resumo, varrer
from kinsight.ingest.google.hashes_pdf import HashesPdf
from tests.google_sintetico import (
    ANEXO_CARTA,
    APARELHO,
    CAD_ANDROID,
    CAD_ANDROID_DUPLO,
    CAD_EMAIL,
    CAD_GAIA,
    CAD_GAIA_REDUZIDA,
    CAD_REDUZIDA,
    CAD_SEM_CONTA,
    IMEI_A,
    IMEI_B,
    IMEI_C,
    IMEI_SEM,
    IMEI_SEM_2,
    OFICIOS,
    gerar_oficios,
    internos_oficios,
    subscriber_cadastral,
    texto_carta,
)


@pytest.fixture(autouse=True)
def carta_de_texto(monkeypatch):
    """A carta sintética é o próprio texto do ``pdftotext -raw``: o pdftotext fica de fora."""
    monkeypatch.setattr(inventario, "ler_carta", lambda c: interpretar_carta(Path(c).read_text(encoding="utf-8")))


def rodar(cfg, inst, caso, conn, **params):
    t = tarefas.criar(inst, caso, conn, "importar_google", params, usuario="teste", origem="cli")
    t = tarefas.executar(cfg, t["id"])
    assert t["estado"] in ("concluida", "parcial"), t
    return t["resultado"]


def _pasta(chave: str) -> str:
    return OFICIOS[chave][0]


# ─── nomes ───────────────────────────────────────────────────────────────────


def test_nome_pedido_por_imei_e_preservado():
    n = analisar_interno(f"{IMEI_A}.{CAD_ANDROID}.{APARELHO}_001.001.zip")
    assert (n.email, n.imei, n.codigo, n.aparelho, n.parte, n.preservado) == (None, IMEI_A, CAD_ANDROID, True, 1, None)
    p = analisar_interno(f"{IMEI_A}.{CAD_ANDROID}.Preserved_002.{APARELHO}_001.zip")
    assert (p.imei, p.codigo, p.preservado, p.aparelho) == (IMEI_A, CAD_ANDROID, 2, True)
    e = analisar_interno(f"{CAD_EMAIL}.{CAD_ANDROID}.Preserved_001.{APARELHO}_001.zip")
    assert (e.email, e.imei, e.preservado, e.codigo) == (CAD_EMAIL, None, 1, CAD_ANDROID)
    # e-mail que começa com dígitos continua sendo e-mail, e número curto não é IMEI
    assert analisar_interno(f"123456789012345@x.com.{CAD_GAIA}.GoogleAccount.SubscriberInfo_001.zip").imei is None
    assert analisar_interno(f"1234.{CAD_ANDROID}.{APARELHO}_001.zip") is None


# ─── carta ───────────────────────────────────────────────────────────────────


def test_carta_hashes_par_a_par_com_hifen_e_cabecalho_no_meio():
    arquivos = internos_oficios()["conta"]
    c = interpretar_carta(texto_carta("100000002", arquivos, nao_localizados=[CAD_SEM_CONTA, IMEI_SEM]))
    assert not c.sem_secao and not c.hashes.ilegiveis
    assert c.hashes.hashes == {n: hashlib.sha512(d).hexdigest() for n, d in arquivos.items()}
    assert any("fulano-de-tal@" in n for n in c.hashes.hashes)  # o hífen no fim da linha fica
    assert (c.data, c.autos, c.ref_interna) == ("2026-12-25", "000/2026", "100000002")  # MM/DD/AAAA, dia > 12
    assert c.nao_localizados == [CAD_SEM_CONTA, IMEI_SEM]


def test_carta_sem_secao_nem_nao_localizados():
    c = interpretar_carta("Google LLC\nMountain View, 01/02/2026 (MM/DD/AAAA)\nAutos n. 1/2026\nRef. Interna: 7\n")
    assert c.sem_secao and not c.hashes.hashes and not c.nao_localizados
    assert (c.data, c.ref_interna) == ("2026-01-02", "7")


def test_hash_sem_hifen_so_quando_nao_ha_duvida():
    # o pdftotext sem -raw apaga o hífen do fim da linha
    h = HashesPdf(hashes={"fulanode-tal@x.com.1.GoogleAccount.SubscriberInfo_001.zip": "a" * 128})
    assert h.de("fulano-de-tal@x.com.1.GoogleAccount.SubscriberInfo_001.zip") == "a" * 128
    assert not h.sem_arquivo({"fulano-de-tal@x.com.1.GoogleAccount.SubscriberInfo_001.zip"})
    h.hashes["fulano-detal@x.com.1.GoogleAccount.SubscriberInfo_001.zip"] = "b" * 128
    assert h.de("fulano-de-tal@x.com.1.GoogleAccount.SubscriberInfo_001.zip") is None


# ─── ExportSummary e cadastro ────────────────────────────────────────────────


def test_resolucao_do_export_summary():
    dados = internos_oficios()["conta"]
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(dados[f"{CAD_EMAIL}.{CAD_ANDROID}.{APARELHO}_001.zip"])) as z:
        texto = z.read(f"{APARELHO}.ExportSummary.txt")
    r = resumo.ler_resolucao(texto)
    assert (r["origem"], r["tipo_origem"], r["resolvido"], r["tipo_resolvido"]) == (
        CAD_EMAIL,
        "Email Address",
        CAD_ANDROID,
        "Android ID",
    )
    assert r["caminho"] == [[CAD_EMAIL, "Email Address"], [CAD_GAIA, "Google Account ID"], [CAD_ANDROID, "Android ID"]]
    assert (r["inicio"], r["fim"]) == ("2020-01-01T03:00:00Z", "2026-01-01T02:59:59Z")
    assert resumo.ler_resolucao(b"sem nada") is None


def test_ultimos_logins_viram_lista_de_datas():
    c = conta.ler_subscriber(subscriber_cadastral()).conta
    assert c["ultimos_logins"] == ["2025-08-07T10:00:00Z", "2025-08-06T09:00:00Z", "2025-08-04T08:00:00Z"]
    assert c["email_recuperacao"] == "beltrano@exemplo.net"
    r = conta.ler_subscriber(subscriber_cadastral(reduzida=True)).conta
    assert r["ultimos_logins"] == ["2025-10-01T08:00:00Z"] and r["exclusao"] == "2025-10-14T12:00:00Z"


# ─── inventário ──────────────────────────────────────────────────────────────


def test_pasta_mae_uma_entrega_por_oficio(tmp_path):
    gerar_oficios(tmp_path)
    (tmp_path / "anotacoes").mkdir()
    inv = varrer(tmp_path)
    assert [g.rotulo for g in inv.entregas] == [_pasta(k) for k in ("imei", "conta", "repetido")]
    assert [g.ref for g in inv.entregas] == ["100000001", "100000002", "100000003"]
    assert all(g.carta and g.anexo and g.registrar for g in inv.entregas)
    assert not inv.sem_hash and not inv.nao_entregues and not inv.avisos
    assert inv.pdf is None  # cada ofício tem a sua carta
    assert "anotacoes/" in inv.ignorados and f"{_pasta('imei')}/Dados extraidos/" in inv.ignorados
    # o mesmo nome em dois ofícios, cada um conferido com a própria carta
    nome = f"{IMEI_A}.{CAD_ANDROID}.{APARELHO}_001.zip"
    um, tres = (next(i for i in g.internos if i.nome == nome) for g in (inv.entregas[0], inv.entregas[2]))
    assert um.sha512_google != tres.sha512_google
    # só a conta tem fonte; o IMEI não
    assert sorted(inv.contas) == [CAD_GAIA, CAD_GAIA_REDUZIDA]
    assert inv.contas[CAD_GAIA].android_ids == [CAD_ANDROID]


def test_consultas_ligam_imei_de_outro_oficio_a_conta(tmp_path):
    gerar_oficios(tmp_path)
    inv = varrer(tmp_path)
    por = {(c.entrega, c.valor, c.preservado): c for c in inv.consultas if c.interno}
    a = por[(_pasta("imei"), IMEI_A, None)]
    assert (a.tipo, a.resultado, a.android_id, a.conta) == ("imei", "sem_registros", CAD_ANDROID, CAD_GAIA)
    assert a.caminho == ((IMEI_A, "IMEI"), (CAD_ANDROID, "Android ID"))
    assert por[(_pasta("imei"), IMEI_A, 2)].inicio == "2019-06-01T03:00:00Z"
    # dual SIM: dois IMEIs chegam ao mesmo Android ID, sem conta
    duplo = [c for c in inv.consultas if c.android_id == CAD_ANDROID_DUPLO]
    assert sorted(c.valor for c in duplo) == [IMEI_B, IMEI_C] and all(c.conta is None for c in duplo)
    cad = por[(_pasta("conta"), CAD_EMAIL, None)]
    assert cad.conta == CAD_GAIA and cad.gaia == CAD_GAIA
    reduzida = next(c for c in inv.consultas if c.valor == CAD_REDUZIDA)  # sem ExportSummary: pelo nome do zip
    assert (reduzida.tipo, reduzida.gaia, reduzida.resultado) == ("email", CAD_GAIA_REDUZIDA, "com_registros")
    nao = sorted((c.entrega, c.tipo, c.valor) for c in inv.consultas if c.resultado == "nao_localizado")
    assert nao == [
        (_pasta("imei"), "imei", IMEI_SEM),
        (_pasta("imei"), "imei", IMEI_SEM_2),
        (_pasta("conta"), "email", CAD_SEM_CONTA),
        (_pasta("repetido"), "imei", IMEI_SEM),
    ]


def test_pasta_de_um_oficio_so(tmp_path):
    gerar_oficios(tmp_path)
    inv = varrer(tmp_path / _pasta("imei"))
    assert len(inv.entregas) == 1 and inv.pdf and inv.pdf.endswith("Carta 100000001.pdf")
    assert not inv.contas and len([c for c in inv.consultas if c.interno]) == 4
    assert "Dados extraidos/" not in inv.ignorados  # dentro da pasta do ofício não é listado como zip


def test_carta_com_hash_errado_e_sem_carta(tmp_path):
    nome = f"{IMEI_B}.{CAD_ANDROID_DUPLO}.{APARELHO}_001.zip"
    gerar_oficios(tmp_path, errados={nome}, sem_carta="repetido")
    inv = varrer(tmp_path)
    g = inv.entregas[0]
    assert (
        next(i for i in g.internos if i.nome == nome).sha512_google
        != hashlib.sha512(internos_oficios()["imei"][nome]).hexdigest()
    )
    sem = inv.entregas[2]
    assert sem.carta is None and sem.registrar and sem.ref == "200000003"  # IMEI sem conta: registra pelo protocolo
    assert any("sem o PDF de hashes" in a for a in inv.avisos)


# ─── importação ──────────────────────────────────────────────────────────────


def test_importar_registra_oficios_consultas_e_fontes_cadastrais(cfg, inst, caso, conn, tmp_path):
    gerar_oficios(tmp_path)
    r = rodar(cfg, inst, caso, conn, pasta=str(tmp_path))
    assert not r["divergentes"] and not r["ausentes"] and not r["ilegiveis"]
    assert [x["ref_interna"] for x in r["retornos"]] == ["100000001", "100000002", "100000003"]
    assert all(x["arquivos"] == x["conferidos"] == x["com_hash_google"] for x in r["retornos"])
    imei = r["retornos"][0]["consultas"]
    assert (imei["imeis"], imei["nao_localizados"], imei["ligadas"]) == (4, 2, 2)

    retornos = conn.execute("SELECT * FROM retornos_google ORDER BY ref_interna").fetchall()
    assert [x["rotulo"] for x in retornos] == [_pasta(k) for k in ("imei", "conta", "repetido")]
    um = retornos[0]
    assert (um["data_carta"], um["autos"], um["carta_nome"], um["hashes_carta"]) == (
        "2026-12-25",
        "000/2026",
        "Carta 100000001.pdf",
        4,
    )
    assert um["anexo_sha256"] == hashlib.sha256(ANEXO_CARTA).hexdigest()
    carta = (tmp_path / _pasta("imei") / "Carta 100000001.pdf").read_bytes()
    assert um["carta_sha256"] == hashlib.sha256(carta).hexdigest()
    assert json.loads(um["nao_localizados"]) == [IMEI_SEM, IMEI_SEM_2]
    assert (um["inicio"], um["fim"]) == ("2019-06-01T03:00:00Z", "2026-01-01T02:59:59Z")

    # cada arquivo conferido par a par com a carta do próprio ofício; o externo com SHA-256
    arquivos = conn.execute("SELECT * FROM retorno_arquivos").fetchall()
    internos = [a for a in arquivos if a["contentor_pai_id"]]
    assert len(internos) == 9 and all(a["sha512"] == a["sha512_google"] for a in internos)
    assert all(a["sha256"] for a in arquivos)
    externo = tmp_path / _pasta("imei") / "200000001-20261225-1.zip"
    ext = next(a for a in arquivos if a["nome"] == externo.name)
    assert (
        ext["sha256"] == hashlib.sha256(externo.read_bytes()).hexdigest() and ext["tamanho"] == externo.stat().st_size
    )
    da_conta = [a for a in internos if a["fonte_arquivo_id"]]
    assert sorted(a["nome"].split(".")[0] for a in da_conta) == ["ciclano@exemplo", *["fulano-de-tal@exemplo"] * 3]

    # fontes: só as contas, de dados cadastrais, sem itens
    fontes = conn.execute("SELECT * FROM fontes ORDER BY id").fetchall()
    assert len(fontes) == 2
    par = {json.loads(f["parametros"])["chave"]: json.loads(f["parametros"]) for f in fontes}
    assert {p["modalidade"] for p in par.values()} == {"cadastral"}
    assert par[CAD_GAIA]["pdf_hashes"]["nome"] == "Carta 100000002.pdf"
    assert not conn.execute("SELECT count(*) FROM audios").fetchone()[0]
    fonte_conta = next(f["id"] for f in fontes if json.loads(f["parametros"])["chave"] == CAD_GAIA)

    # consultas: o IMEI do ofício 1 ligado à conta pedida no ofício 2; o dual SIM sem conta
    q = conn.execute(
        "SELECT c.*, r.ref_interna FROM consultas_google c JOIN retornos_google r ON r.id = c.retorno_id"
    ).fetchall()
    assert len(q) == 13  # 4 IMEIs + 2 não localizados; 4 da conta + 1; 1 repetido + 1 não localizado
    a = [x for x in q if x["valor"] == IMEI_A and x["ref_interna"] == "100000001"]
    assert sorted(x["preservado"] or 0 for x in a) == [0, 2] and {x["fonte_id"] for x in a} == {fonte_conta}
    assert json.loads(a[0]["caminho"]) == [[IMEI_A, "IMEI"], [CAD_ANDROID, "Android ID"]]
    assert all(x["arquivo_id"] for x in a)
    duplo = [x for x in q if x["android_id"] == CAD_ANDROID_DUPLO]
    assert len(duplo) == 2 and all(x["fonte_id"] is None for x in duplo)
    nao = [x for x in q if x["resultado"] == "nao_localizado"]
    assert len(nao) == 4 and all(x["arquivo_id"] is None for x in nao)

    # o cadastro foi lido: últimos logins como lista na conta
    dados = next(f["dados"] for f in r["fontes"] if f["chave"] == CAD_GAIA)
    assert not dados["recusados"]


def test_importar_de_novo_nao_duplica_e_retoma(cfg, inst, caso, conn, tmp_path):
    gerar_oficios(tmp_path)
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path))
    conn.execute("UPDATE retornos_google SET rotulo = 'Ofício renomeado' WHERE ref_interna = '100000001'")
    conn.commit()
    contar = "SELECT (SELECT count(*) FROM retornos_google), (SELECT count(*) FROM retorno_arquivos), " \
        "(SELECT count(*) FROM consultas_google), (SELECT count(*) FROM fontes)"  # fmt: skip
    antes = tuple(conn.execute(contar).fetchone())
    r = rodar(cfg, inst, caso, conn, pasta=str(tmp_path))
    assert tuple(conn.execute(contar).fetchone()) == antes
    assert r["externos_lidos"] == 0  # tudo já conferido
    assert r["retornos"][0]["rotulo"] == "Ofício renomeado"


def test_importar_so_imei_e_hash_divergente(cfg, inst, caso, conn, tmp_path):
    nome = f"{IMEI_B}.{CAD_ANDROID_DUPLO}.{APARELHO}_001.zip"
    gerar_oficios(tmp_path, errados={nome})
    r = rodar(cfg, inst, caso, conn, pasta=str(tmp_path / _pasta("imei")))
    assert r["fontes"] == [] and len(r["retornos"]) == 1
    assert r["divergentes"] == [f"{nome} ({_pasta('imei')}): SHA-512 diferente da carta do Google"]
    x = r["retornos"][0]
    assert (x["arquivos"], x["conferidos"], x["com_hash_google"]) == (4, 4, 3)
    # sem a conta no caso, o IMEI A fica sem dono; importar a conta depois não reescreve, mas reimportar liga
    assert not conn.execute("SELECT count(*) FROM consultas_google WHERE fonte_id IS NOT NULL").fetchone()[0]
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path / _pasta("conta")))
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path / _pasta("imei")))
    assert (
        conn.execute(
            "SELECT count(*) FROM consultas_google WHERE valor = ? AND fonte_id IS NOT NULL", (IMEI_A,)
        ).fetchone()[0]
        == 2
    )


def test_previa_mostra_os_oficios(api, tmp_path):
    gerar_oficios(tmp_path)
    r = api.post("/api/operacoes/previa", json={"operacao": "importar_google", "parametros": {"pasta": str(tmp_path)}})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["valido"] and [x["ref_interna"] for x in p["retornos"]] == ["100000001", "100000002", "100000003"]
    um = p["retornos"][0]
    assert (um["carta"], um["anexo"], um["hashes"], um["arquivos"], um["sem_hash"]) == (
        "Carta 100000001.pdf",
        "Anexo 100000001.pdf",
        4,
        4,
        0,
    )
    assert um["consultas"]["nao_localizados"] == 2


def test_validar_recusa_pasta_sem_retorno(cfg, inst, caso, conn, tmp_path):
    (tmp_path / "vazia").mkdir()
    with pytest.raises(ValueError, match="Nenhum zip do retorno"):
        tarefas.criar(inst, caso, conn, "importar_google", {"pasta": str(tmp_path)}, usuario="teste", origem="cli")


# ─── telas (etapa 2): prévia, consultas, custódia e filtro por IMEI ──────────


def test_previa_so_imei_conta_os_zips_e_nao_exige_conta(api, tmp_path):
    gerar_oficios(tmp_path)
    r = api.post(
        "/api/operacoes/previa",
        json={"operacao": "importar_google", "parametros": {"pasta": str(tmp_path / _pasta("imei"))}},
    )
    assert r.status_code == 200, r.text
    p = r.json()
    # o ofício de IMEIs tem um zip externo e nenhuma conta com cadastro próprio
    assert p["valido"] and p["externos"] == 1 and p["tamanho"] > 0 and p["estimativa_zips"] == 1
    assert [x["ref_interna"] for x in p["retornos"]] == ["100000001"]
    # o IMEI dual SIM (dois IMEIs, um Android ID) aparece como indício; o IMEI A só chega à conta com a pasta toda
    assert any(CAD_ANDROID_DUPLO in x and "dois chips" in x for x in p["indicios"])


def test_previa_indicios_da_pasta_mae(api, tmp_path):
    gerar_oficios(tmp_path)
    p = api.post(
        "/api/operacoes/previa", json={"operacao": "importar_google", "parametros": {"pasta": str(tmp_path)}}
    ).json()
    texto = "\n".join(p["indicios"])
    assert f"O IMEI {IMEI_A} chega ao aparelho da conta {CAD_EMAIL}" in texto
    assert "foi pedido em 2 ofícios" in texto  # o ofício "repetido"
    outra = api.post(
        "/api/operacoes/previa", json={"operacao": "importar_google", "parametros": {"pasta": str(tmp_path)}}
    ).json()
    assert outra["indicios"] == p["indicios"]
    # o IMEI que a carta diz não ter localizado em dois ofícios também é indício
    assert f"O IMEI {IMEI_SEM} foi pedido em 2 ofícios" in texto


def test_previa_e_pagina_retornos_dao_os_mesmos_indicios(api, cfg, inst, caso, conn, tmp_path):
    """A prévia lê o inventário; a página, o banco. Os dois têm de avisar o mesmo (os não localizados inclusive)."""
    gerar_oficios(tmp_path)
    p = api.post(
        "/api/operacoes/previa", json={"operacao": "importar_google", "parametros": {"pasta": str(tmp_path)}}
    ).json()
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path))
    assert api.get("/api/google/retornos").json()["indicios"] == p["indicios"]


def test_so_imei_importa_sem_marcar_conta(cfg, inst, caso, conn, tmp_path):
    """Sem conta na pasta, ``contas`` vazio não importa nada além do ofício (e não vira 'todas as contas')."""
    gerar_oficios(tmp_path)
    r = rodar(cfg, inst, caso, conn, pasta=str(tmp_path / _pasta("imei")), contas=[])
    assert r["fontes"] == [] and len(r["retornos"]) == 1
    assert not conn.execute("SELECT count(*) FROM fontes").fetchone()[0]


def test_api_retornos_lista_oficios_consultas_e_citacoes(api, cfg, inst, caso, conn, tmp_path):
    gerar_oficios(tmp_path)
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path))
    conn.execute(
        "INSERT INTO identificadores (audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
        "VALUES (1, 'imei', ?, ?, 'texto', 0, 5)",
        (IMEI_A, IMEI_A),
    )
    conn.commit()
    r = api.get("/api/google/retornos")
    assert r.status_code == 200, r.text
    d = r.json()
    assert [x["ref_interna"] for x in d["retornos"]] == ["100000001", "100000002", "100000003"]
    assert d["retornos"][0]["nao_localizados"] == [IMEI_SEM, IMEI_SEM_2]
    imeis = [c for c in d["consultas"] if c["tipo"] == "imei" and c["ref_interna"] == "100000001"]
    a = [c for c in imeis if c["valor"] == IMEI_A]
    assert len(a) == 2 and all(c["email"] == CAD_EMAIL and c["fonte_id"] for c in a)
    assert a[0]["caminho"] == [[IMEI_A, "IMEI"], [CAD_ANDROID, "Android ID"]]
    assert a[0]["citado"] == {"valor": IMEI_A, "itens": 1}
    assert all(c["citado"] is None for c in imeis if c["valor"] != IMEI_A)
    assert sum(c["resultado"] == "nao_localizado" for c in d["consultas"]) == 4
    assert d["indicios"]
    # o link da tela (identificador=imei:<valor>) acha o item que cita o IMEI
    achados = api.get("/api/audios", params={"identificador": f"imei:{a[0]['citado']['valor']}"}).json()
    assert [x["id"] for x in achados["itens"]] == [1]


def test_fonte_da_conta_traz_as_consultas_dela(api, cfg, inst, caso, conn, tmp_path):
    gerar_oficios(tmp_path)
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path))
    fontes = [f for f in api.get("/api/fontes").json() if f["tipo"] == "google_telematico"]
    conta = next(f for f in fontes if f["parametros"]["chave"] == CAD_GAIA)
    assert conta["parametros"]["modalidade"] == "cadastral"
    assert conta["parametros"]["conta"]["ultimos_logins"]
    consultas = conta["google"]["consultas"]
    assert {c["tipo"] for c in consultas} >= {"imei", "email"}
    assert any(c["valor"] == IMEI_A and c["caminho"][-1] == [CAD_ANDROID, "Android ID"] for c in consultas)


def test_custodia_traz_carta_anexo_e_externo_de_cada_oficio(api, cfg, inst, caso, conn, tmp_path):
    gerar_oficios(tmp_path)
    rodar(cfg, inst, caso, conn, pasta=str(tmp_path))
    p = api.get("/api/stats/painel/custodia").json()
    assert [o["ref_interna"] for o in p["retornos_google"]] == ["100000001", "100000002", "100000003"]
    um = p["retornos_google"][0]
    carta = (tmp_path / _pasta("imei") / "Carta 100000001.pdf").read_bytes()
    assert um["carta"] == {"nome": "Carta 100000001.pdf", "sha256": hashlib.sha256(carta).hexdigest()}
    assert um["anexo"]["sha256"] == hashlib.sha256(ANEXO_CARTA).hexdigest()
    (ext,) = um["externos"]
    assert ext["no_disco"] == "presente" and ext["sha256"]
    assert (um["internos"], um["conferidos"], um["iguais"], um["pendentes"], um["divergentes"]) == (4, 4, 4, 0, [])
    # um zip sumido do disco aparece, sem derrubar a conferência
    (tmp_path / _pasta("imei") / "200000001-20261225-1.zip").unlink()
    p = api.get("/api/stats/painel/custodia").json()
    assert p["retornos_google"][0]["externos"][0]["no_disco"] == "ausente"
