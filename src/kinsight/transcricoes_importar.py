"""Importar no caso as transcrições que o analista escreveu à mão no leitor exportado ou no Caso portátil
(arquivo ``kinsight-transcricoes-do-pacote`` v1, o "Levar todas" do editor).

Mesmo cuidado de ``marcadores_importar``: **sempre com prévia e confirmação**; o arquivo precisa ser do mesmo caso
(``caso_uid``). Cada transcrição é conferida contra o item do caso antes de entrar:

- o item precisa existir e ser áudio;
- se o arquivo traz o SHA-256 da mídia (``sha``), ele tem de ser o do item; senão o número do item aponta para outra
  mídia (pacote de outra extração, caso reimportado) e a transcrição **não** entra;
- se o caso já tem transcrição manual diferente, é conflito: por padrão fica a do caso, e a troca é decisão explícita.

Entra pelo mesmo caminho do editor do servidor (``transcricao.manual.salvar_manual``): vira a transcrição em uso, a
automática fica guardada e pode voltar com ``descartar_manual``.
"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from kinsight.db import audit, caso_uid
from kinsight.transcricao import manual as mn

TIPO_ARQUIVO = "kinsight-transcricoes-do-pacote"
ACOES = ("aplicar", "pular")
MAX_ITENS = 2_000_000
MAX_TEXTO = 200_000
_SHA = re.compile(r"^[0-9a-fA-F]{64}$")


class ArquivoInvalido(ValueError):
    pass


def ler(arquivo: dict[str, Any], conn: sqlite3.Connection) -> dict[int, dict]:
    """Confere o arquivo e devolve ``{id: {texto, em, sha}}``; levanta ``ArquivoInvalido``."""
    if arquivo.get("tipo") != TIPO_ARQUIVO or arquivo.get("versao") != 1:
        raise ArquivoInvalido("Este arquivo não é de transcrições do kinsight (versão 1).")
    uid = arquivo.get("caso")
    if not isinstance(uid, str) or uid != caso_uid(conn):
        raise ArquivoInvalido(
            "Estas transcrições são de outro caso (ou de um pacote sem a identidade do caso) e não podem ser "
            "importadas aqui."
        )
    itens = arquivo.get("itens")
    if not isinstance(itens, dict) or len(itens) > MAX_ITENS:
        raise ArquivoInvalido("O arquivo está incompleto.")
    saida: dict[int, dict] = {}
    for k, v in itens.items():
        texto = v.get("texto") if isinstance(v, dict) else None
        if not str(k).isdigit() or not isinstance(texto, str) or not texto.strip() or len(texto) > MAX_TEXTO:
            raise ArquivoInvalido("Há uma transcrição inválida no arquivo.")
        sha = v.get("sha")
        if sha is not None and not (isinstance(sha, str) and _SHA.match(sha)):
            raise ArquivoInvalido("Há um SHA-256 inválido no arquivo.")
        em = v.get("em")
        saida[int(k)] = {
            "texto": texto.strip(),
            "em": em if isinstance(em, str) else None,
            "sha": sha.lower() if sha else None,
        }
    return saida


def _itens_do_caso(conn: sqlite3.Connection, ids: list[int]) -> dict[int, sqlite3.Row]:
    achados: dict[int, sqlite3.Row] = {}
    for k in range(0, len(ids), 900):
        lote = ids[k : k + 900]
        for r in conn.execute(
            "SELECT id, tipo, sha256, transcricao, transcricao_versao FROM audios "
            f"WHERE id IN ({','.join('?' * len(lote))})",
            lote,
        ):
            achados[r["id"]] = r
    return achados


def _quem_e_quando(conn: sqlite3.Connection, audio_id: int) -> tuple[str | None, str | None]:
    r = conn.execute(
        "SELECT parametros, criado_em FROM transcricoes WHERE audio_id = ? AND versao = ?", (audio_id, mn.VERSAO_MANUAL)
    ).fetchone()
    if r is None:
        return None, None
    try:
        autor = (json.loads(r["parametros"] or "{}") or {}).get("autor")
    except ValueError:
        autor = None
    return autor, r["criado_em"]


def _situacao(conn: sqlite3.Connection, i: int, v: dict, a: sqlite3.Row | None) -> dict:
    base = {"id": i, "texto": v["texto"], "em": v["em"], "sha_conferido": False}
    if a is None:
        return {**base, "situacao": "fora_do_caso", "acao_sugerida": "pular"}
    if a["tipo"] != "audio":
        return {**base, "situacao": "nao_e_audio", "acao_sugerida": "pular"}
    if v["sha"] is not None:
        if (a["sha256"] or "").lower() != v["sha"]:
            return {**base, "situacao": "outra_midia", "acao_sugerida": "pular"}
        base["sha_conferido"] = True
    if mn.eh_manual(a["transcricao_versao"]):
        if (a["transcricao"] or "").strip() == v["texto"]:
            return {**base, "situacao": "igual", "acao_sugerida": "pular"}
        autor, quando = _quem_e_quando(conn, i)
        return {
            **base,
            "situacao": "conflito",
            "acao_sugerida": "pular",
            "texto_no_caso": a["transcricao"] or "",
            "autor_no_caso": autor,
            "em_no_caso": quando,
        }
    return {**base, "situacao": "novo", "acao_sugerida": "aplicar", "automatica_no_caso": a["transcricao"] or None}


def previa(conn: sqlite3.Connection, arquivo: dict[str, Any]) -> dict:
    """O que o arquivo faria: cada transcrição com a situação (novo, igual, conflito, outra mídia…) e a sugestão."""
    por_id = ler(arquivo, conn)
    no_caso = _itens_do_caso(conn, list(por_id))
    itens = [_situacao(conn, i, por_id[i], no_caso.get(i)) for i in sorted(por_id)]
    contagem: dict[str, int] = {}
    for it in itens:
        contagem[it["situacao"]] = contagem.get(it["situacao"], 0) + 1
    return {
        "itens": itens,
        "contagem": contagem,
        "sem_sha": sum(1 for it in itens if not it["sha_conferido"] and it["situacao"] in ("novo", "conflito")),
        "pacote": str(arquivo.get("pacote") or ""),
    }


def decisoes_padrao(p: dict, conflitos: str = "manter") -> dict[int, str]:
    """Decisões prontas a partir da prévia: o novo entra; o conflito fica como o caso tem (``manter``) ou é trocado
    pelo do arquivo (``substituir``). Outra mídia, fora do caso ou não áudio nunca entra, seja qual for a decisão."""
    if conflitos not in ("manter", "substituir"):
        raise ArquivoInvalido("conflitos deve ser 'manter' ou 'substituir'.")
    saida: dict[int, str] = {}
    for it in p["itens"]:
        s = it["situacao"]
        saida[it["id"]] = "aplicar" if s == "novo" or (s == "conflito" and conflitos == "substituir") else "pular"
    return saida


def aplicar(
    conn: sqlite3.Connection,
    arquivo: dict[str, Any],
    decisoes: dict[int, str],
    login: str,
    *,
    exigir_sha: bool = False,
) -> dict:
    """Grava o que foi decidido (``decisoes[id] = aplicar|pular``; sem decisão é pulado). Devolve, por item, o que
    aconteceu (``antes_versao`` serve ao Desfazer) e o motivo de cada recusa. Decisão inválida: nada é gravado."""
    por_id = ler(arquivo, conn)
    for i, d in decisoes.items():
        if d not in ACOES:
            raise ArquivoInvalido(f"Ação inválida para o item #{i}: {d!r}.")
    no_caso = _itens_do_caso(conn, list(por_id))
    pacote, gerado = str(arquivo.get("pacote") or "?")[:40], str(arquivo.get("gerado_em") or "?")[:19]
    feitos: list[dict] = []
    for i in sorted(por_id):
        if decisoes.get(i, "pular") != "aplicar":
            feitos.append({"id": i, "aplicada": False, "motivo": "pulada"})
            continue
        s = _situacao(conn, i, por_id[i], no_caso.get(i))
        if s["situacao"] in ("fora_do_caso", "nao_e_audio", "outra_midia", "igual"):
            feitos.append({"id": i, "aplicada": False, "motivo": s["situacao"]})
            continue
        if exigir_sha and not s["sha_conferido"]:
            feitos.append({"id": i, "aplicada": False, "motivo": "sem_sha"})
            continue
        segs = mn.dividir_texto(por_id[i]["texto"], distribuir=False) or [
            {"inicio": None, "fim": None, "texto": por_id[i]["texto"]}
        ]
        r = mn.salvar_manual(conn, i, segs, login)
        feitos.append(
            {
                "id": i,
                "aplicada": True,
                "motivo": None,
                "antes_versao": r["antes_versao"],
                # trocou uma manual do caso: o Desfazer (voltar à automática) não a devolve
                "substituiu_manual": mn.eh_manual(r["antes_versao"]),
            }
        )
    n = sum(1 for f in feitos if f["aplicada"])
    audit(
        conn,
        login,
        "transcricoes_importar",
        pacote,
        json.dumps({"pacote": pacote, "gerado": gerado, "aplicadas": n, "total": len(feitos)}),
    )
    return {"itens": feitos, "aplicadas": n}
