"""Procedência do material: fontes, números do caso e custódia."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from zoneinfo import ZoneInfo

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.ingest.google import acessos as acessos_google
from kinsight.ingest.google import backup as backup_google
from kinsight.ingest.google import drive as drive_google
from kinsight.ingest.google import fotos as fotos_google
from kinsight.ingest.google import gmail as gmail_google
from kinsight.ingest.google import minha_atividade as atividade_google
from kinsight.query import (
    SQL_LUGAR_CONSULTADO,
    ativa,
    principal,
)

from .base import Dados
from .origem import arquivos_entregues

# Conversa com itens das fontes ativas (ou ainda sem itens).
_CONV_ATIVA = (
    "(NOT EXISTS (SELECT 1 FROM audios x WHERE x.conversa_id = c.id) OR EXISTS "
    f"(SELECT 1 FROM audios x WHERE x.conversa_id = c.id AND {ativa('x.fonte_id')}))"
)


_DOSSIE_ATIVO = f"EXISTS (SELECT 1 FROM audios x WHERE x.conversa_id = c.conversa_id AND {ativa('x.fonte_id')})"


def _google(conn: sqlite3.Connection, d: Dados) -> None:
    tz = ZoneInfo(d.config.timezone)
    for f in d.fontes:
        if f["tipo"] != "google_telematico":
            continue
        d.google.append(
            {
                "fonte_id": f["id"],
                "rotulo": f["rotulo"],
                "parametros": json.loads(f["parametros"] or "{}"),
                "acessos": acessos_google.resumo(conn, tz, f["id"]),
                "gmail": gmail_google.da_fonte(conn, f["id"]),
                "drive": drive_google.resumo(conn, f["id"]),
                "backup": backup_google.resumo(conn, f["id"]),
                "atividade": atividade_google.resumo(conn, f["id"]),
                "fotos": fotos_google.resumo(conn, f["id"]),
                "lugares": conn.execute(
                    f"SELECT count(*) FROM audios a WHERE a.fonte_id = ? AND {SQL_LUGAR_CONSULTADO}", (f["id"],)
                ).fetchone()[0],
            }
        )
    if d.google:
        _, linhas = acessos_google.listar(conn, tz)
        d.acessos_google = acessos_google.linhas_planilha(linhas, d.config.timezone)


def _procedencia(conn: sqlite3.Connection, d: Dados) -> None:
    """Fontes, modelos e execuções: a base da seção de metodologia e da cadeia de custódia."""
    d.fontes = [
        dict(r)
        for r in conn.execute(
            "SELECT id, tipo, rotulo, caminho, sha256, tamanho, pasta_audios, itens, importado_em, importado_por, "
            "parametros FROM fontes WHERE fora_em IS NULL ORDER BY id"
        )
    ]
    d.analises = [
        dict(r)
        for r in conn.execute("""
        SELECT an.id, an.iniciado_em, an.finalizado_em, an.estado, an.perfil, an.provedor, an.modelo, an.remoto,
               an.autorizacao, an.prompt_versao, an.usuario, count(l.audio_id) AS itens_vigentes
        FROM analises an JOIN llm_itens l ON l.analise_id = an.id GROUP BY an.id ORDER BY an.id""")
    ]
    d.aparelhos = [
        dict(r)
        for r in conn.execute(
            "SELECT ap.*, f.rotulo AS fonte_rotulo FROM aparelhos ap JOIN fontes f ON f.id = ap.fonte_id "
            "WHERE f.fora_em IS NULL ORDER BY ap.id"
        )
    ]
    d.modelos_sintese = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT modelo FROM dossies WHERE modelo IS NOT NULL UNION SELECT DISTINCT modelo FROM sintese_ia"
        )
    ]
    d.execucoes = [
        dict(r)
        for r in conn.execute(
            "SELECT tipo, iniciado_em, finalizado_em, estado, usuario, origem, versao FROM execucoes ORDER BY id"
        )
    ]
    _google(conn, d)
    d.arquivos_entregues = arquivos_entregues(conn, d.fontes)
    if d.arquivos_entregues:
        from kinsight.stats.painel.integridade import google, zips_apple

        ativas = {f["id"] for f in d.fontes}
        d.zips = [z | {"tipo": "Apple"} for z in zips_apple(conn) if z["fonte_id"] in ativas]
        d.zips += [
            g["zips"] | {"fonte_id": g["fonte_id"], "rotulo": g["rotulo"], "tipo": "Google"}
            for g in google(conn)
            if g["fonte_id"] in ativas
        ]
    if len(d.fontes) > 1:
        from kinsight.cruzamento import cruzamento

        d.cruzamento = cruzamento(conn)
    rev: dict[str, dict] = {}

    def soma(sql: str, chave: str) -> None:
        for usuario, n in conn.execute(sql):
            if usuario:
                rev.setdefault(usuario, {"usuario": usuario, "audios": 0, "fatos": 0, "dossies": 0, "pessoas": 0})
                rev[usuario][chave] += n

    soma("SELECT usuario, count(*) FROM revisoes GROUP BY usuario", "audios")
    soma("SELECT decidido_por, count(*) FROM fatos WHERE estado != 'sugerido' GROUP BY decidido_por", "fatos")
    soma("SELECT revisado_por, count(*) FROM dossies GROUP BY revisado_por", "dossies")
    soma(
        "SELECT decidido_por, count(*) FROM resolucoes WHERE estado != 'sugerido' AND origem != 'analista' "
        "GROUP BY decidido_por",
        "pessoas",
    )
    d.revisores = sorted(rev.values(), key=lambda x: x["usuario"])

    def mensagens(condicao: str) -> int:
        """Quantas mensagens das fontes ativas atendem à condição: a registrada por várias fontes conta uma vez, e
        basta uma das cópias atender (a apagada só numa extração continua apagada)."""
        return conn.execute(
            f"SELECT count(DISTINCT coalesce(a.duplicata_de, a.id)) FROM audios a WHERE {ativa()} AND ({condicao})"
        ).fetchone()[0]

    apagado = "a.estado_origem IN ('Deleted', 'Trash', 'Lixeira') OR a.deleted = 1 OR a.carved = 1"
    provedor = "a.fonte_id IN (SELECT id FROM fontes WHERE tipo IN ('apple_telematico', 'google_telematico'))"
    d.numeros = {
        # A mesma mensagem registrada por mais de uma fonte conta uma vez (v20).
        "audios": conn.execute(f"SELECT count(*) FROM audios a WHERE {ativa()} AND {principal()}").fetchone()[0],
        "duplicatas": conn.execute(
            f"SELECT count(*) FROM audios a WHERE {ativa()} AND a.duplicata_de IS NOT NULL"
        ).fetchone()[0],
        "com_transcricao": mensagens("coalesce(a.transcricao, '') != ''"),
        "analisados": conn.execute(
            f"SELECT count(*) FROM llm_itens l JOIN audios a ON a.id = l.audio_id WHERE {ativa()}"
        ).fetchone()[0],
        "relevancia": {
            str(k): v
            for k, v in conn.execute(
                "SELECT coalesce(rv.relevancia, l.relevancia), count(*) FROM llm_itens l LEFT JOIN revisoes rv "
                f"ON rv.audio_id = l.audio_id JOIN audios a ON a.id = l.audio_id WHERE {ativa()} GROUP BY 1"
            )
        },
        "revisados": conn.execute(
            "SELECT count(*) FROM revisoes rv JOIN audios a ON a.id = rv.audio_id "
            f"WHERE relevancia IS NOT NULL AND {ativa()}"
        ).fetchone()[0],
        "trechos_divergentes": conn.execute(
            f"SELECT count(*) FROM llm_itens l JOIN audios a ON a.id = l.audio_id WHERE trechos_ok = 0 AND {ativa()}"
        ).fetchone()[0],
        "conversas": conn.execute(f"SELECT count(*) FROM conversas c WHERE {_CONV_ATIVA}").fetchone()[0],
        "dossies_total": conn.execute(f"SELECT count(*) FROM dossies c WHERE {_DOSSIE_ATIVO}").fetchone()[0],
        "dossies_revisados": conn.execute(
            f"SELECT count(*) FROM dossies c WHERE revisado_por IS NOT NULL AND {_DOSSIE_ATIVO}"
        ).fetchone()[0],
        "refs_invalidas": conn.execute(
            f"SELECT coalesce(sum(refs_invalidas), 0) FROM dossies c WHERE {_DOSSIE_ATIVO}"
        ).fetchone()[0],
        "fatos": {
            k: v
            for k, v in conn.execute(
                "SELECT f.estado, count(*) FROM fatos f JOIN audios a ON a.id = f.audio_id "
                f"WHERE {ativa()} GROUP BY f.estado"
            )
        },
    }
    if d.mensagens:
        d.numeros |= {
            "itens": d.numeros["audios"],
            "por_tipo": dict(
                conn.execute(
                    f"SELECT tipo, count(*) FROM audios a WHERE {ativa()} AND {principal()} "
                    "GROUP BY tipo ORDER BY count(*) DESC"
                )
            ),
            "apagados": mensagens(apagado),
            # Parte dos apagados que veio da Apple ou do Google (o texto não pode dizer "no aparelho" sobre eles)
            "apagados_provedor": mensagens(f"({apagado}) AND {provedor}"),
            "genie": mensagens("a.decodificador = 'genie'"),
            "com_remetente": mensagens(
                "a.tipo NOT IN ('sistema', 'ligacao') AND (a.remetente IS NOT NULL OR a.de_titular IS NOT NULL)"
            ),
            "arquivos_aparelho": mensagens("a.app = 'aparelho'"),
            "anexos_no_tar": conn.execute(
                "SELECT count(*) FROM anexos x JOIN audios a ON a.id = x.audio_id "
                "WHERE membro LIKE '%.tar/%' AND fonte_id IN (SELECT id FROM fontes WHERE tipo = 'ufdr') "
                f"AND {ativa()}"
            ).fetchone()[0],
            "anexos_sem_arquivo": conn.execute(
                "SELECT count(*) FROM anexos x JOIN audios a ON a.id = x.audio_id "
                f"WHERE NOT {tem_arquivo_sql('x')} AND x.tipo != 'link' AND {ativa()}"
            ).fetchone()[0],
            "conversas": conn.execute(
                f"SELECT count(*) FROM conversas c WHERE tipo != 'arquivos' AND {_CONV_ATIVA}"
            ).fetchone()[0],
            "motores": [
                dict(r)
                for r in conn.execute(
                    "SELECT x.tipo, x.versao, count(*) AS n FROM extracoes x JOIN anexos an ON an.id = x.anexo_id "
                    f"JOIN audios a ON a.id = an.audio_id WHERE x.em_uso = 1 AND x.status = 'ok' AND {ativa()} "
                    "GROUP BY x.tipo, x.versao ORDER BY x.tipo, x.versao"
                )
            ],
        }
    if (d.config.briefing or "").strip():
        d.briefing_sha256 = hashlib.sha256(d.config.briefing.encode("utf-8")).hexdigest()
