"""Busca por rosto, só dentro do caso: a partir de uma foto externa, de um rosto ou de um grupo do caso.

A foto externa fica guardada na pasta do caso (``midia/rostos/buscas/``) com SHA-256; se tiver mais de um rosto,
o analista escolhe qual. A comparação vai contra **todos** os rostos do caso (também os de qualidade ruim, que
ficam fora do agrupamento) do mesmo motor, e cada resultado leva a faixa de semelhança. Cada busca é registrada
(``rosto_buscas``: a foto, quem buscou, o motivo, os parâmetros e o resultado daquele momento) e auditada, para a
cadeia de custódia.

É pista para orientar a análise, não perícia de comparação facial.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from kinsight.config import Rostos
from kinsight.db import audit, now_iso
from kinsight.midia import pasta_do_caso
from kinsight.rostos import AVISO, _publico
from kinsight.rostos.agrupamento import faixa, motor_em_uso
from kinsight.rostos.deteccao import PASTA_ROSTOS

PASTA_BUSCAS = PASTA_ROSTOS / "buscas"
TAMANHO_MAX = 40 * 1024 * 1024
EXTENSOES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".heic", ".heif", ".tif", ".tiff"}
LIMITE = 300
LIMITE_FILTRO = 20_000  # filtro da Análise: a lista é o caso todo, não uma primeira página de resultados
TIPOS = ("imagem", "video", "perfil")


class ErroBusca(ValueError):
    pass


# ─── Motor da busca (um por processo, carregado na primeira busca) ───────────

_motor = None
_trava = threading.Lock()


def motor_da_busca(cfg: Rostos, base: Path):
    """Motor para as buscas da interface, no ``busca_device`` (CPU por padrão), reaproveitado entre buscas."""
    global _motor
    from kinsight.rostos.motor import Motor

    with _trava:
        if _motor is None or _motor.cfg.dir_modelos != cfg.dir_modelos:
            _motor = Motor(cfg.model_copy(update={"device": cfg.busca_device}), base)
        return _motor


# ─── Foto externa ────────────────────────────────────────────────────────────


def guardar_foto(conn: sqlite3.Connection, dados: bytes, nome: str | None) -> tuple[str, Path]:
    """Grava a foto na pasta do caso (uma vez por conteúdo). Devolve (SHA-256, caminho)."""
    if not dados:
        raise ErroBusca("Arquivo vazio.")
    if len(dados) > TAMANHO_MAX:
        raise ErroBusca(f"Foto grande demais (máximo {TAMANHO_MAX // 1024 // 1024} MB).")
    sha = hashlib.sha256(dados).hexdigest()
    ext = Path(nome or "").suffix.lower()
    destino = pasta_do_caso(conn) / PASTA_BUSCAS / sha[:2] / f"{sha}{ext if ext in EXTENSOES else '.img'}"
    if not destino.is_file():
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(dados)
    return sha, destino


def _foto_guardada(conn: sqlite3.Connection, sha: str) -> Path:
    sha = sha.lower()
    if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        raise ErroBusca("SHA-256 inválido.")
    achados = sorted((pasta_do_caso(conn) / PASTA_BUSCAS / sha[:2]).glob(f"{sha}.*"))
    if not achados:
        raise KeyError("Foto não encontrada: envie de novo.")
    return achados[0]


@dataclass
class RostoDaFoto:
    seq: int
    caixa: list[float]
    qualidade: str
    motivos: list[str]
    lado_px: float
    recorte: str  # relativo à pasta do caso
    vetor: np.ndarray = field(repr=False)

    def publico(self) -> dict:
        return {k: getattr(self, k) for k in ("seq", "caixa", "qualidade", "motivos", "lado_px", "recorte")}


_cache: OrderedDict[tuple[str, str, str], list[RostoDaFoto]] = OrderedDict()


def rostos_da_foto(conn: sqlite3.Connection, motor, sha: str) -> list[RostoDaFoto]:
    """Rostos da foto guardada (do maior para o menor), com o recorte de cada um ao lado da foto."""
    from kinsight.rostos.motor import Motor, jpeg, ler_imagem

    chave = (str(pasta_do_caso(conn)), sha.lower(), motor.versao)
    if chave in _cache:
        _cache.move_to_end(chave)
        return _cache[chave]
    p = _foto_guardada(conn, sha)
    try:
        img = ler_imagem(p, motor.cfg.lado_max)
    except ValueError as e:
        raise ErroBusca(f"Não foi possível ler a foto: {e}.") from e
    pasta = pasta_do_caso(conn)
    out = []
    achados = sorted(motor.rostos(img), key=lambda r: -r.lado_px)
    for seq, r in enumerate(achados, start=1):
        rec = p.with_name(f"{p.stem}_r{seq:02d}.jpg")
        if not rec.is_file():
            jpeg(Motor.recorte(img, r), rec)
        out.append(
            RostoDaFoto(
                seq,
                r.caixa_rel,
                r.qualidade,
                r.motivos(),
                round(r.lado_px, 1),
                rec.relative_to(pasta).as_posix(),
                r.vetor.astype(np.float32),
            )
        )
    _cache[chave] = out
    while len(_cache) > 32:
        _cache.popitem(last=False)
    return out


def enviar_foto(conn: sqlite3.Connection, motor, dados: bytes, nome: str | None) -> dict:
    """Guarda a foto e devolve os rostos achados nela (para o analista escolher qual buscar)."""
    sha, _ = guardar_foto(conn, dados, nome)
    rostos = rostos_da_foto(conn, motor, sha)
    return {"sha256": sha, "nome": nome, "rostos": [r.publico() for r in rostos], "aviso": AVISO}


# ─── Comparação ──────────────────────────────────────────────────────────────


@dataclass
class Filtros:
    minimo: float | None = None  # semelhança mínima (padrão: faixa fraca)
    limite: int = LIMITE
    tipos: list[str] = field(default_factory=lambda: list(TIPOS))
    conversas: list[int] = field(default_factory=list)
    desde: str | None = None  # data local (AAAA-MM-DD…), inclusive
    ate: str | None = None
    incluir_marcados: bool = False  # rostos marcados "não é rosto" ou "irrelevante"

    def publico(self, cfg: Rostos) -> dict:
        return {
            "minimo": self.minimo if self.minimo is not None else cfg.faixa_fraca,
            "limite": self.limite,
            "tipos": self.tipos,
            "conversas": self.conversas,
            "desde": self.desde,
            "ate": self.ate,
            "incluir_marcados": self.incluir_marcados,
        }


def _origem_passa(o: dict, f: Filtros) -> bool:
    if o["tipo"] == "perfil":
        return "perfil" in f.tipos and not (f.conversas or f.desde or f.ate)
    if f.conversas and o.get("conversa_id") not in f.conversas:
        return False
    ts = o.get("ts_local") or ""
    if f.desde and (not ts or ts < f.desde):
        return False
    return not (f.ate and (not ts or ts[: len(f.ate)] > f.ate))


def comparar(
    conn: sqlite3.Connection, vetor: np.ndarray, motor: str, cfg: Rostos, f: Filtros, excluir: set[int] = frozenset()
) -> list[dict]:
    """[{rosto_id, similaridade, faixa}] dos rostos do caso parecidos com ``vetor``, do mais ao menos parecido."""
    from kinsight.rostos.grupos import _origens

    minimo = f.minimo if f.minimo is not None else cfg.faixa_fraca
    tipos_arq = [t for t in ("imagem", "video") if t in f.tipos] + (["imagem"] if "perfil" in f.tipos else [])
    if not tipos_arq:
        return []
    marca = "" if f.incluir_marcados else "AND (r.marca IS NULL OR r.marca = 'menor')"
    rows = conn.execute(
        f"""
        SELECT r.id, r.arquivo_id, r.vetor, a.tipo FROM rostos r JOIN rosto_arquivos a ON a.id = r.arquivo_id
        WHERE a.motor = ? AND a.tipo IN ({",".join("?" * len(set(tipos_arq)))}) {marca}""",
        (motor, *sorted(set(tipos_arq))),
    ).fetchall()
    rows = [r for r in rows if r["id"] not in excluir]
    if not rows:
        return []
    m = np.frombuffer(b"".join(r["vetor"] for r in rows), np.float32).reshape(len(rows), -1)
    if m.shape[1] != len(vetor):
        raise ErroBusca("O vetor da busca não é do mesmo motor dos rostos do caso.")
    s = m @ vetor.astype(np.float32)
    cand = [i for i in np.argsort(-s, kind="stable") if s[i] >= minimo]  # empate: a ordem do banco, sempre a mesma
    origens = _origens(conn, sorted({rows[i]["arquivo_id"] for i in cand}))
    out = []
    for i in cand:
        r = rows[i]
        os_ = origens.get(r["arquivo_id"], [])
        tipo_ok = [
            o
            for o in os_
            if (o["tipo"] == "perfil" and "perfil" in f.tipos) or (o["tipo"] == "anexo" and r["tipo"] in f.tipos)
        ]
        if not any(_origem_passa(o, f) for o in tipo_ok):
            continue
        sim = float(s[i])
        out.append({"rosto_id": r["id"], "similaridade": round(sim, 4), "faixa": faixa(sim, cfg)})
        if len(out) >= f.limite:
            break
    return out


# ─── Busca (registrada) ──────────────────────────────────────────────────────


def _registrar(
    conn: sqlite3.Connection,
    *,
    origem: str,
    vetor: np.ndarray,
    motor: str,
    cfg: Rostos,
    f: Filtros,
    resultados: list[dict],
    usuario: str | None,
    motivo: str | None,
    ip: str | None,
    rosto_id: int | None = None,
    grupo_id: int | None = None,
    arquivo: str | None = None,
    nome_arquivo: str | None = None,
    sha256: str | None = None,
    extra: dict | None = None,
) -> int:
    param = {
        "filtros": f.publico(cfg),
        "faixas": {"alta": cfg.faixa_alta, "provavel": cfg.faixa_provavel, "fraca": cfg.faixa_fraca},
    } | (extra or {})
    bid = conn.execute(
        """
        INSERT INTO rosto_buscas(origem, rosto_id, grupo_id, arquivo, nome_arquivo, sha256, motor, vetor, parametros,
                                 resultados, n_resultados, motivo, usuario, criado_em)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            origem,
            rosto_id,
            grupo_id,
            arquivo,
            nome_arquivo,
            sha256,
            motor,
            vetor.astype(np.float32).tobytes(),
            json.dumps(param, ensure_ascii=False),
            json.dumps(resultados),
            len(resultados),
            motivo,
            usuario,
            now_iso(),
        ),
    ).lastrowid
    conn.commit()
    audit(
        conn,
        usuario,
        "rosto_buscar",
        str(bid),
        json.dumps(
            {
                "origem": origem,
                "rosto_id": rosto_id,
                "grupo_id": grupo_id,
                "sha256": sha256,
                "n": len(resultados),
                "motivo": motivo,
            },
            ensure_ascii=False,
        ),
        ip,
    )
    return bid


