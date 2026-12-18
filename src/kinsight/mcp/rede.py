"""Rede de vínculos vista pelo MCP: com quem uma pessoa se liga (``rede_vinculos``) e por onde duas pessoas se ligam
(``rede_caminho``).

A rede é montada **uma vez por chamada** (``montar_rede``) e lida direto, sem a cópia profunda de ``rd.rede()``. O
``juntar`` é o mesmo que a tela da rede usa por padrão (``aparelhos_separaveis``): só assim o titular sai como
``a:<fonte>``, que é o id gravado nas relações e papéis que o analista decidiu.

O que sai respeita o princípio do projeto: **o que se observa no material** (quem escreveu a quem, em que grupo,
quem respondeu) sai por padrão; o que a IA inferiu (camadas ``citacao`` e ``fato``, relação e papel gerados) só sai
confirmado pelo analista, ou com ``incluir_sugestoes=true`` e sempre rotulado. O campo ``sugestao`` dos nós (nome de
pessoa só sugerida) nunca sai.
"""

from __future__ import annotations

import json
import sqlite3

from kinsight import rede as rd
from kinsight.mcp.formato import AVISO, ORIGEM, TRECHO_COMPACTO, trecho
from kinsight.mcp.nucleo import Contexto, ErroFerramenta, SessaoCaso, teto
from kinsight.rede.ia.comum import NATUREZAS, PAPEIS, SECOES_RELACAO, montar_rede

LIM_VIZINHOS = 100
LIM_PROVAS = 10
LIM_RELACOES = 10
LIM_CAMINHOS = 6
LIM_PROVAS_CAMINHO = 5
# O observado de pessoa para pessoa: o do caminho (direta, grupo, resposta, menção, repasse) mais membro de grupo e
# agenda. Mesmo arquivo em duas conversas (conteudo/circulacao), identificador citado e Pix só com pedido.
CAMADAS_PADRAO = (*rd.CAMADAS_CAMINHO, "membro", "agenda")

AVISO_REDE = (
    "A rede mostra comunicação observada no material (quem escreveu a quem, em que grupo, quem respondeu, "
    "repasses): não prova que as pessoas se conhecem pessoalmente nem a natureza da relação. 'n' é a quantidade de "
    "itens que sustentam a ligação; cada prova traz o número do item (#N). Relação e papel só saem quando o "
    "analista confirmou o texto da IA; com incluir_sugestoes=true vêm também as sugestões, rotuladas."
)


def _montar(conn: sqlite3.Connection, tz: str, *nos: str | None):
    """A rede do caso todo, com as contas juntadas como a tela faz. ``nos``: ``a:<fonte>`` pedidos à mão."""
    return montar_rede(conn, tz, *(n for n in nos if n), juntar=rd.aparelhos_separaveis(conn))


def _achar_no(r, entidade_id: int | None, telefone: str | None, no: str | None, incluir_sugestoes: bool) -> str:
    """O nó da pessoa por exatamente um de: ``entidade_id`` (pessoa confirmada), ``telefone`` ou ``no``."""
    dados = [x for x in (entidade_id, telefone, no) if x not in (None, "")]
    if len(dados) != 1:
        raise ErroFerramenta("Informe exatamente um entre entidade_id, telefone e no.")
    if entidade_id is not None:
        achado = r.ident.ver(f"e:{int(entidade_id)}")
    elif telefone:
        achado = r.ident.no(telefone)
    else:
        achado = (no or "").strip()
    if not achado or achado not in r.nos or (achado.startswith("n:") and not incluir_sugestoes):
        raise ErroFerramenta(
            "Esse nó não está na rede (pessoa sem nenhuma ligação observada, ou entidade sem telefone confirmado). "
            "Use listar_pessoas ou buscar_itens para achar o telefone, ou o 'no' de uma resposta anterior."
        )
    return achado


