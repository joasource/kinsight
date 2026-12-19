"""Rostos do caso: examina as imagens e vídeos anexados e as fotos de perfil, grava cada rosto (caixa, qualidade,
vetor, recorte) e liga o exame a todos os anexos com o mesmo conteúdo.

Cada conteúdo (SHA-256) é examinado uma vez por motor (``rosto_arquivos``); um anexo ou foto de perfil com o mesmo
conteúdo de outro já examinado só ganha a ligação (``rosto_origens``). Os recortes (e, nos vídeos, o quadro em que
o rosto aparece melhor) ficam na pasta do caso, em ``midia/rostos/…``, com SHA-256, e vão junto no pacote do caso.
"""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from kinsight.anexos_io import COLUNAS_ORIGEM, JUNCAO_ORIGEM, Origem, origem_da_linha, pasta_cache, tem_arquivo_sql
from kinsight.db import now_iso
from kinsight.log import falha_item, logger
from kinsight.midia import pasta_do_caso
from kinsight.midia.motores import FaltaPrograma, sondar
from kinsight.query import SQL_ANEXO_LIVE, SQL_GOOGLE_FOTOS
from kinsight.rostos.motor import Motor, Rosto, jpeg, ler_imagem, trilhas_video
from kinsight.tarefas.base import Cancelada

log = logger(__name__)

PASTA_ROSTOS = Path("midia") / "rostos"  # dentro da pasta do caso
TIPOS = ("imagem", "video")  # tipos de anexo examinados (figurinhas e documentos ficam de fora)
LOTE_COMMIT = 10


@dataclass
class Item:
    """Um arquivo a examinar: anexo de mensagem ou foto de perfil."""

    tipo: str  # imagem | video | perfil
    origem: Origem  # onde estão os bytes (arquivo solto ou dentro de um zip)
    sha256: str | None
    anexo_id: int | None = None
    foto_id: int | None = None
    audio_id: int | None = None

    @property
    def rotulo(self) -> str:
        return f"anexo {self.anexo_id}" if self.anexo_id else f"foto de perfil {self.foto_id}"


def _sha_confiavel(r: sqlite3.Row) -> str | None:
    """SHA-256 do relatório, se a cópia confere com ele; senão, calculado do arquivo na hora do exame."""
    return (r["sha256"] or "").lower() or None if r["hash_ok"] != 0 else None


def _pendente(col: str, alias: str, com_erro: bool) -> str:
    sem_exame = f"NOT EXISTS (SELECT 1 FROM rosto_origens o WHERE o.{col} = {alias}.id)"
    if not com_erro:
        return sem_exame
    return (
        f"({sem_exame} OR EXISTS (SELECT 1 FROM rosto_origens o JOIN rosto_arquivos r ON r.id = o.arquivo_id "
        f"WHERE o.{col} = {alias}.id AND r.status = 'erro'))"
    )


