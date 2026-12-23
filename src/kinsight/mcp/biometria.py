"""Grupos de voz e de rosto no MCP (só leitura): consultas em lote, textos e as ferramentas ``listar_vozes`` e
``listar_rostos``.

Regras que valem para tudo o que sai daqui:

* grupo sem pessoa confirmada aparece, mas sem nome ("Voz N", "Rosto N"); o rótulo que o analista digitou é texto
  livre (pode ser um nome) e, como as sugestões, só sai com ``incluir_sugestoes``;
* o nome passa por uma função só (``_nome_visivel``);
* nada de vetor, centro, pontos, recorte, quadro ou caminho: as consultas nomeiam cada coluna;
* contagens ao vivo, só de fontes ativas e sem duplicatas (os totais gravados nos grupos contam tudo).

Não importa ``ferramentas`` (é ela que importa daqui)."""

from __future__ import annotations

import json
import sqlite3

from kinsight.entidades import rotulo_do_numero
from kinsight.export.markdown.formato import hora_local
from kinsight.ingest.paths import format_phone
from kinsight.mcp.formato import AVISO, AVISO_VOZ
from kinsight.mcp.nucleo import Contexto, ErroFerramenta, SessaoCaso, teto
from kinsight.midia.arquivos import mmss
from kinsight.nomes import nome_de
from kinsight.query import ativa, principal
from kinsight.rostos.documento import documentos_dos_rostos
from kinsight.vozes.remetentes import chave

AVISO_ROSTO = (
    "Rostos vêm do agrupamento automático por semelhança: é pista, não perícia de reconhecimento facial. Nome de "
    "pessoa só aparece quando o analista confirmou o grupo; 'Rosto N' é um grupo sem pessoa confirmada. Aparecer "
    "numa imagem não diz quem a enviou nem onde a pessoa estava."
)
AVISO_GRUPOS = (
    "O número do grupo pode mudar num novo agrupamento ou quando o analista junta grupos: nas conclusões, cite os "
    "itens (#N), não só 'Voz N' ou 'Rosto N'."
)
AVISO_SUGESTAO_BIOMETRICA = (
    "identidade_sugerida e rotulo_do_analista NÃO confirmam quem é: são hipótese para o analista conferir. Não use "
    "como fato nem trate o grupo como identificado."
)
ORIGEM_SUGESTAO = "sugestão automática NÃO confirmada pelo analista"

LIM_GRUPOS = 100
LIM_ROSTOS_POR_ITEM = 10
LIM_CONVERSAS_GRUPO = 50
LIM_SUGESTOES = 10

# Rosto marcado como "não é rosto" ou "irrelevante" sai do grupo, mas o analista pode pô-lo de volta sem tirar a
# marca: o corte é repetido em toda consulta.
_ROSTO_VALE = "(ro.marca IS NULL OR ro.marca = 'menor')"
_DE_VOZ = "FROM voz_audios va JOIN audios a ON a.id = va.audio_id"
_DE_ROSTO = (
    "FROM rosto_membros m JOIN rostos ro ON ro.id = m.rosto_id "
    "JOIN rosto_origens o ON o.arquivo_id = ro.arquivo_id JOIN anexos x ON x.id = o.anexo_id "
    "JOIN audios a ON a.id = x.audio_id"
)
_DE_PERFIL = (
    "FROM rosto_membros m JOIN rostos ro ON ro.id = m.rosto_id "
    "JOIN rosto_origens o ON o.arquivo_id = ro.arquivo_id JOIN fotos_perfil f ON f.id = o.foto_id"
)
# espécie -> (tabela dos grupos, coluna do destino da fusão, nome, artigo da mensagem)
_ESPECIES = {"voz": ("vozes", "fundida_em", "Voz", "a"), "rosto": ("rosto_grupos", "fundido_em", "Rosto", "o")}


def _visiveis() -> str:
    return f"{ativa()} AND {principal()}"


def _em_lotes(ids: list[int]):
    for k in range(0, len(ids), 500):
        lote = ids[k : k + 500]
        yield ",".join("?" * len(lote)), lote


