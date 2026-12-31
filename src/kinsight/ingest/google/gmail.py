"""Gmail do retorno do Google: um item por e-mail (como o MAIL da Apple), anexos pelo intervalo no mbox, lixeira,
apagados definitivamente (``Deleted.mbox``) e as ações com IP do usuário em ``acessos_conta``.

Cada mbox é lido numa passada (índice de 2º nível, SHA-256/SHA-512, corte dos e-mails) e registrado em
``fonte_arquivos`` na mesma transação dos itens: mbox registrado é mbox lido, e reler a fonte o pula."""

from __future__ import annotations

import csv
import email.parser
import email.policy
import hashlib
import json
import sqlite3
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

from kinsight.db import now_iso, transaction
from kinsight.emails import indexar
from kinsight.ingest.apple.itens import fechar_itens
from kinsight.ingest.apple.itens.formatos import ler_email
from kinsight.ingest.google import acesso, leitura, mbox, mensagens
from kinsight.ingest.google.gravador import GravadorGoogle
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

ESTADO_LIXEIRA = "Lixeira"
ESTADO_APAGADO = "Apagado definitivamente"
ESTADO_SPAM = "Spam"

ROTULOS = {
    "Inbox": "Caixa de entrada",
    "Sent": "Enviados",
    "Draft": "Rascunhos",
    "Drafts": "Rascunhos",
    "Trash": "Lixeira",
    "Spam": "Spam",
    "Archived": "Arquivado",
    "Important": "Importante",
    "Starred": "Com estrela",
    "Unread": "Não lido",
    "Opened": "Aberto",
}
CATEGORIAS = {
    "Category Personal": "Pessoal",
    "Category Promotions": "Promoções",
    "Category Updates": "Atualizações",
    "Category Social": "Social",
    "Category Forums": "Fóruns",
    "Category Purchases": "Compras",
}
# a "pasta" da exportação, que também vem nos rótulos
_PASTAS = {"All mail Including Spam and Trash", "Deleted"}


@dataclass
class ResultadoGmail:
    mboxes: int = 0  # lidos agora
    pulados: int = 0  # já lidos antes
    emails: int = 0  # itens novos
    repetidos: int = 0  # o mesmo e-mail na parte repetida: só a segunda origem
    alterados: int = 0  # mesmo server_id com conteúdo diferente: item próprio
    anexos: int = 0
    acoes: int = 0  # ações com IP do usuário gravadas agora
    itens: int = 0
    recusados: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return dict(self.__dict__)


def _abrir(r: sqlite3.Row, pasta_caso: Path) -> acesso.Leitor:
    return acesso.abrir_interno(r["zip_caminho"], r["zip_nome"], pasta_caso, r["sha512"])


def _informacoes(
    conn: sqlite3.Connection, fonte_id: int, pasta_caso: Path, res: ResultadoGmail, tick: Callable[[str], None]
) -> tuple[dict[str, dict], bool]:
    """``server_id`` → dados do MessageInformation (com ``arquivo_id``), e se a conta tem o arquivo no retorno."""
    saida: dict[str, dict] = {}
    tem = False
    for r in leitura.internos_conferidos(conn, fonte_id, "Mail", res.recusados, "MessageInformation"):
        try:
            with _abrir(r, pasta_caso) as f, zipfile.ZipFile(f) as z:
                # na ordem em que estão no zip: o leitor só avança
                for n, info in enumerate(sorted(z.infolist(), key=lambda i: i.header_offset)):
                    if not info.filename.lower().endswith(".json"):
                        continue
                    tem = True
                    if n % 500 == 0:
                        tick(r["zip_nome"])
                    try:
                        lidos = mensagens.objetos(z.read(info).decode("utf-8-sig"))
                        for par in filter(None, map(mensagens.interpretar, lidos)):
                            saida.setdefault(par[0], par[1] | {"arquivo_id": r["id"]})
                    except (ValueError, AttributeError, TypeError) as e:
                        res.avisos.append(f"{r['zip_nome']}: {info.filename} não lido ({e})")
        except leitura.ERROS as e:
            res.recusados.append(f"{r['zip_nome']}: {e}")
    return saida, tem


def _rotulos(cabecalho: str) -> list[str]:
    try:
        return [x.strip() for x in next(csv.reader([cabecalho], skipinitialspace=True), []) if x.strip()]
    except csv.Error:
        return [x.strip() for x in cabecalho.split(",") if x.strip()]


