"""Transcrição manual: o analista corrige o texto do Whisper/IPED ou transcreve do zero o que ficou vazio.

- **Áudio** (``audios.tipo = 'audio'``): versão ``manual`` em ``transcricoes`` (segmentos com tempo opcional). Fica
  sempre em uso: adotar em lote, refazer e reprocessar não a tocam, só ``descartar_manual`` a tira. O texto corrido
  em ``audios.transcricao`` é derivado dos segmentos, então busca, FTS5, triagem e relatório não mudam.
- **Vídeo** (fala): extração ``fala`` de versão ``analista`` (a mesma convenção do texto corrigido das mídias, que
  ``midia.registro.gravar`` já protege de ser trocada por uma nova do motor).
- ``manual:<login>`` (versão do modo administrador, só texto) também conta como manual.

Segmento: ``{inicio, fim, texto}``; ``inicio`` e ``fim`` são opcionais (os dois ou nenhum). Sem tempo, o trecho não toca
sozinho na tela, mas o texto entra em tudo. ``dividir_texto`` parte um texto corrido em frases (com tempos
distribuídos pela duração, se o analista quiser): é o caminho para o áudio que o Whisper deixou vazio.
"""

from __future__ import annotations

import json
import re
import sqlite3

from kinsight.db import now_iso

VERSAO_MANUAL = "manual"
VERSAO_ANALISTA_FALA = "analista"  # extracoes.versao (midia.registro.VERSAO_ANALISTA)
_IPED = "iped"
TOLERANCIA_DURACAO = 1.0  # s: o fim de um segmento pode passar um pouco da duração que o aparelho informou
MAX_SEGMENTOS = 5000
MAX_TEXTO_SEGMENTO = 20000

# Quem termina em abreviação não fecha a frase ("Fala com o Sr. Silva" é uma frase só).
_ABREVIACOES = {
    "sr",
    "sra",
    "srta",
    "dr",
    "dra",
    "prof",
    "profa",
    "av",
    "ex",
    "exa",
    "etc",
    "obs",
    "ref",
    "tel",
    "cel",
    "pag",
    "pág",
    "ltda",
    "dep",
    "gen",
    "cap",
    "ten",
    "sgt",
}
_FIM_DE_FRASE = re.compile(r"(?<=[.!?…])\s+")


def eh_manual(versao: str | None) -> bool:
    """``manual`` (a do analista) ou ``manual:<login>`` (edição de texto no modo administrador)."""
    return bool(versao) and (versao == VERSAO_MANUAL or versao.startswith(VERSAO_MANUAL + ":"))


def automaticas_substituidas(conn: sqlite3.Connection, ids: list[int]) -> dict[int, dict]:
    """Para cada áudio de ``ids`` cuja transcrição em uso é manual, a automática que ela substituiu (a versão-base
    guardada ao salvar; senão a do IPED; senão a mais recente que não é manual): ``{"texto", "conf"}``. Áudio sem
    automática guardada fica de fora. Serve à exportação, que leva as duas camadas separadas (etapa 3)."""
    out: dict[int, dict] = {}
    for audio_id in sorted(ids_com_manual_em_uso(conn, ids)):
        linhas = conn.execute(
            "SELECT versao, texto, confianca, parametros, criado_em FROM transcricoes WHERE audio_id = ?", (audio_id,)
        ).fetchall()
        auto = [r for r in linhas if not eh_manual(r["versao"]) and (r["texto"] or "").strip()]
        if not auto:
            continue
        manual = next((r for r in linhas if r["versao"] == VERSAO_MANUAL), None)
        base = (json.loads(manual["parametros"] or "{}") or {}).get("base") if manual else None
        escolhida = (
            next((r for r in auto if r["versao"] == base), None)
            or next((r for r in auto if r["versao"] == _IPED), None)
            or max(auto, key=lambda r: (r["criado_em"] or "", r["versao"]))
        )
        out[audio_id] = {"texto": escolhida["texto"], "conf": escolhida["confianca"]}
    return out