def _nome_visivel(estado: str, entidade_estado: str | None, nome: str | None, tem_menor: bool) -> str | None:
    """O nome que o grupo pode mostrar: só confirmado pelo analista e com a pessoa ativa. Grupo com rosto marcado
    como menor de idade não leva nome nem quando confirmado."""
    if tem_menor:
        return None
    return nome if estado == "confirmada" and entidade_estado == "ativa" else None


def _grupos_com_menor(conn: sqlite3.Connection) -> set[int]:
    # vale o grupo inteiro, mesmo que o rosto marcado esteja numa fonte fora do caso
    return {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT m.grupo_id FROM rosto_membros m JOIN rostos ro ON ro.id = m.rosto_id "
            "WHERE ro.marca = 'menor'"
        )
    }


def resolver_grupo(conn: sqlite3.Connection, especie: str, n: int) -> tuple[int, list[int]]:
    """``(grupo que vale, caminho percorrido)``: grupo que o analista juntou em outro leva ao destino."""
    tabela, coluna, rotulo, artigo = _ESPECIES[especie]
    erro = f"{rotulo} {n} não encontrad{artigo}."
    atual, caminho = int(n), []
    while atual not in caminho:
        caminho.append(atual)
        r = conn.execute(f"SELECT estado, {coluna} AS destino FROM {tabela} WHERE id = ?", (atual,)).fetchone()
        if r is None:
            break
        if r["estado"] != "fundida":
            return atual, caminho
        atual = r["destino"]
    raise ErroFerramenta(erro)


def aviso_fusao(especie: str, pedido: int, usado: int) -> dict:
    _, _, rotulo, artigo = _ESPECIES[especie]
    return {
        "pedida" if artigo == "a" else "pedido": pedido,
        "usada" if artigo == "a" else "usado": usado,
        "aviso": f"o analista juntou {artigo} {rotulo} {pedido} n{artigo} {rotulo} {usado}",
    }


def ids_da_voz(conn: sqlite3.Connection, voz_id: int) -> list[int]:
    sql = f"SELECT a.id {_DE_VOZ} WHERE va.voz_id = ? AND {_visiveis()} ORDER BY a.id"
    return [r[0] for r in conn.execute(sql, (voz_id,))]


def ids_do_rosto(conn: sqlite3.Connection, grupo_id: int) -> list[int]:
    sql = f"SELECT DISTINCT a.id {_DE_ROSTO} WHERE m.grupo_id = ? AND {_ROSTO_VALE} AND {_visiveis()} ORDER BY a.id"
    return [r[0] for r in conn.execute(sql, (grupo_id,))]


# ─── por item ────────────────────────────────────────────────────────────────


def vozes_dos_itens(conn: sqlite3.Connection, ids: list[int]) -> dict[int, dict]:
    """A voz de cada item que tem uma. Consulta própria (e não ``vozes.falantes``): aqui o nome exige também a
    pessoa ativa."""
    out: dict[int, dict] = {}
    for marcas, lote in _em_lotes(ids):
        for r in conn.execute(
            "SELECT va.audio_id, va.voz_id, va.similaridade, va.fixo, va.confere_remetente, g.estado, "
            "e.estado AS entidade_estado, e.nome AS entidade_nome "
            "FROM voz_audios va JOIN vozes g ON g.id = va.voz_id LEFT JOIN entidades e ON e.id = g.entidade_id "
            f"WHERE va.audio_id IN ({marcas})",
            lote,
        ):
            out[r["audio_id"]] = {
                "voz_id": r["voz_id"],
                "pessoa": _nome_visivel(r["estado"], r["entidade_estado"], r["entidade_nome"], False),
                "similaridade": r["similaridade"],
                "fixo": bool(r["fixo"]),
                # só o 0: "confere" equivaleria a sugerir que a voz é a do número do remetente
                "diverge": r["confere_remetente"] == 0,
            }
    return out