def _cabecalhos(dados: bytes) -> tuple[list[str], str | None]:
    """(rótulos, thread) do e-mail."""
    msg = email.parser.BytesHeaderParser(policy=email.policy.default).parsebytes(dados)

    def cab(nome: str) -> str:
        try:
            return " ".join(str(msg[nome] or "").split())
        except Exception:  # cabeçalho malformado
            return ""

    return _rotulos(cab("X-Gmail-Labels")), cab("X-GM-THRID") or None


def _existentes(conn: sqlite3.Connection, fonte_id: int) -> dict[str, list[tuple[int, str]]]:
    """``server_id`` → itens do Gmail já gravados na fonte (id, SHA-256)."""
    saida: dict[str, list[tuple[int, str]]] = {}
    for r in conn.execute(
        "SELECT id, sha256, json_extract(detalhes, '$.gmail.server_id') AS sid FROM audios "
        "WHERE fonte_id = ? AND app = 'email' AND origem = 'google' ORDER BY id",
        (fonte_id,),
    ):
        if r["sid"]:
            saida.setdefault(r["sid"], []).append((r["id"], r["sha256"]))
    return saida


def _outra_origem(conn: sqlite3.Connection, item_id: int, origem: dict) -> None:
    d = json.loads(conn.execute("SELECT detalhes FROM audios WHERE id = ?", (item_id,)).fetchone()[0] or "{}")
    if origem not in d.setdefault("origem", []):
        d["origem"].append(origem)
        conn.execute("UPDATE audios SET detalhes = ? WHERE id = ?", (json.dumps(d, ensure_ascii=False), item_id))


@dataclass
class _Mbox:
    g: GravadorGoogle
    interno: sqlite3.Row
    externo_nome: str
    info: zipfile.ZipInfo
    linha_id: int
    mi: dict[str, dict]
    existentes: dict[str, list[tuple[int, str]]]
    res: ResultadoGmail
    emails: int = 0
    repetidos: int = 0
    calcular_hashes: bool = False
    alterados: int = 0

    def gravar(self, m: mbox.Email) -> None:
        g, membro, nome_interno = self.g, self.info.filename, self.interno["zip_nome"]
        sha = hashlib.sha256(m.dados).hexdigest().upper()
        md5 = hashlib.md5(m.dados, usedforsecurity=False).hexdigest().upper() if self.calcular_hashes else None
        origem = {
            "arquivo": f"{self.externo_nome} › {nome_interno} › {membro}",
            "tabela": None,
            "offset": f"bytes {m.inicio}–{m.inicio + len(m.dados)}",
        }
        antes = self.existentes.get(m.server_id, [])
        igual = next((i for i, s in antes if s == sha), None)
        if igual is not None:
            _outra_origem(g.conn, igual, origem)
            self.repetidos += 1
            return
        origem_id = f"{nome_interno}:{membro}#{m.server_id}"
        if antes:
            self.alterados += 1
            origem_id += f"#{len(antes) + 1}"
            self.res.avisos.append(
                f"{nome_interno}: o e-mail {m.server_id} aparece com conteúdo diferente (item próprio)"
            )

        em = ler_email(m.dados, com_md5=self.calcular_hashes)
        rotulos, thread = _cabecalhos(m.dados)
        info = self.mi.get(m.server_id) or {}
        marcas = info.get("datas") or {}
        apagado = PurePosixPath(membro).name.lower() == "deleted.mbox"
        lixeira = "Trash" in rotulos
        estado = (
            ESTADO_APAGADO if apagado else ESTADO_LIXEIRA if lixeira else ESTADO_SPAM if "Spam" in rotulos else None
        )
        proprio = g.apple_id  # o e-mail da conta
        enviado = bool({"Sent", "Draft", "Drafts"} & set(rotulos))
        titular = 1 if enviado or (proprio and em.remetente == proprio) else 0
        if titular:
            outro = next((a for a in em.para + em.cc if a != proprio), None) or (em.para + em.cc or [None])[0]
        else:
            outro = em.remetente
        conversa = g.conversa(
            f"mail:{outro or '(sem endereço)'}",
            (em.remetente_nome if not titular and em.remetente_nome else outro),
            app="email",
            tipo="individual",
        )
        assunto = em.assunto or "(sem assunto)"
        corpo = f"Assunto: {assunto}\n\n{em.corpo}".strip() if em.corpo else f"Assunto: {assunto}"
        ts = em.data or m.data
        if ts is None and info.get("criado"):
            ts = datetime.fromisoformat(info["criado"])
        categoria = next((CATEGORIAS[r] for r in rotulos if r in CATEGORIAS), None)
        gmail = {
            "server_id": m.server_id,
            "thread": thread,
            "categoria": categoria,
            "rotulos": [ROTULOS.get(r, r) for r in rotulos if r not in CATEGORIAS and r not in _PASTAS],
            "datas": marcas,
            "criado": info.get("criado"),
            "modificado": info.get("modificado"),
            "read_ts": info.get("read_ts"),
            "entrega": info.get("entrega"),
            "historico": info.get("historico"),
            "apagado_em": marcas.get("apagado" if apagado else "lixeira") if (apagado or lixeira) else None,
            "sem_informacao": None if info else True,
        }
        item = g.item(
            origem_id=origem_id,
            zip_nome=nome_interno,
            membro=membro,
            tipo="texto",
            app="email",
            conversa_id=conversa,
            nome=assunto,
            texto=corpo,
            ts=ts,
            ts_fonte="mensagem",
            remetente=em.remetente,
            remetente_nome=em.remetente_nome,
            de_titular=titular,
            deleted=int(apagado or lixeira),
            estado_origem=estado,
            sha256=sha,
            md5=md5,
            tamanho=len(m.dados),
            msg_uid=em.message_id or f"gmail:{m.server_id}",
            detalhes={
                "para": em.para,
                "cc": em.cc,
                "anexos_do_email": em.anexos,
                "gmail": {k: v for k, v in gmail.items() if v not in (None, "", [], {})},
                "origem": [origem],
            },
        )
        self.existentes.setdefault(m.server_id, []).append((item, sha))
        indexar(g.conn, item, cabecalhos=em, ponteiro=(self.linha_id, m.inicio, len(m.dados)))
        for seq, a in enumerate(em.anexos, 1):
            nome = a["nome"] or f"anexo-{a['indice'] + 1}"
            g.anexo_na_parte(
                item,
                seq,
                nome=nome,
                tipo=tipo_anexo(a["mime"], nome),
                mime=a["mime"],
                tamanho=a["tamanho"],
                sha256=a["sha256"],
                md5=a.get("md5"),
                membro=membro,
                contentor_id=self.linha_id,
                eml_deslocamento=m.inicio,
                eml_tamanho=len(m.dados),
                parte=a["indice"],
                origem_id=f"{origem_id}#anexo{a['indice']}",
            )
            self.res.anexos += 1
        g.limpar_anexos_alem(item, len(em.anexos))
        self.emails += 1


