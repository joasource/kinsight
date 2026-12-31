"""Gravação do UFDR: o item (tabela audios), a referência de origem e os anexos."""

from __future__ import annotations

from datetime import datetime
from pathlib import PurePosixPath

from kinsight.hashes import MANTER_MD5, limpar_anexos_trocados, md5_dos_anexos
from kinsight.ingest.ufdr import (
    Arquivo,
)

from ..comum import _ident, _iso, _j, tipo_anexo
from .base import _Base


class _Itens(_Base):
    # itens ────────────────────────────────────────────────────────────────────
    def origem(self, model_id: str) -> list[dict]:
        out = []
        for n in self.rel.origens.get(model_id, []):
            arq = self.rel.arquivos.get(n.get("id") or "")
            d = {
                "arquivo": arq.caminho if arq else n.get("path") or None,
                "tabela": n.get("tableName") or None,
                "offset": n.get("offset") or None,
            }
            if any(d.values()):
                out.append(d)
        return out

    def item(
        self,
        *,
        tipo: str,
        app: str,
        conta_id: int,
        conversa_id: int,
        m: dict,
        ts: datetime | None,
        nome: str,
        texto: str | None,
        remetente: dict | None,
        de_titular: int | None,
        msg_uid: str | None,
        detalhes: dict,
        arquivo: tuple[Arquivo | None, str | None, str | None] = (None, None, None),
        resposta_uid: str | None = None,
        encaminhada: int | None = None,
        status_msg: str | None = None,
        dec: str = "nativo",
    ) -> int:
        estado = m["_attrs"].get("deleted_state")
        a, local, _ = arquivo
        ok = self.extraidos.get(a.membro, (None, None))[1] if a and a.membro else None
        ext = PurePosixPath(nome).suffix.lstrip(".").lower() or None
        detalhes = {k: v for k, v in (detalhes | {"origem": self.origem(m["_id"])}).items() if v}
        self.res.sem_horario += ts is None
        self.res.apagadas += estado in ("Deleted", "Trash")
        vals = dict(
            fonte_id=self.fonte_id,
            nome=nome,
            ext=ext,
            sha256=a.sha256 if a else None,
            md5=a.md5 if a else None,
            tamanho=a.tamanho if a else None,
            path=a.caminho if a else None,
            conta_id=conta_id,
            conversa_id=conversa_id,
            origem="ufdr",
            ts_utc=_iso(ts),
            ts_epoch=int(ts.timestamp()) if ts else None,
            ts_local=ts.astimezone(self.tz).strftime("%Y-%m-%d %H:%M:%S") if ts else None,
            ts_fonte="mensagem" if ts else "desconhecida",
            status_transcricao=("pendente" if local else "sem_arquivo") if tipo == "audio" else None,
            deleted=int(estado in ("Deleted", "Trash")),
            carved=0,
            arquivo_local=local,
            hash_ok=ok,
            tipo=tipo,
            app=app,
            origem_id=m["_id"],
            msg_uid=msg_uid,
            remetente=_ident(remetente),
            remetente_nome=(remetente or {}).get("Name"),
            de_titular=de_titular,
            texto=texto,
            status_msg=status_msg,
            resposta_uid=resposta_uid,
            encaminhada=encaminhada,
            decodificador=dec,
            estado_origem=estado,
            detalhes=_j(detalhes),
        )
        cols = ", ".join(vals)
        upd = ", ".join(f"{c} = excluded.{c}" for c in vals if c not in ("fonte_id", "origem_id", "status_transcricao"))
        upd = upd.replace(
            "md5 = excluded.md5",
            f"md5 = {MANTER_MD5}",
        )
        # outro caminho pode ser outro arquivo (extração sem hash): o formato é lido de novo (formatos.py)
        upd += ", fmt = CASE WHEN audios.arquivo_local IS excluded.arquivo_local THEN audios.fmt END"
        row = self.conn.execute(
            f"INSERT INTO audios({cols}) VALUES ({', '.join('?' * len(vals))}) "
            f"ON CONFLICT(fonte_id, origem_id) WHERE origem_id IS NOT NULL DO UPDATE SET {upd} RETURNING id",
            tuple(vals.values()),
        ).fetchone()
        self.res.por_tipo[tipo] = self.res.por_tipo.get(tipo, 0) + 1
        self.res.por_app[app] = self.res.por_app.get(app, 0) + 1
        return row[0]

    def anexos(self, item_id: int, lista: list[tuple[dict, Arquivo | None, str | None]]) -> None:
        md5_de = md5_dos_anexos(self.conn, item_id)
        limpar_anexos_trocados(
            self.conn,
            item_id,
            {s: (a.sha256, a.tamanho) if a else (None, None) for s, (_, a, _) in enumerate(lista, 1)},
        )
        for seq, (an, a, vinculo) in enumerate(lista, 1):
            local, ok = self.extrair(a) if a else (None, None)
            nome = (PurePosixPath(a.caminho).name if a else None) or an.get("Filename")
            self.conn.execute(
                "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, tamanho, sha256, md5, caminho_origem, membro, "
                "arquivo_local, hash_ok, vinculo, url, origem_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(audio_id, seq) DO UPDATE SET tipo=excluded.tipo, nome=excluded.nome, mime=excluded.mime, "
                "md5=excluded.md5, caminho_origem=excluded.caminho_origem, membro=excluded.membro, "
                "arquivo_local=excluded.arquivo_local, hash_ok=excluded.hash_ok, vinculo=excluded.vinculo, "
                "url=excluded.url, origem_id=excluded.origem_id",
                (
                    item_id,
                    seq,
                    tipo_anexo(an.get("ContentType"), nome, an.get("URL"), a is not None),
                    nome,
                    an.get("ContentType"),
                    a.tamanho if a else None,
                    a.sha256 if a else None,
                    (a.md5 or md5_de.get(a.sha256)) if a else None,
                    a.caminho if a else None,
                    a.membro if a else None,
                    local,
                    ok,
                    vinculo,
                    an.get("URL"),
                    an["_id"],
                ),
            )
            self.res.anexos += 1
            self.res.anexos_localizados += local is not None
            self.res.anexos_hash_divergente += ok == 0
            chave = vinculo or "nao_localizado"
            self.res.por_vinculo[chave] = self.res.por_vinculo.get(chave, 0) + 1