def _motor_do_caso(conn: sqlite3.Connection) -> str:
    m = motor_em_uso(conn)
    if m is None:
        raise ErroBusca('Nenhum rosto detectado no caso ainda: rode antes "Detectar rostos".')
    return m


def buscar_foto(
    conn: sqlite3.Connection,
    motor,
    cfg: Rostos,
    sha: str,
    seq: int | None,
    f: Filtros,
    *,
    nome: str | None = None,
    usuario: str | None,
    motivo: str | None = None,
    ip: str | None = None,
    extra: dict | None = None,
) -> int:
    m = _motor_do_caso(conn)
    if motor.versao != m:
        raise ErroBusca(f"Os rostos do caso foram examinados com outro motor ({m}); o desta busca é {motor.versao}.")
    rostos = rostos_da_foto(conn, motor, sha)
    if not rostos:
        raise ErroBusca("Nenhum rosto encontrado na foto.")
    if seq is None:
        if len(rostos) > 1:
            raise ErroBusca(f"A foto tem {len(rostos)} rostos: escolha qual buscar.")
        seq = 1
    r = next((x for x in rostos if x.seq == seq), None)
    if r is None:
        raise ErroBusca(f"A foto não tem o rosto {seq}.")
    res = comparar(conn, r.vetor, m, cfg, f)
    p = _foto_guardada(conn, sha)
    return _registrar(
        conn,
        origem="foto",
        vetor=r.vetor,
        motor=m,
        cfg=cfg,
        f=f,
        resultados=res,
        usuario=usuario,
        motivo=motivo,
        ip=ip,
        arquivo=p.relative_to(pasta_do_caso(conn)).as_posix(),
        nome_arquivo=nome,
        sha256=sha.lower(),
        extra={"rosto_da_foto": r.publico(), "rostos_na_foto": len(rostos)} | (extra or {}),
    )