def fila(
    conn: sqlite3.Connection,
    *,
    imagens: bool = True,
    videos: bool = True,
    perfis: bool = True,
    conversas: list[int] | None = None,
    anexos: list[int] | None = None,
    itens: list[int] | None = None,
    limite: int | None = None,
    pendentes: bool = True,
    google_fotos: bool = False,
    fontes: list[int] | None = None,
    com_erro: bool = False,
) -> list[Item]:
    """Arquivos a examinar, na ordem do tempo. ``pendentes``: só os que ainda não têm exame ligado. ``fontes``: só
    os delas (o Google Fotos continua fora sem ``google_fotos``, como na contagem por fonte da Central). As fotos de
    perfil entram só no caso todo ou por fonte (sem filtro de conversa, anexo ou item). ``com_erro`` (com
    ``pendentes``): também os ligados a um exame que deu erro (o Refazer da Central, sem percorrer os que deram
    certo: num retorno do Google seriam milhares de arquivos dentro de zip)."""
    tipos = [t for t, sim in (("imagem", imagens), ("video", videos)) if sim]
    out: list[Item] = []
    cache = pasta_cache(conn)
    if tipos:
        w, p = [f"x.tipo IN ({','.join('?' * len(tipos))})", tem_arquivo_sql("x")], list(tipos)
        for col, ids in (("a.conversa_id", conversas), ("x.id", anexos), ("x.audio_id", itens), ("a.fonte_id", fontes)):
            if ids:
                w.append(f"{col} IN ({','.join('?' * len(ids))})")
                p += ids
        if pendentes:
            w.append(_pendente("anexo_id", "x", com_erro))
        if not anexos:
            w.append(f"NOT {SQL_ANEXO_LIVE}")
            if not (google_fotos or itens or conversas):
                w.append(f"NOT {SQL_GOOGLE_FOTOS}")
        out += [
            Item(r["tipo"], origem_da_linha(r, cache), _sha_confiavel(r), anexo_id=r["id"], audio_id=r["audio_id"])
            for r in conn.execute(
                f"""
                    SELECT x.id, x.audio_id, x.tipo, x.sha256, x.hash_ok, x.nome, {COLUNAS_ORIGEM} FROM anexos x
                    {JUNCAO_ORIGEM} JOIN audios a ON a.id = x.audio_id
                    WHERE {" AND ".join(w)} ORDER BY a.ts_epoch, x.id""",
                p,
            )
        ]
    if perfis and not (conversas or anexos or itens):
        w = "f.arquivo_local IS NOT NULL" + (f" AND {_pendente('foto_id', 'f', com_erro)}" if pendentes else "")
        if fontes:
            w += f" AND f.fonte_id IN ({','.join('?' * len(fontes))})"
        out += [
            Item("perfil", Origem(arquivo=r["arquivo_local"]), _sha_confiavel(r), foto_id=r["id"])
            for r in conn.execute(
                "SELECT f.id, f.sha256, f.hash_ok, f.arquivo_local FROM fotos_perfil f "
                f"WHERE {w} ORDER BY f.titular DESC, f.id",
                list(fontes or ()),
            )
        ]
    return out[:limite] if limite else out


@dataclass
class Estatisticas:
    examinados: int = 0  # conteúdos examinados agora
    herdados: int = 0  # ligados a um exame que já existia (mesmo conteúdo)
    sem_arquivo: int = 0
    com_rosto: int = 0
    sem_rosto: int = 0
    ilegiveis: int = 0
    rostos: int = 0
    qualidade: dict = field(default_factory=lambda: {"boa": 0, "media": 0, "ruim": 0})
    quadros: int = 0
    erros: list[str] = field(default_factory=list)


def _sha_arquivo(origem: Origem) -> str:
    return origem.sha256().lower()


def _ligar(conn: sqlite3.Connection, arquivo_id: int, item: Item) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO rosto_origens (arquivo_id, anexo_id, foto_id) VALUES (?, ?, ?)",
        (arquivo_id, item.anexo_id, item.foto_id),
    )


def _rel(p: Path, pasta: Path) -> str:
    return p.relative_to(pasta).as_posix()


