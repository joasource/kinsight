"""Grava no caso o que se leu do retorno da Apple: conta iCloud, conversas, itens (tabela ``audios``) e anexos."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import PurePosixPath
from zoneinfo import ZoneInfo

from kinsight.hashes import MANTER_MD5
from kinsight.ingest.paths import uf_from_number

ORIGEM = "apple"


def _j(obj) -> str | None:
    obj = {k: v for k, v in obj.items() if v not in (None, "", [], {})} if isinstance(obj, dict) else obj
    return json.dumps(obj, ensure_ascii=False, default=str) if obj else None


class GravadorApple:
    # o retorno do Google (ingest/google/gravador.py) grava do mesmo jeito, só com outros nomes
    origem = ORIGEM
    decodificador = "apple"
    prefixo = "icloud"

    def __init__(self, conn: sqlite3.Connection, fonte_id: int, alvo: str, conta: dict, tz: ZoneInfo):
        self.conn, self.fonte_id, self.alvo, self.tz = conn, fonte_id, alvo, tz
        self.apple_id = (conta.get("apple_id") or "").strip().lower() or None
        self.conta_info = conta
        self.telefones = {"".join(c for c in t if c.isdigit()) for t in conta.get("telefones") or []} - {""}
        self._conta: int | None = None
        self._conversas: dict[tuple[int, str], int] = {}
        self._contas_wa: dict[str, int] = {}

    def esquecer_cache(self) -> None:
        """Depois de um rollback: contas e conversas criadas na transação sumiram do banco, e o SQLite reaproveita os
        ids. Sem esquecer, o item seguinte cairia na conversa de outra pessoa."""
        self._conta = None
        self._conversas.clear()
        self._contas_wa.clear()

    # conta ────────────────────────────────────────────────────────────────────
    def conta_id(self) -> int:
        """``icloud:<Apple ID>``: o padrão ``<app>:<id>`` dos aplicativos que não são telefone. O mesmo Apple ID em
        duas fontes é uma conta só. Os telefones da conta ficam em ``fontes.parametros``, não viram conta."""
        if self._conta is None:
            numero = f"{self.prefixo}:{self.apple_id or 'alvo-' + self.alvo}"
            self.conn.execute(
                "INSERT INTO contas(numero, email, codigo, app, nome) VALUES (?,?,?,?,?) ON CONFLICT(numero) DO UPDATE "
                "SET email = coalesce(contas.email, excluded.email), "
                "codigo = coalesce(contas.codigo, excluded.codigo), app = coalesce(contas.app, excluded.app), "
                "nome = coalesce(contas.nome, excluded.nome)",
                (numero, self.apple_id, self.conta_info.get("ds_id"), self.prefixo, self.conta_info.get("nome")),
            )
            self._conta = self.conn.execute("SELECT id FROM contas WHERE numero = ?", (numero,)).fetchone()[0]
        return self._conta

    def conta_whatsapp(self, telefone: str) -> int:
        """Conta do WhatsApp pelo telefone (``contas.numero`` = só dígitos, a convenção do UFDR): se o mesmo celular
        também veio num UFDR, a conta e as conversas se juntam e a deduplicação por SHA-256 entre fontes funciona."""
        if telefone not in self._contas_wa:
            self.conn.execute(
                "INSERT INTO contas(numero, app) VALUES (?, 'whatsapp') ON CONFLICT(numero) DO UPDATE SET "
                "app = coalesce(contas.app, excluded.app)",
                (telefone,),
            )
            self._contas_wa[telefone] = self.conn.execute(
                "SELECT id FROM contas WHERE numero = ?", (telefone,)
            ).fetchone()[0]
        return self._contas_wa[telefone]

    def conversa(
        self,
        jid: str,
        nome: str | None,
        *,
        app: str,
        tipo: str = "avulso",
        numero: str | None = None,
        conta: int | None = None,
        notas: str | None = None,
    ) -> int:
        """``numero`` (telefone, só dígitos) é o que o cruzamento e a rede usam para ligar esta conversa à do mesmo
        número em outro aplicativo ou aparelho (como o UFDR faz). ``conta``: outra conta que não a do iCloud (as
        mídias do WhatsApp ficam na conta do telefone)."""
        conta = conta or self.conta_id()
        if (conta, jid) not in self._conversas:
            self.conn.execute(
                "INSERT INTO conversas(conta_id, jid, tipo, app, nome, numero, uf, notas) VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(conta_id, jid) DO UPDATE SET nome = coalesce(excluded.nome, conversas.nome), "
                "app = coalesce(conversas.app, excluded.app), numero = coalesce(conversas.numero, excluded.numero), "
                "uf = coalesce(conversas.uf, excluded.uf), notas = coalesce(conversas.notas, excluded.notas)",
                (conta, jid, tipo, app, nome, numero, uf_from_number(numero) if numero else None, notas),
            )
            self._conversas[(conta, jid)] = self.conn.execute(
                "SELECT id FROM conversas WHERE conta_id = ? AND jid = ?", (conta, jid)
            ).fetchone()[0]
        return self._conversas[(conta, jid)]

    # itens ────────────────────────────────────────────────────────────────────
    def item(
        self,
        *,
        origem_id: str,
        zip_nome: str,
        membro: str,
        tipo: str,
        app: str,
        conversa_id: int,
        nome: str,
        texto: str | None,
        ts: datetime | None,
        ts_fonte: str,
        remetente: str | None = None,
        remetente_nome: str | None = None,
        de_titular: int | None = None,
        deleted: int = 0,
        estado_origem: str | None = None,
        sha256: str | None = None,
        md5: str | None = None,
        tamanho: int | None = None,
        msg_uid: str | None = None,
        status_msg: str | None = None,
        detalhes: dict | None = None,
        conta_id: int | None = None,
        contentor: tuple[int, int, int] | None = None,
        contentor_membro: str | None = None,
        ext: str | None = None,
    ) -> int:
        """``contentor`` = (zip em ``fonte_arquivos``, deslocamento, tamanho): só o item de áudio guarda o arquivo
        aqui (v36); os demais tipos o guardam num anexo (``anexo_no_zip``), que o OCR, a visão e os rostos leem."""
        vals = dict(
            fonte_id=self.fonte_id,
            nome=nome[:300],
            ext=ext or PurePosixPath(membro).suffix.lstrip(".").lower() or None,
            sha256=sha256,
            md5=md5,
            # O SHA-256 vem da leitura de um zip que acabou de ser conferido contra o cadastro (zip que não bate não
            # grava nada): é o mesmo "a cópia confere com o registrado" do UFDR, e a Integridade conta como conferido.
            hash_ok=1 if sha256 else None,
            tamanho=tamanho,
            path=membro,
            conta_id=conta_id or self.conta_id(),
            conversa_id=conversa_id,
            origem=self.origem,
            container=zip_nome,
            ts_utc=ts.strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None,
            ts_epoch=int(ts.timestamp()) if ts else None,
            ts_local=ts.astimezone(self.tz).strftime("%Y-%m-%d %H:%M:%S") if ts else None,
            ts_fonte=ts_fonte if ts else "desconhecida",
            deleted=deleted,
            carved=0,
            tipo=tipo,
            app=app,
            origem_id=origem_id,
            msg_uid=msg_uid,
            remetente=remetente,
            remetente_nome=remetente_nome,
            de_titular=de_titular,
            texto=texto,
            status_msg=status_msg,
            decodificador=self.decodificador,
            estado_origem=estado_origem,
            detalhes=_j(detalhes or {}),
            contentor_id=contentor[0] if contentor else None,
            contentor_offset=contentor[1] if contentor else None,
            contentor_tamanho=contentor[2] if contentor else None,
            contentor_membro=contentor_membro,
        )
        cols = ", ".join(vals)
        upd = ", ".join(
            f"{c} = {MANTER_MD5}" if c == "md5" else f"{c} = excluded.{c}"
            for c in vals
            if c not in ("fonte_id", "origem_id")
        )
        return self.conn.execute(
            f"INSERT INTO audios({cols}) VALUES ({', '.join('?' * len(vals))}) "
            f"ON CONFLICT(fonte_id, origem_id) WHERE origem_id IS NOT NULL DO UPDATE SET {upd} RETURNING id",
            tuple(vals.values()),
        ).fetchone()[0]

    def anexo_no_zip(
        self,
        item_id: int,
        seq: int,
        *,
        nome: str,
        tipo: str,
        mime: str | None,
        tamanho: int,
        sha256: str,
        md5: str | None = None,
        membro: str,
        contentor_id: int,
        deslocamento: int,
        vinculo: str,
        origem_id: str,
    ) -> None:
        """Anexo que continua dentro do zip: ``abrir_anexo`` o lê pelo deslocamento, sem extrair."""
        self.conn.execute(
            "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, tamanho, sha256, md5, hash_ok, membro, contentor_id, "
            "contentor_offset, contentor_tamanho, vinculo, origem_id) VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?,?,?) "
            "ON CONFLICT(audio_id, seq) DO UPDATE SET tipo=excluded.tipo, nome=excluded.nome, mime=excluded.mime, "
            "md5=coalesce(excluded.md5, anexos.md5), hash_ok=1, membro=excluded.membro, "
            "contentor_id=excluded.contentor_id, contentor_offset=excluded.contentor_offset, "
            "contentor_tamanho=excluded.contentor_tamanho, vinculo=excluded.vinculo, origem_id=excluded.origem_id",
            (
                item_id,
                seq,
                tipo,
                nome,
                mime,
                tamanho,
                sha256,
                md5,
                membro,
                contentor_id,
                deslocamento,
                tamanho,
                vinculo,
                origem_id,
            ),
        )

    def anexo_na_parte(
        self,
        item_id: int,
        seq: int,
        *,
        nome: str,
        tipo: str,
        mime: str | None,
        tamanho: int,
        sha256: str,
        md5: str | None = None,
        membro: str,
        contentor_id: int,
        eml_deslocamento: int,
        eml_tamanho: int,
        parte: int,
        origem_id: str,
    ) -> None:
        """Anexo de e-mail: o dado está em base64 dentro do ``.eml``, que fica no zip. Guarda onde está o ``.eml`` e
        qual parte decodificar; ``abrir_anexo`` decodifica e confere o SHA-256. Regrava no lugar (UNIQUE audio_id+seq)
        para a reexecução não perder a extração (OCR, PDF, visão) já feita sobre o anexo."""
        self.conn.execute(
            "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, tamanho, sha256, md5, hash_ok, membro, contentor_id, "
            "contentor_offset, contentor_tamanho, contentor_parte, vinculo, origem_id) "
            "VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?,?,'email',?) "
            "ON CONFLICT(audio_id, seq) DO UPDATE SET tipo=excluded.tipo, nome=excluded.nome, mime=excluded.mime, "
            "tamanho=excluded.tamanho, sha256=excluded.sha256, "
            "md5=coalesce(excluded.md5, CASE WHEN anexos.sha256 IS excluded.sha256 THEN anexos.md5 END), hash_ok=1, "
            "membro=excluded.membro, contentor_id=excluded.contentor_id, contentor_offset=excluded.contentor_offset, "
            "contentor_tamanho=excluded.contentor_tamanho, contentor_parte=excluded.contentor_parte, "
            "vinculo='email', origem_id=excluded.origem_id",
            (
                item_id,
                seq,
                tipo,
                nome,
                mime,
                tamanho,
                sha256,
                md5,
                membro,
                contentor_id,
                eml_deslocamento,
                eml_tamanho,
                str(parte),
                origem_id,
            ),
        )

    def limpar_anexos_alem(self, item_id: int, ultimo_seq: int) -> None:
        """Reexecução: anexos que o e-mail já não tem (seq acima do último) saem."""
        self.conn.execute("DELETE FROM anexos WHERE audio_id = ? AND seq > ?", (item_id, ultimo_seq))