def _camadas(camadas: list[str] | None, incluir_sugestoes: bool, padrao: tuple[str, ...]) -> list[str]:
    if camadas is None:
        return [*padrao, *sorted(rd.CAMADAS_IA)] if incluir_sugestoes else list(padrao)
    desconhecidas = [c for c in camadas if c not in rd.CAMADAS]
    if desconhecidas:
        raise ErroFerramenta(f"Camada desconhecida: {', '.join(desconhecidas)}. Camadas: {', '.join(rd.CAMADAS)}.")
    da_ia = [c for c in camadas if c in rd.CAMADAS_IA]
    if da_ia and not incluir_sugestoes:
        raise ErroFerramenta(f"A camada {', '.join(da_ia)} vem da IA: peça incluir_sugestoes=true para recebê-la.")
    return list(dict.fromkeys(camadas))


def _origem(camada: str) -> str:
    return ORIGEM["ia" if camada in rd.CAMADAS_IA else "observado"]


def _prova(x: dict) -> dict:
    return {
        "id": x["id"],
        "quando": x["ts_local"],
        "conversa": x["conversa"],
        "tipo": x["tipo"],
        "de_nome": x["de_nome"],
        "trecho": trecho(x["texto"], TRECHO_COMPACTO),
    }


def _no_publico(r, no: str) -> dict:
    """O nó como o Claude o vê. Sem ``sugestao``: o nome de pessoa só sugerida não sai."""
    d = r.nos.get(no, {})
    return {
        "no": no,
        "rotulo": d.get("label", no),
        "tipo": d.get("tipo"),
        **({"entidade_id": d["entidade_id"]} if d.get("entidade_id") is not None else {}),
        **({"titular": True} if d.get("titular") else {}),
        **({"alvo": True} if d.get("alvo") else {}),
    }


def _ligacao(conn: sqlite3.Connection, r, e, n: str, provas: int, ids: list[int]) -> dict:
    """Uma camada da ligação entre ``n`` e o outro nó, com o sentido a partir de ``n`` e as primeiras provas.
    ``conn`` é a da chamada: a rede vem do cache e guarda a conexão de quem a montou, que pode já estar fechada."""
    enviou, recebeu = (e.ab, e.ba) if e.a == n else (e.ba, e.ab)
    out: dict = {"camada": e.camada, "origem": _origem(e.camada), "n": e.n}
    if enviou or recebeu:
        out["enviadas_por_ele"], out["recebidas"] = enviou, recebeu
    if e.lig:
        out["ligacoes"] = {"total": e.lig, "atendidas": e.lig_atendidas, "segundos": e.lig_seg}
    out |= {"conversas": len(e.conversas), "primeiro": e.primeiro, "ultimo": e.ultimo}
    if e.admin:
        out["admin"] = True
    if provas and e.itens:
        out["provas"] = [_prova(x) for x in rd._itens(conn, r, e, provas, 0)]
        ids += [p["id"] for p in out["provas"]]
    return out


def _secoes(conteudo: dict) -> dict:
    """As seções de texto da relação (síntese, natureza, marcos, assuntos, pontos de atenção) com os itens citados."""
    out = {}
    for s in SECOES_RELACAO:
        lista = []
        for e in conteudo.get(s) or []:
            x = {"texto": e.get("texto"), "itens": e.get("itens") or []}
            if s == "natureza":
                x["tipo"] = NATUREZAS.get(e.get("tipo"), e.get("tipo"))
            if s == "marcos" and e.get("data"):
                x["data"] = e["data"]
            if e.get("sem_fonte"):
                x["sem_fonte"] = True
            lista.append(x)
        if lista:
            out[s] = lista
    return out


def _relacoes(r, conn: sqlite3.Connection, n: str, estados: tuple[str, ...], incluir_sugestoes: bool, ids: list[int]):
    marcas = ",".join("?" * len(estados))
    linhas = conn.execute(
        f"SELECT a, b, conteudo, estado, nota FROM rede_relacoes WHERE (a = ? OR b = ?) AND estado IN ({marcas}) "
        "ORDER BY (estado = 'confirmado') DESC, id",
        (n, n, *estados),
    ).fetchall()
    out = []
    for x in linhas:
        outro = x["b"] if x["a"] == n else x["a"]
        if outro.startswith("n:") and not incluir_sugestoes:
            continue
        c = json.loads(x["conteudo"])
        secoes = _secoes(c)
        ids += [i for lista in secoes.values() for e in lista for i in e["itens"]]
        out.append(
            {
                "com": _no_publico(r, outro),
                "origem": ORIGEM["ia_revisada" if x["estado"] == "confirmado" else "ia"],
                "periodo": c.get("periodo"),
                **({"nota_do_analista": x["nota"]} if x["nota"] else {}),
                **secoes,
            }
        )
    return len(out), out[:LIM_RELACOES]


