"""Relatório: a planilha (``relatorio.xlsx``), com as mesmas informações do DOCX em abas."""

from __future__ import annotations

import re
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from kinsight.export import valor_celula
from kinsight.export.relatorio.coleta import TELEMATICOS, Dados, onde_no_zip, partes_texto, rotulo_fato, texto_ajustes
from kinsight.export.relatorio.copias import copias_do_item
from kinsight.identificadores import ROTULOS as ROTULOS_IDENTIFICADOR
from kinsight.ingest.google import acessos as acessos_google
from kinsight.ingest.google.citacao import comparacao_pdf

# Fuso do caso da planilha em geração: instantes gravados em UTC ("…Z": operações, decisões, buscas, importações)
# saem nele, como no DOCX; as colunas "…_utc" e os horários já locais das mensagens (sem fuso) ficam como estão.
_FUSO_XLSX: ContextVar[ZoneInfo | None] = ContextVar("fuso_planilha", default=None)
_INSTANTE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:?\d\d)")


def _no_fuso(v, fuso: ZoneInfo) -> str | None:
    """O instante no fuso do caso ("2026-10-03 09:33:01"), ou None se ``v`` não é um instante com fuso."""
    if not isinstance(v, str) or not _INSTANTE.fullmatch(v):
        return None
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(fuso).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _aba(
    wb, titulo: str, linhas: list[dict], larguras: dict[str, int] | None = None, quebra: tuple[str, ...] = ()
) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    ws = wb.create_sheet(titulo[:31])
    if not linhas:
        ws.append(["(sem itens)"])
        return
    cab = list(linhas[0].keys())
    if (fuso := _FUSO_XLSX.get()) is not None:
        convertidas = set()
        for linha in linhas:
            for k, v in linha.items():
                if not k.endswith("_utc") and (x := _no_fuso(v, fuso)) is not None:
                    linha[k] = x
                    convertidas.add(k)
        larguras = {(f"{k} ({fuso.key})" if k in convertidas else k): w for k, w in (larguras or {}).items()}
        quebra = tuple(f"{k} ({fuso.key})" if k in convertidas else k for k in quebra)
        cab = [f"{k} ({fuso.key})" if k in convertidas else k for k in cab]
    ws.append(cab)
    for i, nome in enumerate(cab, 1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F2937")
        ws.column_dimensions[get_column_letter(i)].width = (larguras or {}).get(nome, 16)
    for linha in linhas:
        ws.append([valor_celula(ws, v) for v in linha.values()])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for nome in quebra:
        if nome in cab:
            col = cab.index(nome) + 1
            for row in ws.iter_rows(min_row=2, min_col=col, max_col=col):
                row[0].alignment = Alignment(wrap_text=True, vertical="top")


def _aba_itens(wb, d: Dados, copias: dict) -> None:
    """Casos com mensagens: um item por linha, com conteúdo por tipo e referência de origem."""

    def conteudo(a: dict, ia: bool) -> str:
        return "\n\n".join(
            f"{b['rotulo']}" + (f" ({b['motor']})" if b.get("motor") else "") + f": {b['texto']}"
            for b in a["conteudo"]
            if bool(b.get("ia")) == ia
        )

    def contexto(a: dict) -> str:
        linhas = [
            f"{'↑' if lado == 'antes' else '↓'} #{c['id']} {c['ts_local'] or '—'}"
            + (f" · {c['de']}" if c["de"] else "")
            + f" · {c['tipo']}: {c['texto']}"
            for lado in ("antes", "depois")
            for c in a["contexto"][lado]
        ]
        return "\n".join(linhas)

    linhas = []
    google = any(a.get("origem_google") for a in d.audios.values())
    provedor = any(a.get("fonte_tipo") in TELEMATICOS for a in d.audios.values())
    ufdr = any(a.get("fonte_tipo") not in TELEMATICOS for a in d.audios.values())
    for a in d.audios.values():
        ref = dict(a["origem_ref"])
        cps = copias_do_item(copias, a["id"])
        linhas.append(
            {
                "id": a["id"],
                "tipo": a["tipo_rotulo"],
                "data_hora_local": a["ts_local"],
                "data_hora_utc": a["ts_utc"],
                "conversa": a["conversa"],
                "conta": a["conta_nome"],
                "remetente": a["de"],
                "encaminhada": bool(a["encaminhada"]),
                "apagado_recuperado": a["apagado"],
                "estado_na_origem": a["estado_origem"],
                "decodificador": a["decodificador"],
                "app": a["app"],
                # o identificador tem o nome de onde veio; ``_aba`` tira o cabeçalho da 1ª linha: chave em todas
                **({"id_item_ufdr": None if a["fonte_tipo"] in TELEMATICOS else a["origem_id"]} if ufdr else {}),
                **(
                    {"id_item_no_provedor": a["origem_id"] if a["fonte_tipo"] in TELEMATICOS else None}
                    if provedor
                    else {}
                ),
                "id_mensagem_app": a["msg_uid"],
                "lido_de": "; ".join(v for k, v in a["origem_ref"] if k.startswith("Lido de")),
                "fonte": ref.get("Fonte"),
                "fonte_sha256": ref.get("SHA-256 da fonte"),
                "iped_id": a["iped_id"],
                "path_iped": a["path"] if a["fonte_tipo"] == "iped_csv" else None,
                **(_colunas_google(a) if google else {}),
                "anexos": "; ".join(
                    f"{x['nome'] or '—'} | {_onde_esta(a, x)} | sha256: {x['sha256'] or '—'} | hash na importação: "
                    f"{ {1: 'confere', 0: 'diverge'}.get(x['hash_ok'], 'não verificado') }"
                    for x in a["anexos"]
                    if x["tipo"] != "link"
                ),
                "copias": "; ".join(f"{c['arquivo'] or '—'} ({c['situacao']})" for c in cps),
                "relevancia": a["relevancia"],
                "relevancia_do_analista": bool(a["revisado"]),
                "resumo_ia": a["resumo"],
                "falante_provavel_voz": a.get("falante_voz"),
                **({"marcadores": "; ".join(a["marcadores"])} if d.marcadores else {}),
                **(
                    {"ajustado_pelo_admin": texto_ajustes(d.audios_ajustados.get(a["id"], []))}
                    if d.marcar_ajustes
                    else {}
                ),
                "conteudo": conteudo(a, False),
                "descricao_por_ia_nao_citavel": conteudo(a, True),
                "contexto_nao_citado": contexto(a),
            }
        )
    _aba(
        wb,
        _titulo_itens(d),
        linhas,
        {
            "conteudo": 80,
            "descricao_por_ia_nao_citavel": 40,
            "contexto_nao_citado": 60,
            "resumo_ia": 40,
            "anexos": 60,
            "lido_de": 50,
            "fonte": 30,
            "fonte_sha256": 20,
            "conversa": 24,
            "remetente": 24,
            "copias": 40,
        },
        ("conteudo", "descricao_por_ia_nao_citavel", "contexto_nao_citado"),
    )


def _titulo_itens(d: Dados) -> str:
    """Aba dos itens do Anexo I: "Itens citados" (ou "Áudios citados"), "… e marcados" ou só "… marcados"."""
    base = "Itens" if d.mensagens else "Áudios"
    if d.so_marcadores:
        return f"{base} marcados"
    return f"{base} citados" + (" e marcados" if d.marcadores else "")


def _aba_marcadores(wb, d: Dados) -> None:
    """Uma linha por marcador e item (o item com dois marcadores aparece duas vezes), em ordem cronológica."""
    from kinsight.export.relatorio.documento.marcados import _trecho

    ref = "item" if d.mensagens else "audio"
    _aba(
        wb,
        "Marcadores",
        [
            {
                "marcador": m["nome"],
                "cor": m["cor"],
                "comentario_do_marcador": m["comentario"],
                ref: a["id"],
                "data_hora": a["ts_local"],
                "tipo": a.get("tipo_rotulo") or "Áudio",
                "conversa": a["conversa"],
                "remetente": a.get("de"),
                "apagado_recuperado": a.get("apagado"),
                "conteudo": _trecho(a, d.mensagens),
            }
            for m in d.marcadores
            for a in (d.audios[i] for i in m["itens"])
        ],
        {
            "marcador": 22,
            "comentario_do_marcador": 30,
            "conversa": 24,
            "remetente": 24,
            "conteudo": 80,
            "data_hora": 20,
        },
        ("conteudo",),
    )


def planilha(d: Dados, destino: Path, copias: dict) -> Path:
    from openpyxl import Workbook

    wb = Workbook()
    wb.remove(wb.active)
    try:
        fuso = ZoneInfo(d.config.timezone)
    except Exception:  # fuso inválido na configuração: instantes ficam em UTC, como gravados
        fuso = None
    marca = _FUSO_XLSX.set(fuso)
    try:
        _abas(wb, d, copias)
    finally:
        _FUSO_XLSX.reset(marca)
    wb.save(destino)
    return destino


def _abas(wb, d: Dados, copias: dict) -> None:
    ref = "item" if d.mensagens else "audio"
    if not d.so_marcadores:
        _abas_sintese(wb, d, ref)
    if d.marcadores:
        _aba_marcadores(wb, d)
    if d.mensagens:
        _aba_itens(wb, d, copias)
    else:
        _aba_audios(wb, d, copias)
    _abas_restantes(wb, d, ref)
    _abas_rostos(wb, d, ref)


def _abas_sintese(wb, d: Dados, ref: str) -> None:
    _aba(
        wb,
        "Fatos",
        [
            {
                "id": f["id"],
                f"data_{ref}": f["data_audio"],
                "tipo": rotulo_fato(f["tipo"]),
                "descricao": f["descricao"],
                "valor": f["valor"],
                "valor_reais": f["valor_num"],
                "quando": f["quando"],
                "partes": partes_texto(f["partes"]),
                "conversa": (f["conversa"] or {}).get("nome"),
                ref: f["audio_id"],
                "citacao": f["trecho"],
                "citacao_confere": f["trecho_confere"],
                "situacao": f["estado"],
                "decidido_por": f["decidido_por"],
                "nota": f["nota"],
            }
            for f in d.fatos
        ],
        {"descricao": 60, "citacao": 60, "partes": 30, "conversa": 24},
        ("descricao", "citacao"),
    )
    _aba(
        wb,
        "Linha do tempo",
        [
            {
                "data_hora": e["ts_local"],
                "tipo": rotulo_fato(e["subtipo"])
                if e["tipo"] == "fato"
                else ("Item (rel. 3)" if d.mensagens else "Áudio (rel. 3)"),
                "evento": e["texto"],
                "valor": e.get("valor"),
                "situacao": e.get("estado"),
                "conversa": e["conversa"],
                ref: e["audio_id"],
            }
            for e in d.linha_do_tempo
        ],
        {"evento": 80, "conversa": 24, "data_hora": 20},
        ("evento",),
    )


def _abas_rostos(wb, d: Dados, ref: str) -> None:
    if d.rostos_linhas:
        _aba(
            wb,
            "Rostos",
            [
                {
                    "pessoa": r["pessoa"],
                    "grupo": r["rotulo"],
                    ref: r["item_id"],
                    "data_hora": r["ts_local"],
                    "conversa": r["conversa"],
                    "arquivo": f"anexo {r['anexo_seq']} ({r['anexo_tipo']})",
                    "instante_video_s": r["tempo"],
                    "rosto": r["rosto_id"],
                    "qualidade": r["qualidade"],
                    "semelhanca_ao_grupo": round(r["similaridade"], 3) if r["similaridade"] is not None else None,
                    "marcado_menor": r["marca"] == "menor",
                }
                for r in d.rostos_linhas
            ],
            {"pessoa": 30, "conversa": 24, "data_hora": 20, "arquivo": 18},
        )
    if d.rostos_buscas:
        _aba(
            wb,
            "Buscas por rosto",
            [
                {
                    "busca": b["id"],
                    "quando": b["criado_em"],
                    "usuario": b["usuario"],
                    "origem": b["descricao"],
                    "motivo": b["motivo"],
                    "resultados": b["n_resultados"],
                    "semelhanca_minima": b["minimo"],
                    "motor": b["motor"],
                }
                for b in d.rostos_buscas
            ],
            {"origem": 60, "motivo": 40, "quando": 20, "motor": 30},
        )


def _aba_audios(wb, d: Dados, copias: dict) -> None:
    _aba(
        wb,
        _titulo_itens(d),
        [
            {
                "id": a["id"],
                "data_hora_local": a["ts_local"],
                "data_hora_utc": a["ts_utc"],
                "conversa": a["conversa"],
                "conta": a["conta_nome"],
                "arquivo": a["nome"],
                "sha256": a["sha256"],
                "md5": a["md5"],
                "duracao_s": a["duracao"],
                "iped_id": a["iped_id"],
                "path_iped": a["path"],
                "hash_importacao": {1: "confere", 0: "diverge"}.get(a["hash_ok"], "não verificado"),
                "copia": (copias.get(a["id"]) or {}).get("arquivo"),
                "copia_situacao": (copias.get(a["id"]) or {}).get("situacao"),
                "relevancia": a["relevancia"],
                "relevancia_do_analista": bool(a["revisado"]),
                "resumo_ia": a["resumo"],
                "falante_provavel_voz": a.get("falante_voz"),
                **({"marcadores": "; ".join(a["marcadores"])} if d.marcadores else {}),
                **(
                    {"ajustado_pelo_admin": texto_ajustes(d.audios_ajustados.get(a["id"], []))}
                    if d.marcar_ajustes
                    else {}
                ),
                "transcricao": a["transcricao"],
            }
            for a in d.audios.values()
        ],
        {"transcricao": 80, "resumo_ia": 40, "sha256": 20, "path_iped": 40, "conversa": 24},
        ("transcricao",),
    )


def _abas_pessoas(wb, d: Dados, ref: str) -> None:
    """Pessoas e identificadores citados."""
    _aba(
        wb,
        "Pessoas",
        [
            {
                "id": e["id"],
                "nome": e["nome"],
                "tipo": e["tipo"],
                "alvo": e["alvo"],
                "identificadores": "; ".join(e["identificadores"]),
                "descricao": e["descricao"],
                "origem": e["origem"],
                "citacoes": e["citacoes"],
                "conversas": e["conversas"],
            }
            for e in d.pessoas
        ],
        {"nome": 30, "identificadores": 40, "descricao": 50},
    )
    if d.identificadores:
        _aba(
            wb,
            "Identificadores",
            [
                {
                    "tipo": ROTULOS_IDENTIFICADOR.get(x["tipo"], x["tipo"]),
                    "identificador": x["exibir"],
                    "valor_normalizado": x["valor_norm"],
                    "itens": x["itens"],
                    "conversas": x["conversas"],
                    "fontes": x["fontes"],
                    "primeira": x["primeira"],
                    "ultima": x["ultima"],
                    "ligado_a": "; ".join(g["rotulo"] for g in x["ligacoes"]),
                    f"{ref}s": ", ".join(f"#{i}" for i in x["itens_ids"]),
                    "nota": x["nota"],
                }
                for x in d.identificadores
            ],
            {"identificador": 24, "ligado_a": 50, f"{ref}s": 30, "nota": 30},
        )


def _abas_dossies(wb, d: Dados, ref: str) -> None:
    """Dossiês, fios abertos e temas: a síntese da IA."""
    if not d.so_marcadores:  # sem a síntese da IA: sem dossiês, fios nem temas
        _aba(
            wb,
            "Dossiês",
            [
                {
                    "conversa": ds["conversa"]["nome"],
                    "conversa_id": ds["conversa"]["id"],
                    "secao": secao,
                    "texto": texto,
                    f"{ref}s": ", ".join(f"#{a}" for a in e.get("audios") or []),
                    "sem_fonte": bool(e.get("sem_fonte")),
                    "revisado_por": ds.get("revisado_por"),
                }
                for ds in d.dossies
                for secao, lista in (
                    ("síntese", ds["dossie"]["sintese"]),
                    ("pessoas", ds["dossie"]["pessoas"]),
                    ("cronologia", ds["dossie"]["cronologia"]),
                    ("pontos de atenção", ds["dossie"]["pontos_atencao"]),
                )
                for e in lista
                for texto in [
                    f"{e['nome']} — {e['papel']}"
                    if secao == "pessoas"
                    else (f"{e['data']}: " if e.get("data") else "") + e["texto"]
                ]
            ],
            {"conversa": 24, "texto": 90},
            ("texto",),
        )
        _aba(
            wb,
            "Fios abertos",
            [
                {
                    "assunto": f["texto"],
                    "conversa": f["conversa"],
                    "surgiu_em": f["inicio"],
                    "acompanhado_ate": f["fim"],
                    "situacao": f["estado"],
                    ref: f["audio_inicio"],
                    "nota": f["nota"],
                }
                for f in d.fios
            ],
            {"assunto": 70, "conversa": 24},
            ("assunto",),
        )
        if d.temas:
            _aba(
                wb,
                "Temas",
                [
                    {
                        "tema": t["nome"],
                        "origem_nome": t["nome_origem"],
                        "descricao": t["descricao"],
                        f"{ref}s": t["n_audios"],
                        "conversas": t["conversas"],
                        "inicio": t["inicio"],
                        "fim": t["fim"],
                    }
                    for t in d.temas
                ],
                {"tema": 30, "descricao": 60},
            )


def _abas_custodia(wb, d: Dados) -> None:
    """Custódia (fontes, aparelhos, operações, análises) e ajustes do admin."""
    _aba(
        wb,
        "Custódia",
        [
            {
                "registro": "fonte",
                "detalhe": f"#{f['id']} {f['rotulo'] or ''}".strip(),
                "arquivo": f["caminho"],
                "sha256": f["sha256"],
                "quando": f["importado_em"],
                "usuario": f["importado_por"],
            }
            for f in d.fontes
        ]
        + [
            {
                "registro": "aparelho",
                "detalhe": " · ".join(
                    str(x) for x in (ap["nome"], ap["modelo"], ap["imei"] and f"IMEI {ap['imei']}") if x
                ),
                "arquivo": " ".join(
                    str(x)
                    for x in (
                        ap["ferramenta"],
                        ap["ferramenta_versao"],
                        ap["extracao_tipo"] and f"({ap['extracao_tipo']})",
                    )
                    if x
                ),
                "sha256": "",
                "quando": ap["extracao_inicio"],
                "usuario": ap["examinador"],
            }
            for ap in d.aparelhos
        ]
        + [
            {
                "registro": "operação",
                "detalhe": f"{e['tipo']} ({e['estado']})",
                "arquivo": "",
                "sha256": "",
                "quando": e["iniciado_em"],
                "usuario": e["usuario"],
            }
            for e in d.execucoes
        ]
        + [
            {
                "registro": "análise por IA",
                "detalhe": f"#{a['id']} {a['modelo']} prompt {a['prompt_versao']}"
                + (" EXTERNO" if a["remoto"] else ""),
                "arquivo": "",
                "sha256": "",
                "quando": a["iniciado_em"],
                "usuario": a["usuario"],
            }
            for a in d.analises
        ],
        {"detalhe": 40, "arquivo": 50, "sha256": 66, "quando": 20},
    )
    if d.anexo_ajustes:
        _aba(
            wb,
            "Ajustes do admin",
            [
                {
                    "operacao": o["id"],
                    "quando": o["ts"],
                    "usuario": o["usuario"],
                    "tipo": o["tipo"],
                    "o_que_foi_feito": o["descricao"],
                    "motivo": o["motivo"],
                    "linhas": o["n_linhas"],
                    "forcada": bool(o["forcada"]),
                }
                for o in d.ajustes
            ],
            {"o_que_foi_feito": 70, "motivo": 40, "quando": 20},
        )


def _aba_acessos(wb, d: Dados) -> None:
    """Todos os acessos às contas Google das fontes ativas, para o ofício à operadora."""
    if not d.acessos_google:
        return
    linhas = [{k: acessos_google.texto_celula(v) for k, v in x.items()} for x in d.acessos_google]
    linhas[0]["Aviso"] = acessos_google.AVISO
    for x in linhas[1:]:
        x["Aviso"] = None
    _aba(wb, "Acessos", linhas, {"User agent": 60, "Aviso": 80, "IP": 40, "Data e hora (UTC)": 22})


def _aba_cadastral(wb, d: Dados) -> None:
    """Retorno de dados cadastrais do Google: cada identificador consultado, com o zip e a conferência do hash."""
    if d.cadastral:
        _aba(
            wb,
            "Dados cadastrais Google",
            [dict(x) for x in d.cadastral["linhas"]],
            {"oficio": 34, "identificador": 30, "zip_interno": 60, "sha512_calculado": 40, "sha512_carta": 40},
        )


def _aba_exclusoes(wb, d: Dados) -> None:
    """Exclusões das contas Google: na Minha Atividade (ações de apagar e lotes dia × produto) e no Google Fotos."""
    linhas = []
    for g in d.google:
        exc = (g["parametros"].get("atividade") or {}).get("exclusoes") or {}
        fonte = g["rotulo"] or f"Fonte #{g['fonte_id']}"
        massa = {m["dia"] for m in exc.get("massa") or []}
        for x in exc.get("lotes") or []:
            linhas.append(
                {
                    "Fonte": fonte,
                    "Registro": "atividades apagadas",
                    "Dia ou data (UTC)": x["dia"],
                    "Produtos": x["produto"],
                    "Quantas": x["quantas"],
                    "Linhas no arquivo do Google": x.get("linhas"),
                    "De": x["de"],
                    "Até": x["ate"],
                    "Observação": "exclusão em massa" if x["dia"] in massa else None,
                }
            )
        fotos = (g["parametros"].get("google_fotos") or {}).get("exclusoes") or {}
        em_massa = {m["dia"] for m in fotos.get("massa") or []}
        for dia, quantas in (fotos.get("por_dia") or {}).items():
            linhas.append(
                {
                    "Fonte": fonte,
                    "Registro": "mídias excluídas (dia do expurgo)",
                    "Dia ou data (UTC)": dia,
                    "Produtos": "Google Fotos",
                    "Quantas": quantas,
                    "Linhas no arquivo do Google": None,
                    "De": None,
                    "Até": None,
                    "Observação": "exclusão em massa" if dia in em_massa else None,
                }
            )
        for a in exc.get("acoes") or []:
            linhas.append(
                {
                    "Fonte": fonte,
                    "Registro": "ação de apagar",
                    "Dia ou data (UTC)": a["data"],
                    "Produtos": ", ".join(a["produtos"]),
                    "Quantas": None,
                    "Linhas no arquivo do Google": None,
                    "De": a["de"],
                    "Até": a["ate"],
                    "Observação": f"{_TIPO_EXCLUSAO[a['tipo']]}: {a['registro']}",
                }
            )
    if linhas:
        _aba(wb, "Exclusões Google", linhas, {"Produtos": 60, "Observação": 80, "Dia ou data (UTC)": 22})


_TIPO_EXCLUSAO = {"automatica": "automática", "periodo": "de um período", "registros": "de registros"}


def _onde_esta(a: dict, x: dict) -> str:
    if a.get("fonte_tipo") == "apple_telematico":
        return f"no zip da Apple: {onde_no_zip(a, x)}"
    if a.get("fonte_tipo") == "google_telematico":
        return f"no zip do Google: {onde_no_zip(a, x)}"
    return f"no aparelho: {x['caminho_origem'] or '—'} | no UFDR: {x['membro'] or '—'}"


def _colunas_google(a: dict) -> dict:
    """Origem dos itens do Google em colunas (vazias nos demais), para filtrar e conferir os hashes."""
    o = a.get("origem_google") or {}
    externo, interno = o.get("externo") or {}, o.get("interno") or {}
    return {
        "conta_google": o.get("conta"),
        "produto_google": o.get("produto"),
        "zip_entregue": externo.get("zip_nome"),
        "zip_interno": interno.get("zip_nome"),
        "sha512_calculado": interno.get("sha512"),
        "sha512_pdf_google": interno.get("sha512_google"),
        "comparacao_pdf": comparacao_pdf(interno.get("sha512"), interno.get("sha512_google")) if o else None,
        "arquivo_no_zip": o.get("membro"),
    }


def _aba_arquivos_entregues(wb, d: Dados) -> None:
    linhas = []
    for f in d.arquivos_entregues:
        fonte = f["rotulo"] or f"Fonte #{f['fonte_id']}"
        if pdf := f["pdf"]:
            linhas.append(_linha_entregue(fonte, "PDF de hashes do Google", pdf["nome"], sha256=pdf["sha256"]))
        for registro, chave in (("zip entregue", "externos"), ("zip interno", "internos")):
            for x in f[chave]:
                linhas.append(
                    _linha_entregue(
                        fonte,
                        registro,
                        x["zip_nome"],
                        x["tamanho"],
                        x["sha256"],
                        x["sha512"],
                        x["sha512_google"],
                        x.get("comparacao"),
                    )
                )
    if linhas:
        _aba(wb, "Arquivos entregues", linhas, {"Arquivo": 70, "SHA-256": 66, "SHA-512 calculado": 40, "Fonte": 30})


def _linha_entregue(fonte, registro, nome, tamanho=None, sha256=None, sha512=None, pdf=None, comparacao=None) -> dict:
    return {
        "Fonte": fonte,
        "Registro": registro,
        "Arquivo": nome,
        "Tamanho (bytes)": tamanho,
        "SHA-256": sha256,
        "SHA-512 calculado": sha512,
        "SHA-512 do PDF do Google": pdf,
        "Comparação com o PDF": comparacao,
    }


def _abas_restantes(wb, d: Dados, ref: str) -> None:
    _abas_pessoas(wb, d, ref)
    _abas_dossies(wb, d, ref)
    _abas_custodia(wb, d)
    _aba_arquivos_entregues(wb, d)
    _aba_acessos(wb, d)
    _aba_cadastral(wb, d)
    _aba_exclusoes(wb, d)