def buscar_rosto(
    conn: sqlite3.Connection,
    cfg: Rostos,
    rosto_id: int,
    f: Filtros,
    *,
    usuario: str | None,
    motivo: str | None = None,
    ip: str | None = None,
    extra: dict | None = None,
    excluir_proprio: bool = True,
) -> int:
    r = conn.execute(
        "SELECT r.vetor, a.motor FROM rostos r JOIN rosto_arquivos a ON a.id = r.arquivo_id WHERE r.id = ?", (rosto_id,)
    ).fetchone()
    if r is None:
        raise KeyError("Rosto não encontrado.")
    v = np.frombuffer(r["vetor"], np.float32)
    res = comparar(conn, v, r["motor"], cfg, f, excluir={rosto_id} if excluir_proprio else frozenset())
    m = conn.execute("SELECT grupo_id FROM rosto_membros WHERE rosto_id = ?", (rosto_id,)).fetchone()
    return _registrar(
        conn,
        origem="rosto",
        vetor=v,
        motor=r["motor"],
        cfg=cfg,
        f=f,
        resultados=res,
        usuario=usuario,
        motivo=motivo,
        ip=ip,
        rosto_id=rosto_id,
        extra={"grupo_do_rosto": _retrato_grupo(conn, m[0]) if m else None} | (extra or {}),
    )