def rostos_dos_itens(conn: sqlite3.Connection, ids: list[int]) -> dict[int, list[dict]]:
    """Os rostos agrupados de cada item, na ordem dos anexos. A mesma foto em dois anexos conta uma vez."""
    menores = _grupos_com_menor(conn) if ids else set()
    out: dict[int, list[dict]] = {}
    vistos: set[tuple[int, int]] = set()
    for marcas, lote in _em_lotes(ids):
        for r in conn.execute(
            "SELECT x.audio_id, x.id AS anexo_id, ro.id AS rosto_id, ro.tempo, ro.inicio, ro.fim, m.grupo_id, "
            "m.similaridade, m.fixo, g.estado, e.estado AS entidade_estado, e.nome AS entidade_nome "
            "FROM anexos x JOIN rosto_origens o ON o.anexo_id = x.id JOIN rostos ro ON ro.arquivo_id = o.arquivo_id "
            "JOIN rosto_membros m ON m.rosto_id = ro.id JOIN rosto_grupos g ON g.id = m.grupo_id "
            f"LEFT JOIN entidades e ON e.id = g.entidade_id WHERE x.audio_id IN ({marcas}) AND {_ROSTO_VALE} "
            "ORDER BY x.audio_id, x.seq, ro.seq, ro.id, x.id",
            lote,
        ):
            if (r["audio_id"], r["rosto_id"]) in vistos:
                continue
            vistos.add((r["audio_id"], r["rosto_id"]))
            menor = r["grupo_id"] in menores
            item: dict = {"rosto": r["grupo_id"]}
            if pessoa := _nome_visivel(r["estado"], r["entidade_estado"], r["entidade_nome"], menor):
                item["pessoa"] = pessoa
            item["semelhanca"] = None if r["similaridade"] is None else round(r["similaridade"], 2)
            if r["fixo"]:
                item["posto_pelo_analista"] = True
            item["anexo_id"] = r["anexo_id"]
            for campo, valor in (("instante", r["tempo"]), ("de", r["inicio"]), ("ate", r["fim"])):
                if valor is not None:
                    item[campo] = mmss(valor)
            if menor:
                item["menor"] = True
            out.setdefault(r["audio_id"], []).append(item)
    return out


def _semelhanca(valor: float | None, posto: bool) -> str | None:
    if valor is not None:
        return f"semelhança com o grupo {valor:.2f}".replace(".", ",")
    return "posto no grupo pelo analista" if posto else None


def frase_voz(v: dict) -> str:
    """O falante de um áudio em uma frase só (a mesma no markdown e no JSON, para a saída não variar).

    Mesmo confirmada, a frase lembra que é semelhança de voz: o nome vale para todos os áudios do grupo no caso."""
    if v["pessoa"]:
        inicio = f"{v['pessoa']} (voz confirmada pelo analista; voz #{v['voz_id']}"
        fim = "pista por semelhança de voz, não perícia de locutor"
    else:
        inicio = f"Voz {v['voz_id']} (voz #{v['voz_id']} sem pessoa confirmada"
        fim = "pista por semelhança de voz"
    partes = [inicio, _semelhanca(v["similaridade"], v["fixo"]), fim]
    frase = "; ".join(p for p in partes if p) + ")"
    if v["diverge"]:
        frase += "; ATENÇÃO: não é a voz mais comum do remetente declarado"
    return frase


def linha_rostos(lista: list[dict]) -> str:
    """Os rostos de um item numa frase (markdown e modo compacto)."""
    partes = []
    for r in lista[:LIM_ROSTOS_POR_ITEM]:
        nome = r.get("pessoa") or f"Rosto {r['rosto']}"
        if r.get("pessoa"):
            dentro = [f"Rosto {r['rosto']}, confirmado pelo analista"]
        else:
            dentro = ["marcado pelo analista como menor de idade" if r.get("menor") else "sem pessoa confirmada"]
        if r["semelhanca"] is not None:
            dentro.append(f"semelhança {r['semelhanca']:.2f}".replace(".", ","))
        elif r.get("posto_pelo_analista"):
            dentro.append("posto no grupo pelo analista")
        if "instante" in r:
            intervalo = f", de {r['de']} a {r['ate']}" if "de" in r and "ate" in r else ""
            dentro.append(f"vídeo em {r['instante']}{intervalo}")
        partes.append(f"{nome} ({'; '.join(dentro)})")
    if len(lista) > LIM_ROSTOS_POR_ITEM:
        partes.append(f"e mais {len(lista) - LIM_ROSTOS_POR_ITEM}")
    return "; ".join(partes)


# ─── sugestões (só com incluir_sugestoes) ────────────────────────────────────