def _pendentes(
    conn: sqlite3.Connection, fonte_id: int, pasta_caso: Path, res: ResultadoGmail
) -> list[tuple[sqlite3.Row, zipfile.ZipInfo]]:
    lidos = {
        r[0]
        for r in conn.execute(
            "SELECT zip_nome FROM fonte_arquivos WHERE fonte_id = ? AND categoria = 'mbox' AND sha512 IS NOT NULL",
            (fonte_id,),
        )
    }
    saida = []
    for r in leitura.internos_conferidos(conn, fonte_id, "Mail", res.recusados, "Messages"):
        try:
            with _abrir(r, pasta_caso) as f:
                for info in mbox.membros_mbox(f):
                    if f"{r['zip_nome']}/{info.filename}" in lidos:
                        res.pulados += 1
                    else:
                        saida.append((r, info))
        except leitura.ERROS as e:
            res.recusados.append(f"{r['zip_nome']}: {e}")
    return saida


def _acoes(conn: sqlite3.Connection, fonte_id: int, conta_id: int, mi: dict[str, dict], res: ResultadoGmail) -> int:
    """Cada ação do histórico com IP do usuário vira um acesso ``tipo='email'``, ligado ao e-mail."""
    itens = _existentes(conn, fonte_id)
    vistos: Counter = Counter()
    linhas, sem_data = [], 0
    for sid in sorted(mi):
        d = mi[sid]
        for h in d.get("historico") or []:
            if not h.get("ip"):
                continue
            if not h.get("data"):
                sem_data += 1
                continue
            acao = f"Gmail: {h['acao']}"
            chave = (h["data"], h["ip"], acao)
            vistos[chave] += 1
            item = itens[sid][0][0] if sid in itens else None
            epoch = int(datetime.fromisoformat(h["data"]).timestamp())
            linhas.append(
                (fonte_id, conta_id, d["arquivo_id"], h["data"], epoch, "email", acao, h["ip"], vistos[chave], item)
            )
    if sem_data:
        res.avisos.append(f"{sem_data} ações do Gmail com IP sem data: ficaram só no e-mail")
    antes = conn.execute("SELECT count(*) FROM acessos_conta WHERE fonte_id = ?", (fonte_id,)).fetchone()[0]
    conn.executemany(
        "INSERT INTO acessos_conta(fonte_id, conta_id, arquivo_id, ts_utc, ts_epoch, tipo, tipo_original, ip, "
        "ocorrencia, item_id) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
        linhas,
    )
    return conn.execute("SELECT count(*) FROM acessos_conta WHERE fonte_id = ?", (fonte_id,)).fetchone()[0] - antes