def buscar_grupo(
    conn: sqlite3.Connection,
    cfg: Rostos,
    grupo_id: int,
    f: Filtros,
    *,
    usuario: str | None,
    motivo: str | None = None,
    ip: str | None = None,
    incluir_membros: bool = False,
) -> int:
    """Pelo centro do grupo; os rostos que já estão nele ficam de fora (``incluir_membros`` os mantém)."""
    g = conn.execute("SELECT centro FROM rosto_grupos WHERE id = ?", (grupo_id,)).fetchone()
    if g is None:
        raise KeyError("Grupo de rostos não encontrado.")
    if g["centro"] is None:
        raise ErroBusca("O grupo ainda não tem rostos.")
    m = _motor_do_caso(conn)
    v = np.frombuffer(g["centro"], np.float32)
    membros = (
        set()
        if incluir_membros
        else {r[0] for r in conn.execute("SELECT rosto_id FROM rosto_membros WHERE grupo_id = ?", (grupo_id,))}
    )
    res = comparar(conn, v, m, cfg, f, excluir=membros)
    return _registrar(
        conn,
        origem="grupo",
        vetor=v,
        motor=m,
        cfg=cfg,
        f=f,
        resultados=res,
        usuario=usuario,
        motivo=motivo,
        ip=ip,
        grupo_id=grupo_id,
        extra={"incluir_membros": incluir_membros, "grupo_na_busca": _retrato_grupo(conn, grupo_id)},
    )


def _retrato_grupo(conn: sqlite3.Connection, grupo_id: int) -> dict | None:
    """O grupo como estava no momento da busca (o registro não pode mudar se ele for renomeado ou desfeito)."""
    g = conn.execute(
        "SELECT g.id, g.rotulo, g.estado, g.n_rostos, e.nome AS pessoa FROM rosto_grupos g "
        "LEFT JOIN entidades e ON e.id = g.entidade_id AND g.estado = 'confirmada' WHERE g.id = ?",
        (grupo_id,),
    ).fetchone()
    return {k: g[k] for k in ("id", "rotulo", "estado", "n_rostos", "pessoa")} if g else None


def _nome_grupo(rotulo: str | None, pessoa: str | None) -> str:
    return (rotulo or "sem nome") + (f" ({pessoa})" if pessoa else "")


def descricao(b) -> str:
    """De onde veio o rosto buscado, como estava no momento da busca (e, se mudou, como está hoje). ``b`` tem as
    colunas da busca, ``parametros`` (dict ou JSON), ``grupo`` e ``pessoa_grupo`` (o grupo hoje)."""
    p = b["parametros"] if isinstance(b["parametros"], dict) else json.loads(b["parametros"] or "{}")
    if b["origem"] == "foto":
        s = f"foto enviada: {b['nome_arquivo'] or 'sem nome'} (SHA-256 {b['sha256'] or '—'})"
        if (n := p.get("rostos_na_foto") or 0) > 1:
            s += f", rosto {(p.get('rosto_da_foto') or {}).get('seq', '?')} de {n}"
        return s
    if b["origem"] == "rosto":
        s = f"rosto #{b['rosto_id']} do caso" if b["rosto_id"] else "rosto do caso (apagado depois)"
        if g := p.get("grupo_do_rosto"):
            s += f", do grupo {_nome_grupo(g['rotulo'], g.get('pessoa'))} no momento da busca"
        return s
    hoje = _nome_grupo(b["grupo"], b["pessoa_grupo"]) if b["grupo_id"] and b["grupo"] else None
    na = p.get("grupo_na_busca")
    if not na:  # buscas anteriores ao retrato
        return f"grupo {hoje or '#' + str(b['grupo_id'])}" if b["grupo_id"] else "grupo do caso (desfeito depois)"
    antes = _nome_grupo(na["rotulo"], na.get("pessoa"))
    n = na.get("n_rostos")
    s = f"grupo {antes}" + (f", {n} rosto{'s' if n > 1 else ''}" if n else "") + ", no momento da busca"
    if not b["grupo_id"]:
        s += "; o grupo foi desfeito depois"
    elif hoje and hoje != antes:
        s += f"; hoje: {hoje}"
    return s


