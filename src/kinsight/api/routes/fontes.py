from __future__ import annotations

import json
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from kinsight import fontes_ativas
from kinsight.anexos_io import tem_arquivo_sql
from kinsight.api.deps import Audit, Conn, PodeEditar, User
from kinsight.api.respostas import Ok, contrato
from kinsight.api.respostas.fontes import ComparacaoEntregas, Fonte, ResultadoNoCaso
from kinsight.ingest import fotos_perfil
from kinsight.ingest.apple import grupos
from kinsight.ingest.google import backup, comparacao, drive, fotos, gmail, minha_atividade, retornos
from kinsight.ingest.google import grupos as grupos_google
from kinsight.ingest.google.citacao import contagens_atividade, contagens_internos
from kinsight.ingest.google.conta import lista_logins
from kinsight.ingest.google.cruzar import aparelhos_google

router = APIRouter(prefix="/api/fontes", tags=["fontes"])


@router.get("", **contrato(list[Fonte]))
def listar(conn: Conn, _u: User) -> list[dict]:
    rows = conn.execute(f"""
        SELECT f.*,
               count(a.id) AS n,
               sum({tem_arquivo_sql("a", "audios")}) AS localizados,
               sum(a.hash_ok = 1) AS hash_ok,
               sum(a.hash_ok = 0) AS hash_divergente,
               count(DISTINCT CASE WHEN coalesce(a.app, '') != 'aparelho' THEN a.conta_id END) AS contas,
               count(DISTINCT CASE WHEN coalesce(a.app, '') != 'aparelho' THEN a.conversa_id END) AS conversas,
               min(a.ts_local) AS inicio, max(a.ts_local) AS fim,
               sum(a.duplicata_de IS NOT NULL) AS duplicatas,
               count(DISTINCT CASE WHEN c.dialogo_id IS NOT NULL THEN a.conversa_id END) AS conversas_ligadas
        FROM fontes f LEFT JOIN audios a ON a.fonte_id = f.id LEFT JOIN conversas c ON c.id = a.conversa_id
        GROUP BY f.id ORDER BY f.id
    """).fetchall()
    google = aparelhos_google(conn) if any(r["tipo"] == "google_telematico" for r in rows) else []
    nomes = fontes_ativas.rotulos(conn)
    out = []
    for r in rows:
        d = dict(r)
        d["rotulo_curto"] = nomes[d["id"]]["curto"]
        d["rotulo_detalhe"] = nomes[d["id"]]["detalhe"]
        d["parametros"] = json.loads(d["parametros"]) if d["parametros"] else {}
        if d["tipo"] == "ufdr":
            d |= _ufdr(conn, d["id"])
            no_google = [
                {"fonte_id": a["fonte_id"], "email": a["email"], "modelo": a["modelo"]}
                for a in google
                if any(x["fonte_id"] == d["id"] for x in a["mesmo_aparelho"])
            ]
            if no_google:
                d["no_google"] = no_google
        elif d["tipo"] == "apple_telematico":
            d["grupos"] = grupos.resumo(conn, d["id"])
        elif d["tipo"] == "google_telematico":
            if "ultimos_logins" in (conta := d["parametros"].get("conta") or {}):
                conta["ultimos_logins"] = lista_logins(conta["ultimos_logins"])
            d["google"] = _google(conn, d["id"], [a for a in google if a["fonte_id"] == d["id"]])
            d["grupos"] = grupos_google.resumo(conn, d["id"])
        out.append(d)
    return out


def _google(conn, fonte_id: int, aparelhos: list[dict]) -> dict:
    r = contagens_internos(conn, fonte_id)
    del r["sem_hash_pdf"]  # só a Integridade mostra
    acessos, acoes, acoes_drive = contagens_atividade(conn, fonte_id)
    a_ler = conn.execute(
        "SELECT 1 FROM fonte_arquivos a JOIN fontes f ON f.id = a.fonte_id WHERE a.fonte_id = ? "
        "AND a.categoria IN ('Drive', 'DriveMobileBackups', 'MyActivity', 'GooglePhotos') AND a.sha512 IS NOT NULL "
        "AND coalesce(a.sha512_google, a.sha512) = a.sha512 AND NOT EXISTS (SELECT 1 FROM json_each(f.parametros, "
        "CASE a.categoria WHEN 'Drive' THEN '$.drive.lidos' WHEN 'MyActivity' THEN '$.atividade.lidos' "
        "WHEN 'GooglePhotos' THEN '$.google_fotos.lidos' ELSE '$.backup_google.lidos' END) j "
        "WHERE j.key = a.zip_nome) LIMIT 1",
        (fonte_id,),
    ).fetchone()
    return (
        r
        | grupos_google.da_conta(conn, fonte_id)
        | {
            "acessos": acessos,
            "acoes_email": acoes,
            "acoes_drive": acoes_drive,
            "a_ler": a_ler is not None,
            "gmail": gmail.da_fonte(conn, fonte_id),
            "drive": drive.resumo(conn, fonte_id),
            "backup": backup.resumo(conn, fonte_id),
            "atividade": minha_atividade.resumo(conn, fonte_id),
            "fotos": fotos.resumo(conn, fonte_id),
            "aparelhos": aparelhos,
            "consultas": retornos.da_conta(conn, fonte_id),
        }
    )


