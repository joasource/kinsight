"""Fontes ativas no caso: o analista escolhe quais fontes (aparelhos, extrações) o caso considera.

Deixar uma fonte **fora do caso** não apaga nada — os itens, as mídias, as análises e as decisões continuam no
banco, e trazê-la de volta deixa tudo como era. Enquanto ela está fora:

- telas, contagens, filtros, painel, coleções, rede, cruzamento e relatórios só consideram as fontes ativas
  (``kinsight.query.ativa`` e ``Filtros``; escolher a fonte pelo filtro ``fontes`` ainda mostra os itens dela);
- as duplicatas são remarcadas: a mensagem que a fonte fora registrava primeiro passa a ter como principal a
  cópia de uma fonte ativa (``kinsight.ingest.duplicatas``), e as conversas ligadas só ligam fontes ativas;
- os nomes do aparelho (``nomes_fonte``) e as ocorrências repetidas são recalculados sem ela;
- o que a IA já gerou não é refeito: o dossiê cujo material mudou aparece desatualizado (refazer pela central
  de processamento), e fatos, fios e temas de itens dela deixam de aparecer;
- o relatório sai só com as fontes ativas, sem mencionar a que ficou de fora.

É uma escolha de análise: não pede motivo nem vai para a auditoria.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import PurePath

from kinsight.db import now_iso, transaction
from kinsight.ingest.google.entregas import sufixo_rotulo


class ErroFontes(ValueError):
    pass


def fora(conn: sqlite3.Connection) -> list[int]:
    """Ids das fontes deixadas fora do caso."""
    return [r[0] for r in conn.execute("SELECT id FROM fontes WHERE fora_em IS NOT NULL ORDER BY id")]


def situacao(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT id, tipo, rotulo, fora_em FROM fontes ORDER BY id")]


def _sem(texto: str | None, parte: str) -> str | None:
    """O rótulo sem a parte automática (o que sobra é o prefixo que o analista deu na importação)."""
    if not texto:
        return None
    resto = texto.replace(parte, "").strip(" —-·") if parte and parte in texto else texto.strip()
    return resto or None


def rotulos(conn: sqlite3.Connection) -> dict[int, dict[str, str | None]]:
    """Nome curto de cada fonte para a interface (``curto``) e o que fica em segundo plano (``detalhe``).

    O rótulo gravado começa pelo que o analista digitou na importação (muitas vezes o protocolo do ofício, igual em
    todas as contas da mesma entrega) e termina no que distingue: na tela, cortado no fim, as fontes ficavam todas
    iguais. Aqui vem primeiro o que distingue: Google, a conta; Apple, o Apple ID; UFDR, o rótulo do analista (a
    importação exige um quando o caso tem outra fonte) ou o aparelho. O resto do rótulo, ou o nome do arquivo, vai
    no ``detalhe``. Vale para todas as fontes, inclusive as fora do caso, para o nome de uma não mudar quando outra
    sai ou volta. Só a interface usa: relatório, leitor e pacotes continuam com o rótulo gravado.
    """
    linhas = conn.execute(
        "SELECT f.id, f.tipo, f.rotulo, f.caminho, f.parametros, ap.fabricante, ap.modelo, ap.nome AS aparelho, "
        "ap.extracao_inicio FROM fontes f LEFT JOIN aparelhos ap ON ap.fonte_id = f.id ORDER BY f.id"
    ).fetchall()
    emails: dict[str, set] = {}  # e-mail → contas (IDs); duas entregas da mesma conta não contam como duas
    for r in linhas:
        if r["tipo"] == "google_telematico":
            p = json.loads(r["parametros"] or "{}")
            emails.setdefault((p.get("email") or "").lower(), set()).add(p.get("gaia"))
    out: dict[int, dict[str, str | None]] = {}
    extracao: dict[int, str | None] = {}
    for r in linhas:
        p = json.loads(r["parametros"] or "{}")
        arquivo = PurePath(r["caminho"]).name if r["caminho"] else None
        modelo = " ".join(x for x in (r["fabricante"], r["modelo"]) if x) or r["aparelho"]
        curto: str | None = None
        detalhe: str | None = None
        if r["tipo"] == "google_telematico" and p.get("email"):
            curto = f"Google · {p['email']}"
            if len(emails.get(p["email"].lower(), ())) > 1 and p.get("gaia"):
                curto += f" (ID {p['gaia']})"
            auto = _sem(r["rotulo"], sufixo_rotulo(p.get("entrega")))
            if p.get("entrega"):
                curto += f" · {p['entrega']['n']}ª entrega"
            detalhe = _sem(_sem(auto, f" (ID {p.get('gaia')})"), f"Google — {p['email']}")
        elif r["tipo"] == "apple_telematico" and (p.get("apple_id") or p.get("alvo")):
            conta = p.get("apple_id") or p["alvo"]
            curto = f"Apple · {conta}"
            auto = f"Apple {p.get('alvo')}" + (f" — {p['apple_id']}" if p.get("apple_id") else "")
            detalhe = _sem(r["rotulo"], auto)
        elif r["tipo"] == "ufdr":
            curto = (r["rotulo"] or "").strip() or modelo
            # o aparelho ao lado do rótulo, se o analista não o escreveu
            if r["rotulo"] and modelo and r["modelo"] and r["modelo"].lower() not in r["rotulo"].lower():
                detalhe = modelo
            extracao[r["id"]] = r["extracao_inicio"]
        if not curto:
            curto = (r["rotulo"] or "").strip() or arquivo or f"fonte #{r['id']}"
        partes = [x for x in (detalhe, arquivo) if x and x != curto]
        out[r["id"]] = {"curto": curto, "detalhe": " · ".join(partes) or None}
    # Nomes iguais (ex.: duas extrações do mesmo aparelho sem rótulo): a data da extração e, se ainda igual, o id.
    # Desempate na ordem do id, para o nome não mudar de uma consulta para outra.
    for passo in ("extracao", "id"):
        vistos: dict[str, list[int]] = {}
        for i in sorted(out):
            vistos.setdefault(out[i]["curto"] or "", []).append(i)
        for ids in vistos.values():
            if len(ids) < 2:
                continue
            for i in ids:
                if passo == "extracao" and extracao.get(i):
                    a, m, d = [*extracao[i][:10].split("-"), "", ""][:3]
                    out[i]["curto"] = f"{out[i]['curto']} · " + (f"{d}/{m}/{a}" if d else extracao[i][:10])
                elif passo == "id":
                    out[i]["curto"] = f"{out[i]['curto']} · #{i}"
    return out


def recalcular(conn: sqlite3.Connection) -> dict:
    """Refaz o que depende das fontes ativas (sem IA). Não abre transação."""
    from kinsight.ingest.duplicatas import marcar_duplicatas
    from kinsight.nomes import atualizar_nomes

    r = marcar_duplicatas(conn)  # também recalcula as ocorrências repetidas
    nomes = atualizar_nomes(conn)
    return {
        "conversas_ligadas": r.conversas_ligadas,
        "duplicatas": r.por_uid + r.por_sha + r.por_horario + r.por_entrega,
        "do_analista": r.do_analista,
        "nomes": nomes,
    }


def _dossies_afetados(conn: sqlite3.Connection, fonte_id: int) -> int:
    """Dossiês gerados com itens desta fonte (ficam desatualizados quando ela sai ou volta)."""
    return conn.execute(
        """
        SELECT count(DISTINCT d.conversa_id) FROM dossies d JOIN audios a ON a.conversa_id = d.conversa_id
        JOIN llm_itens l ON l.audio_id = a.id WHERE a.fonte_id = ?""",
        (fonte_id,),
    ).fetchone()[0]


def definir(conn: sqlite3.Connection, fonte_id: int, ativa: bool, *, usuario: str | None = None) -> dict:
    """Põe a fonte fora do caso (``ativa=False``) ou de volta. Devolve o que foi recalculado."""
    f = conn.execute("SELECT id, fora_em FROM fontes WHERE id = ?", (fonte_id,)).fetchone()
    if f is None:
        raise KeyError("Fonte não encontrada.")
    if ativa == (f["fora_em"] is None):
        raise ErroFontes("A fonte já está " + ("no caso." if ativa else "fora do caso."))
    if not ativa and conn.execute("SELECT count(*) FROM fontes WHERE fora_em IS NULL").fetchone()[0] <= 1:
        raise ErroFontes("O caso precisa de pelo menos uma fonte ativa.")
    with transaction(conn):
        if ativa:
            conn.execute(
                "UPDATE fontes SET fora_em = NULL, fora_por = NULL, fora_motivo = NULL WHERE id = ?", (fonte_id,)
            )
        else:
            conn.execute(
                "UPDATE fontes SET fora_em = ?, fora_por = ?, fora_motivo = NULL WHERE id = ?",
                (now_iso(), usuario, fonte_id),
            )
        res = recalcular(conn)
    res |= {
        "fonte_id": fonte_id,
        "ativa": ativa,
        "dossies_afetados": _dossies_afetados(conn, fonte_id),
        "itens": conn.execute("SELECT count(*) FROM audios WHERE fonte_id = ?", (fonte_id,)).fetchone()[0],
    }
    return res