def ids_com_manual_em_uso(conn: sqlite3.Connection, ids: list[int]) -> set[int]:
    """Dos ``ids``, os áudios cuja transcrição em uso é manual (em lotes: o SQLite limita as variáveis)."""
    out: set[int] = set()
    for i in range(0, len(ids), 500):
        lote = ids[i : i + 500]
        out |= {
            r[0]
            for r in conn.execute(
                f"SELECT id FROM audios WHERE id IN ({','.join('?' * len(lote))}) "
                "AND (transcricao_versao = 'manual' OR transcricao_versao LIKE 'manual:%')",
                lote,
            )
        }
    return out


# ─── Segmentos ───────────────────────────────────────────────────────────────


def texto_dos_segmentos(segmentos: list[dict]) -> str:
    return " ".join(s["texto"] for s in segmentos if s["texto"]).strip()


def _numero(v, campo: str, n: int) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise ValueError(f"Segmento {n}: {campo} precisa ser um número em segundos.")
    if v != v or v < 0:  # NaN ou negativo
        raise ValueError(f"Segmento {n}: {campo} não pode ser negativo.")
    return float(v)


def normalizar_segmentos(segmentos: list[dict], duracao: float | None = None) -> list[dict]:
    """Confere e limpa os segmentos do analista. Segmento sem texto é descartado; os que têm tempo precisam ter início
    e fim, fim ≥ início, ordem crescente de início e (se a duração é conhecida) cair dentro dela."""
    if len(segmentos) > MAX_SEGMENTOS:
        raise ValueError(f"Segmentos demais ({len(segmentos)}); o limite é {MAX_SEGMENTOS}.")
    out: list[dict] = []
    ultimo_inicio = -1.0
    for n, s in enumerate(segmentos, 1):
        texto = " ".join(str(s.get("texto") or "").split())
        if not texto:
            continue
        if len(texto) > MAX_TEXTO_SEGMENTO:
            raise ValueError(f"Segmento {n}: texto longo demais.")
        ini, fim = _numero(s.get("inicio"), "o início", n), _numero(s.get("fim"), "o fim", n)
        if (ini is None) != (fim is None):
            raise ValueError(f"Segmento {n}: informe início e fim, ou nenhum dos dois.")
        if ini is not None and fim is not None:
            if fim < ini:
                raise ValueError(f"Segmento {n}: o fim vem antes do início.")
            if ini < ultimo_inicio:
                raise ValueError(f"Segmento {n}: fora de ordem (começa antes do segmento anterior).")
            if duracao and fim > duracao + TOLERANCIA_DURACAO:
                raise ValueError(f"Segmento {n}: termina depois do fim da mídia ({duracao:.1f} s).")
            ultimo_inicio = ini
            out.append({"inicio": round(ini, 2), "fim": round(fim, 2), "texto": texto})
        else:
            out.append({"inicio": None, "fim": None, "texto": texto})
    if not out:
        raise ValueError("A transcrição está vazia. Para tirar a transcrição manual, use Descartar.")
    return out


def _termina_em_abreviacao(frase: str) -> bool:
    ult = frase.split()[-1] if frase.split() else ""
    if not ult.endswith("."):
        return False
    base = ult.rstrip(".").lower()
    return base in _ABREVIACOES or (len(base) == 1 and base.isalpha())  # "J. Silva"


def frases(texto: str) -> list[str]:
    """Parte um texto corrido em frases: por quebra de linha e por ``. ! ? …`` (sem cortar em abreviações)."""
    bruto: list[str] = []
    for par in re.split(r"\n+", texto.strip()):
        bruto += [f.strip() for f in _FIM_DE_FRASE.split(par) if f.strip()]
    out: list[str] = []
    for f in bruto:
        if out and _termina_em_abreviacao(out[-1]):
            out[-1] += " " + f
        else:
            out.append(f)
    return out