def _sugestao(r: sqlite3.Row, nome: str | None) -> dict:
    """Só os campos desta lista saem. Pessoa descartada ou mesclada não dá nome, nem pela justificativa."""
    apagada = r["entidade_estado"] in ("descartada", "mesclada")
    out = {"origem": ORIGEM_SUGESTAO, "tipo": r["tipo"]}
    if nome and not apagada:
        out["nome"] = nome
    if r["telefone"]:
        out["telefone"] = format_phone(r["telefone"])
    out |= {"apoio": r["apoio"], "total": r["total"]}
    if not apagada:
        out["justificativa"] = r["justificativa"]
    return out


def _sugestoes_voz(conn: sqlite3.Connection, voz_id: int) -> list[dict]:
    linhas = conn.execute(
        "SELECT s.tipo, s.telefone, s.apoio, s.total, s.justificativa, s.conta_id, s.conversa_id, "
        "e.nome AS entidade_nome, e.estado AS entidade_estado "
        "FROM voz_sugestoes s LEFT JOIN entidades e ON e.id = s.entidade_id "
        "WHERE s.voz_id = ? AND s.estado = 'sugerida' ORDER BY s.tipo, s.apoio DESC, s.id",
        (voz_id,),
    ).fetchall()
    if not linhas:
        return []
    # a base de cada sugestão tem de existir nas fontes ativas
    conversas, contas, remetentes = set(), set(), set()
    for a in conn.execute(
        f"SELECT a.conversa_id, a.conta_id, a.remetente, a.de_titular, ct.numero AS conta_numero {_DE_VOZ} "
        f"LEFT JOIN contas ct ON ct.id = a.conta_id WHERE va.voz_id = ? AND {_visiveis()}",
        (voz_id,),
    ):
        conversas.add(a["conversa_id"])
        contas.add(a["conta_id"])
        remetentes.add(chave(a["remetente"], a["de_titular"], a["conta_numero"]))
    out = []
    for r in linhas:
        if r["conversa_id"] is not None:
            tem_base = r["conversa_id"] in conversas
        elif r["conta_id"] is not None:
            tem_base = r["conta_id"] in contas
        else:
            tem_base = r["telefone"] in remetentes
        if not tem_base:
            continue
        nome = r["entidade_nome"] or rotulo_do_numero(conn, r["telefone"])
        if not nome and r["tipo"] == "remetente" and not r["conta_id"]:
            nome = (nome_de(conn, r["telefone"]) or {}).get("nome")
        out.append(_sugestao(r, nome))
        if len(out) == LIM_SUGESTOES:
            break
    return out


def _rosto_tem_base(conn: sqlite3.Connection, rosto_id: int | None) -> bool:
    if rosto_id is None:
        return False
    origem = f"FROM rostos ro JOIN rosto_origens o ON o.arquivo_id = ro.arquivo_id WHERE ro.id = ? AND {_ROSTO_VALE}"
    return bool(
        conn.execute(
            f"SELECT 1 {origem} AND (EXISTS (SELECT 1 FROM anexos x JOIN audios a ON a.id = x.audio_id "
            f"WHERE x.id = o.anexo_id AND {_visiveis()}) OR EXISTS (SELECT 1 FROM fotos_perfil f "
            f"WHERE f.id = o.foto_id AND {ativa('f.fonte_id')})) LIMIT 1",
            (rosto_id,),
        ).fetchone()
    )


def _sugestoes_rosto(conn: sqlite3.Connection, grupo_id: int) -> list[dict]:
    out = []
    for r in conn.execute(
        "SELECT s.tipo, s.telefone, s.nome, s.rosto_id, s.apoio, s.total, s.justificativa, "
        "e.nome AS entidade_nome, e.estado AS entidade_estado "
        "FROM rosto_sugestoes s LEFT JOIN entidades e ON e.id = s.entidade_id "
        "WHERE s.grupo_id = ? AND s.estado = 'sugerida' ORDER BY s.tipo, s.apoio DESC, s.id",
        (grupo_id,),
    ).fetchall():
        if not _rosto_tem_base(conn, r["rosto_id"]):
            continue
        nome = r["nome"]
        if not nome and r["tipo"] == "documento":
            doc = documentos_dos_rostos(conn, [r["rosto_id"]]).get(r["rosto_id"])
            if (
                doc
                and conn.execute(
                    f"SELECT 1 FROM audios a WHERE a.id = ? AND {_visiveis()}", (doc["audio_id"],)
                ).fetchone()
            ):
                nome = doc["nome_lido"]
        out.append(_sugestao(r, nome or r["entidade_nome"] or rotulo_do_numero(conn, r["telefone"])))
        if len(out) == LIM_SUGESTOES:
            break
    return out


