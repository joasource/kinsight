"""A planilha do cruzamento. O cruzamento nunca entra no relatório de um caso (exporia outro por engano): sai só
aqui, num arquivo à parte, que não é gravado dentro de caso nenhum. Mesmos dados, mesmo arquivo."""

from __future__ import annotations

import io
import re
import sqlite3
import zipfile
from collections.abc import Mapping
from datetime import datetime
from itertools import combinations

from kinsight.entre_casos import auditoria, consulta, decisoes, elegiveis, mensagens
from kinsight.entre_casos.chaves import exibir
from kinsight.entre_casos.forca import FORCAS
from kinsight.entre_casos.prova import provas as ler_provas
from kinsight.export import _limpa_xlsx
from kinsight.export.markdown.formato import hora_local
from kinsight.identificadores import ROTULOS as ROTULOS_IDENTIFICADOR
from kinsight.versao import VERSAO_COMPLETA

NOME_ARQUIVO = "cruzamento-entre-casos.xlsx"
MAX_NAO_DECIDIDAS = 1_000
MAX_MENSAGENS = 20_000
PROVAS_POR_PAPEL = 3
PAPEIS = {
    "titular": "dono do aparelho ou da conta",
    "aparelho": "é o próprio aparelho (IMEI)",
    "grupo": "está no grupo",
    "conversa": "conversou com",
    "pessoa": "pessoa confirmada pelo analista",
    "pessoa_sugerida": "pessoa sugerida (não confirmada)",
    "pix": "chave em consulta PIX",
    "conta_google": "recuperação de conta Google",
    "arquivo": "tem o mesmo arquivo",
    "citado": "citado em mensagem",
    "membro": "membro de grupo",
    "agenda": "na agenda",
}
SINAIS = {"servico": "número de serviço", "circulacao": "arquivo em circulação", "grupo_grande": "grupo grande"}
FORA = {"sem_autorizacao": "sem autorização registrada", "sem_indice": "sem índice", "indisponivel": "indisponível"}
DIFERENCAS = {
    "apagada": "apagada num lado só",
    "sem_texto": "sem texto num lado",
    "texto": "texto diferente",
    "midia": "mídia num lado só",
    "transcricao": "transcrição num lado só",
}
_FORMULA = ("=", "+", "-", "@")
_DATA_FIXA = datetime(1980, 1, 1)


def _tipo(tipo: str) -> str:
    return {"grupo": "Grupo do WhatsApp", "arquivo": "Arquivo"}.get(tipo) or ROTULOS_IDENTIFICADOR.get(tipo, tipo)


def _aba(wb, titulo: str, cabecalho: list[str], linhas: list[list], larguras: list[int]) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    ws = wb.create_sheet(titulo)
    quebra = Alignment(wrap_text=True, vertical="top")
    for n, linha in enumerate([cabecalho, *(linhas or [["(sem itens)"]])], 1):
        for col, valor in enumerate(linha, 1):
            c = ws.cell(row=n, column=col, value=_limpa_xlsx(valor))
            if isinstance(c.value, str) and c.value.startswith(_FORMULA):
                c.data_type = "s"  # texto apreendido nunca vira fórmula
                c.quotePrefix = True
            if n == 1:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = PatternFill("solid", fgColor="1F2937")
            else:
                c.alignment = quebra
    for i, largura in enumerate(larguras, 1):
        ws.column_dimensions[get_column_letter(i)].width = largura
    ws.freeze_panes = "A2"


def _bytes(wb) -> bytes:
    """O openpyxl grava a hora da geração nas propriedades e no zip: trocada por uma fixa."""
    wb.properties.creator = f"kinsight {VERSAO_COMPLETA}"
    wb.properties.created = _DATA_FIXA
    bruto, saida = io.BytesIO(), io.BytesIO()
    wb.save(bruto)
    with zipfile.ZipFile(bruto) as origem, zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as destino:
        for nome in origem.namelist():
            dados = origem.read(nome)
            if nome == "docProps/core.xml":
                dados = re.sub(rb"(<dcterms:modified[^>]*>)[^<]*", rb"\g<1>1980-01-01T00:00:00Z", dados)
            info = zipfile.ZipInfo(nome, _DATA_FIXA.timetuple()[:6])
            info.compress_type = zipfile.ZIP_DEFLATED
            destino.writestr(info, dados)
    return saida.getvalue()


