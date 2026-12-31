"""``ler_item`` e ``ler_conversa`` carregam só a janela pedida, e a saída é a mesma de quando carregavam a conversa
inteira: os mesmos vizinhos, a mesma ordem, os mesmos filtros e a mesma auditoria.

A referência é uma cópia do caminho antigo, congelada aqui, com o SQL escrito por extenso: se ela usasse as funções
de produção, um erro comum aos dois lados passaria.
"""

from __future__ import annotations

import json
import random

import pytest

from kinsight.casos import abrir_caso
from kinsight.export.markdown import pacote
from kinsight.export.markdown.selecao import ParamsMarkdown, _filtro_itens
from kinsight.ingest.paths import format_phone
from kinsight.mcp import ferramentas as f
from kinsight.mcp.nucleo import SessaoCaso
from kinsight.pipeline.conteudo import Remetentes
from tests.test_mcp import (  # noqa: F401  (fixtures e semeadores do MCP)
    _audios_com_voz,
    _config,
    _ctx,
    _semear_triagem_ia,
    criar_token,
    mcp_ok,
    usuario,
)
from tests.test_mcp_biometria import Montagem

# ─── o caminho antigo, congelado ─────────────────────────────────────────────


def _linhas_antigas(conn, p, tz, conversa_id):
    wi, pi = _filtro_itens(p, tz)
    return conn.execute(
        f"""SELECT a.id, a.ts_utc, a.ts_fonte, a.tipo, a.app, a.duracao, a.transcricao, a.confianca,
                   a.status_transcricao, a.transcricao_versao, a.texto, a.remetente, a.de_titular,
                   coalesce(nf.nome_fonte, a.remetente_nome) AS remetente_nome, a.encaminhada, a.deleted,
                   a.carved, a.estado_origem, a.resposta_id, a.duplicata_de, a.detalhes, a.nome, a.sha256, a.fonte_id
            FROM audios a JOIN conversas c ON c.id = a.conversa_id LEFT JOIN nomes_fonte nf ON nf.chave = a.remetente
            LEFT JOIN llm_itens l ON l.audio_id = a.id LEFT JOIN revisoes r ON r.audio_id = a.id
            WHERE a.conversa_id = ? AND {wi} ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id""",
        [conversa_id, *pi],
    ).fetchall()


def _markdown_antigo(s, cid, rows, email, triagem_ia):
    """Monta o markdown de TODOS os itens da conversa e só depois escolhe os pedidos, como era."""
    original = pacote.itens_da_conversa
    pacote.itens_da_conversa = lambda conn, p, tz, conversa_id, **_: _linhas_antigas(conn, p, tz, conversa_id)
    try:
        c = {"id": cid, "categoria": "emails" if email else "conversa"}
        blocos, _, _ = pacote._blocos(s.conn, ParamsMarkdown(conversas=[cid]), s.cc.timezone, c, Remetentes(s.conn))
    finally:
        pacote.itens_da_conversa = original
    por_id = {b.id: b for b in blocos}
    escolhidos = [por_id[r["id"]] for r in rows if r["id"] in por_id]
    ids = [b.id for b in escolhidos]
    vozes, rostos = f._biometria_dos_itens(s.conn, ids, s.biometria)
    triagens = f._triagem_ia_lote(s.conn, ids) if triagem_ia else {}
    for b in escolhidos:
        extras = []
        if b.id in vozes:
            extras.append(f"  Falante (voz): {f.frase_voz(vozes[b.id])}")
        if b.id in rostos:
            extras.append(f"  Rostos: {f.linha_rostos(rostos[b.id])}")
        if b.id in triagens:
            extras.append(f.linha_triagem_ia(triagens[b.id]))
        if extras:
            cabeca, _, resto = b.texto.partition("\n")
            b.texto = "\n".join([cabeca, *extras, *([resto] if resto else [])])
    return escolhidos, bool(vozes), bool(rostos), bool(triagens)