# ─── listagens ───────────────────────────────────────────────────────────────


def _totais_voz(conn: sqlite3.Connection, conversa_id: int | None) -> dict[int, dict]:
    return {
        r["grupo"]: dict(r)
        for r in conn.execute(
            "SELECT va.voz_id AS grupo, count(*) AS itens, count(DISTINCT a.conversa_id) AS conversas, "
            "min(a.ts_utc) AS primeiro, max(a.ts_utc) AS ultimo, avg(va.similaridade) AS media, "
            "sum(coalesce(va.confere_remetente = 0, 0)) AS divergem, max(a.conversa_id = ?) AS na_conversa "
            f"{_DE_VOZ} WHERE {_visiveis()} GROUP BY va.voz_id",
            (conversa_id,),
        )
    }


def _totais_rosto(conn: sqlite3.Connection, conversa_id: int | None) -> dict[int, dict]:
    vazio = {"itens": 0, "conversas": 0, "primeiro": None, "ultimo": None, "na_conversa": None}
    out: dict[int, dict] = {}
    for r in conn.execute(
        "SELECT m.grupo_id AS grupo, count(DISTINCT a.id) AS itens, count(DISTINCT a.conversa_id) AS conversas, "
        "min(a.ts_utc) AS primeiro, max(a.ts_utc) AS ultimo, max(a.conversa_id = ?) AS na_conversa "
        f"{_DE_ROSTO} WHERE {_ROSTO_VALE} AND {_visiveis()} GROUP BY m.grupo_id",
        (conversa_id,),
    ):
        out[r["grupo"]] = dict(r)
    # rostos visíveis (em item ou em foto de perfil), um por linha: a média não pesa a foto reenviada
    rostos: dict[int, dict[int, tuple]] = {}
    fotos: dict[int, dict[int, str | None]] = {}
    campos = "m.grupo_id, ro.id AS rosto_id, ro.arquivo_id, ra.tipo, m.similaridade"
    exame = "JOIN rosto_arquivos ra ON ra.id = ro.arquivo_id"
    for r in conn.execute(
        f"SELECT DISTINCT {campos} {_DE_ROSTO} {exame} WHERE {_ROSTO_VALE} AND {_visiveis()} ORDER BY m.grupo_id, ro.id"
    ):
        rostos.setdefault(r["grupo_id"], {})[r["rosto_id"]] = (r["arquivo_id"], r["tipo"], r["similaridade"])
    for r in conn.execute(
        f"SELECT DISTINCT {campos}, f.id AS foto_id, f.sha256 {_DE_PERFIL} {exame} WHERE {_ROSTO_VALE} "
        f"AND f.arquivo_local IS NOT NULL AND {ativa('f.fonte_id')} ORDER BY m.grupo_id, f.id"
    ):
        rostos.setdefault(r["grupo_id"], {}).setdefault(r["rosto_id"], (None, None, r["similaridade"]))
        fotos.setdefault(r["grupo_id"], {})[r["foto_id"]] = r["sha256"]
    for gid, por_rosto in rostos.items():
        t = out.setdefault(gid, {"grupo": gid} | vazio)
        sims = [s for _, _, s in por_rosto.values() if s is not None]
        t["media"] = sum(sims) / len(sims) if sims else None
        t["n_rostos"] = len(por_rosto)
        for tipo, campo in (("imagem", "fotos"), ("video", "videos")):
            t[campo] = len({a for a, tp, _ in por_rosto.values() if tp == tipo})
        t["perfis"] = fotos.get(gid, {})
    return out


