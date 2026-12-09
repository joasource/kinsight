"""Fotos de perfil do WhatsApp guardadas no aparelho (schema v16).

O WhatsApp guarda no aparelho uma miniatura (96×96) da foto de cada contato e grupo em
``/apps/com.whatsapp/f/Avatars/<jid>.j`` (JPEG) e a foto do titular em ``/apps/com.whatsapp/f/me.jpg``. No iPhone,
em ``…/group.net.whatsapp.WhatsApp.shared/Media/Profile/<número>-<data>.thumb`` (ou ``.jpg``; grupo:
``<criador>-<criação>-<data>``), uma por troca de foto: vale a mais recente.
O WhatsApp Business (``com.whatsapp.w4b``; no iPhone ``group.net.whatsapp.WhatsAppSMB.shared``) guarda as fotos do
mesmo jeito. As conversas dele entram como ``whatsapp``, então as fotos dele também valem; com o mesmo jid nos dois,
fica a do comum.
O UFDR traz esses arquivos com o SHA-256 e a data de modificação. Cada foto é copiada para a pasta do caso
(como as mídias das mensagens) e conferida pelo hash do relatório.

É a foto **em cache no momento da extração**, não necessariamente a atual do contato. Registrar cada exibição
na auditoria não acrescenta nada (uma lista de conversas mostra dezenas): a auditoria guarda a importação.
"""

from __future__ import annotations

import html
import re
import sqlite3
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from kinsight.ingest.ufdr import Arquivo, Relatorio, telefone_do_id

if TYPE_CHECKING:
    from kinsight.ingest.ufdr_ingestao import Tars

# O grupo 1 só existe no WhatsApp Business (com.whatsapp.w4b / WhatsAppSMB), que perde para o comum.
_RE_AVATAR = re.compile(
    r"/com\.whatsapp(\.w4b)?/(?:f|files)/Avatars/([^/]+@(?:s\.whatsapp\.net|g\.us|c\.us))\.j$", re.I
)
_RE_TITULAR = re.compile(r"/com\.whatsapp(\.w4b)?/(?:f|files)/me\.jpg$", re.I)
_RE_IOS = re.compile(
    r"/group\.net\.whatsapp\.WhatsApp(SMB)?\.shared/Media/Profile/(\d+)(?:-(\d+))?-(\d{9,})\.(thumb|jpg)$", re.I
)


@dataclass
class ResultadoFotos:
    no_relatorio: int = 0
    gravadas: int = 0
    titular: bool = False
    sem_arquivo: int = 0  # listadas no relatório, mas fora do ZIP
    hash_divergente: int = 0
    titular_por_nome: str | None = None  # com mais de uma conta: o push_name que apontou a do titular
    avisos: list[str] = field(default_factory=list)


def candidatas(rel: Relatorio) -> tuple[list[tuple[str, Arquivo]], Arquivo | None]:
    """(fotos por jid, foto do titular). Com mais de um arquivo para o mesmo jid, vale o do WhatsApp comum e,
    no mesmo aplicativo, o modificado por último."""
    por_jid: dict[str, tuple[tuple, Arquivo]] = {}
    titular: tuple[bool, Arquivo] | None = None
    for a in rel.arquivos.values():
        caminho = rel.caminho_logico(a.caminho)
        mod = a.modificado.timestamp() if a.modificado else 0
        if m := _RE_AVATAR.search(caminho):
            jid, chave = m.group(2).lower().replace("@c.us", "@s.whatsapp.net"), (not m.group(1), mod, 0)
        elif m := _RE_IOS.search(caminho):
            jid = f"{m.group(2)}-{m.group(3)}@g.us" if m.group(3) else f"{m.group(2)}@s.whatsapp.net"
            # a troca mais recente; .jpg é maior
            chave = (not m.group(1), int(m.group(4)), m.group(5).lower() == "jpg", mod)
        else:
            if (m := _RE_TITULAR.search(caminho)) and (titular is None or titular[0] < (not m.group(1))):
                titular = (not m.group(1), a)
            continue
        if jid not in por_jid or chave > por_jid[jid][0]:
            por_jid[jid] = (chave, a)
    return sorted((j, a) for j, (_c, a) in por_jid.items()), titular[1] if titular else None


_RE_PUSH_NAME = re.compile(r'<string name="push_name">([^<]*)</string>')


def push_name(zf: zipfile.ZipFile, rel: Relatorio, eu: Arquivo) -> str | None:
    """Nome de exibição do titular no aplicativo de onde veio o me.jpg (Android: ``shared_prefs/startup_prefs.xml``
    na mesma pasta do aplicativo)."""
    base = re.sub(r"/(?:f|files)/me\.jpg$", "/shared_prefs/startup_prefs.xml", rel.caminho_logico(eu.caminho))
    for a in rel.arquivos.values():
        if a.local and not a.tar and rel.caminho_logico(a.caminho) == base:
            try:
                texto = zf.read(a.local).decode("utf-8", "replace")
            except KeyError:
                return None
            m = _RE_PUSH_NAME.search(texto)
            return html.unescape(m.group(1)).strip() or None if m else None
    return None