def _gravar_rosto(
    conn: sqlite3.Connection,
    arquivo_id: int,
    seq: int,
    r: Rosto,
    img: np.ndarray,
    pasta: Path,
    destino: Path,
    *,
    vetor: np.ndarray | None = None,
    tempo: float | None = None,
    inicio: float | None = None,
    fim: float | None = None,
    n_quadros: int | None = None,
) -> None:
    recorte = destino / f"r_{seq:03d}.jpg"
    sha_recorte = jpeg(Motor.recorte(img, r), recorte)
    quadro = sha_quadro = None
    if tempo is not None:  # vídeo: o quadro inteiro, para ver o rosto no contexto
        q = destino / f"q_{seq:03d}.jpg"
        sha_quadro, quadro = jpeg(img, q), _rel(q, pasta)
    w, h = r.largura_img, r.altura_img
    pontos = [[round(float(x) / w, 4), round(float(y) / h, 4)] for x, y in r.pontos]
    v = (vetor if vetor is not None else r.vetor).astype(np.float32)
    conn.execute(
        """
        INSERT INTO rostos (arquivo_id, seq, tempo, inicio, fim, n_quadros, caixa, pontos, deteccao, lado_px, nitidez,
                            yaw, pitch, qualidade, motivos, vetor, recorte, recorte_sha256, quadro, quadro_sha256)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            arquivo_id,
            seq,
            tempo,
            inicio,
            fim,
            n_quadros,
            json.dumps(r.caixa_rel),
            json.dumps(pontos),
            r.det,
            round(r.lado_px, 1),
            r.nitidez,
            r.yaw,
            r.pitch,
            r.qualidade,
            json.dumps(r.motivos(), ensure_ascii=False),
            v.tobytes(),
            _rel(recorte, pasta),
            sha_recorte,
            quadro,
            sha_quadro,
        ),
    )


def _examinar(
    conn: sqlite3.Connection,
    motor: Motor,
    item: Item,
    sha: str,
    pasta: Path,
    usuario: str | None,
    st: Estatisticas,
    *,
    ao_quadro: Callable[[int, int | None], None] | None = None,
) -> int:
    """Examina o arquivo e grava o exame com os rostos; devolve o id em ``rosto_arquivos``."""
    with item.origem.caminho_real(legivel=True) as arquivo:  # dentro de um zip: cópia temporária, apagada ao sair
        return _examinar_arquivo(conn, motor, item, str(arquivo), sha, pasta, usuario, st, ao_quadro=ao_quadro)


def _examinar_arquivo(
    conn: sqlite3.Connection,
    motor: Motor,
    item: Item,
    caminho: str,
    sha: str,
    pasta: Path,
    usuario: str | None,
    st: Estatisticas,
    *,
    ao_quadro: Callable[[int, int | None], None] | None = None,
) -> int:
    t0 = time.monotonic()
    cfg = motor.cfg
    sonda = sondar(caminho)
    destino = pasta / PASTA_ROSTOS / sha[:2] / sha[:16]
    tipo = "video" if sonda.tipo == "video" and sonda.largura else "imagem"
    param = {"det_limiar": cfg.det_limiar, "min_px": cfg.min_px, "lado_max": cfg.lado_max}
    if tipo == "video":
        param |= {
            "video_fps": cfg.video_fps,
            "video_max_quadros": cfg.video_max_quadros,
            "trilha_limiar": cfg.trilha_limiar,
        }
    status, erro, n_quadros = "ok", None, None
    achados: list[tuple] = []
    if sonda.tipo not in ("imagem", "video") or not sonda.largura:
        status = "ilegivel"
    else:
        try:
            if tipo == "imagem":
                img = ler_imagem(caminho, cfg.lado_max)
                achados = [(r, img, {}) for r in motor.rostos(img)]
            else:
                est = (
                    min(cfg.video_max_quadros, max(1, round(sonda.duracao * cfg.video_fps))) if sonda.duracao else None
                )
                trilhas, n_quadros = trilhas_video(
                    motor,
                    caminho,
                    ao_quadro=(lambda q: ao_quadro(q, est)) if ao_quadro else None,
                )
                st.quadros += n_quadros
                achados = [
                    (
                        tr.rosto,
                        tr.imagem,
                        {
                            "vetor": tr.centro(),
                            "tempo": tr.tempo,
                            "inicio": tr.inicio,
                            "fim": tr.fim,
                            "n_quadros": tr.n_quadros,
                        },
                    )
                    for tr in trilhas
                ]
        except (FaltaPrograma, Cancelada):
            raise
        except ValueError as e:  # imagem que o ffmpeg não decodifica direito
            status, erro = "ilegivel", str(e)[:300]
        except Exception as e:
            falha_item(log, e, "Rostos, %s: falha na detecção", item.rotulo)
            status, erro = "erro", f"{item.rotulo}: {type(e).__name__}: {e}"[:500]
    if status == "ok" and not achados:
        status = "sem_rosto"
    cur = conn.execute(
        """
        INSERT INTO rosto_arquivos (sha256, motor, tipo, status, n_rostos, largura, altura, duracao, quadros,
                                    parametros, erro, duracao_proc, criado_em, criado_por)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            sha,
            motor.versao,
            tipo,
            status,
            len(achados),
            sonda.largura,
            sonda.altura,
            sonda.duracao,
            n_quadros,
            json.dumps(param),
            erro,
            None,
            now_iso(),
            usuario,
        ),
    )
    arquivo_id = cur.lastrowid
    for seq, (r, img, extra) in enumerate(achados, start=1):
        _gravar_rosto(conn, arquivo_id, seq, r, img, pasta, destino, **extra)
        st.qualidade[r.qualidade] += 1
    conn.execute(
        "UPDATE rosto_arquivos SET duracao_proc = ? WHERE id = ?", (round(time.monotonic() - t0, 3), arquivo_id)
    )
    st.rostos += len(achados)
    if status == "ok":
        st.com_rosto += 1
    elif status == "sem_rosto":
        st.sem_rosto += 1
    elif status == "ilegivel":
        st.ilegiveis += 1
    else:
        st.erros.append(erro)
    return arquivo_id