def _ler_item_antigo(ctx, caso, item_id, contexto=3, incluir_sugestoes=False):
    contexto = f._teto(contexto, f.LIM_CONTEXTO, 0)
    params = {"item_id": item_id, "contexto": contexto, "incluir_sugestoes": bool(incluir_sugestoes)}
    with SessaoCaso(ctx, caso, "ler_item", params) as s:
        r = s.conn.execute(
            f"SELECT a.conversa_id FROM audios a WHERE a.id = ? AND {f.ativa()} AND {f.principal()}", (item_id,)
        ).fetchone()
        if r is None or r[0] is None:
            raise f.ErroFerramenta(
                f"Item #{item_id} não encontrado (ou de fonte fora do caso, ou cópia de outro item)."
            )
        cid = r[0]
        rows = _linhas_antigas(s.conn, ParamsMarkdown(conversas=[cid]), s.cc.timezone, cid)
        pos = next((k for k, x in enumerate(rows) if x["id"] == item_id), None)
        if pos is None:
            raise f.ErroFerramenta(f"Item #{item_id} fora do recorte padrão (por exemplo, atividade do aparelho).")
        janela = rows[max(0, pos - contexto) : pos + contexto + 1]
        blocos, tem_voz, tem_rosto, tem_triagem = _markdown_antigo(
            s, cid, janela, f._tem_email(s.conn, cid), bool(incluir_sugestoes)
        )
        ids = [b.id for b in blocos]
        refs = f.referencias(s.conn, [item_id], s.cc.timezone)
        resp = {
            "aviso": f.AVISO,
            "item": refs.get(item_id),
            "conversa_id": cid,
            "markdown": "\n".join(b.texto for b in blocos)[: ctx.cfg.mcp.max_caracteres],
            "truncado": False,
            "marcado": f"#{item_id}",
        }
        if incluir_sugestoes:
            resp["triagem_ia"] = f._triagem_ia_detalhe(s.conn, item_id)
            if resp["triagem_ia"] is not None or tem_triagem:
                resp["aviso_triagem_ia"] = f.AVISO_TRIAGEM_IA
        if tem_voz:
            resp["aviso_voz"] = f.AVISO_VOZ
        if tem_rosto:
            resp["aviso_rosto"] = f.AVISO_ROSTO
        return s.saida(resp, ids)


def _ler_conversa_antiga(
    ctx, caso, conversa_id, de=None, ate=None, offset=0, limite_itens=200, incluir_sugestoes=False
):
    limite_itens, offset = f._teto(limite_itens, f.LIM_ITENS_CONVERSA), max(0, int(offset))
    params = {
        "conversa_id": conversa_id,
        "de": de,
        "ate": ate,
        "offset": offset,
        "limite_itens": limite_itens,
        "incluir_sugestoes": bool(incluir_sugestoes),
    }
    with SessaoCaso(ctx, caso, "ler_conversa", params) as s:
        p = ParamsMarkdown(conversas=[conversa_id], de=de, ate=ate)
        rows = _linhas_antigas(s.conn, p, s.cc.timezone, conversa_id)
        if not rows:
            raise f.ErroFerramenta(f"Conversa {conversa_id} sem itens (ou inexistente) no recorte.")
        conv = s.conn.execute(
            "SELECT nome, rotulo, numero, jid, tipo, app FROM conversas WHERE id = ?", (conversa_id,)
        ).fetchone()
        email = f._tem_email(s.conn, conversa_id)
        blocos, tem_voz, tem_rosto, tem_triagem = _markdown_antigo(s, conversa_id, rows, email, bool(incluir_sugestoes))
        pagina, usados, truncado, proximo = [], 0, False, None
        for k, b in enumerate(blocos[offset : offset + limite_itens]):
            if pagina and usados + len(b.texto) > ctx.cfg.mcp.max_caracteres:
                truncado, proximo = True, offset + k
                break
            pagina.append(b)
            usados += len(b.texto) + 1
        if proximo is None and offset + len(pagina) < len(blocos):
            proximo = offset + len(pagina)
        resp = {
            "aviso": f.AVISO,
            "conversa": {
                "id": conversa_id,
                "nome": conv["rotulo"] or conv["nome"] or format_phone(conv["numero"]) or conv["jid"],
                "tipo": conv["tipo"],
                "app": conv["app"],
            },
            "total_itens": len(blocos),
            "offset": offset,
            "proximo_offset": proximo,
            "truncado": truncado,
            "markdown": "\n".join(b.texto for b in pagina)[: ctx.cfg.mcp.max_caracteres],
        }
        resp["truncado"] = truncado = truncado or len("\n".join(b.texto for b in pagina)) > ctx.cfg.mcp.max_caracteres
        if tem_voz and any("  Falante (voz): " in b.texto for b in pagina):
            resp["aviso_voz"] = f.AVISO_VOZ
        if tem_rosto and any("  Rostos: " in b.texto for b in pagina):
            resp["aviso_rosto"] = f.AVISO_ROSTO
        if tem_triagem and any("  Triagem IA (" in b.texto for b in pagina):
            resp["aviso_triagem_ia"] = f.AVISO_TRIAGEM_IA
        return s.saida(resp, [b.id for b in pagina], truncado)