def _papeis(papeis: list[tuple]) -> str:
    """``papel, itens, conversas, primeira, ultima, sinal`` do índice, em palavras."""
    partes = []
    for p in papeis:
        texto = PAPEIS.get(p[0], p[0])
        if p[1]:
            texto += f" ({p[1]} {'item' if p[1] == 1 else 'itens'})"
        if p[5]:
            texto += f" [{SINAIS.get(p[5], p[5])}]"
        partes.append(texto)
    return "; ".join(partes) or "não está mais no índice deste caso"


def _linhas_de_chaves(inst, dentro: list, incluir_nao_decididas: bool, forca_min: str) -> tuple[list[dict], list[str]]:
    """Uma linha por chave e par de casos: as confirmadas e, se pedido, as ainda sem decisão."""
    ids = [s.caso.id for s in dentro]
    posicao = {s.caso.id: n for n, s in enumerate(dentro)}
    ignoradas = decisoes.chaves_ignoradas(inst)
    decididos = decisoes.decisoes_entre(inst, ids)
    avisos, linhas = [], []
    marcas = ",".join("?" * len(ids))
    ocultas = 0
    for r in inst.execute(
        "SELECT caso_a, caso_b, tipo, chave, nota, decidido_por, decidido_em FROM cruz_decisoes "
        f"WHERE decisao = 'confirmado' AND caso_a IN ({marcas}) AND caso_b IN ({marcas}) "
        "ORDER BY tipo, chave, caso_a, caso_b",
        (*ids, *ids),
    ).fetchall():
        if (r["tipo"], r["chave"]) in ignoradas:
            ocultas += 1
            continue
        i, j = sorted((posicao[r["caso_a"]], posicao[r["caso_b"]]))
        linhas.append({"tipo": r["tipo"], "chave": r["chave"], "i": i, "j": j, "decisao": r})
    if ocultas:
        avisos.append(f"{ocultas} confirmada(s) ficaram de fora por estarem na lista de chaves ignoradas.")
    if incluir_nao_decididas:
        ordem, _, _ = consulta._varrer(dentro, (), FORCAS.index(forca_min), False, False, ignoradas, decididos)
        novas = []
        for *_, tipo, chave in ordem:
            por_caso = consulta._sem_sugestoes(tipo, consulta._do_indice(dentro, tipo, chave))
            por_caso = consulta._visiveis(tipo, por_caso, False)
            for i, j, f, decisao, _nota in consulta._pares(tipo, chave, por_caso, ids, decididos):
                if decisao is None and FORCAS.index(f) >= FORCAS.index(forca_min):
                    novas.append({"tipo": tipo, "chave": chave, "i": i, "j": j, "decisao": None})
            if len(novas) > MAX_NAO_DECIDIDAS:
                avisos.append(f"Não conferidas cortadas em {MAX_NAO_DECIDIDAS} linhas (as mais fortes primeiro).")
                break
        linhas += novas[:MAX_NAO_DECIDIDAS]
    for x in linhas:
        do_indice = consulta._do_indice(dentro, x["tipo"], x["chave"])
        if x["decisao"] is None:
            do_indice = consulta._visiveis(x["tipo"], consulta._sem_sugestoes(x["tipo"], do_indice), False)
        x["papeis"] = (do_indice.get(x["i"], []), do_indice.get(x["j"], []))
        pares = consulta._pares(x["tipo"], x["chave"], {x["i"]: x["papeis"][0], x["j"]: x["papeis"][1]}, ids, {})
        x["forca"] = pares[0][2] if pares else None
    return linhas, avisos