def _jid_titular(conn: sqlite3.Connection, fonte_id: int, nome: str | None = None) -> tuple[str | None, bool]:
    """(conta do WhatsApp desta fonte, se foi escolhida pelo nome). Única: ela. Mais de uma: a de nome igual ao
    ``nome`` (push_name do aplicativo), se só uma bater."""
    contas = conn.execute(
        "SELECT DISTINCT ct.numero, ct.nome FROM contas ct JOIN audios a ON a.conta_id = ct.id "
        "WHERE a.fonte_id = ? AND ct.app = 'whatsapp' AND ct.numero GLOB '[0-9]*'",
        (fonte_id,),
    ).fetchall()
    if len(contas) == 1:
        return f"{contas[0][0]}@s.whatsapp.net", False
    iguais = [n for n, nm in contas if nome and (nm or "").strip().casefold() == nome.casefold()]
    return (f"{iguais[0]}@s.whatsapp.net", True) if len(iguais) == 1 else (None, False)


def gravar_fotos(
    conn: sqlite3.Connection,
    zf: zipfile.ZipFile,
    rel: Relatorio,
    fonte_id: int,
    pasta_midia: Path | None,
    tars: Tars | None = None,
) -> ResultadoFotos:
    """Copia e registra as fotos de perfil da fonte (substitui as já registradas dela). Sem commit."""
    from kinsight.ingest.ufdr_ingestao import copiar_do_zip

    res = ResultadoFotos()
    fotos, eu = candidatas(rel)
    nome = push_name(zf, rel, eu) if eu is not None else None
    jid_titular, pelo_nome = _jid_titular(conn, fonte_id, nome)
    res.titular_por_nome = nome if pelo_nome else None
    lista: list[tuple[str, int, Arquivo]] = [(jid, int(jid == jid_titular), a) for jid, a in fotos]
    res.titular = any(t for _j, t, _a in lista)
    if eu is not None:
        jid = jid_titular
        if jid:
            lista = [x for x in lista if x[0] != jid] + [(jid, 1, eu)]  # me.jpg (maior) no lugar da miniatura
            res.titular = True
        else:
            res.avisos.append(
                "Foto do titular (me.jpg) sem conta do WhatsApp única na fonte (nem pelo nome de exibição): não usada."
            )
    res.no_relatorio = len(lista)
    conn.execute("DELETE FROM fotos_perfil WHERE fonte_id = ?", (fonte_id,))
    for jid, titular, a in lista:
        local, ok = copiar_do_zip(zf, a, pasta_midia, tars) if pasta_midia is not None else (None, None)
        if local is None:
            res.sem_arquivo += 1
        if ok == 0:
            res.hash_divergente += 1
        conn.execute(
            "INSERT INTO fotos_perfil(fonte_id, app, chave, titular, caminho_origem, membro, origem_id, sha256, "
            "tamanho, modificado_em, estado_origem, arquivo_local, hash_ok) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                fonte_id,
                "whatsapp",
                jid,
                titular,
                a.caminho,
                a.membro,
                a.id,
                a.sha256,
                a.tamanho,
                a.modificado.strftime("%Y-%m-%dT%H:%M:%SZ") if a.modificado else None,
                "Deleted" if a.apagado else "Intact",
                local,
                ok,
            ),
        )
        res.gravadas += 1
    return res


def importar_de_ufdr(conn: sqlite3.Connection, caminho: str | Path, fonte_id: int, pasta_midia: Path) -> ResultadoFotos:
    """Fotos de uma fonte UFDR já importada (relê o relatório; não toca nas mensagens)."""
    from kinsight.ingest.ufdr import ler_relatorio
    from kinsight.ingest.ufdr_ingestao import conteudo_tars

    with zipfile.ZipFile(caminho) as zf:
        rel = ler_relatorio(zf)
        with conteudo_tars(zf, rel, pasta_midia) as tars:
            return gravar_fotos(conn, zf, rel, fonte_id, pasta_midia, tars)


# ─── Consulta ────────────────────────────────────────────────────────────────


def mapa(conn: sqlite3.Connection) -> dict[str, int]:
    """Identificador → id da foto: o jid e, para pessoas, também o telefone (dígitos com DDI). Com a mesma
    pessoa em mais de uma fonte, vale a foto modificada por último."""
    out: dict[str, int] = {}
    for r in conn.execute(
        "SELECT id, chave FROM fotos_perfil WHERE arquivo_local IS NOT NULL ORDER BY coalesce(modificado_em, ''), id"
    ):
        out[r["chave"]] = r["id"]
        if tel := telefone_do_id(r["chave"]):
            out[tel] = r["id"]
    return out


def resumo(conn: sqlite3.Connection, fonte_id: int) -> dict:
    r = conn.execute(
        """SELECT count(*) AS fotos, coalesce(sum(arquivo_local IS NOT NULL), 0) AS com_arquivo,
                               coalesce(sum(hash_ok = 0), 0) AS hash_divergente, coalesce(max(titular), 0) AS titular
                        FROM fotos_perfil WHERE fonte_id = ?""",
        (fonte_id,),
    ).fetchone()
    return dict(r)