def dividir_texto(texto: str, duracao: float | None = None, distribuir: bool = True) -> list[dict]:
    """Segmentos a partir de um texto corrido. Com ``distribuir`` e uma ``duracao``, os tempos são contíguos e
    proporcionais ao tamanho de cada frase (ponto de partida: o analista ajusta onde errou); sem isso, sem tempo."""
    fs = frases(texto)
    if not fs:
        return []
    if not distribuir or not duracao or duracao <= 0:
        return [{"inicio": None, "fim": None, "texto": f} for f in fs]
    total = sum(len(f) for f in fs)
    out, acc = [], 0.0
    for i, f in enumerate(fs):
        ini = acc
        acc += duracao * len(f) / total
        fim = duracao if i == len(fs) - 1 else acc
        out.append({"inicio": round(ini, 2), "fim": round(fim, 2), "texto": f})
    return out


# ─── Leitura ─────────────────────────────────────────────────────────────────


def _item(conn: sqlite3.Connection, audio_id: int) -> sqlite3.Row:
    a = conn.execute(
        "SELECT id, tipo, duracao, transcricao, confianca, status_transcricao, transcricao_versao FROM audios "
        "WHERE id = ?",
        (audio_id,),
    ).fetchone()
    if a is None:
        raise KeyError("Item não encontrado.")
    return a


def _anexo_de_video(conn: sqlite3.Connection, audio_id: int, anexo_id: int | None) -> int:
    if anexo_id is not None:
        r = conn.execute("SELECT id FROM anexos WHERE id = ? AND audio_id = ?", (anexo_id, audio_id)).fetchone()
    else:
        r = conn.execute(
            "SELECT id FROM anexos WHERE audio_id = ? AND tipo = 'video' ORDER BY seq, id LIMIT 1", (audio_id,)
        ).fetchone()
    if r is None:
        raise ValueError("Este item não tem um vídeo para transcrever.")
    return r[0]


def _segmentos_json(texto: str | None) -> list[dict]:
    try:
        v = json.loads(texto or "[]")
    except ValueError:
        return []
    return v if isinstance(v, list) else []


def ler(conn: sqlite3.Connection, audio_id: int, anexo_id: int | None = None) -> dict:
    """O que o editor precisa: a transcrição em uso (manual, se houver) com segmentos, a duração e a base.

    ``base_segmentos`` é a transcrição automática em uso quando a manual não existe (ponto de partida da edição)."""
    a = _item(conn, audio_id)
    if a["tipo"] == "audio":
        em_uso = a["transcricao_versao"] or _IPED
        manual = conn.execute(
            "SELECT texto, segmentos, parametros, criado_em FROM transcricoes WHERE audio_id = ? AND versao = ?",
            (audio_id, VERSAO_MANUAL),
        ).fetchone()
        auto = conn.execute(
            "SELECT texto, segmentos FROM transcricoes WHERE audio_id = ? AND versao = ?",
            (audio_id, em_uso if not eh_manual(em_uso) else _IPED),
        ).fetchone()
        base_texto = auto["texto"] if auto else (a["transcricao"] if not eh_manual(em_uso) else None)
        base_segs = _segmentos_json(auto["segmentos"]) if auto else []
        base_versao = em_uso if not eh_manual(em_uso) else (_IPED if auto else None)
        anexo = None
        anexos_video = []
    elif a["tipo"] == "video":
        anexo = _anexo_de_video(conn, audio_id, anexo_id)
        manual = conn.execute(
            "SELECT texto, dados AS segmentos, NULL AS parametros, criado_em FROM extracoes "
            "WHERE anexo_id = ? AND tipo = 'fala' AND versao = ?",
            (anexo, VERSAO_ANALISTA_FALA),
        ).fetchone()
        auto = conn.execute(
            "SELECT versao, texto, dados FROM extracoes WHERE anexo_id = ? AND tipo = 'fala' AND versao != ? "
            "AND status = 'ok' ORDER BY em_uso DESC, criado_em DESC LIMIT 1",
            (anexo, VERSAO_ANALISTA_FALA),
        ).fetchone()
        base_texto = auto["texto"] if auto else None
        base_segs = (json.loads(auto["dados"] or "{}") or {}).get("segmentos") or [] if auto else []
        base_versao = auto["versao"] if auto else None
        anexos_video = [
            {"id": r["id"], "nome": r["nome"] or f"vídeo {r['seq'] + 1}"}
            for r in conn.execute(
                "SELECT id, seq, nome FROM anexos WHERE audio_id = ? AND tipo = 'video' ORDER BY seq, id", (audio_id,)
            )
        ]
    else:
        raise ValueError("A transcrição manual vale para áudios e vídeos.")
    segs_manual: list[dict] = []
    if manual is not None:
        bruto = manual["segmentos"]
        segs_manual = (
            (json.loads(bruto or "{}") or {}).get("segmentos") or [] if a["tipo"] == "video" else _segmentos_json(bruto)
        )
    return {
        "audio_id": audio_id,
        "tipo": a["tipo"],
        "anexo_id": anexo,
        "anexos_video": anexos_video,  # vários vídeos no mesmo item: o editor deixa escolher qual transcrever
        "duracao": a["duracao"],
        "tem_manual": manual is not None,
        "manual": {
            "texto": manual["texto"],
            "segmentos": [_publico(s) for s in segs_manual],
            "criado_em": manual["criado_em"],
        }
        if manual is not None
        else None,
        "base_versao": base_versao,
        "base_texto": base_texto,
        "base_segmentos": [_publico(s) for s in base_segs],
    }


