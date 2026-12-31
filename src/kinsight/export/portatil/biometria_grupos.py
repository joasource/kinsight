"""Caso portátil: os grupos de rosto e de voz do pacote, para as páginas Rostos e Vozes rodarem sobre o pacote.

Camada ``biometria_grupos`` (exige ``ia``): o que o servidor chama de "Rosto N" e "Voz N" — inclusive os grupos que o
analista **não** identificou e as sugestões — é saída da IA, não confirmada. Por isso vai com o aviso de pista que as
páginas já mostram, só na predefinição *Equipe* e nunca por padrão. Cada resposta é a que a rota devolveria, recortada
ao pacote: o grupo só existe se algum item dele está no pacote, as contagens são refeitas só sobre os itens do pacote e
nada do que o pacote não leva (outros itens, conversas de fora, fotos de perfil) fica em campo nenhum.

Nunca vão: o vetor de voz e o de rosto, o centro dos grupos, quem decidiu e quando, quem marcou, as buscas por foto, a
validação e a conferência de remetentes (são do caso inteiro), os rostos marcados (``menor``, ``não é rosto``,
``irrelevante``) e o quadro inteiro dos vídeos. O recorte de rosto segue a mídia, como em ``biometria.py``: só vai se
o pacote copiou o anexo de onde ele sai, e a cópia é conferida pelo SHA-256 que o exame gravou."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from kinsight import rostos as rs
from kinsight import vozes as vz
from kinsight.config import get_config
from kinsight.ingest import sha256_arquivo
from kinsight.rostos import grupos as gr

from .itens_pacote import tabela
from .vetores_pacote import gravar as gravar_vetores
from .vetores_pacote import levar_modelos

RECORTES_POR_GRUPO = 60  # rostos de cada grupo que o pacote lista (com recorte); o resto só conta
ANEXOS_POR_FATIA = 300  # rostos por anexo: um arquivo de dados por fatia de anexos
GRUPOS_POR_FATIA = 25  # detalhes de grupo por arquivo de dados
AUDIOS_POR_FATIA = 800  # falante de cada áudio por arquivo de dados

AVISO_CORTE = " O pacote lista só os {n} rostos de melhor qualidade de cada grupo; as contagens são de todo o pacote."

_BASES = ("rostos", "vozes")


def _fatiar(itens: dict[str, object], tamanho: int, prefixo: str) -> tuple[dict[str, dict], dict[str, str]]:
    """Agrupa respostas em arquivos de dados: (arquivo → {chave → resposta}, chave → arquivo). Ordem estável."""
    arquivos: dict[str, dict] = {}
    carga: dict[str, str] = {}
    chaves = sorted(itens)
    for n in range(0, len(chaves), tamanho):
        arq = f"dados/{prefixo}-{n // tamanho}.js"
        arquivos[arq] = {k: itens[k] for k in chaves[n : n + tamanho]}
        carga.update({k: arq for k in arquivos[arq]})
    return arquivos, carga


def _copiar_recorte(conn: sqlite3.Connection, pasta: Path, rosto_id: int, sha: str, ja: dict[int, str]) -> str | None:
    """Copia o recorte do rosto para ``rostos/`` e confere o SHA-256; ``None`` se não confere ou não existe."""
    if rosto_id in ja:
        return ja[rosto_id]
    origem = rs.caminho(conn, rosto_id)
    if origem is None or not sha:
        return None
    destino = pasta / "rostos" / f"{rosto_id}_{sha[:8]}{origem.suffix or '.jpg'}"
    if not destino.is_file():
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(origem.read_bytes())
    if sha256_arquivo(destino).lower() != sha.lower():
        destino.unlink()  # a cópia não confere com o que o exame gravou: não vai
        return None
    ja[rosto_id] = f"rostos/{destino.name}"
    return ja[rosto_id]


def _anexo_copiado(copias: dict[str, dict] | None, anexo_id: int) -> bool:
    return bool((copias or {}).get(f"anexo:{anexo_id}", {}).get("arquivo"))


def _sugestoes_rosto(sug: list[dict], itens: set[int], rostos_ok: set[int]) -> list[dict]:
    out = []
    for s in sug:
        d = dict(s)
        if d.get("rosto_id") not in rostos_ok:
            d["rosto_id"] = None  # o rosto que sustenta a sugestão ficou fora do pacote
        doc = d.get("documento")
        if doc and doc.get("audio_id") not in itens:
            d["documento"] = None  # o documento é de um item que o pacote não leva
        out.append(d)
    return out


def _rosto_publico(r: dict, itens: set[int], copias: dict | None) -> dict | None:
    """O rosto como o pacote o leva, ou ``None`` se ele não tem origem no pacote ou foi marcado pelo analista."""
    if r.get("marca"):
        return None
    origens = [
        o
        for o in r.get("origens") or []
        if o["tipo"] == "anexo" and o["audio_id"] in itens  # foto de perfil não vai (não é de conversa)
    ]
    if not origens:
        return None
    d = dict(r) | {"marcado_por": None, "marcado_em": None, "tem_quadro": False, "quadro_sha256": None}
    d["origens"] = origens
    d["_copiado"] = any(_anexo_copiado(copias, o["anexo_id"]) for o in origens)
    return d


def _rostos(
    conn: sqlite3.Connection, itens: set[int], pasta: Path, copias: dict | None, nomes: dict[int, str]
) -> tuple[dict[str, object], dict[str, object], dict, dict[int, str]]:
    """(dados do módulo, respostas lidas sob demanda, resumo, rosto → arquivo do recorte)."""
    ja: dict[int, str] = {}
    lista: list[dict] = []
    detalhes: dict[str, object] = {}
    for g in gr.listar(conn):
        v = gr.ver(conn, g["id"], limite=-1)  # sem corte: o recorte ao pacote vem depois
        mantidos = [x for x in (_rosto_publico(r, itens, copias) for r in v["rostos"]) if x]
        if not mantidos:
            continue
        mantidos.sort(key=lambda r: (r["qualidade"] != "boa", -(r.get("similaridade") or 0), r["id"]))
        # O recorte só vai com a mídia copiada e conferida; o que não tem recorte não é listado (a imagem quebrada
        # não diz nada), mas continua nas contagens do grupo.
        listados = []
        for r in mantidos:
            if len(listados) >= RECORTES_POR_GRUPO:
                break
            if r.pop("_copiado") and _copiar_recorte(conn, pasta, r["id"], r.get("recorte_sha256") or "", ja):
                listados.append(r)
        for r in mantidos:
            r.pop("_copiado", None)
        ok = {r["id"] for r in listados}
        capa = next((r["id"] for r in listados), None)
        n_arquivos = len({r["arquivo_id"] for r in mantidos})
        conversas: dict[int, int] = {}
        for r in mantidos:
            for c in {o["conversa_id"] for o in r["origens"] if o.get("conversa_id")}:
                conversas[c] = conversas.get(c, 0) + 1
        for r in listados:
            for o in r["origens"]:
                o["conversa"] = nomes.get(o["conversa_id"]) if o.get("conversa_id") else None
        base = {
            k: v[k]
            for k in (
                "id",
                "rotulo",
                "coesao",
                "entidade_id",
                "estado",
                "fundido_em",
                "criado_em",
                "atualizado_em",
                "entidade",
            )
        } | {
            "n_rostos": len(mantidos),
            "n_arquivos": n_arquivos,
            "n_conversas": len(conversas),
            "capa_id": capa,
            "decidido_por": None,
            "decidido_em": None,
            "sugestoes": _sugestoes_rosto(v["sugestoes"], itens, ok),
        }
        lista.append(base | {"alvo": bool(g["alvo"]), "amostras": [r["id"] for r in listados[:6]]})
        detalhes[str(g["id"])] = base | {
            "rostos": listados,
            "conversas": [
                {"conversa_id": c, "conversa": nomes.get(c), "rostos": n}
                for c, n in sorted(conversas.items(), key=lambda x: (-x[1], x[0]))
                if c in nomes
            ],
            "fundidos": [{**f, "decidido_por": None, "decidido_em": None} for f in v["fundidos"]],
            "parecidos": v["parecidos"],  # filtrado abaixo, quando se sabe quais grupos o pacote leva
            "aviso": v["aviso"] + (AVISO_CORTE.format(n=RECORTES_POR_GRUPO) if len(mantidos) > len(listados) else ""),
        }
    leva = {g["id"]: g for g in lista}
    for d in detalhes.values():
        d["parecidos"] = [
            p | {"n_rostos": leva[p["id"]]["n_rostos"], "n_arquivos": leva[p["id"]]["n_arquivos"], "separado": False}
            for p in d["parecidos"]
            if p["id"] in leva
        ]
    sit = {
        "grupos": len(lista),
        "confirmados": sum(1 for g in lista if g["estado"] == "confirmada"),
        "com_grupo": sum(g["n_rostos"] for g in lista),
        "sugestoes": sum(1 for g in lista for s in g["sugestoes"] if s["estado"] == "sugerida"),
    }
    por_anexo = _rostos_por_anexo(conn, itens, leva, copias, ja)
    dados = {
        "/rostos/grupos": sit | {"itens": lista, "aviso": rs.AVISO},
        "/rostos/situacao": _situacao(conn, itens, sit),
        "/rostos/buscas": {"itens": [], "aviso": rs.AVISO},
        "/portatil/rostos-arquivos": {str(k): v for k, v in sorted(ja.items())},
    }
    return dados, {f"/rostos/grupos/{k}": v for k, v in detalhes.items()} | por_anexo, sit, ja


def _rostos_por_anexo(
    conn: sqlite3.Connection, itens: set[int], leva: dict[int, dict], copias: dict | None, ja: dict[int, str]
) -> dict[str, object]:
    """``/rostos/anexo/{id}`` dos anexos do pacote que têm rosto (os sem rosto o adaptador responde vazio)."""
    por: dict[int, list[dict]] = {}
    ids_anexo = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT o.anexo_id FROM rosto_origens o JOIN anexos x ON x.id = o.anexo_id "
            "WHERE o.anexo_id IS NOT NULL ORDER BY o.anexo_id"
        )
        if r[0] is not None
    ]
    audio_do = {r[0]: r[1] for r in conn.execute("SELECT id, audio_id FROM anexos")}
    for aid in ids_anexo:
        if audio_do.get(aid) not in itens:
            continue
        rostos = []
        for r in rs.do_anexo(conn, aid):
            if r.get("marca"):
                continue
            g = leva.get(r.get("grupo_id"))
            r = r | {"marcado_por": None, "marcado_em": None, "tem_quadro": False, "quadro_sha256": None}
            if not g or not _anexo_copiado(copias, aid):
                r["recorte_sha256"] = None if not g else r["recorte_sha256"]
            if g is None:
                r |= {"grupo_id": None, "grupo": None, "grupo_estado": None, "pessoa": None}
            rostos.append(r)
        if rostos:
            por[aid] = rostos
    out: dict[str, object] = {}
    for aid, rostos in por.items():
        out[f"/rostos/anexo/{aid}"] = {"exame": rs.exame_do_anexo(conn, aid), "rostos": rostos, "aviso": rs.AVISO}
    return out


def _situacao(conn: sqlite3.Connection, itens: set[int], sit: dict) -> dict:
    """A situação do exame só sobre o pacote: tudo "examinado" (o pacote não tem pendência nem erro a mostrar)."""
    por_tipo = {"imagem": 0, "video": 0}
    qual = {"boa": 0, "media": 0, "ruim": 0}
    motores: set[str] = set()
    marcados = 0
    vistos: set[int] = set()
    for r in conn.execute(
        """SELECT DISTINCT r.id, r.arquivo_id, r.qualidade, r.marca, a.tipo, a.motor, x.audio_id
        FROM rostos r JOIN rosto_arquivos a ON a.id = r.arquivo_id
        JOIN rosto_origens o ON o.arquivo_id = a.id JOIN anexos x ON x.id = o.anexo_id"""
    ):
        if r["audio_id"] not in itens or r["id"] in vistos:
            continue
        vistos.add(r["id"])
        if r["marca"]:
            marcados += 1
            continue
        qual[r["qualidade"]] = qual.get(r["qualidade"], 0) + 1
        motores.add(r["motor"])
    arquivos: dict[str, set[int]] = {"imagem": set(), "video": set()}
    for r in conn.execute(
        "SELECT DISTINCT a.id, a.tipo, x.audio_id FROM rosto_arquivos a JOIN rosto_origens o ON o.arquivo_id = a.id "
        "JOIN anexos x ON x.id = o.anexo_id"
    ):
        if r["audio_id"] in itens and r["tipo"] in arquivos:
            arquivos[r["tipo"]].add(r["id"])
    por_tipo = {t: len(v) for t, v in arquivos.items()}
    total = sum(por_tipo.values())
    return {
        "por_origem": {
            "imagem": {"com_arquivo": por_tipo["imagem"], "examinados": por_tipo["imagem"], "pendentes": 0},
            "video": {"com_arquivo": por_tipo["video"], "examinados": por_tipo["video"], "pendentes": 0},
            "perfil": {"com_arquivo": 0, "examinados": 0, "pendentes": 0},
        },
        "com_arquivo": total,
        "examinados": total,
        "pendentes": 0,
        "conteudos": {"ok": total, "sem_rosto": 0, "ilegivel": 0, "erro": 0},
        "rostos": qual,
        "marcados": 0,  # os marcados não vão no pacote: nem a contagem
        "motores": sorted(motores),
        "erros": [],
        "agrupamento": sit,
        "aviso": rs.AVISO,
    }


# ─── Vozes ───────────────────────────────────────────────────────────────────────


def _sugestoes_voz(sug: list[dict], nomes: dict[int, str], parcial: bool) -> list[dict]:
    """As sugestões são calculadas sobre o caso inteiro (telefone, conversa, apoio e total): num pacote parcial elas
    falariam de conversas que ele não leva, então não vão."""
    if parcial:
        return []
    return [d | {"conversa": nomes.get(d["conversa_id"]) if d.get("conversa_id") else None} for d in sug]


def _vozes(
    conn: sqlite3.Connection,
    itens: set[int],
    nomes: dict[int, str],
    copias: dict | None,
    parcial: bool,
    triagem: bool,
) -> tuple[dict[str, object], dict[str, object], dict, dict[int, str]]:
    # A relevância ajustada pelo analista é da camada de triagem; sem ela vai só a da IA.
    so_ia = None if triagem else dict(conn.execute("SELECT audio_id, relevancia FROM llm_itens"))
    contas_pacote = {r["conta_id"] for r in conn.execute("SELECT id, conta_id FROM audios") if r["id"] in itens}
    em_voz = {
        r["audio_id"]: r["voz_id"]
        for r in conn.execute("SELECT audio_id, voz_id FROM voz_audios")
        if r["audio_id"] in itens
    }
    lista: list[dict] = []
    detalhes: dict[str, object] = {}
    for v in vz.listar(conn):
        d = vz.ver(conn, v["id"], limite=-1)  # sem corte: o recorte ao pacote vem depois
        audios = [a for a in d["audios"] if a["id"] in itens]
        if not audios:
            continue
        for a in audios:
            a["conversa"] = nomes.get(a["conversa_id"]) if a.get("conversa_id") else None
            if so_ia is not None:
                a["relevancia"] = so_ia.get(a["id"])
        por_conversa: dict[int, int] = {}
        for a in audios:
            if a.get("conversa_id"):
                por_conversa[a["conversa_id"]] = por_conversa.get(a["conversa_id"], 0) + 1
        base = {
            k: d[k]
            for k in (
                "id",
                "rotulo",
                "coesao",
                "entidade_id",
                "estado",
                "fundida_em",
                "criado_em",
                "atualizado_em",
                "entidade",
            )
        } | {
            "n_audios": len(audios),
            "n_conversas": len(por_conversa),
            "decidido_por": None,
            "decidido_em": None,
            "sugestoes": _sugestoes_voz(d["sugestoes"], nomes, parcial),
        }
        amostras = [a for a in v["amostras"] if a in itens]
        lista.append(
            base
            | {"alvo": bool(v["alvo"]), "contas": [c for c in v["contas"] if c in contas_pacote], "amostras": amostras}
        )
        detalhes[str(v["id"])] = base | {
            "audios": audios,
            "conversas": [
                {"conversa_id": c, "conversa": nomes.get(c), "audios": n}
                for c, n in sorted(por_conversa.items(), key=lambda x: (-x[1], x[0]))
            ],
            "aviso": d["aviso"],
            "remetentes": [],  # conferência de remetente é do caso inteiro: não vai
            "divergentes": 0,
            "parecidas": d["parecidas"],
            "fundidas": [{**f, "decidido_por": None, "decidido_em": None} for f in d["fundidas"]],
            "retirados": [],
        }
    leva = {v["id"]: v for v in lista}
    for d in detalhes.values():
        d["parecidas"] = [
            p | {"n_audios": leva[p["id"]]["n_audios"], "n_conversas": leva[p["id"]]["n_conversas"], "separada": False}
            for p in d["parecidas"]
            if p["id"] in leva
        ]
        d["audios"] = [a | {"confere_remetente": None} for a in d["audios"]]
    for v in lista:
        v["amostras"] = [a for a in v["amostras"] if a in {x for x in itens}]
    falantes = {f"/vozes/audio/{a}": {"falante": vz.falante(conn, a)} for a in sorted(em_voz) if em_voz[a] in leva}
    for f in falantes.values():
        if f["falante"] and f["falante"]["id"] not in leva:
            f["falante"] = None
    audios_arq = {
        str(a): (copias or {}).get(f"item:{a}", {}).get("arquivo")
        for a in sorted(em_voz)
        if (copias or {}).get(f"item:{a}", {}).get("arquivo")
    }
    sit = {
        "vetores": {},
        "audios": len(em_voz),
        "com_voz": len([a for a, v in em_voz.items() if v in leva]),
        "vozes": len(lista),
        "confirmadas": sum(1 for v in lista if v["estado"] == "confirmada"),
        "sugestoes": sum(1 for v in lista for s in v["sugestoes"] if s["estado"] == "sugerida"),
        "validacao": [],
        "remetentes": None,
        "fortes": 0,
        "aviso": vz.AVISO,
    }
    dados = {
        "/vozes": sit | {"itens": lista},
        "/vozes/fortes": {"itens": []},
        "/portatil/vozes-audios": audios_arq,
    }
    return dados, {f"/vozes/{k}": v for k, v in detalhes.items()} | falantes, sit, audios_arq


def gerar(
    conn: sqlite3.Connection,
    itens: list[int],
    pasta: Path,
    copias: dict[str, dict] | None,
    nomes: dict[int, str],
    quais: tuple[str, ...] = _BASES,
    *,
    parcial: bool = False,
    triagem: bool = True,
) -> tuple[dict[str, dict], dict[str, str], dict]:
    """(arquivo de dados → {chave → resposta}, chave → arquivo de dados lido sob demanda, resumo para o manifesto).
    O arquivo ``dados/biometria-grupos.js`` leva as respostas pequenas; o resto vem em fatias."""
    ids = set(itens)
    vazio: tuple = ({}, {}, {"grupos": 0, "com_grupo": 0, "vozes": 0}, {})
    with tabela(conn, itens):  # a tabela temporária garante que o escopo é o mesmo dos outros módulos
        d_r, sob_r, sit_r, arq_r = _rostos(conn, ids, pasta, copias, nomes) if "rostos" in quais else vazio
        d_v, sob_v, sit_v, _arq_v = (
            _vozes(conn, ids, nomes, copias, parcial, triagem)
            if "vozes" in quais
            else (*vazio[:2], {"vozes": 0, "com_voz": 0}, {})
        )
    vetores = {"rostos": 0, "linhas": 0}
    if "rostos" in quais and d_r:
        # A busca ao vivo (servir.py): vetores num arquivo ao lado do pacote, com o recorte de cada rosto que ele leva.
        vetores = gravar_vetores(conn, ids, pasta, copias, {g["id"] for g in d_r["/rostos/grupos"]["itens"]}, arq_r)
        if vetores["linhas"]:
            cfg = get_config()
            levar_modelos(pasta, cfg.resolve(cfg.rostos.dir_modelos))
        d_r["/portatil/rostos-arquivos"] = {str(k): v for k, v in sorted(arq_r.items())}
    fatias_r, carga_r = _fatiar(
        {k: v for k, v in sob_r.items() if k.startswith("/rostos/grupos/")}, GRUPOS_POR_FATIA, "rostos-grupos"
    )
    fatias_a, carga_a = _fatiar(
        {k: v for k, v in sob_r.items() if k.startswith("/rostos/anexo/")}, ANEXOS_POR_FATIA, "rostos-anexos"
    )
    fatias_v, carga_v = _fatiar(
        {k: v for k, v in sob_v.items() if "/audio/" not in k}, GRUPOS_POR_FATIA, "vozes-grupos"
    )
    fatias_f, carga_f = _fatiar({k: v for k, v in sob_v.items() if "/audio/" in k}, AUDIOS_POR_FATIA, "vozes-audios")
    arquivos = {**fatias_r, **fatias_a, **fatias_v, **fatias_f}
    carga = {**carga_r, **carga_a, **carga_v, **carga_f}
    arquivos["dados/biometria-grupos.js"] = d_r | d_v
    resumo = {
        "grupos_rosto": sit_r.get("grupos", 0),
        "rostos": sit_r.get("com_grupo", 0),
        "grupos_voz": sit_v.get("vozes", 0),
        "audios_com_voz": sit_v.get("com_voz", 0),
        "recortes": len(arq_r),
        "busca_ao_vivo": vetores["linhas"]
        > 0,  # só um sim ou não: o conteúdo do arquivo de vetores nunca vai ao manifesto
    }
    return arquivos, carga, resumo