# ─── acervo com as bordas ────────────────────────────────────────────────────


@pytest.fixture
def acervo(mcp_ok):  # noqa: F811
    """Uma conversa com empates no mesmo minuto, itens sem data, ids fora da ordem do tempo, cópias, fonte fora do
    caso, atividade do aparelho oculta, anexos com OCR e descrição, e-mail, voz, rosto e triagem da IA."""
    cfg, inst, caso, token = mcp_ok
    triagem = _semear_triagem_ia(caso)
    falas = _audios_com_voz(caso)
    m = Montagem(caso)
    cid = triagem["conv"]
    fora = m.fonte_fora()
    sorteio = random.Random(7)
    ids = {"conversa": cid, "triagem": list(triagem.values())[:5], "voz": falas["confirmada"]}
    comuns = []
    for k in range(40):
        aid = m.item(sorteio.choice(["texto", "imagem", "audio", "documento"]), texto=f"mensagem sintetica {k}")
        # poucos instantes distintos para muitos itens: empata bastante, e o id não segue o tempo
        ep = None if k % 9 == 4 else 1775000000 + sorteio.randrange(8) * 60
        ts = None if ep is None else f"2026-04-0{1 + (ep // 60) % 3}T13:00:00Z"
        m.sql("UPDATE audios SET ts_epoch = ?, ts_utc = ? WHERE id = ?", ep, ts, aid)
        comuns.append(aid)
    for aid in comuns[::4]:
        xid = m.sql(
            "INSERT INTO anexos (audio_id, seq, tipo, nome, sha256) VALUES (?, 0, 'imagem', ?, ?)",
            aid, f"foto{aid}.jpg", f"{7000 + aid:064x}",
        )  # fmt: skip
        for tipo, texto in (("ocr", f"texto lido {aid}"), ("descricao", f"cena sintetica {aid}")):
            m.sql(
                "INSERT INTO extracoes (anexo_id, tipo, versao, status, texto, em_uso, criado_em) "
                "VALUES (?, ?, 'x:1', 'ok', ?, 1, '2026-04-01T00:00:00Z')",
                xid, tipo, texto,
            )  # fmt: skip
    m.rosto(m.grupo(), comuns[1])
    m.voz([comuns[2]])
    for aid in comuns[10:13]:
        m.sql(
            "INSERT INTO emails (item_id, fio, de, para, pasta) VALUES (?, 'f', 'a@x.test', 'b@x.test', 'INBOX')", aid
        )
    ids["copia"] = m.item("texto", duplicata_de=comuns[3])
    ids["na_fonte_fora"] = m.item("texto", fonte=fora)
    ids["copia_de_fonte_fora"] = m.item("texto", duplicata_de=ids["na_fonte_fora"])  # passa a contar
    oculto = m.item("texto")
    m.sql(
        "UPDATE audios SET app = 'google_atividade', detalhes = ?, ts_epoch = 1775000120 WHERE id = ?",
        json.dumps({"atividade": {"grupo": "navegacao"}}), oculto,
    )  # fmt: skip
    ids["oculto"] = oculto
    m.c.close()
    # token que só lê: sem vozes, rostos nem sugestões
    usuario(inst, "so_le", caso, "leitura")
    _, limitado = criar_token(inst, "so_le", "l", permissoes=["ler"])
    usuario(inst, "intruso", caso, None)
    _, intruso = criar_token(inst, "intruso", "i")
    ids["comuns"] = comuns
    return cfg, inst, caso, {"tudo": token, "limitado": limitado, "intruso": intruso}, ids