def _publico(s: dict) -> dict:
    return {"inicio": s.get("inicio"), "fim": s.get("fim"), "texto": s.get("texto") or ""}


# ─── Gravação ────────────────────────────────────────────────────────────────


def salvar_manual(
    conn: sqlite3.Connection,
    audio_id: int,
    segmentos: list[dict],
    usuario: str | None,
    *,
    anexo_id: int | None = None,
) -> dict:
    """Grava a transcrição manual e a põe em uso. A do IPED é guardada antes da primeira troca (como em ``adotar``)."""
    a = _item(conn, audio_id)
    segs = normalizar_segmentos(segmentos, a["duracao"])
    texto = texto_dos_segmentos(segs)
    if a["tipo"] == "audio":
        antes = a["transcricao_versao"] or _IPED
        if a["transcricao_versao"] is None:
            conn.execute(
                "INSERT OR IGNORE INTO transcricoes(audio_id, versao, texto, confianca, parametros, criado_em) "
                "VALUES (?,?,?,?,?,?)",
                (
                    audio_id,
                    _IPED,
                    a["transcricao"],
                    a["confianca"],
                    json.dumps({"status_transcricao": a["status_transcricao"]}),
                    now_iso(),
                ),
            )
        ant = conn.execute(
            "SELECT parametros FROM transcricoes WHERE audio_id = ? AND versao = ?", (audio_id, VERSAO_MANUAL)
        ).fetchone()
        base = (json.loads(ant["parametros"] or "{}") if ant else {}).get("base") or (
            antes if not eh_manual(antes) else None
        )
        par = {"autor": usuario, "base": base, "manual": True}
        conn.execute(
            "INSERT INTO transcricoes(audio_id, versao, texto, segmentos, confianca, parametros, criado_em) "
            "VALUES (?,?,?,?,NULL,?,?) ON CONFLICT(audio_id, versao) DO UPDATE SET texto=excluded.texto, "
            "segmentos=excluded.segmentos, confianca=NULL, suspeita=NULL, parametros=excluded.parametros, "
            "criado_em=excluded.criado_em",
            (audio_id, VERSAO_MANUAL, texto, json.dumps(segs, ensure_ascii=False), json.dumps(par), now_iso()),
        )
        # O que o analista escreveu não passa pelo limiar de confiança: vale como "ok".
        conn.execute(
            "UPDATE audios SET transcricao = ?, confianca = NULL, status_transcricao = 'ok', transcricao_versao = ? "
            "WHERE id = ?",
            (texto, VERSAO_MANUAL, audio_id),
        )
        conn.commit()
        return {"audio_id": audio_id, "anexo_id": None, "texto": texto, "segmentos": segs, "antes_versao": antes}
    if a["tipo"] == "video":
        from kinsight.midia.registro import corrigir

        anexo = _anexo_de_video(conn, audio_id, anexo_id)
        r = corrigir(
            conn,
            anexo,
            "fala",
            texto,
            usuario,
            dados={"segmentos": segs, "manual": True},
        )
        return {
            "audio_id": audio_id,
            "anexo_id": anexo,
            "texto": texto,
            "segmentos": segs,
            "antes_versao": (r["antes"] or {}).get("versao"),
        }
    raise ValueError("A transcrição manual vale para áudios e vídeos.")