def _papel(conn: sqlite3.Connection, n: str, estados: tuple[str, ...], ids: list[int]) -> dict | None:
    x = conn.execute(
        f"SELECT conteudo, estado, nota FROM rede_papeis WHERE no = ? AND estado IN ({','.join('?' * len(estados))})",
        (n, *estados),
    ).fetchone()
    if x is None:
        return None
    c = json.loads(x["conteudo"])
    evid = c.get("evidencias") or {}
    candidatos = []
    for cand in c.get("candidatos") or []:
        itens = list(
            dict.fromkeys(i for k in cand.get("evidencias") or [] for i in evid.get(str(k), {}).get("itens", []))
        )
        ids += itens
        candidatos.append(
            {
                "papel": PAPEIS.get(cand.get("papel"), cand.get("papel")),
                "detalhe": cand.get("detalhe") or None,
                "confianca": cand.get("confianca"),
                "justificativa": cand.get("justificativa"),
                "itens": itens,
                **({"contradiz": cand["contradiz"]} if cand.get("contradiz") else {}),
                **({"sem_fonte": True} if cand.get("sem_fonte") else {}),
            }
        )
    return {
        "origem": ORIGEM["ia_revisada" if x["estado"] == "confirmado" else "ia"],
        **({"nota_do_analista": x["nota"]} if x["nota"] else {}),
        "candidatos": candidatos,
    }


def rede_vinculos(
    ctx: Contexto,
    caso: str,
    entidade_id: int | None = None,
    telefone: str | None = None,
    no: str | None = None,
    camadas: list[str] | None = None,
    incluir_sugestoes: bool = False,
    provas: int = 3,
    limite: int = 30,
    offset: int = 0,
) -> dict:
    provas, limite, offset = teto(provas, LIM_PROVAS, 0), teto(limite, LIM_VIZINHOS), max(0, int(offset))
    params = {
        "entidade_id": entidade_id, "telefone": telefone, "no": no, "camadas": camadas,
        "incluir_sugestoes": bool(incluir_sugestoes), "provas": provas, "limite": limite, "offset": offset,
    }  # fmt: skip
    with SessaoCaso(ctx, caso, "rede_vinculos", params) as s:
        usar = _camadas(camadas, incluir_sugestoes, CAMADAS_PADRAO)
        r = _montar(s.conn, s.cc.timezone, no)
        n = _achar_no(r, entidade_id, telefone, no, incluir_sugestoes)
        estados = ("confirmado", "sugestao") if incluir_sugestoes else ("confirmado",)
        ids: list[int] = []
        vizinhos: dict[str, list] = {}
        for chave in sorted(r.arestas):  # ordem fixa: a saída não depende da montagem
            e = r.arestas[chave]
            if e.camada in usar and n in (e.a, e.b):
                outro = e.b if e.a == n else e.a
                if not (outro.startswith("n:") and not incluir_sugestoes):
                    vizinhos.setdefault(outro, []).append(e)
        ordem = sorted(vizinhos, key=lambda o: (-sum(e.n for e in vizinhos[o]), r.nos.get(o, {}).get("label", o), o))
        total_relacoes, relacoes = _relacoes(r, s.conn, n, estados, incluir_sugestoes, ids)
        interm = s.conn.execute("SELECT nota FROM rede_intermediarios WHERE no = ? AND estado = 'confirmado'", (n,))
        interm = interm.fetchone()
        d = r.nos[n]
        resp = {
            "aviso": AVISO,
            "aviso_rede": AVISO_REDE,
            "pessoa": _no_publico(r, n)
            | {"pessoa_confirmada": d.get("entidade_id") is not None, "telefones": d.get("telefones", [])},
            "camadas": usar,
            "papel": _papel(s.conn, n, estados, ids),
            "intermediario_confirmado": None if interm is None else {"nota_do_analista": interm["nota"]},
            "relacoes": relacoes,
            "total_relacoes": total_relacoes,
            "total_vizinhos": len(ordem),
            "offset": offset,
        }
        # O espaço que sobra depois do cabeçalho vai para os vizinhos, em ordem; o que não couber fica para a
        # próxima página (nunca parte um vizinho).
        orcamento = ctx.cfg.mcp.max_caracteres - len(json.dumps(resp, ensure_ascii=False))
        pagina, usados, proximo = [], 0, None
        for k, o in enumerate(ordem[offset : offset + limite]):
            ids_do = []
            item = _no_publico(r, o) | {
                "telefones": r.nos.get(o, {}).get("telefones", []),
                "n_total": sum(e.n for e in vizinhos[o]),
                "ligacoes": [
                    _ligacao(s.conn, r, e, n, provas, ids_do)
                    for e in sorted(vizinhos[o], key=lambda e: (e.camada in rd.CAMADAS_IA, -e.n, e.camada))
                ],
            }
            tam = len(json.dumps(item, ensure_ascii=False))
            if pagina and usados + tam > orcamento:
                proximo = offset + k
                break
            pagina.append(item)
            usados += tam
            ids += ids_do
        if proximo is None and offset + len(pagina) < len(ordem):
            proximo = offset + len(pagina)
        resp |= {"vizinhos": pagina, "proximo_offset": proximo, "truncado": proximo is not None}
        return s.saida(resp, list(dict.fromkeys(ids)), proximo is not None)


