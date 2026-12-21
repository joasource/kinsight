"""Relatório do caso (Etapa 3d): pacote com DOCX editável, XLSX, cópia dos áudios citados e manifesto.

Estrutura da pasta gerada (``exports/relatorio-AAAAMMDD-HHMMSS/``)::

    relatorio.docx     o relatório que se lê (editável)
    anexo-provas.docx  cada item citado, com a referência de origem
    anexo-tecnico.docx metodologia, síntese completa, custódia e demais anexos
    relatorio.xlsx     as mesmas informações em abas (fatos, linha do tempo, áudios citados…)
    audios/            cópia dos áudios citados (<id>_<sha8>.<ext>), hash reconferido na cópia
    arquivos/          (casos com mensagens, no lugar de audios/) cópia dos arquivos de todos os itens citados —
                       áudios, imagens, vídeos, documentos (<id>_<seq>_<sha8>.<ext>), hash reconferido na cópia
    rostos/            recortes dos rostos das pessoas identificadas pelo rosto (<rosto>_<sha8>.jpg), os mesmos
                       do anexo "Reconhecimento facial", hash reconferido na cópia
    SHA256SUMS         hash de cada arquivo acima (formato do sha256sum: "sha256sum -c SHA256SUMS")
    manifesto.json     procedência: caso, fontes, modelos, parâmetros, usuário, arquivos e hashes

O SHA-256 do manifesto é devolvido e gravado na auditoria do caso.

Partes: ``coleta`` (o que entra no relatório), ``copias`` (arquivos citados), ``planilha`` (XLSX) e ``documento``
(DOCX); aqui, a montagem do pacote (``gerar``) e a listagem dos já gerados.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from kinsight.casos import ConfigCaso
from kinsight.db import audit, now_iso
from kinsight.export.comum import entregas_geradas
from kinsight.export.relatorio.coleta import coletar
from kinsight.export.relatorio.copias import copiar_arquivos, copiar_audios, copias_do_item
from kinsight.export.relatorio.planilha import planilha
from kinsight.ingest import sha256_arquivo
from kinsight.versao import VERSAO_COMPLETA

PREFIXO = "relatorio-"


# ─── Pacote ──────────────────────────────────────────────────────────────────


def _manifesto(
    d,
    config: ConfigCaso,
    caso: str,
    usuario: str | None,
    parametros: dict,
    copias: dict,
    copias_rostos: dict,
    hashes: list[dict],
    divergentes: list,
    nao_localizados: list,
    anexo_ajustes: bool,
) -> dict:
    """O manifesto.json do relatório: o que entrou, de onde veio e os hashes de tudo."""
    return {
        "tipo": "relatorio_kinsight",
        "caso": caso,
        "orgao": config.orgao,
        "procedimento": config.procedimento,
        "responsavel": config.responsavel,
        "gerado_em": now_iso(),
        "gerado_por": usuario,
        "versao_kinsight": VERSAO_COMPLETA,
        "parametros": parametros,
        "conteudo": {
            "dossies": len(d.dossies),
            "fatos": len(d.fatos),
            "eventos_linha_do_tempo": len(d.linha_do_tempo),
            "fios": len(d.fios),
            "temas": len(d.temas),
            "pessoas": len(d.pessoas),
            "audios_citados": len(d.audios),
            "pessoas_pelo_rosto": len(d.rostos),
            "visoes_da_rede": len(d.rede),
            "itens_marcados": len({i for m in d.marcadores for i in m["itens"]}),
        }
        | (
            {
                "itens_citados_por_tipo": dict(Counter(a["tipo"] for a in d.audios.values()).most_common()),
                "itens_apagados_citados": sum(1 for a in d.audios.values() if a["apagado"]),
            }
            if d.mensagens
            else {}
        ),
        "fontes": [
            {k: f[k] for k in ("id", "rotulo", "caminho", "sha256", "tamanho", "importado_em")} for f in d.fontes
        ],
        "analises_llm": [
            {k: a[k] for k in ("id", "modelo", "prompt_versao", "provedor", "remoto", "iniciado_em", "finalizado_em")}
            for a in d.analises
        ],
        "modelos_sintese": d.modelos_sintese,
        "briefing_sha256": d.briefing_sha256,
        **(
            {
                "marcadores": [
                    {"nome": m["nome"], "cor": m["cor"], "comentario": m["comentario"], "itens": m["itens"]}
                    for m in d.marcadores
                ]
            }
            if d.marcadores
            else {}
        ),
        "ajustes_admin": [
            {k: o[k] for k in ("id", "ts", "usuario", "tipo", "descricao", "motivo", "n_linhas")} for o in d.ajustes
        ]
        if anexo_ajustes
        else None,
        **(
            {
                "aparelhos": [
                    {
                        k: ap[k]
                        for k in (
                            "fonte_id",
                            "nome",
                            "fabricante",
                            "modelo",
                            "imei",
                            "extracao_tipo",
                            "extracao_inicio",
                            "extracao_fim",
                            "ferramenta",
                            "ferramenta_versao",
                            "relatorio_versao",
                            "examinador",
                        )
                    }
                    for ap in d.aparelhos
                ],
                "motores_extracao": d.numeros["motores"],
                "itens_copiados": {str(i): c for i, c in copias.items()},
                "itens_com_arquivo_nao_localizado": nao_localizados,
            }
            if d.mensagens
            else {"audios_copiados": {str(i): c for i, c in copias.items()}, "audios_nao_localizados": nao_localizados}
        ),
        "copias_divergentes": divergentes,
        **(
            {
                "rede": [
                    {
                        "visao_id": r["visao"]["id"],
                        "nome": r["visao"]["nome"],
                        "recorte": r["recorte"],
                        "nos": r["nos"],
                        "ligacoes": r["n_ligacoes"],
                        "ligacoes_ia": r["ia"],
                        "nos_sem_posicao_salva": r["sem_posicao"],
                        "figura": r["arquivo_figura"],
                        "lista_completa": r["arquivo_csv"],
                    }
                    for r in d.rede
                ]
            }
            if d.rede
            else {}
        ),
        **(
            {
                "rostos": {
                    "aviso": "pista para orientar a análise, não perícia de comparação facial",
                    "motores": d.rostos_numeros.get("motores"),
                    "pessoas": [
                        {
                            "entidade_id": p["entidade_id"],
                            "pessoa": p["pessoa"],
                            "grupos": [g["rotulo"] for g in p["grupos"]],
                            "itens": p["itens"],
                            "recortes": [
                                {"rosto_id": a["rosto_id"], "sha256": a["sha256"]}
                                | (copias_rostos.get(a["rosto_id"]) or {})
                                for a in p["amostras"]
                            ],
                        }
                        for p in d.rostos
                    ],
                    "buscas": [
                        {
                            k: b[k]
                            for k in (
                                "id",
                                "criado_em",
                                "usuario",
                                "origem",
                                "nome_arquivo",
                                "sha256",
                                "motivo",
                                "n_resultados",
                                "motor",
                            )
                        }
                        for b in d.rostos_buscas
                    ],
                }
            }
            if d.rostos or d.rostos_buscas
            else {}
        ),
        "arquivos": hashes,
    }


def gerar(
    conn: sqlite3.Connection,
    config: ConfigCaso,
    caso: str,
    base: Path,
    *,
    usuario: str | None,
    conversas: list[int] | None = None,
    so_revisado: bool = False,
    copiar: bool = True,
    marcar_ajustes: bool = True,
    anexo_ajustes: bool = True,
    rede_visoes: list[int] | None = None,
    marcadores: list[str] | None = None,
    so_marcadores: bool = False,
    logo: Path | None = None,
    etapa: Callable[[str, int | None], None] | None = None,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    from kinsight.export.relatorio.documento import Relatorio, RelatorioPrincipal

    def _etapa(nome: str, total: int | None = None) -> None:
        if etapa:
            etapa(nome, total)

    parametros = {
        "conversas": list(conversas or []),
        "so_revisado": so_revisado,
        "copiar_audios": copiar,
        "marcar_ajustes": marcar_ajustes,
        "anexo_ajustes": anexo_ajustes,
        "rede_visoes": list(rede_visoes or []),
        "marcadores": list(marcadores or []),
        "so_marcadores": so_marcadores,
    }
    _etapa("Reunindo os itens marcados" if so_marcadores else "Reunindo dossiês, fatos e áudios citados")
    d = coletar(
        conn,
        config,
        caso,
        conversas=conversas,
        so_revisado=so_revisado,
        marcar_ajustes=marcar_ajustes,
        anexo_ajustes=anexo_ajustes,
        marcadores=marcadores,
        so_marcadores=so_marcadores,
    )
    if rede_visoes:
        from kinsight.rede.saidas import para_relatorio

        _etapa("Desenhando a rede de vínculos", len(rede_visoes))
        d.rede = para_relatorio(conn, config.timezone, rede_visoes, so_revisado=so_revisado)
    agora = f"{datetime.now():%Y%m%d-%H%M%S}"
    pasta = base / f"{PREFIXO}{agora}"
    n = 1
    while pasta.exists():
        n += 1
        pasta = base / f"{PREFIXO}{agora}-{n}"
    pasta.mkdir(parents=True, exist_ok=False)
    for r in d.rede:  # a figura e a lista completa das ligações de cada visão, ao lado do DOCX
        (pasta / "rede").mkdir(exist_ok=True)
        r["arquivo_figura"] = f"rede/visao-{r['visao']['id']}.png"
        r["arquivo_csv"] = f"rede/visao-{r['visao']['id']}-ligacoes.csv"
        (pasta / r["arquivo_figura"]).write_bytes(r["figura"])
        (pasta / r["arquivo_csv"]).write_bytes(r["csv"])
    copias: dict = {}
    if copiar and d.mensagens:
        _etapa("Copiando e conferindo os arquivos dos itens citados", len(d.audios))
        copias = copiar_arquivos(d, pasta / "arquivos", progresso)
    elif copiar:
        _etapa("Copiando e conferindo os áudios citados", len(d.audios))
        copias = copiar_audios(d, pasta / "audios", progresso)
    copias_rostos: dict = {}
    if copiar and d.rostos:
        from kinsight.rostos.saidas import copiar_amostras

        copias_rostos = copiar_amostras(d.rostos, pasta / "rostos")
    _etapa("Gerando o DOCX")
    RelatorioPrincipal(d).gerar(pasta / "relatorio.docx", gerado_por=usuario, copias=copias, pasta=pasta, logo=logo)
    Relatorio(d).provas(pasta / "anexo-provas.docx", gerado_por=usuario, copias=copias)
    Relatorio(d).tecnico(
        pasta / "anexo-tecnico.docx", gerado_por=usuario, parametros=parametros, copias_rostos=copias_rostos
    )
    _etapa("Gerando o XLSX")
    planilha(d, pasta / "relatorio.xlsx", copias)

    _etapa("Calculando hashes")
    arquivos = sorted(p for p in pasta.rglob("*") if p.is_file())
    hashes = [
        {"arquivo": p.relative_to(pasta).as_posix(), "sha256": sha256_arquivo(p), "bytes": p.stat().st_size}
        for p in arquivos
    ]
    (pasta / "SHA256SUMS").write_text("".join(f"{h['sha256']}  {h['arquivo']}\n" for h in hashes), encoding="utf-8")
    todas = [(i, c) for i in copias for c in copias_do_item(copias, i)]
    divergentes = sorted({i for i, c in todas if c.get("sha256_copia") and not c.get("confere")})
    nao_localizados = sorted({i for i, c in todas if not c.get("sha256_copia")})
    manifesto = _manifesto(
        d, config, caso, usuario, parametros, copias, copias_rostos, hashes, divergentes, nao_localizados, anexo_ajustes
    )
    (pasta / "manifesto.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=1), encoding="utf-8")
    sha_manifesto = sha256_arquivo(pasta / "manifesto.json")
    audit(
        conn,
        usuario,
        "relatorio",
        pasta.name,
        json.dumps({"manifesto_sha256": sha_manifesto, "parametros": parametros}, ensure_ascii=False),
    )
    return {
        "pasta": str(pasta),
        "nome": pasta.name,
        "manifesto_sha256": sha_manifesto,
        "arquivos": {h["arquivo"]: h["sha256"] for h in hashes if "/" not in h["arquivo"]}
        | {"SHA256SUMS": sha256_arquivo(pasta / "SHA256SUMS"), "manifesto.json": sha_manifesto},
        **manifesto["conteudo"],
        "mensagens": d.mensagens,
        "copias_divergentes": len(divergentes),
        "audios_nao_localizados": len(nao_localizados),
    }


def listar(base: Path) -> list[dict]:
    """Relatórios já gerados no caso (mais recentes primeiro)."""
    out = []
    for p, m, comum in entregas_geradas(base, PREFIXO):
        arquivos = m.get("arquivos", [])
        out.append(
            comum
            | {
                "parametros": m.get("parametros"),
                "arquivos": [a for a in arquivos if "/" not in a["arquivo"]]
                + [
                    {"arquivo": x.name, "sha256": sha256_arquivo(x), "bytes": x.stat().st_size}
                    for x in (p / "SHA256SUMS", p / "manifesto.json")
                    if x.is_file()
                ],
                "mensagens": "itens_copiados" in m,
                "audios_copiados": sum(1 for a in arquivos if a["arquivo"].startswith(("audios/", "arquivos/"))),
            }
        )
    return out


def arquivo(base: Path, nome: str, arq: str) -> Path:
    """Caminho de um arquivo de relatório, recusando qualquer coisa fora da pasta do relatório."""
    if not nome.startswith(PREFIXO) or "/" in nome or "\\" in nome:
        raise KeyError("Relatório não encontrado.")
    pasta = (base / nome).resolve()
    alvo = (pasta / arq).resolve()
    if base.resolve() not in pasta.parents or pasta not in alvo.parents or not alvo.is_file():
        raise KeyError("Arquivo não encontrado.")
    return alvo