def descartar_manual(
    conn: sqlite3.Connection,
    audio_id: int,
    *,
    limiar_confianca: float,
    anexo_id: int | None = None,
) -> dict:
    """Tira a transcrição manual e volta à automática (a que ela substituiu; o IPED se não houver outra)."""
    a = _item(conn, audio_id)
    if a["tipo"] == "audio":
        from kinsight.transcricao import adotar

        m = conn.execute(
            "SELECT parametros FROM transcricoes WHERE audio_id = ? AND versao = ?", (audio_id, VERSAO_MANUAL)
        ).fetchone()
        if m is None and not eh_manual(a["transcricao_versao"]):
            raise KeyError("Este item não tem transcrição manual.")
        base = (json.loads(m["parametros"] or "{}") if m else {}).get("base")
        conn.execute("DELETE FROM transcricoes WHERE audio_id = ? AND versao = ?", (audio_id, VERSAO_MANUAL))
        # Volta ao texto do IPED e destrava a adoção; depois adota a automática que estava em uso antes da manual.
        orig = conn.execute(
            "SELECT texto, confianca, parametros FROM transcricoes WHERE audio_id = ? AND versao = ?",
            (audio_id, _IPED),
        ).fetchone()
        if eh_manual(a["transcricao_versao"]):
            status = (json.loads(orig["parametros"] or "{}") if orig else {}).get("status_transcricao") or "vazia"
            conn.execute(
                "UPDATE audios SET transcricao = ?, confianca = ?, status_transcricao = ?, transcricao_versao = NULL "
                "WHERE id = ?",
                (orig["texto"] if orig else None, orig["confianca"] if orig else None, status, audio_id),
            )
        conn.commit()
        if base and base != _IPED and not eh_manual(base):
            adotar(conn, base, limiar_confianca=limiar_confianca, audios=[audio_id], incluir_suspeitas=True)
        em_uso = conn.execute("SELECT transcricao_versao FROM audios WHERE id = ?", (audio_id,)).fetchone()[0]
        return {"audio_id": audio_id, "versao_em_uso": em_uso or _IPED}
    if a["tipo"] == "video":
        from kinsight.midia.registro import atualizar_busca

        anexo = _anexo_de_video(conn, audio_id, anexo_id)
        if not conn.execute(
            "SELECT 1 FROM extracoes WHERE anexo_id = ? AND tipo = 'fala' AND versao = ?",
            (anexo, VERSAO_ANALISTA_FALA),
        ).fetchone():
            raise KeyError("Este vídeo não tem transcrição manual.")
        conn.execute(
            "DELETE FROM extracoes WHERE anexo_id = ? AND tipo = 'fala' AND versao = ?", (anexo, VERSAO_ANALISTA_FALA)
        )
        ficou = conn.execute(
            "SELECT id, versao FROM extracoes WHERE anexo_id = ? AND tipo = 'fala' "
            "ORDER BY (status = 'ok') DESC, criado_em DESC LIMIT 1",
            (anexo,),
        ).fetchone()
        if ficou:
            conn.execute(
                "UPDATE extracoes SET em_uso = (id = ?) WHERE anexo_id = ? AND tipo = 'fala'", (ficou[0], anexo)
            )
        atualizar_busca(conn, [audio_id])
        conn.commit()
        return {"audio_id": audio_id, "versao_em_uso": ficou[1] if ficou else None}
    raise ValueError("A transcrição manual vale para áudios e vídeos.")