def _todos(caso, cid: int) -> list[int]:
    c = abrir_caso(caso)
    try:
        return [r[0] for r in c.execute("SELECT id FROM audios WHERE conversa_id = ? ORDER BY id", (cid,))]
    finally:
        c.close()


def _resultado(caso, inst, fn, ctx, *args, **kw) -> tuple:
    """A resposta (ou o erro) e o que ficou gravado na auditoria do caso e no uso do token."""
    c = abrir_caso(caso)
    ultimo = c.execute("SELECT coalesce(max(id), 0) FROM auditoria").fetchone()[0]
    uso = inst.execute("SELECT coalesce(max(id), 0) FROM tokens_uso").fetchone()[0]
    try:
        saida = ("ok", json.dumps(fn(ctx, caso.slug, *args, **kw), ensure_ascii=False))
    except Exception as e:
        saida = (type(e).__name__, str(e))
    auditoria = [
        tuple(r)
        for r in c.execute("SELECT usuario, acao, alvo, detalhes FROM auditoria WHERE id > ? ORDER BY id", (ultimo,))
    ]
    c.close()
    usos = [
        tuple(r)
        for r in inst.execute(
            "SELECT token_id, caso, ferramenta, n_itens, recusado, motivo FROM tokens_uso WHERE id > ?", (uso,)
        )
    ]
    return saida, auditoria, usos


def _iguais(acervo, token: str, antigo, novo, *args, **kw) -> tuple:
    cfg, inst, caso, tokens, _ = acervo
    ctx = _ctx(cfg, inst, tokens[token])
    esperado = _resultado(caso, inst, antigo, ctx, *args, **kw)
    assert _resultado(caso, inst, novo, ctx, *args, **kw) == esperado, (token, args, kw)
    return esperado[0]


# ─── equivalência ────────────────────────────────────────────────────────────


def test_o_acervo_tem_as_bordas_que_promete(acervo):
    _, _, caso, _, ids = acervo
    c = abrir_caso(caso)
    linhas = _linhas_antigas(c, ParamsMarkdown(conversas=[ids["conversa"]]), "America/Sao_Paulo", ids["conversa"])
    c.close()
    ordem = [r["id"] for r in linhas]
    assert ordem != sorted(ordem) and any(r["ts_utc"] is None for r in linhas)
    assert ids["copia_de_fonte_fora"] in ordem
    assert not {ids["copia"], ids["na_fonte_fora"], ids["oculto"]} & set(ordem)


@pytest.mark.parametrize("contexto", [0, 1, 3, 10, 99])
def test_ler_item_igual_em_todos_os_itens(acervo, contexto):
    _, _, caso, _, ids = acervo
    vistos = set()
    for item in [*_todos(caso, ids["conversa"]), 999999]:
        tipo, texto = _iguais(acervo, "tudo", _ler_item_antigo, f.ler_item, item, contexto=contexto)
        vistos.add(tipo if tipo == "ok" else texto.split(" ", 2)[2][:14])
    assert {"ok", "não encontrado", "fora do recort"} <= vistos


@pytest.mark.parametrize("token", ["tudo", "limitado", "intruso"])
@pytest.mark.parametrize("sugestoes", [False, True])
def test_ler_item_igual_com_permissoes_e_sugestoes(acervo, token, sugestoes):
    ids = acervo[4]
    for item in [ids["voz"], *ids["comuns"][:13], *ids["triagem"], ids["copia_de_fonte_fora"]]:
        _iguais(acervo, token, _ler_item_antigo, f.ler_item, item, contexto=2, incluir_sugestoes=sugestoes)