def _por_conversa(conn: sqlite3.Connection, especie: str, grupo_id: int, tz: str) -> tuple[list[dict], int]:
    if especie == "voz":
        de, onde = _DE_VOZ, "va.voz_id = ?"
    else:
        de, onde = _DE_ROSTO, f"m.grupo_id = ? AND {_ROSTO_VALE}"
    linhas = conn.execute(
        "SELECT a.conversa_id, coalesce(c.nome, nfc.nome_fonte) AS conversa, count(DISTINCT a.id) AS n, "
        f"min(a.ts_utc) AS primeiro, max(a.ts_utc) AS ultimo {de} "
        "LEFT JOIN conversas c ON c.id = a.conversa_id LEFT JOIN nomes_fonte nfc ON nfc.chave = c.numero "
        f"WHERE {onde} AND {_visiveis()} GROUP BY a.conversa_id ORDER BY n DESC, a.conversa_id",
        (grupo_id,),
    ).fetchall()
    return [
        {
            "conversa_id": r["conversa_id"],
            "conversa": r["conversa"],
            "itens": r["n"],
            "primeiro": hora_local(r["primeiro"], tz),
            "ultimo": hora_local(r["ultimo"], tz),
        }
        for r in linhas[:LIM_CONVERSAS_GRUPO]
    ], len(linhas)


def _entrada(s: SessaoCaso, especie: str, g: dict, detalhar: bool, incluir_sugestoes: bool) -> dict:
    voz = especie == "voz"
    rotulo = f"{_ESPECIES[especie][2]} {g['id']}"
    t, tz = g["totais"], s.cc.timezone
    out: dict = {especie: g["id"], "rotulo": rotulo}
    if g["confirmado"]:
        out["situacao"] = f"confirmad{'a' if voz else 'o'} pelo analista"
        if g["pessoa"]:
            out |= {"pessoa": g["pessoa"], "entidade_id": g["entidade_id"]}
        else:
            out["nome_omitido"] = "há rosto marcado como menor"
    else:
        out["situacao"] = "sem pessoa confirmada"
    if g["menor"]:
        out["tem_menor"] = True
    out |= {
        "itens": t["itens"],
        "conversas": t["conversas"],
        "primeiro": hora_local(t["primeiro"], tz) if t["primeiro"] else None,
        "ultimo": hora_local(t["ultimo"], tz) if t["ultimo"] else None,
        "semelhanca_media": None if t["media"] is None else round(t["media"], 2),
    }
    if voz:
        out["divergem_do_remetente"] = t["divergem"]
    else:
        out |= {"fotos": t["fotos"], "videos": t["videos"], "n_rostos": t["n_rostos"]}
        out["n_fotos_perfil"] = len(t["perfis"])
    if t["itens"]:
        out["uso"] = f"buscar_itens({especie}={g['id']})"
    if detalhar:
        out["por_conversa"], out["total_conversas"] = _por_conversa(s.conn, especie, g["id"], tz)
        # a foto de perfil leva ao número (e ao nome): em grupo com menor não se aponta qual é
        if not voz and not g["menor"]:
            out["fotos_perfil"] = [{"foto_id": i, "sha256": h} for i, h in sorted(t["perfis"].items())]
    if incluir_sugestoes and not g["menor"]:
        if g["rotulo"] != rotulo:
            out["rotulo_do_analista"] = f"{g['rotulo']} (rótulo dado pelo analista; não confirma identidade)"
        sugestoes = (_sugestoes_voz if voz else _sugestoes_rosto)(s.conn, g["id"])
        if sugestoes:
            out["identidade_sugerida"] = sugestoes
    return out