def gerar(
    inst: sqlite3.Connection,
    usuario: Mapping,
    *,
    casos: list[str] | None = None,
    incluir_nao_decididas: bool = False,
    com_mensagens: bool = False,
    forca_min: str = "media",
    ip: str | None = None,
) -> bytes:
    """O XLSX do cruzamento dos casos que participam (ou dos pedidos)."""
    from openpyxl import Workbook

    if forca_min not in FORCAS:
        raise ValueError(f"Força inválida: {forca_min}. Use: {', '.join(FORCAS)}.")
    with elegiveis.participantes(inst, usuario, casos) as (dentro, fora):
        if len(dentro) < 2:
            raise ValueError("Menos de dois casos participam do cruzamento: não há o que exportar.")
        chaves, avisos = _linhas_de_chaves(inst, dentro, incluir_nao_decididas, forca_min)
        saiu = [{"chaves": set(), "itens": set()} for _ in dentro]

        confirmadas, provas, vistas = [], [], set()
        for x in chaves:
            a, b = dentro[x["i"]], dentro[x["j"]]
            d = x["decisao"]
            uso = f"{x['tipo']}:{x['chave']}"
            valor = exibir(x["tipo"], x["chave"])
            confirmadas.append(
                [
                    a.caso.nome,
                    b.caso.nome,
                    _tipo(x["tipo"]),
                    valor,
                    x["forca"],
                    _papeis(x["papeis"][0]),
                    _papeis(x["papeis"][1]),
                    "Confirmada pelo analista" if d else "Não conferida",
                    d["nota"] if d else None,
                    d["decidido_por"] if d else None,
                    f"{hora_local(d['decidido_em'], a.fuso)} ({a.fuso})" if d else None,
                ]
            )
            for n, papeis in zip((x["i"], x["j"]), x["papeis"], strict=True):
                s = dentro[n]
                saiu[n]["chaves"].add(uso)
                for p in papeis:
                    if (n, uso, p[0]) in vistas:
                        continue
                    vistas.add((n, uso, p[0]))
                    achadas = ler_provas(s.conn, x["tipo"], x["chave"], p[0], tz=s.fuso, limite=PROVAS_POR_PAPEL)
                    for v in achadas or [{"registro": "nada encontrado ao vivo (índice desatualizado)"}]:
                        if v.get("item"):
                            saiu[n]["itens"].add(v["item"])
                        fonte = v.get("fonte") or {}
                        provas.append(
                            [
                                s.caso.nome,
                                _tipo(x["tipo"]),
                                valor,
                                PAPEIS.get(p[0], p[0]),
                                v.get("item"),
                                v.get("sha256"),
                                v.get("quando"),
                                s.fuso,
                                v.get("conversa"),
                                v.get("remetente"),
                                v.get("trecho"),
                                v.get("registro"),
                                fonte.get("rotulo"),
                                fonte.get("sha256"),
                            ]
                        )

        linhas_msg = []
        if com_mensagens:
            cortadas = 0
            for i, j in combinations(range(len(dentro)), 2):
                par = [dentro[i], dentro[j]]
                r = mensagens.comparar(par[0].conn, par[1].conn, primeiros=max(1, MAX_MENSAGENS - len(linhas_msg)))
                cabem = r.pares[: MAX_MENSAGENS - len(linhas_msg)]
                cortadas += r.total - len(cabem)
                for m in mensagens.mensagens(par, cabem, 500):
                    linha = []
                    for n, s, lado in ((i, par[0], m["a"]), (j, par[1], m["b"])):
                        saiu[n]["itens"].add(lado["item"])
                        linha += [
                            s.caso.nome,
                            lado["item"],
                            lado["sha256"],
                            lado["quando"],
                            lado["conversa"],
                            lado["remetente"],
                            lado["texto"],
                            lado["transcricao"],
                            (lado["fonte"] or {}).get("rotulo"),
                            (lado["fonte"] or {}).get("sha256"),
                        ]
                    linhas_msg.append([*linha, "; ".join(DIFERENCAS[x] for x in m["diferencas"])])
                if r.descartadas:
                    avisos.append(
                        f"{par[0].caso.nome} × {par[1].caso.nome}: {r.descartadas} identificador(es) iguais "
                        "descartados por não conferirem a hora, o grupo ou o remetente."
                    )
            if cortadas:
                avisos.append(
                    f"Mensagens em comum cortadas em {MAX_MENSAGENS} linhas: {cortadas} ficaram de fora desta planilha."
                )

        filtros = "confirmadas" + (f" e não conferidas (força {forca_min} ou mais)" if incluir_nao_decididas else "")
        resumo = [["Chaves", filtros], ["Mensagens em comum", "incluídas" if com_mensagens else "não pedidas"]]
        resumo.append(["Versão do kinsight", VERSAO_COMPLETA])
        for s in dentro:
            resumo.append(["Caso", f"{s.caso.nome} ({s.caso.slug})"])
            velho = " (desatualizado)" if s.situacao == "desatualizado" else ""
            resumo.append(["Índice do caso", f"{hora_local(s.atualizado_em, s.fuso)} ({s.fuso}){velho}"])
            resumo.append(["Autorização registrada", s.config.autorizacao_entre_casos])
        for motivo, lista in fora.items():
            resumo += [["Ficou de fora", f"{c['nome']} ({c['slug']}): {FORA.get(motivo, motivo)}"] for c in lista]
        resumo += [["Aviso", consulta.AVISO]]
        if com_mensagens:
            resumo.append(["Aviso", mensagens.AVISO])
        for p in consulta._mesma_extracao(dentro):
            resumo.append(["Aviso", f"{' × '.join(p['casos'])}: {', '.join(p['motivos'])}. Quase tudo coincide."])
        resumo += [["Aviso", a] for a in avisos]

        wb = Workbook()
        wb.remove(wb.active)
        _aba(wb, "Resumo", ["Campo", "Valor"], resumo, [26, 100])
        _aba(
            wb,
            "Confirmadas",
            [
                *("Caso A", "Caso B", "Tipo", "Valor", "Força", "Papel no caso A", "Papel no caso B"),
                *("Situação", "Nota", "Decidido por", "Decidido em"),
            ],
            confirmadas,
            [22, 22, 18, 30, 10, 40, 40, 24, 40, 16, 34],
        )
        _aba(
            wb,
            "Provas",
            [
                *("Caso", "Tipo", "Valor", "Papel", "Item (#)", "SHA-256 do item", "Data", "Fuso", "Conversa"),
                *("Remetente", "Trecho", "Registro", "Fonte", "SHA-256 da fonte"),
            ],
            provas,
            [22, 18, 30, 28, 10, 44, 18, 20, 28, 24, 60, 40, 24, 44],
        )
        if com_mensagens:
            colunas = ["Item (#)", "SHA-256", "Data", "Conversa", "Remetente", "Texto", "Transcrição", "Fonte"]
            _aba(
                wb,
                "Mensagens em comum",
                [f"{c} {lado}" for lado in ("A", "B") for c in ["Caso", *colunas, "SHA-256 da fonte"]] + ["Diferenças"],
                linhas_msg,
                [20, 10, 44, 18, 26, 22, 50, 30, 22, 44] * 2 + [34],
            )
        conteudo = _bytes(wb)
        por_caso = [{"chaves": sorted(x["chaves"]), "itens": sorted(x["itens"])} for x in saiu]
        opcoes = {"nao_decididas": incluir_nao_decididas, "mensagens": com_mensagens, "forca_min": forca_min}
        auditoria.registrar(
            inst,
            usuario["login"],
            "entre_casos_planilha",
            [(s.caso, {"saida": "planilha do cruzamento"} | por_caso[n]) for n, s in enumerate(dentro)],
            {"filtros": opcoes, "por_caso": {s.caso.slug: por_caso[n] for n, s in enumerate(dentro)}},
            ip=ip,
        )
    return conteudo