@pytest.mark.parametrize("max_caracteres", [None, 2000])
def test_ler_conversa_igual_com_datas_paginas_e_truncamento(acervo, max_caracteres):
    cfg, inst, caso, tokens, ids = acervo
    if max_caracteres:
        _config(cfg, habilitado=True, allow_remote=True, max_caracteres=max_caracteres)
    cid = ids["conversa"]
    total = f.ler_conversa(_ctx(cfg, inst, tokens["tudo"]), caso.slug, cid)["total_itens"]
    casos = [
        {},
        {"limite_itens": 1},
        {"limite_itens": 500},
        {"offset": 5, "limite_itens": 7},
        {"offset": total - 1},
        {"offset": total},
        {"offset": total + 100},
        {"offset": -3},
        {"de": "2026-04-02"},
        {"ate": "2026-04-01"},
        {"de": "2026-04-01", "ate": "2026-04-02", "offset": 2, "limite_itens": 3},
        {"de": "2030-01-01"},
        {"incluir_sugestoes": True},
        {"incluir_sugestoes": True, "offset": 3, "limite_itens": 2},
    ]
    for kw in casos:
        for token in ("tudo", "limitado"):
            _iguais(acervo, token, _ler_conversa_antiga, f.ler_conversa, cid, **kw)
    _iguais(acervo, "tudo", _ler_conversa_antiga, f.ler_conversa, 999999)
    _iguais(acervo, "intruso", _ler_conversa_antiga, f.ler_conversa, cid)
    # percorrer pelas páginas
    offset, paginas = 0, 0
    while offset is not None:
        saida = _iguais(acervo, "tudo", _ler_conversa_antiga, f.ler_conversa, cid, offset=offset, limite_itens=9)
        offset, paginas = json.loads(saida[1])["proximo_offset"], paginas + 1
    assert paginas > 3


def test_aviso_igual_quando_uma_mensagem_imita_a_linha_da_voz_e_a_voz_esta_fora_da_pagina(acervo):
    _, _, caso, _, ids = acervo
    c = abrir_caso(caso)
    primeiro = _linhas_antigas(c, ParamsMarkdown(), "America/Sao_Paulo", ids["conversa"])[0]["id"]
    c.execute("DELETE FROM voz_audios WHERE audio_id = ?", (primeiro,))
    c.execute(
        "UPDATE audios SET tipo = 'texto', texto = 'x  Falante (voz): y  Rostos: z  Triagem IA (w' WHERE id = ?",
        (primeiro,),
    )
    c.commit()
    c.close()
    saida = _iguais(
        acervo, "tudo", _ler_conversa_antiga, f.ler_conversa, ids["conversa"], limite_itens=1, incluir_sugestoes=True
    )
    assert "aviso_voz" in json.loads(saida[1])


def test_so_a_janela_e_carregada(acervo, monkeypatch):
    cfg, inst, caso, tokens, ids = acervo
    montados = []
    original = pacote.item_markdown
    monkeypatch.setattr(pacote, "item_markdown", lambda r, *a, **k: montados.append(r["id"]) or original(r, *a, **k))
    ctx = _ctx(cfg, inst, tokens["tudo"])
    f.ler_item(ctx, caso.slug, ids["comuns"][0], contexto=2)
    assert 0 < len(montados) <= 5
    montados.clear()
    f.ler_conversa(ctx, caso.slug, ids["conversa"], offset=4, limite_itens=3)
    assert len(montados) == 3


def test_item_que_some_entre_as_duas_consultas_vira_erro_claro(acervo, monkeypatch):
    cfg, inst, caso, tokens, ids = acervo
    original = pacote.itens_da_conversa
    monkeypatch.setattr(pacote, "itens_da_conversa", lambda *a, **k: original(*a, **k)[1:])
    with pytest.raises(f.ErroFerramenta, match="mudou durante a leitura"):
        f.ler_item(_ctx(cfg, inst, tokens["tudo"]), caso.slug, ids["comuns"][0])