def marcar_mesmo_email(conn: sqlite3.Connection) -> None:
    """O mesmo Message-ID em contas diferentes do caso: os itens ficam separados (cada conta é uma prova) e cada um
    diz em que outras contas o e-mail está."""
    contas: dict[str, set[str]] = {}
    itens = conn.execute(
        "SELECT a.id, a.msg_uid, k.email, a.origem, "
        "json_extract(a.detalhes, '$.tambem_nas_contas') AS antes FROM audios a JOIN contas k ON k.id = a.conta_id "
        "WHERE a.app = 'email' AND a.msg_uid IS NOT NULL AND a.msg_uid NOT LIKE 'gmail:%' AND k.email IS NOT NULL "
        "ORDER BY a.id"
    ).fetchall()
    for r in itens:
        contas.setdefault(r["msg_uid"], set()).add(r["email"])
    for r in itens:
        outras = sorted(contas[r["msg_uid"]] - {r["email"]}) if r["origem"] == "google" else []
        antes = json.loads(r["antes"]) if r["antes"] else []
        if outras == antes:
            continue
        if outras:
            conn.execute(
                "UPDATE audios SET detalhes = json_set(coalesce(detalhes, '{}'), '$.tambem_nas_contas', json(?)) "
                "WHERE id = ?",
                (json.dumps(outras), r["id"]),
            )
        else:
            conn.execute(
                "UPDATE audios SET detalhes = json_remove(detalhes, '$.tambem_nas_contas') WHERE id = ?", (r["id"],)
            )


def resumo(conn: sqlite3.Connection, fonte_id: int) -> dict:
    """Os números do Gmail de uma fonte, pelo que está gravado (cartão, relatório e Integridade)."""
    onde = "FROM audios WHERE fonte_id = ? AND app = 'email' AND origem = 'google'"
    r = conn.execute(
        f"SELECT count(*), coalesce(sum(de_titular), 0), coalesce(sum(estado_origem = ?), 0), "
        f"coalesce(sum(estado_origem = ?), 0), min(ts_utc), max(ts_utc) {onde}",
        (ESTADO_LIXEIRA, ESTADO_APAGADO, fonte_id),
    ).fetchone()
    anexos = conn.execute(f"SELECT count(*) FROM anexos WHERE audio_id IN (SELECT id {onde})", (fonte_id,)).fetchone()
    acoes = conn.execute(
        "SELECT count(*) FROM acessos_conta WHERE fonte_id = ? AND tipo = 'email'", (fonte_id,)
    ).fetchone()
    return {
        "emails": r[0],
        "enviados": r[1],
        "lixeira": r[2],
        "apagados": r[3],
        "inicio": r[4],
        "fim": r[5],
        "anexos": anexos[0],
        "acoes_ip": acoes[0],
    }


def da_fonte(conn: sqlite3.Connection, fonte_id: int) -> dict | None:
    """``resumo`` mais o que a leitura registrou; ``None`` se não há e-mail da fonte."""
    r = resumo(conn, fonte_id)
    if not r["emails"]:
        return None
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    lido = par.get("gmail") or {}
    return r | {
        "sem_informacao": bool(lido.get("sem_informacao")),
        "repetidos": sum(m["repetidos"] for m in lido.get("mboxes") or []),
        "alterados": sum(m["alterados"] for m in lido.get("mboxes") or []),
    }