def detectar(
    conn: sqlite3.Connection,
    motor: Motor,
    itens: list[Item],
    *,
    refazer: bool = False,
    usuario: str | None = None,
    progresso: Callable[..., None] | None = None,
    cancelado: Callable[[], None] | None = None,
) -> Estatisticas:
    """Examina os ``itens``. Conteúdo já examinado por este motor só ganha a ligação; ``refazer`` examina de novo
    o que deu erro (o resto fica: os rostos podem ter decisões do analista)."""
    st = Estatisticas()
    pasta = pasta_do_caso(conn)
    ja = {
        r[0]: (r[1], r[2])
        for r in conn.execute("SELECT sha256, id, status FROM rosto_arquivos WHERE motor = ?", (motor.versao,))
    }
    for n, item in enumerate(itens):
        if cancelado:
            cancelado()
        if progresso:
            progresso(n, len(itens), None)
        if not item.origem or not item.origem.disponivel():
            st.sem_arquivo += 1
            continue
        sha = item.sha256 or _sha_arquivo(item.origem)
        anterior = ja.get(sha)
        if anterior and not (refazer and anterior[1] == "erro"):
            _ligar(conn, anterior[0], item)
            st.herdados += 1
        else:
            # A inferência (sobretudo vídeo) leva segundos: não pode segurar a transação de escrita aberta, senão
            # outra tarefa do mesmo caso (ex.: processar itens, que não é exclusiva) estoura "database is locked".
            conn.commit()
            if anterior:
                conn.execute("DELETE FROM rosto_arquivos WHERE id = ?", (anterior[0],))
                conn.commit()

            def _no_quadro(q: int, est: int | None, _n: int = n) -> None:
                if cancelado:
                    cancelado()
                if progresso:
                    det = f"vídeo: quadro {q}/{est}" if est else f"vídeo: quadro {q}"
                    progresso(_n, len(itens), det)

            arquivo_id = _examinar(conn, motor, item, sha, pasta, usuario, st, ao_quadro=_no_quadro)
            _ligar(conn, arquivo_id, item)
            ja[sha] = (
                arquivo_id,
                conn.execute("SELECT status FROM rosto_arquivos WHERE id = ?", (arquivo_id,)).fetchone()[0],
            )
            st.examinados += 1
        if n % LOTE_COMMIT == LOTE_COMMIT - 1:
            conn.commit()
    conn.commit()
    if progresso:
        progresso(len(itens), len(itens), None)
    return st
