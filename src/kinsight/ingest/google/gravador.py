"""Grava o que se leu do retorno do Google como a Apple grava, com a conta ``google:<email>``."""

from __future__ import annotations

from kinsight.ingest.apple.itens.gravador import GravadorApple


class GravadorGoogle(GravadorApple):
    origem = "google"
    decodificador = "google"
    prefixo = "google"

    def anexo_no_membro(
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
        vinculo: str,
        origem_id: str,
    ) -> None:
        """Arquivo que é um membro do zip interno (``contentor_id``): lido no lugar, sem extrair. Regrava no lugar
        (UNIQUE audio_id+seq) para a reexecução não perder o que já se extraiu dele."""
        self.conn.execute(
            "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, tamanho, sha256, md5, hash_ok, membro, contentor_id, "
            "contentor_offset, contentor_tamanho, contentor_membro, vinculo, origem_id) "
            "VALUES (?,?,?,?,?,?,?,?,1,?,?,0,?,?,?,?) "
            "ON CONFLICT(audio_id, seq) DO UPDATE SET tipo=excluded.tipo, nome=excluded.nome, mime=excluded.mime, "
            "tamanho=excluded.tamanho, sha256=excluded.sha256, md5=coalesce(excluded.md5, anexos.md5), hash_ok=1, "
            "membro=excluded.membro, contentor_id=excluded.contentor_id, contentor_offset=0, "
            "contentor_tamanho=excluded.contentor_tamanho, contentor_membro=excluded.contentor_membro, "
            "vinculo=excluded.vinculo, origem_id=excluded.origem_id",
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
                tamanho,
                membro,
                vinculo,
                origem_id,
            ),
        )