def ler_gmail(
    conn: sqlite3.Connection,
    fonte_id: int,
    *,
    pasta_caso: Path,
    tz: ZoneInfo,
    gap_min: int,
    calcular_hashes: bool = False,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> ResultadoGmail:
    """Uma transação por mbox (cancelar não perde os prontos). ``progresso(feito, total, nome)`` em bytes de mbox."""
    fonte = conn.execute("SELECT * FROM fontes WHERE id = ? AND tipo = 'google_telematico'", (fonte_id,)).fetchone()
    if fonte is None:
        raise ValueError(f"A fonte #{fonte_id} não é um retorno do Google.")
    par = json.loads(fonte["parametros"] or "{}")
    res = ResultadoGmail()
    pendentes = _pendentes(conn, fonte_id, pasta_caso, res)
    gmail = par.get("gmail") or {}
    informacoes = sorted(
        r["sha512"] for r in leitura.internos_conferidos(conn, fonte_id, "Mail", res.recusados, "MessageInformation")
    )
    # O MessageInformation que chega depois dos mbox traz ações com IP: lê de novo quando muda.
    if not pendentes and gmail.get("acoes_lidas") and gmail.get("informacoes", informacoes) == informacoes:
        _recusas(res, log)
        return res

    total = sum(i.file_size for _, i in pendentes)
    feito = 0

    def tick(nome: str, n: int = 0) -> None:
        if progresso:
            progresso(feito + n, total, nome)

    mi, tem_mi = _informacoes(conn, fonte_id, pasta_caso, res, tick)
    conta = par.get("conta") or {}
    g = GravadorGoogle(conn, fonte_id, str(par.get("gaia") or ""), {"apple_id": par.get("email")}, tz)
    g.conta_info = {"ds_id": par.get("gaia"), "nome": conta.get("nome")}
    existentes = _existentes(conn, fonte_id)
    mboxes = {m["nome"]: m for m in gmail.get("mboxes") or []}

    for interno, info in pendentes:
        nome = f"{interno['zip_nome']}/{info.filename}"
        externo_nome = conn.execute(
            "SELECT zip_nome FROM fonte_arquivos WHERE id = ?", (interno["contentor_pai_id"],)
        ).fetchone()[0]
        conhecidos = {k: list(v) for k, v in existentes.items()}
        try:
            with transaction(conn):
                conn.execute("DELETE FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (fonte_id, nome))
                linha_id = conn.execute(
                    "INSERT INTO fonte_arquivos(fonte_id, zip_nome, zip_caminho, tamanho, categoria, alvo, parte, "
                    "contentor_pai_id) VALUES (?,?,?,?,'mbox',?,?,?)",
                    (
                        fonte_id,
                        nome,
                        interno["zip_caminho"],
                        info.file_size,
                        interno["alvo"],
                        interno["parte"],
                        interno["id"],
                    ),
                ).lastrowid
                um = _Mbox(
                    g, interno, externo_nome, info, linha_id, mi, existentes, res, calcular_hashes=calcular_hashes
                )

                def ao_email(m: mbox.Email, um=um, nome=nome) -> None:
                    tick(nome, m.inicio)
                    um.gravar(m)

                with _abrir(interno, pasta_caso) as f:
                    indice, avisos = mbox.passar(f, info, ao_email)
                mbox.gravar_indice(pasta_caso, indice)
                conn.execute(
                    "UPDATE fonte_arquivos SET sha256 = ?, sha512 = ? WHERE id = ?",
                    (indice.sha256, indice.sha512, linha_id),
                )
        except leitura.ERROS as e:
            res.recusados.append(f"{nome}: {e}")
            existentes = conhecidos
            g.esquecer_cache()
            feito += info.file_size
            continue
        feito += info.file_size
        res.mboxes += 1
        res.emails += um.emails
        res.repetidos += um.repetidos
        res.alterados += um.alterados
        res.avisos += [f"{nome}: {a}" for a in avisos]
        mboxes[nome] = {
            "nome": nome,
            "emails": um.emails,
            "repetidos": um.repetidos,
            "alterados": um.alterados,
            "avisos": avisos,
        }

    with transaction(conn):
        if mi:
            res.acoes = _acoes(conn, fonte_id, g.conta_id(), mi, res)
        marcar_mesmo_email(conn)
        par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0])
        par["gmail"] = {
            "em": now_iso(),
            "mboxes": [mboxes[k] for k in sorted(mboxes)],
            "sem_informacao": not tem_mi,
            "acoes_lidas": True,
            "informacoes": informacoes,
            "recusados": res.recusados,
        }
        conn.execute(
            "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
            (json.dumps(par, ensure_ascii=False), now_iso(), fonte_id),
        )
        fechar_itens(conn, fonte_id, res, gap_min)
    _recusas(res, log)
    return res


def _recusas(res: ResultadoGmail, log: Callable[[str, str], None] | None) -> None:
    res.recusados = list(dict.fromkeys(res.recusados))
    if log:
        for r in res.recusados:
            log(f"Não lido: {r}", "aviso")
