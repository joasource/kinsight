"""Identificadores citados no texto (telefone, CPF/CNPJ, chave PIX, placa…) vistos pelo MCP.

Duas coisas: ``buscar_itens(identificador="tipo:valor")`` acha onde um valor aparece (o filtro e a normalização
ficam aqui; a busca em si é a de ``ferramentas.py``) e ``listar_identificadores`` mostra o que o caso cita. Os
identificadores são achados **por regra** no texto, na transcrição e no texto das mídias: só valem como confirmados
quando o analista decidiu, e a ausência de um valor só prova algo quando todos os itens já foram lidos.
"""

from __future__ import annotations

import sqlite3

from kinsight import identificadores as idf
from kinsight.mcp.formato import AVISO, TRECHO, TRECHO_COMPACTO, trecho_em
from kinsight.mcp.nucleo import Contexto, ErroFerramenta, SessaoCaso, teto

LIM_IDENTIFICADORES = 200
DECISOES_PEDIDAS = ("confirmado", "descartado", "pendente")
ROTULO_DECISAO = {
    "confirmado": "confirmado pelo analista",
    "descartado": "descartado pelo analista",
    None: "achado por regra, não conferido pelo analista",
}


def normalizar_identificador(conn: sqlite3.Connection, identificador: str) -> tuple[str, str]:
    """``"tipo:valor"`` como o Claude o escreve (CPF com ou sem pontos, telefone com ou sem DDI…) → ``(tipo,
    valor_norm)`` como o banco o guarda. Sem achado pela regra, só vale um valor que já está no banco."""
    tipo, _, valor = (identificador or "").partition(":")
    tipo, valor = tipo.strip().lower(), valor.strip()
    if tipo not in idf.TIPOS or not valor:
        raise ErroFerramenta(f"identificador deve ser 'tipo:valor', com tipo em {', '.join(idf.TIPOS)}.")
    achados = [a for a in idf.extrair(valor) if a.tipo == tipo]
    if len(achados) == 1:
        return tipo, achados[0].valor_norm
    if conn.execute(
        "SELECT 1 FROM identificadores WHERE tipo = ? AND valor_norm = ? LIMIT 1", (tipo, valor)
    ).fetchone():
        return tipo, valor
    raise ErroFerramenta(
        f"'{valor}' não é um {tipo} reconhecido. Use listar_identificadores(busca=…) para ver o valor como o caso "
        "o guarda."
    )


def centrar_trechos(conn: sqlite3.Connection, itens: list[dict], tipo: str, valor_norm: str, compacto: bool) -> None:
    """Troca o ``trecho`` de cada item por um centrado na primeira citação do identificador (no campo em que ela
    foi achada): o valor pode estar depois dos primeiros caracteres, ou só no texto lido da mídia."""
    n = TRECHO_COMPACTO if compacto else TRECHO
    ids = [i["id"] for i in itens]
    for k in range(0, len(ids), 500):
        lote = ids[k : k + 500]
        marcas = ",".join("?" * len(lote))
        achados = {
            r["audio_id"]: r
            for r in conn.execute(
                f"SELECT audio_id, campo, min(inicio) AS inicio, fim FROM identificadores "
                f"WHERE tipo = ? AND valor_norm = ? AND audio_id IN ({marcas}) GROUP BY audio_id",
                (tipo, valor_norm, *lote),
            )
        }
        textos = {
            r["id"]: r
            for r in conn.execute(f"SELECT id, texto, transcricao, midia FROM audios WHERE id IN ({marcas})", lote)
        }
        for i in itens:
            a = achados.get(i["id"])
            if a is None or isinstance(i.get("trecho"), dict):  # {"igual_a": …} remete ao texto de outro item
                continue
            if novo := trecho_em(textos[i["id"]][a["campo"]], a["inicio"], a["fim"], n):
                i["trecho"] = novo


def leitura(conn: sqlite3.Connection) -> dict:
    """Quantos itens com texto já foram lidos pelas regras e quantos faltam: sem isto, "não achei" enganaria."""
    s = idf.situacao(conn)
    out = {"com_texto": s["com_texto"], "lidos": s["lidos"], "pendentes": s["pendentes"]}
    if s["pendentes"]:
        out["aviso"] = (
            f"Faltam {s['pendentes']} itens com texto a ler pelas regras de identificadores: não achar um valor "
            "não prova que ele não aparece."
        )
    return out


def _ligacao(d: dict) -> dict:
    return {k: d[k] for k in ("tipo", "rotulo", "conversa_id", "fonte_id", "entidade_id") if d.get(k) is not None}


def listar_identificadores(
    ctx: Contexto,
    caso: str,
    conversa_id: int | None = None,
    tipos: list[str] | None = None,
    busca: str | None = None,
    decisao: str | None = None,
    limite: int = 50,
    offset: int = 0,
) -> dict:
    limite, offset = teto(limite, LIM_IDENTIFICADORES), max(0, int(offset))
    tipos = [t.strip().lower() for t in tipos or []]
    if (ruim := [t for t in tipos if t not in idf.TIPOS]) or (decisao and decisao not in DECISOES_PEDIDAS):
        raise ErroFerramenta(
            f"tipos aceitos: {', '.join(idf.TIPOS)}; decisao: {', '.join(DECISOES_PEDIDAS)}."
            + (f" Tipo desconhecido: {', '.join(ruim)}." if ruim else "")
        )
    params = {
        "conversa_id": conversa_id, "tipos": tipos, "busca": busca, "decisao": decisao,
        "limite": limite, "offset": offset,
    }  # fmt: skip
    with SessaoCaso(ctx, caso, "listar_identificadores", params) as s:
        r = idf.listar(
            s.conn,
            tipos=tipos or None,
            q=busca,
            decisao=decisao,
            limite=offset + limite,
            # inteiro forçado: entra direto no SQL, como no Caso portátil
            so_itens=f"SELECT id FROM audios WHERE conversa_id = {int(conversa_id)}" if conversa_id else None,
        )
        pagina = r["identificadores"][offset:]
        resp = {
            "aviso": AVISO,
            "total": r["total"],
            "offset": offset,
            "proximo_offset": offset + len(pagina) if offset + len(pagina) < r["total"] else None,
            "por_tipo": r["por_tipo"],
            "ocultos_servico": r["ocultos_servico"],
            "leitura": leitura(s.conn),
            "identificadores": [
                {
                    "tipo": x["tipo"],
                    "rotulo_tipo": idf.ROTULOS[x["tipo"]],
                    "exibir": x["exibir"],
                    "valor_norm": x["valor_norm"],
                    "uso": f"{x['tipo']}:{x['valor_norm']}",  # pronto para buscar_itens(identificador=…)
                    "itens": x["itens"],
                    "conversas": x["conversas"],
                    "fontes": x["fontes"],
                    "primeira": x["primeira"],
                    "ultima": x["ultima"],
                    "so_servico": x["so_servico"],
                    "decisao": ROTULO_DECISAO[x["decisao"]],
                    **({"nota_do_analista": x["nota"]} if x["nota"] else {}),
                    "ligacoes": [_ligacao(d) for d in x["ligacoes"]],
                    "ligacoes_total": x["ligacoes_total"],
                }
                for x in pagina
            ],
        }
        # não devolve itens: na auditoria vão as chaves que saíram, no lugar dos ids
        params["devolvidos"] = [i["uso"] for i in resp["identificadores"]]
        return s.saida(resp, [])
