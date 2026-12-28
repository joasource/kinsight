"""Exportações: CSV/XLSX/JSONL por áudio, TXT/JSON por conversa, participantes, estatísticas e grafo."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from kinsight import rede, stats
from kinsight.anexos_io import tem_arquivo_sql
from kinsight.db import now_iso
from kinsight.ingest import sha256_arquivo
from kinsight.ingest.paths import format_phone
from kinsight.query import BASE_FROM, Filtros

COLUNAS_AUDIO = [
    ("id", "a.id"),
    ("iped_id", "a.iped_id"),
    ("data_hora_local", "a.ts_local"),
    ("data_hora_utc", "a.ts_utc"),
    ("fonte_data_hora", "a.ts_fonte"),
    ("conta", "ct.numero"),
    ("conta_rotulo", "ct.rotulo"),
    ("conversa_jid", "c.jid"),
    ("conversa_tipo", "c.tipo"),
    ("conversa_rotulo", "c.rotulo"),
    ("sessao", "a.sessao"),
    ("tipo_item", "a.tipo"),
    ("remetente", "a.remetente"),
    ("enviada_pelo_titular", "a.de_titular"),
    ("texto", "a.texto"),
    ("texto_das_midias", "a.midia"),
    ("duracao_s", "a.duracao"),
    ("transcricao", "a.transcricao"),
    ("confianca", "a.confianca"),
    ("status_transcricao", "a.status_transcricao"),
    ("ocorrencias_mesmo_hash", "a.n_ocorrencias"),
    ("origem", "a.origem"),
    ("arquivo", "a.nome"),
    ("sha256", "a.sha256"),
    ("md5", "a.md5"),
    ("hash_conferido", "a.hash_ok"),
    ("path_iped", "a.path"),
    ("regex_iped", "a.regex_json"),
    ("relevancia_analista", "r.relevancia"),
    ("verificado", "r.verificado"),
    ("nota_analista", "r.nota"),
    ("revisado_por", "r.usuario"),
    ("relevancia_llm", "l.relevancia"),
    ("categorias_llm", "l.categorias"),
    ("resumo_llm", "l.resumo"),
    ("trechos_llm", "l.trechos"),
    ("trechos_conferem", "l.trechos_ok"),
    ("triagem_llm", "l.triagem"),
    ("analise_llm", "l.analise_id"),
]


def listar_em(pastas: list[Path], listar) -> list[dict]:
    """Junta o que ``listar(pasta)`` acha em cada pasta de saída (a escolhida e a padrão), sem repetir nomes, do
    mais novo para o mais antigo (os nomes trazem a data e a hora)."""
    vistos: dict[str, dict] = {}
    for p in pastas:
        for item in listar(p):
            vistos.setdefault(item["nome"], item)
    return sorted(vistos.values(), key=lambda i: i.get("criado_em") or i["nome"], reverse=True)


def achar_em(pastas: list[Path], achar):
    """O primeiro ``achar(pasta)`` que não levanta KeyError (a última KeyError sobe)."""
    erro: KeyError | None = None
    for p in pastas:
        try:
            return achar(p)
        except KeyError as e:
            erro = e
    raise erro or KeyError("Não encontrado")


def iter_audios(conn: sqlite3.Connection, tz: str, f: Filtros | None = None) -> Iterator[dict]:
    where, p = (f or Filtros()).sql(tz)
    cols = ", ".join(f"{expr} AS {nome}" for nome, expr in COLUNAS_AUDIO)
    tags = "(SELECT group_concat(tag, ', ') FROM audio_tags t WHERE t.audio_id = a.id) AS tags"
    for r in conn.execute(f"SELECT {cols}, {tags} {BASE_FROM} WHERE {where} ORDER BY a.ts_epoch, a.id", p):
        yield dict(r)


def csv_bytes(linhas: Iterator[dict]) -> bytes:
    """CSV amigável ao Excel pt-BR: UTF-8 com BOM e separador ';'."""
    buf = io.StringIO()
    w = None
    for linha in linhas:
        if w is None:
            w = csv.DictWriter(buf, fieldnames=list(linha.keys()), delimiter=";", quoting=csv.QUOTE_MINIMAL)
            w.writeheader()
        w.writerow(linha)
    return ("﻿" + buf.getvalue()).encode("utf-8")


def xlsx_bytes(linhas: Iterator[dict], titulo: str = "Áudios") -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook(write_only=False)
    ws = wb.active
    ws.title = titulo[:31]
    cab = None
    larguras = {"transcricao": 80, "path_iped": 40, "sha256": 20, "nota_analista": 40}
    for linha in linhas:
        if cab is None:
            cab = list(linha.keys())
            ws.append(cab)
            for i, nome in enumerate(cab, 1):
                c = ws.cell(row=1, column=i)
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="1F2937")
                ws.column_dimensions[get_column_letter(i)].width = larguras.get(nome, 16)
        ws.append([valor_celula(ws, v) for v in linha.values()])
    if cab:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        col_t = cab.index("transcricao") + 1 if "transcricao" in cab else None
        if col_t:
            for row in ws.iter_rows(min_row=2, min_col=col_t, max_col=col_t):
                row[0].alignment = Alignment(wrap_text=True, vertical="top")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_ILEGAL_XLSX = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _limpa_xlsx(v):
    return _ILEGAL_XLSX.sub("", v) if isinstance(v, str) else v


_PARECE_FORMULA = ("=", "+", "-", "@")


def so_texto(celula) -> None:
    """Texto apreendido nunca vira fórmula: o openpyxl grava como fórmula o que começa com "=" (e como erro um
    "#N/A" escrito na mensagem). O ``quotePrefix`` mantém o texto como está também se alguém editar a célula no
    Excel, sem acrescentar nada ao conteúdo."""
    if isinstance(celula.value, str):
        celula.data_type = "s"
        if celula.value.startswith(_PARECE_FORMULA):
            celula.quotePrefix = True


def valor_celula(ws, v):
    """O valor pronto para ``ws.append``: texto entra como texto, número e data seguem como estão."""
    v = _limpa_xlsx(v)
    if not (isinstance(v, str) and v.startswith((*_PARECE_FORMULA, "#"))):
        return v
    from openpyxl.cell import Cell

    c = Cell(ws, row=1, column=1, value=v)  # o append põe a linha e a coluna certas
    so_texto(c)
    return c


def _nome_seguro(s: str) -> str:
    return re.sub(r"[^\w.@+-]", "_", s)[:120]


_ROTULO_ITEM = {
    "texto": "Mensagem",
    "imagem": "Imagem",
    "video": "Vídeo",
    "documento": "Documento",
    "figurinha": "Figurinha",
    "ligacao": "Ligação",
    "sistema": "Aviso do aplicativo",
    "outro": "Item",
}


_SINGULAR = {
    "audio": "áudio",
    "texto": "texto",
    "imagem": "imagem",
    "video": "vídeo",
    "documento": "documento",
    "figurinha": "figurinha",
    "ligacao": "ligação",
    "sistema": "aviso do aplicativo",
    "outro": "outro",
}
_PLURAL = {
    "audio": "áudios",
    "texto": "textos",
    "imagem": "imagens",
    "video": "vídeos",
    "documento": "documentos",
    "figurinha": "figurinhas",
    "ligacao": "ligações",
    "sistema": "avisos do aplicativo",
    "outro": "outros",
}


def _remetente_txt(r: dict, conta: str) -> str | None:
    if r["de_titular"] == 1:
        return f"{conta} (titular)"
    if r["remetente"]:
        return r["remetente_nome"] or r["remetente"].split("@")[0]
    return None


def _ligacao_txt(detalhes: str | None) -> str:
    d = json.loads(detalhes) if detalhes else {}
    partes = [
        x
        for x in (
            d.get("direcao"),
            d.get("situacao") if d.get("situacao") != d.get("direcao") else None,
            d.get("duracao"),
            d.get("fonte"),
        )
        if x
    ]
    return ", ".join(partes) or "sem detalhes"


def _extracoes_txt(extracoes: list[dict]) -> list[str]:
    """Texto extraído de um anexo, com o motor (proveniência); a descrição por IA é marcada como sugestão."""
    from kinsight.midia import ROTULOS, VERSAO_ANALISTA

    out = []
    for e in extracoes:
        if e["status"] == "miniatura":
            out.append("      (só a miniatura da prévia: sem conteúdo legível)")
            continue
        if e["status"] == "ilegivel":
            out.append("      (arquivo corrompido ou truncado: não foi possível ler)")
            continue
        if e["status"] != "ok" or not e["texto"]:
            continue
        origem = "corrigido pelo analista" if e["versao"] == VERSAO_ANALISTA else e["versao"]
        if e["confianca"] is not None and e["versao"] != VERSAO_ANALISTA:
            origem += f", confiança {e['confianca']:.0%}"
        if e["tipo"] == "descricao" and e["versao"] != VERSAO_ANALISTA:
            origem += ", sugestão da IA a revisar"
        out.append(f"      {ROTULOS[e['tipo']]} ({origem}):")
        out.extend(f"        {x}" for x in e["texto"].splitlines() if x.strip())
    return out


def texto_conversa(conn: sqlite3.Connection, conversa_id: int) -> tuple[str, list[dict]]:
    c = conn.execute(
        """
        SELECT c.*, ct.numero AS conta, ct.rotulo AS conta_rotulo FROM conversas c
        LEFT JOIN contas ct ON ct.id = c.conta_id WHERE c.id = ?""",
        (conversa_id,),
    ).fetchone()
    rows = [
        dict(r)
        for r in conn.execute(
            """
        SELECT a.id, a.iped_id, a.ts_local, a.ts_fonte, a.sessao, a.duracao, a.transcricao, a.confianca,
               a.status_transcricao, a.n_ocorrencias, a.nome, a.sha256, a.tipo, a.texto, a.remetente, a.de_titular,
               coalesce(nf.nome_fonte, a.remetente_nome) AS remetente_nome, a.encaminhada, a.deleted,
               a.estado_origem, a.detalhes
        FROM audios a LEFT JOIN nomes_fonte nf ON nf.chave = a.remetente
        WHERE a.conversa_id = ? ORDER BY a.ts_epoch IS NULL, a.ts_epoch, a.id""",
            (conversa_id,),
        )
    ]
    anexos: dict[int, list[dict]] = {}
    for n in conn.execute(
        f"""
            SELECT n.id, n.audio_id, n.tipo, n.nome, n.url, n.sha256, {tem_arquivo_sql("n")} AS tem
            FROM anexos n JOIN audios a ON a.id = n.audio_id WHERE a.conversa_id = ? ORDER BY n.audio_id, n.seq""",
        (conversa_id,),
    ):
        anexos.setdefault(n["audio_id"], []).append(dict(n))
    from kinsight.midia import extracoes_de

    extracoes = extracoes_de(conn, [n["id"] for ns in anexos.values() for n in ns])
    titulo = c["rotulo"] or format_phone(c["numero"]) or c["jid"]
    conta = c["conta_rotulo"] or format_phone(c["conta"]) or "-"
    from kinsight.vozes import falantes_confirmados

    falantes = falantes_confirmados(conn, [r["id"] for r in rows if r["tipo"] == "audio"])
    com_remetente = any(r["remetente"] or r["de_titular"] is not None for r in rows)
    por_tipo: dict[str, int] = {}
    for r in rows:
        por_tipo[r["tipo"]] = por_tipo.get(r["tipo"], 0) + 1
    contagem = ", ".join(
        f"{n} {_PLURAL.get(t, t) if n > 1 else _SINGULAR.get(t, t)}"
        for t, n in sorted(por_tipo.items(), key=lambda x: -x[1])
    )
    linhas = [
        f"Conversa: {titulo}",
        f"JID: {c['jid']}  |  Tipo: {c['tipo']}",
        f"Conta: {conta}",
        f"Itens: {len(rows)}" + (f" ({contagem})" if len(por_tipo) > 1 else ""),
        "Remetente e horário de cada item: segundo o relatório da extração."
        if com_remetente
        else "Remetente de cada áudio: indeterminado (não há base de mensagens do WhatsApp).",
        *(
            [
                "Falante provável (voz): semelhança de voz confirmada por analista; pista, não perícia de comparação "
                "de locutor."
            ]
            if falantes
            else []
        ),
        "Horários convertidos para o fuso local."
        if com_remetente
        else "Horários: gravação da mídia no backup, convertidos para o fuso local.",
        "=" * 80,
    ]
    sessao = None
    for r in rows:
        if r["sessao"] != sessao:
            sessao = r["sessao"]
            linhas.append(f"\n--- Sessão {sessao} ---")
        marcas = []
        if r["encaminhada"]:
            marcas.append("[ENCAMINHADA]")
        if r["deleted"] or r["estado_origem"] in ("Deleted", "Trash", "Lixeira"):
            marcas.append("[APAGADA, RECUPERADA]")
        rem = _remetente_txt(r, conta)
        quem = f" {rem}:" if rem else ""
        if r["tipo"] == "audio":
            if r["status_transcricao"] in ("baixa_confianca", "sem_confianca"):
                marcas.append("[TRANSCRIÇÃO DUVIDOSA]")
            elif r["status_transcricao"] == "vazia":
                marcas.append("[SEM TRANSCRIÇÃO]")
            if r["n_ocorrencias"] > 1:
                marcas.append(f"[conteúdo em {r['n_ocorrencias']} locais]")
            m = (" " + " ".join(marcas)) if marcas else ""
            linhas.append(f"[{r['ts_local'] or 'sem data'}] (#{r['id']}, áudio {r['duracao'] or 0:.0f}s){m}{quem}")
            if r["id"] in falantes:
                linhas.append(f"    Falante provável (voz): {falantes[r['id']]}")
            linhas.append(f"    {r['transcricao'] or ''}")
            continue
        m = (" " + " ".join(marcas)) if marcas else ""
        rotulo = _ROTULO_ITEM.get(r["tipo"], r["tipo"])
        if r["tipo"] == "ligacao":
            rotulo += f": {_ligacao_txt(r['detalhes'])}"
        linhas.append(f"[{r['ts_local'] or 'sem data'}] (#{r['id']}, {rotulo}){m}{quem}")
        for n in anexos.get(r["id"], []):
            if n["tipo"] == "link":
                linhas.append(f"    Link: {n['url'] or n['nome'] or ''}")
            else:
                sit = "" if n["tem"] else " (arquivo não localizado)"
                sha = f" SHA-256 {n['sha256']}" if n["sha256"] else ""
                linhas.append(f"    Anexo ({n['tipo']}): {n['nome'] or 'sem nome'}{sha}{sit}")
                linhas.extend(_extracoes_txt(extracoes.get(n["id"], [])))
        if r["texto"]:
            linhas.extend(f"    {x}" for x in r["texto"].splitlines() or [""])
    return "\n".join(linhas) + "\n", rows


def grafo_graphml(grafo: dict) -> bytes:
    """A rede de vínculos (``kinsight.rede``) em GraphML, para o Gephi/i2: uma aresta por camada entre dois nós."""
    import networkx as nx

    def attrs(d: dict, fora: tuple[str, ...]) -> dict:
        out = {}
        for k, v in d.items():
            if k in fora or v is None or isinstance(v, dict):
                continue
            out[k] = "; ".join(map(str, v)) if isinstance(v, list) else v
        return out

    g = nx.MultiGraph()
    for n in grafo["nos"]:
        g.add_node(n["id"], **attrs(n, ("id", "sugestao")))
    fora = ("source", "target", "por_tipo", "via", "nomes", "pix", "fatos", "google")
    for e in grafo["arestas"]:
        g.add_edge(e["source"], e["target"], **attrs(e, fora))
    buf = io.BytesIO()
    nx.write_graphml(g, buf)
    return buf.getvalue()


def exportar_tudo(
    conn: sqlite3.Connection, destino: str | Path, tz: str, f: Filtros | None = None, caso: str | None = None
) -> dict:
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    arquivos: list[Path] = []

    def grava(nome: str, dados: bytes | str) -> None:
        p = destino / nome
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(dados if isinstance(dados, bytes) else dados.encode("utf-8"))
        arquivos.append(p)

    grava("audios.csv", csv_bytes(iter_audios(conn, tz, f)))
    grava("audios.xlsx", xlsx_bytes(iter_audios(conn, tz, f)))
    grava("audios.jsonl", "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in iter_audios(conn, tz, f)))

    for c in conn.execute("""SELECT c.id, c.jid, ct.numero AS conta FROM conversas c
                             LEFT JOIN contas ct ON ct.id = c.conta_id""").fetchall():
        txt, rows = texto_conversa(conn, c["id"])
        base = f"conversas/{c['conta'] or 'sem_conta'}/{_nome_seguro(c['jid'])}"
        grava(base + ".txt", txt)
        grava(
            base + ".json",
            json.dumps({"jid": c["jid"], "conta": c["conta"], "audios": rows}, ensure_ascii=False, indent=1),
        )

    parts = stats.participantes(conn)
    grava("participantes.json", json.dumps(parts, ensure_ascii=False, indent=1))
    grava(
        "participantes.csv",
        csv_bytes(
            {
                k: (
                    ", ".join(v)
                    if isinstance(v, list) and v and isinstance(v[0], str)
                    else (len(v) if isinstance(v, list) else v)
                )
                for k, v in p.items()
            }
            for p in parts
        ),
    )
    esp = stats.espelhos(conn, limite=100000)
    grava("espelhos.csv", csv_bytes(iter(esp["grupos"])))
    grava(
        "estatisticas.json",
        json.dumps(
            {
                "resumo": stats.resumo(conn, tz, f),
                "atividade_diaria": stats.atividade_diaria(conn, tz, f),
                "mapa_calor": stats.mapa_calor(conn, tz, f),
                "rajadas": stats.rajadas(conn, tz, f),
                "top_conversas": stats.top_conversas(conn, tz, f, 50),
                "distribuicoes": stats.distribuicoes(conn, tz, f),
                "espelhos": {k: v for k, v in esp.items() if k != "grupos"},
            },
            ensure_ascii=False,
            indent=1,
        ),
    )
    grava("grafo.graphml", grafo_graphml(rede.rede(conn, tz, f)))

    manifesto = {
        "caso": caso,
        "gerado_em": now_iso(),
        "fontes": [
            dict(r)
            for r in conn.execute(
                "SELECT id, tipo, rotulo, caminho, sha256, tamanho, pasta_audios, itens, importado_em, importado_por "
                "FROM fontes ORDER BY id"
            )
        ],
        "timezone": tz,
        "filtros": (f or Filtros()).__dict__,
        "arquivos": [{"arquivo": str(p.relative_to(destino)), "sha256": sha256_arquivo(p)} for p in arquivos],
    }
    (destino / "manifesto.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=1), encoding="utf-8")
    return manifesto