def _ufdr(conn, fonte_id: int) -> dict:
    """Aparelho, itens por tipo e situação dos arquivos (anexos) de uma fonte UFDR."""
    ap = conn.execute(
        "SELECT nome, fabricante, modelo, imei, extracao_tipo, extracao_inicio, ferramenta, "
        "ferramenta_versao, examinador FROM aparelhos WHERE fonte_id = ?",
        (fonte_id,),
    ).fetchone()
    an = conn.execute(
        f"""
        SELECT count(*) AS anexos, sum({tem_arquivo_sql("n")}) AS localizados,
               sum(n.hash_ok = 1) AS hash_ok, sum(n.hash_ok = 0) AS hash_divergente,
               sum(n.tipo = 'link') AS links
        FROM anexos n JOIN audios a ON a.id = n.audio_id
        WHERE a.fonte_id = ? AND coalesce(n.vinculo, '') != 'arquivo'""",
        (fonte_id,),
    ).fetchone()
    return {
        "aparelho": dict(ap) if ap else None,
        "por_tipo": dict(
            conn.execute(
                "SELECT tipo, count(*) FROM audios WHERE fonte_id = ? GROUP BY tipo ORDER BY count(*) DESC", (fonte_id,)
            ).fetchall()
        ),
        "por_app": dict(
            conn.execute(
                "SELECT app, count(*) FROM audios WHERE fonte_id = ? GROUP BY app ORDER BY count(*) DESC", (fonte_id,)
            ).fetchall()
        ),
        "arquivos": {k: v or 0 for k, v in dict(an).items()},
        "contatos": conn.execute("SELECT count(*) FROM contatos WHERE fonte_id = ?", (fonte_id,)).fetchone()[0],
        "fotos": fotos_perfil.resumo(conn, fonte_id),
        "arquivos_aparelho": conn.execute(
            "SELECT count(*) FROM audios WHERE fonte_id = ? AND app = 'aparelho'", (fonte_id,)
        ).fetchone()[0],
        "transcricao": dict(
            conn.execute(
                "SELECT status_transcricao, count(*) FROM audios WHERE fonte_id = ? AND tipo = 'audio' GROUP BY 1",
                (fonte_id,),
            ).fetchall()
        ),
    }


class Rotulo(BaseModel):
    rotulo: str | None = Field(default=None, max_length=120)


class NoCaso(BaseModel):
    ativa: bool


@router.put("/{fonte_id}/no-caso", **contrato(ResultadoNoCaso))
def no_caso(fonte_id: int, body: NoCaso, conn: Conn, u=PodeEditar) -> dict:
    """Deixa a fonte fora do caso (``ativa=false``) ou a traz de volta, recalculando o resto (sem apagar nada)."""
    try:
        return fontes_ativas.definir(conn, fonte_id, body.ativa, usuario=u["login"])
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    except fontes_ativas.ErroFontes as e:
        raise HTTPException(409, str(e)) from e


@router.patch("/{fonte_id}", **contrato(Ok))
def rotular(fonte_id: int, body: Rotulo, conn: Conn, auditar: Audit, _u=PodeEditar) -> dict:
    if not conn.execute("UPDATE fontes SET rotulo = ? WHERE id = ?", (body.rotulo, fonte_id)).rowcount:
        raise HTTPException(404, "Fonte não encontrada.")
    conn.commit()
    auditar("fonte_rotular", str(fonte_id), body.rotulo)
    return {"ok": True}


@router.get("/{fonte_id}/entregas", **contrato(ComparacaoEntregas))
def comparar_entregas(
    fonte_id: int,
    conn: Conn,
    _u: User,
    categoria: Literal["estado", "conteudo", "so_nova", "so_antiga"] | None = None,
    inicio: Annotated[int, Query(ge=0)] = 0,
    limite: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict:
    """O que mudou desta entrega da conta do Google em relação à anterior."""
    antes = comparacao.anterior_de(conn, fonte_id)
    if not antes:
        raise HTTPException(404, "Esta fonte não tem entrega anterior da mesma conta.")
    resumo, linhas = comparacao.comparar(conn, antes["id"], fonte_id)
    escolhidas = [x for x in linhas if categoria in (None, x["categoria"])]
    return {
        "anterior": antes["id"],
        "resumo": resumo,
        "total": len(escolhidas),
        "linhas": escolhidas[inicio : inicio + limite],
    }