# ─── Consultas ───────────────────────────────────────────────────────────────

COM_GRUPO = (
    "SELECT b.*, g.rotulo AS grupo, e.nome AS pessoa_grupo FROM rosto_buscas b "
    "LEFT JOIN rosto_grupos g ON g.id = b.grupo_id "
    "LEFT JOIN entidades e ON e.id = g.entidade_id AND g.estado = 'confirmada' "
)


def _resumo(r: sqlite3.Row) -> dict:
    d = {k: r[k] for k in r.keys() if k not in ("vetor", "resultados", "arquivo")}  # noqa: SIM118
    d["parametros"] = json.loads(r["parametros"] or "{}")
    d["tem_foto"] = bool(r["arquivo"])
    d["descricao"] = descricao(d)
    return d


def listar(conn: sqlite3.Connection, limite: int = 200) -> list[dict]:
    return [_resumo(r) for r in conn.execute(COM_GRUPO + "ORDER BY b.id DESC LIMIT ?", (limite,))]


def ver(conn: sqlite3.Connection, busca_id: int) -> dict:
    """A busca como foi registrada (rostos e semelhanças daquele momento), com o que se sabe hoje de cada rosto
    (grupo, pessoa confirmada, onde aparece)."""
    from kinsight.rostos.grupos import _nomes_conversas, _origens

    b = conn.execute(COM_GRUPO + "WHERE b.id = ?", (busca_id,)).fetchone()
    if b is None:
        raise KeyError("Busca não encontrada.")
    res = json.loads(b["resultados"] or "[]")
    ids = [x["rosto_id"] for x in res]
    rostos: dict[int, dict] = {}
    for i in range(0, len(ids), 900):
        parte = ids[i : i + 900]
        for r in conn.execute(
            f"""
                SELECT r.*, a.tipo AS arquivo_tipo, a.motor, g.id AS grupo_id, g.rotulo AS grupo,
                       g.estado AS grupo_estado, e.nome AS pessoa
                FROM rostos r JOIN rosto_arquivos a ON a.id = r.arquivo_id
                LEFT JOIN rosto_membros m ON m.rosto_id = r.id LEFT JOIN rosto_grupos g ON g.id = m.grupo_id
                LEFT JOIN entidades e ON e.id = g.entidade_id AND g.estado = 'confirmada'
                WHERE r.id IN ({",".join("?" * len(parte))})""",
            parte,
        ):
            rostos[r["id"]] = _publico(r)
    origens = _origens(conn, sorted({d["arquivo_id"] for d in rostos.values()}))
    nomes = _nomes_conversas(conn, {o.get("conversa_id") for v in origens.values() for o in v})
    itens = []
    for x in res:
        d = rostos.get(x["rosto_id"])
        if d is None:  # rosto apagado depois da busca
            itens.append(x | {"apagado": True})
            continue
        os_ = [
            o | ({"conversa": nomes.get(o["conversa_id"])} if o.get("conversa_id") else {})
            for o in origens.get(d["arquivo_id"], [])
        ]
        itens.append(x | {"rosto": d, "origens": os_})
    por_faixa = {k: sum(1 for x in res if x["faixa"] == k) for k in ("alta", "provavel", "fraca")}
    return _resumo(b) | {"resultados": itens, "por_faixa": por_faixa, "aviso": AVISO}


def caminho(conn: sqlite3.Connection, busca_id: int, qual: str = "foto") -> Path | None:
    """A foto enviada numa busca (ou o recorte do rosto buscado), só dentro de midia/rostos/buscas do caso."""
    b = conn.execute("SELECT arquivo, parametros FROM rosto_buscas WHERE id = ?", (busca_id,)).fetchone()
    if b is None:
        return None
    if qual == "foto":
        rel = b["arquivo"]
    elif qual == "recorte":
        rel = json.loads(b["parametros"] or "{}").get("rosto_da_foto", {}).get("recorte")
    else:
        raise ValueError(qual)
    if not rel:
        return None
    pasta = pasta_do_caso(conn)
    base = (pasta / PASTA_BUSCAS).resolve()
    p = (pasta / rel).resolve()
    return p if p.is_relative_to(base) and p.is_file() else None


def recorte_enviado(conn: sqlite3.Connection, sha: str, seq: int) -> Path | None:
    """Recorte de um rosto de uma foto enviada (antes de buscar), para o analista escolher qual."""
    try:
        p = _foto_guardada(conn, sha)
    except (KeyError, ErroBusca):
        return None
    r = p.with_name(f"{p.stem}_r{int(seq):02d}.jpg")
    return r if r.is_file() else None
