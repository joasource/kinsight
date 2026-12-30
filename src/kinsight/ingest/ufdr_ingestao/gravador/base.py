"""Gravação do UFDR: aparelho, contas, conversas, membros e arquivos."""

from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path
from zoneinfo import ZoneInfo

from kinsight.ingest.paths import classify_jid, uf_from_number
from kinsight.ingest.ufdr import (
    Arquivo,
    IndiceArquivos,
    Relatorio,
    banco_whatsapp,
    telefone_do_id,
    vincular_tars,
)

from ..comum import ResultadoUfdr, _b, _ident
from ..tars import Tars, copiar_do_zip


class _Base:
    def __init__(
        self,
        conn: sqlite3.Connection,
        fonte_id: int,
        zf: zipfile.ZipFile,
        rel: Relatorio,
        pasta_midia: Path | None,
        tz: ZoneInfo,
        res: ResultadoUfdr,
        *,
        calcular_hashes: bool = True,
    ):
        self.conn, self.fonte_id, self.zf, self.rel, self.tz, self.res = conn, fonte_id, zf, rel, tz, res
        self.pasta_midia = pasta_midia
        self.calcular_hashes = calcular_hashes
        membros = set(zf.namelist())
        self.tars = Tars(zf, vincular_tars(rel, membros), pasta_midia)
        self.indice = IndiceArquivos(rel, membros)
        wa = banco_whatsapp(zf, rel)
        self.midias_wa, self.citacoes_wa, self.banco_wa = wa.midias, wa.citacoes, wa.nome
        self.contas: dict[tuple[str, str], int] = {}
        self.conversas: dict[tuple[int, str], int] = {}
        # membro → (arquivo local, hash_ok, sha256, md5)
        self.extraidos: dict[str, tuple[str | None, int | None, str | None, str | None]] = {}
        self.vistos: set[tuple] = set()  # chaves de mensagens do Genie já gravadas
        self.aparelho_id = self._aparelho()

    # aparelho / contas / conversas ────────────────────────────────────────────
    def _aparelho(self) -> str:
        a = self.rel.aparelho()
        return a.get("imei") or a.get("nome") or f"fonte-{self.fonte_id}"

    def conta(self, app: str, identificador: str | None, nome: str | None) -> int:
        """Conta do titular no aplicativo. WhatsApp e telefone: o número (como nas fontes IPED, o que
        junta a mesma conta vista em fontes diferentes); outros aplicativos: "<app>:<id>"."""
        tel = telefone_do_id(identificador)
        if app in ("whatsapp", "telefone", "sms") and tel:
            numero = tel if app == "whatsapp" else f"tel:{tel}"
        elif identificador:
            numero = f"{app}:{identificador}"
        else:
            numero = f"{app}:aparelho:{self.aparelho_id}"  # titular não identificado pela fonte
        chave = (app, numero)
        if chave not in self.contas:
            self.conn.execute(
                "INSERT INTO contas(numero, app, nome) VALUES (?,?,?) ON CONFLICT(numero) DO UPDATE SET "
                "app = coalesce(contas.app, excluded.app), nome = coalesce(contas.nome, excluded.nome)",
                (numero, app, nome),
            )
            self.contas[chave] = self.conn.execute("SELECT id FROM contas WHERE numero = ?", (numero,)).fetchone()[0]
        return self.contas[chave]

    def conversa(
        self,
        conta_id: int,
        conta_num: str | None,
        app: str,
        jid: str,
        *,
        nome: str | None = None,
        n_participantes: int = 0,
        notas: str | None = None,
    ) -> int:
        chave = (conta_id, jid)
        if chave in self.conversas:
            return self.conversas[chave]
        row = self.conn.execute("SELECT id FROM conversas WHERE conta_id = ? AND jid = ?", (conta_id, jid)).fetchone()
        if row:
            cid = row[0]
            self.conn.execute(
                "UPDATE conversas SET app = coalesce(app, ?), nome = coalesce(?, nome) WHERE id = ?", (app, nome, cid)
            )
        else:
            if app == "whatsapp" and (jid.startswith("Status") or jid == "status@broadcast"):
                numero = telefone_do_id(jid.split(":", 1)[-1].strip())
                tipo, uf, nota = "status", None, "Status (stories) do WhatsApp"
            elif jid.startswith("ligacao-grupo:"):
                tipo, numero, uf, nota = "grupo", None, None, "Ligação em grupo"
            elif app == "whatsapp":
                info = classify_jid(jid, conta_num)
                tipo, numero, uf, nota = info.tipo, info.numero, info.uf, info.notas
            else:
                numero = telefone_do_id(jid.removeprefix("tel:"))
                tipo = "grupo" if n_participantes > 2 else "individual"
                uf, nota = (uf_from_number(numero) if numero else None), None
            notas = "; ".join(n for n in (nota, notas) if n) or None
            cid = self.conn.execute(
                "INSERT INTO conversas(conta_id, jid, tipo, numero, uf, notas, app, nome) VALUES (?,?,?,?,?,?,?,?)",
                (conta_id, jid, tipo, numero, uf, notas, app, nome),
            ).lastrowid
        self.conversas[chave] = cid
        return cid

    def membros(self, conversa_id: int, partes: list[dict]) -> None:
        for p in partes:
            ident = _ident(p)
            if not ident:
                continue
            self.conn.execute(
                "INSERT INTO conversa_membros(conversa_id, identificador, telefone, nome, admin, titular, fonte_id) "
                "VALUES (?,?,?,?,?,?,?) ON CONFLICT(conversa_id, identificador) DO UPDATE SET "
                "nome = coalesce(excluded.nome, nome), admin = coalesce(excluded.admin, admin), "
                "titular = coalesce(excluded.titular, titular), "
                # a linha passa a ser do relatório; a situação (ex-membro) vem de novo do banco, logo depois
                "origem = NULL, saiu_em = NULL, como_saiu = NULL",
                (
                    conversa_id,
                    ident,
                    telefone_do_id(ident),
                    p.get("Name"),
                    _b(p.get("IsGroupAdmin")),
                    _b(p.get("IsPhoneOwner")),
                    self.fonte_id,
                ),
            )

    # arquivos ─────────────────────────────────────────────────────────────────
    def localizar(self, anexo: dict, msg_uid: str | None, app: str) -> tuple[Arquivo | None, str | None]:
        a = self.indice.pelo_id(anexo["_attrs"].get("file_id"))
        if a:
            return a, "file_id"
        if app == "whatsapp" and msg_uid:
            for rel in self.midias_wa.get(msg_uid, []):
                a = self.indice.pelo_sufixo(rel)
                if a:
                    return a, self.banco_wa
        a = self.indice.pelo_nome(anexo.get("Filename"))
        if a:
            return a, "nome"
        return None, None

    def extrair(self, a: Arquivo) -> tuple[str | None, int | None]:
        """Copia o arquivo do UFDR para a pasta do caso e confere o SHA-256 (uma vez por arquivo)."""
        if not a.membro or self.pasta_midia is None:
            return None, None
        if a.membro not in self.extraidos:
            local, ok = copiar_do_zip(
                self.zf,
                a,
                self.pasta_midia,
                self.tars,
                calcular_md5=self.calcular_hashes,
            )
            self.extraidos[a.membro] = (local, ok, a.sha256, a.md5)
            return local, ok
        local, ok, sha, md5 = self.extraidos[a.membro]
        if not a.sha256 and sha:
            a.sha256 = sha
        if not a.md5 and md5:
            a.md5 = md5
        return local, ok
