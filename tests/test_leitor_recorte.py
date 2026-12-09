"""Pacote do leitor com recorte: o que fica de fora não entra no index.html (mensagens, camadas e mídias)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight import tarefas
from kinsight.casos import abrir_caso
from kinsight.export import leitor as lt
from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.recorte import Recorte
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_ufdr import api_ufdr, importado  # noqa: F401 — fixture


def _dados(r: dict) -> tuple[str, dict]:
    html = (Path(r["pasta"]) / "index.html").read_text(encoding="utf-8")
    bruto = re.search(r"window\.LEITOR = (.*?);</script>", html, re.S).group(1).replace("<\\/", "</")
    return html, json.loads(bruto)


def _manifesto(r: dict) -> dict:
    return json.loads((Path(r["pasta"]) / "manifesto.json").read_text(encoding="utf-8"))


def _com_analise(conn) -> dict:
    return next(c for c in lt.lista(conn) if c["analisados"] and (c["fatos"] or c["dossie"]))


def test_sem_recorte_e_o_pacote_inteiro(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    r = lt.gerar(conn, cc, tmp_path, usuario="a")
    _, d = _dados(r)
    assert d["recorte"]["parcial"] is False and r["mensagens_fora_do_recorte"] == 0
    assert all("omit_antes" not in i for c in d["conversas"].values() for i in c["itens"])


def test_entrega_integral_sem_nada_da_analise(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    alvo = _com_analise(conn)
    completo = lt.conversa(conn, alvo["id"])
    item = next(i for i in completo["itens"] if "ia" in i)
    conn.execute("UPDATE llm_itens SET resumo = 'RESUMO-SIGILOSO-DA-IA' WHERE audio_id = ?", (item["id"],))
    conn.execute(
        "INSERT OR REPLACE INTO revisoes(audio_id, nota, usuario) VALUES (?, ?, 'ana')",
        (item["id"], "COMENTARIO-SIGILOSO-DO-ANALISTA"),
    )
    conn.execute("UPDATE conversas SET notas = 'NOTA-SIGILOSA-DA-CONVERSA' WHERE id = ?", (alvo["id"],))
    valores = rc.MODELOS["integral"]["valores"]
    rec = Recorte(modelo="integral", camadas=valores["camadas"])
    r = lt.gerar(conn, cc, tmp_path, usuario="a", conversas=[alvo["id"]], recorte=rec)
    html, d = _dados(r)
    c = d["conversas"][str(alvo["id"])]
    assert len(c["itens"]) == len(completo["itens"])  # todas as mensagens…
    assert all(k not in i for i in c["itens"] for k in ("ia", "mencoes", "voz", "coment", "rev"))
    assert not c["fatos"] and c["dossie"] is None and c["memoria"] is None and c["notas"] is None
    # …e nada da análise em lugar nenhum da página.
    for segredo in (
        "RESUMO-SIGILOSO-DA-IA",
        "COMENTARIO-SIGILOSO-DO-ANALISTA",
        "NOTA-SIGILOSA-DA-CONVERSA",
        completo["dossie"]["sintese"][0]["texto"] if completo["dossie"] else "SEM-DOSSIE",
    ):
        assert segredo not in html
    assert d["analises"] == [] and d["categorias"] == {} and d["descricao"] is None
    assert all(e["tipo"] != "descricao" for i in c["itens"] for a in i.get("anexos", []) for e in a["extr"])
    # A origem e os hashes ficam (fazem parte da entrega integral).
    assert any("msg_uid" in i for i in c["itens"])
    assert d["recorte"]["parcial"] and d["recorte"]["modelo"] == "Entrega integral (sem análise)"
    assert any("sem análise da IA" in x for x in d["recorte"]["descricao"])
    man = _manifesto(r)
    assert man["recorte"]["modelo_titulo"] == "Entrega integral (sem análise)"
    assert man["recorte"]["camadas"] == valores["camadas"]
    aud = conn.execute("SELECT detalhes FROM auditoria WHERE acao = 'leitor_pacote' ORDER BY id DESC").fetchone()[0]
    assert json.loads(aud)["parametros"]["recorte"]["modelo"] == "integral"


def test_sem_transcricao_nem_origem_nem_hashes(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    r = lt.gerar(conn, cc, tmp_path, usuario="a", recorte=Recorte(camadas=["ia"]))
    _, d = _dados(r)
    itens = [i for c in d["conversas"].values() for i in c["itens"]]
    assert all(k not in i for i in itens for k in ("transcricao", "msg_uid", "origem", "sha256", "md5", "caminho"))
    assert all(k not in a for i in itens for a in i.get("anexos", []) for k in ("sha256", "md5", "caminho"))
    assert all(e["tipo"] == "descricao" for i in itens for a in i.get("anexos", []) for e in a["extr"])


def test_relevancia_com_contexto_e_lacunas(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    alvo = _com_analise(conn)
    completo = lt.conversa(conn, alvo["id"])
    ordem = [i["id"] for i in completo["itens"]]
    rel = {i["id"]: rc._rel(i) for i in completo["itens"]}
    passam = [n for n, i in enumerate(ordem) if rel[i] >= 2]
    assert passam and len(passam) < len(ordem)
    esperado = {ordem[j] for n in passam for j in range(max(0, n - 1), min(len(ordem), n + 2))}

    r = lt.gerar(conn, cc, tmp_path, usuario="a", conversas=[alvo["id"]], recorte=Recorte(relevancia_min=2, contexto=1))
    _, d = _dados(r)
    c = d["conversas"][str(alvo["id"])]
    ids = [i["id"] for i in c["itens"]]
    assert set(ids) == esperado and ids == [i for i in ordem if i in esperado]  # mesma ordem
    # Lacunas: as omitidas antes de cada uma + as do fim somam tudo o que ficou fora.
    fora = sum(i.get("omit_antes", 0) for i in c["itens"]) + (c.get("omit_fim") or 0)
    assert fora == len(ordem) - len(ids) == r["mensagens_fora_do_recorte"] == c["omitidos"]
    assert all(f["item"] in ids for f in c["fatos"] if f.get("item"))
    assert c["n"] == len(ids) and d["lista"][0]["n"] == len(ids)
    assert any("relevância média ou maior" in x for x in d["recorte"]["descricao"])


def test_mensagens_escolhidas(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    convs = [c["id"] for c in lt.lista(conn) if c["n"] >= 2][:2]
    escolhidas = [lt.conversa(conn, cid)["itens"][0]["id"] for cid in convs]
    pv = lt.previa(conn, [], recorte=Recorte(itens=escolhidas))
    assert pv["itens"] == len(escolhidas) and pv["conversas"] == len(convs) and not pv["padrao"]
    r = lt.gerar(conn, cc, tmp_path, usuario="a", recorte=Recorte(modelo="escolhidas", itens=escolhidas))
    _, d = _dados(r)
    assert sorted(int(k) for k in d["conversas"]) == sorted(convs)  # conversas tiradas das mensagens
    assert sorted(i["id"] for c in d["conversas"].values() for i in c["itens"]) == sorted(escolhidas)
    # Fotos de perfil só de quem aparece no que ficou.
    for c in d["conversas"].values():
        quem = {i.get("rem") for i in c["itens"]} | {c.get("jid")}
        assert set(c["fotos"]) <= quem


def test_periodo_tipos_e_remetentes(ufdr_sintetizado):  # noqa: F811
    conn, _ = ufdr_sintetizado
    cid = next(c["id"] for c in lt.lista(conn) if c["tipo"] == "grupo")
    itens = lt.conversa(conn, cid)["itens"]
    datas = sorted({i["ts"][:10] for i in itens if i.get("ts")})
    sel = rc.selecionar(conn, [cid], [], Recorte(de=datas[-1], ate=datas[-1]))
    assert sel[cid] == [i["id"] for i in itens if (i.get("ts") or "")[:10] == datas[-1]]
    sel = rc.selecionar(conn, [cid], [], Recorte(tipos=["texto"]))
    assert sel[cid] == [i["id"] for i in itens if i["tipo"] == "texto"]
    rems = rc.remetentes(conn, [cid])
    assert rems and all({"id", "nome", "n"} <= set(x) for x in rems)
    um = next(x for x in rems if x["id"] != "titular")
    sel = rc.selecionar(conn, [cid], [], Recorte(remetentes=[um["id"]]))
    assert sel[cid] == [i["id"] for i in itens if i.get("rem") == um["id"] and i.get("de_titular") != 1]
    assert Recorte(remetentes=[um["id"]]).descrever({um["id"]: um["nome"]})[0] == f"enviadas por {um['nome']}"
    # Nada no recorte: a conversa sai do resultado.
    assert rc.selecionar(conn, [cid], [], Recorte(de="1990-01-01", ate="1990-01-02")) == {}


def test_video_acima_do_limite_fica_fora(ufdr_sintetizado, tmp_path):  # noqa: F811
    conn, cc = ufdr_sintetizado
    img = conn.execute("""SELECT a.id, a.conversa_id, x.id AS anexo FROM audios a JOIN anexos x ON x.audio_id = a.id
                          WHERE a.tipo = 'imagem' AND x.arquivo_local IS NOT NULL LIMIT 1""").fetchone()
    conn.execute("UPDATE audios SET tipo = 'video' WHERE id = ?", (img["id"],))
    conn.execute("UPDATE anexos SET tamanho = ? WHERE id = ?", (5 * 1024 * 1024, img["anexo"]))
    pv = lt.previa(conn, [img["conversa_id"]], recorte=Recorte(video_max_mb=2))
    assert pv["videos_fora"] == 1
    r = lt.gerar(conn, cc, tmp_path, usuario="a", conversas=[img["conversa_id"]], recorte=Recorte(video_max_mb=2))
    _, d = _dados(r)
    it = next(i for i in d["conversas"][str(img["conversa_id"])]["itens"] if i["id"] == img["id"])
    assert it["anexos"][0]["fora"] == "tamanho" and "arquivo" not in it["anexos"][0]
    assert r["videos_fora_por_tamanho"] == 1 and not list((Path(r["pasta"]) / "midia").glob(f"{img['id']}_*"))


def test_recorte_invalido():
    for ruim in (
        Recorte(de="2024-13"),
        Recorte(de="2024-02-02", ate="2024-02-01"),
        Recorte(tipos=["x"]),
        Recorte(camadas=["nada"]),
        Recorte(contexto=99),
        Recorte(modelo="escolhidas"),
    ):
        with pytest.raises(ValueError):
            ruim.validar()


def test_operacao_com_recorte(cfg, inst, caso):
    conn = abrir_caso(caso)
    try:
        with pytest.raises(ValueError, match="escolhidas"):
            tarefas.criar(inst, caso, conn, "leitor", {"modelo": "escolhidas"}, usuario="t", origem="cli")
        with pytest.raises(ValueError, match="inexistentes"):
            tarefas.criar(inst, caso, conn, "leitor", {"itens": [987654]}, usuario="t", origem="cli")
    finally:
        conn.close()


def test_api_opcoes_e_remetentes(api_ufdr):  # noqa: F811
    c, _ = api_ufdr
    op = c.get("/api/leitor/opcoes").json()
    assert [m["id"] for m in op["modelos"]] == ["integral", "analise", "escolhidas", "marcados"]
    assert {x["id"] for x in op["camadas"]} == set(rc.CAMADAS) and op["tipos"]
    grupo = next(x for x in c.get("/api/leitor/conversas").json()["itens"] if x["tipo"] == "grupo")
    rems = c.get("/api/leitor/remetentes", params={"conversas": str(grupo["id"])}).json()
    assert rems and rems[0]["n"] >= 1
    assert c.get("/api/leitor/remetentes").json() == []
    pv = c.post(
        "/api/operacoes/previa",
        json={"operacao": "leitor", "parametros": {"conversas": [grupo["id"]], "tipos": ["texto"], "camadas": []}},
    ).json()
    assert pv["itens"] <= grupo["n"] and pv["itens_total"] == grupo["n"] and pv["recorte"]


def test_membros_do_grupo_no_leitor_e_no_recorte(importado):  # noqa: F811
    from tests.ufdr_sintetico import GRUPO

    conn, *_ = importado
    gid = conn.execute("SELECT id FROM conversas WHERE jid = ?", (GRUPO,)).fetchone()[0]
    c = lt.conversa(conn, gid)
    assert len(c["membros"]) == 5 and any(m["admin"] for m in c["membros"]) and any(m["titular"] for m in c["membros"])
    assert sum(m["ex"] for m in c["membros"]) == 2 and {m["como_saiu"] for m in c["membros"]} == {
        None,
        "saiu",
        "removido",
    }
    assert all(isinstance(m["rem"], list) for m in c["membros"])
    ids = [it["id"] for it in c["itens"]]
    assert rc.aplicar(c, ids, Recorte())[0]["membros"] == c["membros"]
    sem = Recorte(camadas=[k for k in rc.TODAS if k != "membros"])
    assert rc.aplicar(c, ids, sem)[0]["membros"] == []
    assert "membros" in rc.MODELOS["integral"]["valores"]["camadas"]
