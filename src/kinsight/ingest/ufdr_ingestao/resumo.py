"""Ingestão UFDR: validação, pré-visualização (sem gravar nada), estimativa e sugestão de capa."""

from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path, PurePosixPath

from kinsight.ingest import arquivos_aparelho as aa
from kinsight.ingest.ufdr import (
    XML,
    Relatorio,
    app_da_fonte,
    banco_whatsapp,
    decodificador,
    ler_relatorio,
)


def validar_ufdr(caminho: str | Path) -> None:
    try:
        with zipfile.ZipFile(caminho) as zf:
            if "report.xml" not in zf.namelist():
                raise ValueError("O arquivo não parece um relatório UFDR: falta o report.xml.")
    except zipfile.BadZipFile as e:
        raise ValueError("O arquivo não parece um relatório UFDR (não é um ZIP válido).") from e


def resumo_ufdr(caminho: str | Path, conn: sqlite3.Connection | None = None) -> dict:
    """Pré-visualização (sem gravar nada): caso, aparelho e o que o relatório contém, por aplicativo."""
    from kinsight.ingest.sobreposicao import Assinatura, coletor_ufdr, sobreposicao

    caminho = Path(caminho)
    validar_ufdr(caminho)
    existente = None
    if conn is not None:
        row = conn.execute(
            "SELECT id, rotulo, importado_em FROM fontes WHERE tipo = 'ufdr' AND caminho = ? AND tamanho = ?",
            (str(caminho), caminho.stat().st_size),
        ).fetchone()
        existente = dict(row) if row else None
    # Caso com outras fontes: colhe na mesma leitura o que permite cruzar (números, conversas, mensagens).
    outras = (
        conn is not None
        and conn.execute("SELECT count(*) FROM fontes WHERE id IS NOT ?", (existente and existente["id"],)).fetchone()[
            0
        ]
        > 0
    )
    assinatura = Assinatura() if outras else None
    with zipfile.ZipFile(caminho) as zf:
        rel = ler_relatorio(zf, coletor_ufdr(assinatura) if assinatura else None)
        banco = banco_whatsapp(zf, rel).nome
        arquivos = aa.prever(None, rel, set(zf.namelist()), None)
        xml = zf.getinfo(XML).file_size
    estimativa = estimar(rel, xml)
    apps: dict[str, dict] = {}
    for src, (chats, msgs) in rel.chats_por_fonte.items():
        a = apps.setdefault(app_da_fonte(src), {"chats": 0, "mensagens": 0, "nativo": 0, "genie": 0})
        a["chats"] += chats
        a["mensagens"] += msgs
        a[decodificador(src)] += msgs
    avisos = []
    for app, a in apps.items():
        if a["nativo"] and a["genie"]:
            avisos.append(
                f"{app}: {a['genie']} mensagens do decodificador genérico (Genie) serão ignoradas, "
                f"porque o decodificador nativo já cobre o aplicativo."
            )
        elif a["genie"] and not a["nativo"]:
            avisos.append(
                f"{app}: só há o decodificador genérico (Genie); as mensagens entram marcadas como tal, "
                f"e as repetidas entre agrupamentos são descartadas."
            )
    if "whatsapp" in apps and not banco:
        avisos.append(
            "Banco do WhatsApp (msgstore.db no Android, ChatStorage.sqlite no iPhone) não encontrado: só "
            "os anexos com referência direta no relatório terão o arquivo localizado."
        )
    sob = None
    if assinatura is not None:
        assinatura.imei = rel.aparelho().get("imei")
        # Só mídia e documentos: ícones, arquivos de sistema e figurinhas (.webp) iguais entre aparelhos não
        # dizem nada.
        nomes = {i: PurePosixPath(a.caminho.replace("\\", "/")).name for i, a in rel.arquivos.items()}
        assinatura.shas = {
            a.sha256
            for i, a in rel.arquivos.items()
            if a.sha256 and aa.tipo_do_arquivo(nomes[i]) and not nomes[i].lower().endswith(".webp")
        }
        sob = sobreposicao(conn, assinatura, excluir_fonte=existente and existente["id"])
        avisos = sob.pop("avisos") + avisos
    return {
        "arquivo": str(caminho),
        "tamanho": caminho.stat().st_size,
        "aparelho": rel.aparelho(),
        "caso": {rel.caso_rotulos.get(k, k): v for k, v in rel.caso.items() if v},
        "capa": sugestao_capa(rel.caso),
        "modelos": rel.modelos_por_tipo,
        "apps": apps,
        "arquivos": len(rel.arquivos),
        "arquivos_aparelho": arquivos,
        "msgstore": banco is not None,
        "banco_whatsapp": banco,
        "estimativa": estimativa,
        "avisos": avisos,
        "sobreposicao": sob,
        "rotulo_obrigatorio": bool(outras),
        "fonte_existente": existente,
        "valido": True,
    }


def estimar(rel: Relatorio, tamanho_xml: int) -> dict:
    """Teto do espaço que a importação ocupa na pasta do caso (mídia, documentos e a cópia temporária dos .tar) e
    tempo aproximado (medido: ~5 MB/s de report.xml e ~100 MB/s de cópia)."""
    copia = sum(
        a.tamanho or 0
        for a in rel.arquivos.values()
        if (a.local or a.tar) and aa.tipo_do_arquivo(PurePosixPath(a.caminho.replace("\\", "/")).name)
    )
    tars = sum(a.tamanho or 0 for a in rel.arquivos.values() if a.local and a.caminho.lower().endswith(".tar"))
    return {"copia_bytes": copia + tars, "segundos": int(tamanho_xml / 5e6 + (copia + tars) / 1e8) + 5}


def sugestao_capa(rel_caso: dict[str, str]) -> dict[str, str]:
    """Campos da capa do relatório do kinsight que o UFDR permite sugerir."""
    orgao = " / ".join(x for x in (rel_caso.get("Organization"), rel_caso.get("Department")) if x)
    out = {}
    if orgao:
        out["orgao"] = orgao
    if rel_caso.get("CaseNumber"):
        out["procedimento"] = rel_caso["CaseNumber"]
    return out