def _listar(
    ctx: Contexto,
    caso: str,
    especie: str,
    ferramenta: str,
    numero: int | None,
    conversa_id: int | None,
    entidade_id: int | None,
    confirmados: bool | None,
    incluir_sugestoes: bool,
    limite: int,
    offset: int,
    params: dict,
) -> dict:
    limite, offset = teto(limite, LIM_GRUPOS), max(0, int(offset))
    params |= {"limite": limite, "offset": offset}
    tabela = _ESPECIES[especie][0]
    chave_lista = "vozes" if especie == "voz" else "rostos"
    with SessaoCaso(ctx, caso, ferramenta, params) as s:
        usado = None if numero is None else resolver_grupo(s.conn, especie, numero)[0]
        totais = (_totais_voz if especie == "voz" else _totais_rosto)(s.conn, conversa_id)
        menores = _grupos_com_menor(s.conn) if especie == "rosto" else set()
        grupos = []
        for r in s.conn.execute(
            "SELECT g.id, g.rotulo, g.estado, g.entidade_id, e.estado AS entidade_estado, e.nome AS entidade_nome "
            f"FROM {tabela} g LEFT JOIN entidades e ON e.id = g.entidade_id WHERE g.estado != 'fundida' ORDER BY g.id"
        ):
            t = totais.get(r["id"])
            if t is None or (usado is not None and r["id"] != usado):
                continue
            if conversa_id is not None and not t["na_conversa"]:
                continue
            menor = r["id"] in menores
            nome = (r["estado"], r["entidade_estado"], r["entidade_nome"])
            g = {
                "id": r["id"],
                "rotulo": r["rotulo"],
                "entidade_id": r["entidade_id"],
                "menor": menor,
                "confirmado": _nome_visivel(*nome, False) is not None,
                "pessoa": _nome_visivel(*nome, menor),
                "totais": t,
            }
            # o filtro por pessoa só casa com o nome que pode sair: senão a lista vazia ou não revelaria quem é
            if entidade_id is not None and not (g["pessoa"] and g["entidade_id"] == entidade_id):
                continue
            if confirmados is not None and g["confirmado"] != bool(confirmados):
                continue
            grupos.append(g)
        grupos.sort(key=lambda g: (not g["confirmado"], -g["totais"]["itens"], g["id"]))

        pagina, usados = [], 0
        for g in grupos[offset : offset + limite]:
            entrada = _entrada(s, especie, g, usado is not None, bool(incluir_sugestoes))
            usados += len(json.dumps(entrada, ensure_ascii=False, indent=1))
            if pagina and usados > ctx.cfg.mcp.max_caracteres:
                break
            pagina.append(entrada)
        fim = offset + len(pagina)
        resp: dict = {"aviso": AVISO}
        resp["aviso_voz" if especie == "voz" else "aviso_rosto"] = AVISO_VOZ if especie == "voz" else AVISO_ROSTO
        resp |= {
            "aviso_grupos": AVISO_GRUPOS,
            "total": len(grupos),
            "offset": offset,
            "proximo_offset": fim if fim < len(grupos) else None,
            "truncado": fim < len(grupos),
            chave_lista: pagina,
        }
        if any("identidade_sugerida" in e or "rotulo_do_analista" in e for e in pagina):
            resp["aviso_sugestao"] = AVISO_SUGESTAO_BIOMETRICA
        if usado is not None and usado != numero:
            resp["grupo"] = aviso_fusao(especie, numero, usado)
        if not s.conn.execute(f"SELECT 1 FROM {tabela} LIMIT 1").fetchone():
            # lista vazia não quer dizer que não há ninguém: a etapa pode não ter rodado
            resp["status"] = f"{chave_lista} ainda não agrupad{'as' if especie == 'voz' else 'os'} neste caso"
        # a resposta não devolve itens: na auditoria ficam os números dos grupos que saíram
        s.params["grupos"] = [e[especie] for e in pagina]
        return s.saida(resp, [], resp["truncado"])


def listar_vozes(
    ctx: Contexto,
    caso: str,
    voz: int | None = None,
    conversa_id: int | None = None,
    entidade_id: int | None = None,
    confirmadas: bool | None = None,
    incluir_sugestoes: bool = False,
    limite: int = 30,
    offset: int = 0,
) -> dict:
    params = {
        "voz": voz, "conversa_id": conversa_id, "entidade_id": entidade_id, "confirmadas": confirmadas,
        "incluir_sugestoes": bool(incluir_sugestoes),
    }  # fmt: skip
    return _listar(
        ctx, caso, "voz", "listar_vozes", voz, conversa_id, entidade_id, confirmadas, incluir_sugestoes, limite,
        offset, params,
    )  # fmt: skip


def listar_rostos(
    ctx: Contexto,
    caso: str,
    rosto: int | None = None,
    conversa_id: int | None = None,
    entidade_id: int | None = None,
    confirmados: bool | None = None,
    incluir_sugestoes: bool = False,
    limite: int = 30,
    offset: int = 0,
) -> dict:
    params = {
        "rosto": rosto, "conversa_id": conversa_id, "entidade_id": entidade_id, "confirmados": confirmados,
        "incluir_sugestoes": bool(incluir_sugestoes),
    }  # fmt: skip
    return _listar(
        ctx, caso, "rosto", "listar_rostos", rosto, conversa_id, entidade_id, confirmados, incluir_sugestoes, limite,
        offset, params,
    )  # fmt: skip