def rede_caminho(
    ctx: Contexto,
    caso: str,
    de_entidade_id: int | None = None,
    de_telefone: str | None = None,
    de_no: str | None = None,
    ate_entidade_id: int | None = None,
    ate_telefone: str | None = None,
    ate_no: str | None = None,
    camadas: list[str] | None = None,
    incluir_sugestoes: bool = False,
    k: int = 3,
    provas: int = 2,
) -> dict:
    k, provas = teto(k, LIM_CAMINHOS), teto(provas, LIM_PROVAS_CAMINHO, 0)
    params = {
        "de_entidade_id": de_entidade_id, "de_telefone": de_telefone, "de_no": de_no,
        "ate_entidade_id": ate_entidade_id, "ate_telefone": ate_telefone, "ate_no": ate_no,
        "camadas": camadas, "incluir_sugestoes": bool(incluir_sugestoes), "k": k, "provas": provas,
    }  # fmt: skip
    with SessaoCaso(ctx, caso, "rede_caminho", params) as s:
        tz = s.cc.timezone
        usar = _camadas(camadas, incluir_sugestoes, tuple(rd.CAMADAS_CAMINHO))
        r = _montar(s.conn, tz, de_no, ate_no)
        a = _achar_no(r, de_entidade_id, de_telefone, de_no, incluir_sugestoes)
        b = _achar_no(r, ate_entidade_id, ate_telefone, ate_no, incluir_sugestoes)
        if a == b:
            raise ErroFerramenta("Escolha duas pessoas diferentes.")
        bruto = rd.caminhos(s.conn, tz, None, a, b, usar, k=k, provas=provas, juntar=rd.aparelhos_separaveis(s.conn))
        ids: list[int] = []
        caminhos = []
        for c in bruto["caminhos"]:
            passos = []
            for p in c["passos"]:
                ligacoes = []
                for lig in p["ligacoes"]:
                    provas_do = [_prova(x) for x in lig["itens"]]
                    ids += [x["id"] for x in provas_do]
                    ligacoes.append(
                        {
                            "camada": lig["camada"],
                            "origem": _origem(lig["camada"]),
                            "n": lig["n"],
                            "primeiro": lig["primeiro"],
                            "ultimo": lig["ultimo"],
                            "provas": provas_do,
                        }
                    )
                passos.append({"de": _no_publico(r, p["a"]), "para": _no_publico(r, p["b"]), "ligacoes": ligacoes})
            caminhos.append({"passos": len(passos), "nos": [_no_publico(r, x) for x in c["nos"]], "ligacoes": passos})
        resp = {
            "aviso": AVISO,
            "aviso_rede": AVISO_REDE,
            "de": _no_publico(r, a),
            "para": _no_publico(r, b),
            "camadas": usar,
            "caminhos": caminhos,
        }
        if not caminhos:
            resp["sem_caminho"] = "Não há ligação entre as duas pessoas pelas camadas escolhidas."
        return s.saida(resp, list(dict.fromkeys(ids)))
