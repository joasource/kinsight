"""Agrupamento dos rostos ("Rosto N") e sugestões de identidade.

Mesmo método das vozes (``vozes.agrupamento``): os rostos melhores entram primeiro e cada um vai para o grupo de
centro mais parecido (``limiar``) ou abre um novo; os grupos de centro quase igual se fundem (``fusao``). Entram
só os rostos de qualidade boa ou média que o analista não marcou como "não é rosto" ou "irrelevante". Um grupo
precisa de ``min_rostos`` rostos em ``min_arquivos`` arquivos diferentes: o mesmo rosto em várias trilhas de um
só vídeo não é um "Rosto N".

**Identidade entre execuções e decisões do analista**, como nas vozes: cada grupo herda o anterior em que estava a
maioria dos seus rostos (ou, sem isso, o de centro quase igual); grupos fundidos pelo analista continuam juntos,
grupos separados (ou identificados como pessoas diferentes) nunca se fundem; rosto posto num grupo pelo analista
fica nele, rosto tirado de um grupo não volta a ele.

**Sugestões** (só sugestões: a identidade vale depois de confirmada pelo analista):
- *perfil*: o rosto da foto de perfil de um número está no grupo ou é parecido com ele (faixa provável ou alta);
- *documento*: o rosto numa imagem que parece documento de identidade (pelo texto lido ou pela descrição da IA),
  com o nome do documento quando o texto o mostra;
- *selfie*: a maioria das fotos com um só rosto, grande, deste grupo foi enviada pelo mesmo número (sem marca de
  encaminhada).

É pista para orientar a análise, não perícia de comparação facial.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from kinsight.config import Rostos
from kinsight.db import now_iso
from kinsight.ingest.paths import format_phone
from kinsight.vozes.agrupamento import _entidade_do_telefone, _norm, agrupar_vetores, consolidar, fundir_grupos

HERDAR_MIN = 0.75  # semelhança entre centros para um grupo novo herdar a identidade do anterior
MARCAS_FORA = ("nao_e_rosto", "irrelevante")  # marcas do analista que tiram o rosto do agrupamento
MARCAS = (*MARCAS_FORA, "menor")
MARGEM = 0.05  # o grupo mais parecido precisa ficar esta distância à frente do segundo
SELFIE_LADO = 0.3  # o rosto ocupa pelo menos esta fração da largura ou da altura da foto
SELFIE_MIN = 2
SELFIE_FRACAO = 0.6

DOCUMENTO = re.compile(
    r"registro\s+geral|carteira\s+(nacional\s+)?de\s+(habilita|identidade)|"
    r"documento\s+de\s+identi(dade|fica)|departamento\s+de\s+identifica|passaporte|"
    r"instituto\s+de\s+identifica",
    re.I,
)
_NOME_DOC = re.compile(r"(?i:\bnome\b)\s*[:\-]?\s*\n?\s*([A-ZÀ-Ü][A-ZÀ-Ü' ]{4,60}[A-ZÀ-Ü])")


def faixa(sim: float | None, cfg: Rostos) -> str | None:
    """alta | provavel | fraca | None (abaixo da faixa fraca)."""
    if sim is None:
        return None
    if sim >= cfg.faixa_alta:
        return "alta"
    if sim >= cfg.faixa_provavel:
        return "provavel"
    return "fraca" if sim >= cfg.faixa_fraca else None


def motor_em_uso(conn: sqlite3.Connection) -> str | None:
    """O motor com mais rostos (vetores de motores diferentes não se comparam)."""
    r = conn.execute(
        "SELECT a.motor FROM rostos r JOIN rosto_arquivos a ON a.id = r.arquivo_id GROUP BY a.motor "
        "ORDER BY count(*) DESC, max(a.id) DESC LIMIT 1"
    ).fetchone()
    return r[0] if r else None


def _nota(r: sqlite3.Row) -> float:
    """Ordem de entrada no agrupamento: qualidade, confiança da detecção e tamanho."""
    return (2 if r["qualidade"] == "boa" else 1) + (r["deteccao"] or 0) + min(r["lado_px"] or 0, 112) / 112


def _filtrar_arquivos(
    rot: np.ndarray, x: np.ndarray, arq: np.ndarray, minimo: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Desfaz os grupos com rostos de menos de ``minimo`` arquivos. Devolve (rótulos, similaridade, centros,
    novo índice de cada grupo ou -1)."""
    g = int(rot.max()) + 1 if len(rot) and rot.max() >= 0 else 0
    fica = [k for k in range(g) if len(set(arq[rot == k].tolist())) >= minimo]
    novo = np.full(g, -1)
    novo[fica] = np.arange(len(fica))
    rot2 = np.where(rot >= 0, novo[np.maximum(rot, 0)], -1) if g else rot
    centros = (
        np.array([_norm(x[rot2 == k].sum(0)) for k in range(len(fica))])
        if fica
        else np.zeros((0, x.shape[1] if x.ndim == 2 else 0))
    )
    sim = np.array([float(x[i] @ centros[r]) if r >= 0 else 0.0 for i, r in enumerate(rot2)])
    return rot2, sim, centros, novo


@dataclass
class Resultado:
    rostos: int  # rostos que entraram no agrupamento
    com_grupo: int
    grupos: int
    herdados: int
    sugestoes: int
    motor: str | None


def agrupar(conn: sqlite3.Connection, cfg: Rostos) -> Resultado:
    motor = motor_em_uso(conn)
    rows = (
        conn.execute(
            f"""
        SELECT r.id, r.arquivo_id, r.vetor, r.qualidade, r.deteccao, r.lado_px FROM rostos r
        JOIN rosto_arquivos a ON a.id = r.arquivo_id
        WHERE a.motor = ? AND r.qualidade IN ('boa', 'media')
          AND (r.marca IS NULL OR r.marca NOT IN ({",".join("?" * len(MARCAS_FORA))}))
        ORDER BY r.id""",
            (motor, *MARCAS_FORA),
        ).fetchall()
        if motor
        else []
    )
    x = (
        np.array([np.frombuffer(r["vetor"], np.float32) for r in rows], dtype=np.float64)
        if rows
        else np.zeros((0, 512))
    )
    arq = np.array([r["arquivo_id"] for r in rows])
    rot0, _, frags = agrupar_vetores(x, np.array([_nota(r) for r in rows]), cfg.limiar, cfg.min_rostos)

    agora = now_iso()
    antigos = {r["id"]: r for r in conn.execute("SELECT * FROM rosto_grupos")}
    com_centro = [i for i, r in antigos.items() if r["centro"] is not None]
    m_antigos = (
        np.array([np.frombuffer(antigos[i]["centro"], np.float32) for i in com_centro], float)
        if com_centro
        else np.zeros((0, x.shape[1]))
    )

    def destino(gid: int) -> int:
        vistos = set()
        while antigos[gid]["estado"] == "fundida" and antigos[gid]["fundido_em"] in antigos and gid not in vistos:
            vistos.add(gid)
            gid = antigos[gid]["fundido_em"]
        return gid

    # Herança: o grupo anterior da maioria dos rostos do fragmento; sem ela, o de centro quase igual.
    anterior = dict(conn.execute("SELECT rosto_id, grupo_id FROM rosto_membros"))
    votos: list[Counter] = [Counter() for _ in frags]
    membros = np.bincount(rot0[rot0 >= 0], minlength=len(frags)) if len(frags) else np.zeros(0, int)
    for i, r in enumerate(rows):
        f = rot0[i]
        if f >= 0 and anterior.get(r["id"]) in antigos:
            votos[f][destino(anterior[r["id"]])] += 1
    alvo: list[int | None] = []
    for f, c in enumerate(frags):
        if votos[f]:
            gid, n = votos[f].most_common(1)[0]
            if n * 2 > membros[f]:
                alvo.append(gid)
                continue
        if len(m_antigos):
            s_ = m_antigos @ c
            j = int(np.argmax(s_))
            alvo.append(destino(com_centro[j]) if s_[j] >= HERDAR_MIN else None)
        else:
            alvo.append(None)
    juntar = [
        (i, j)
        for i in range(len(frags))
        for j in range(i + 1, len(frags))
        if alvo[i] is not None and alvo[i] == alvo[j]
    ]
    separados = {frozenset(r) for r in conn.execute("SELECT a, b FROM rosto_separacoes")}
    pessoa = {
        i: antigos[a]["entidade_id"]
        for i, a in enumerate(alvo)
        if a is not None and antigos[a]["estado"] == "confirmada"
    }
    separar = {
        frozenset((i, j))
        for i in range(len(frags))
        for j in range(i + 1, len(frags))
        if (
            alvo[i] is not None
            and alvo[j] is not None
            and alvo[i] != alvo[j]
            and frozenset((alvo[i], alvo[j])) in separados
        )
        or (i in pessoa and j in pessoa and pessoa[i] != pessoa[j])
    }
    grupo = fundir_grupos(frags, cfg.fusao, juntar, separar, membros)
    rot, _, _, mapa = consolidar(x, rot0, grupo, cfg.limiar, cfg.min_rostos)
    rot, sim, centros, novo = _filtrar_arquivos(rot, x, arq, cfg.min_arquivos)
    final_de = (
        np.where(mapa[grupo] >= 0, novo[np.maximum(mapa[grupo], 0)], -1)
        if len(frags) and len(novo)
        else np.full(len(frags), -1)
    )

    # O grupo final fica com o anterior dos seus fragmentos: o identificado primeiro, depois o de mais rostos.
    ids_grupo: list[int] = []
    herdados = 0
    usados: set[int] = set()
    prox = (conn.execute("SELECT max(id) FROM rosto_grupos").fetchone()[0] or 0) + 1
    for k, c in enumerate(centros):
        cands = Counter()
        for f in range(len(frags)):
            if final_de[f] == k and alvo[f] is not None and alvo[f] not in usados:
                cands[alvo[f]] += int(membros[f])
        herda = max(cands, key=lambda g: (antigos[g]["estado"] == "confirmada", cands[g], -g)) if cands else None
        if herda is not None:
            usados.add(herda)
            ids_grupo.append(herda)
            herdados += 1
            conn.execute(
                "UPDATE rosto_grupos SET centro = ?, atualizado_em = ?, fundido_em = NULL, estado = CASE "
                "WHEN estado = 'fundida' THEN 'sem_identidade' ELSE estado END WHERE id = ?",
                (c.astype(np.float32).tobytes(), agora, herda),
            )
        else:
            gid = conn.execute(
                "INSERT INTO rosto_grupos(id, rotulo, centro, criado_em, atualizado_em) VALUES (?,?,?,?,?)",
                (prox, f"Rosto {prox}", c.astype(np.float32).tobytes(), agora, agora),
            ).lastrowid
            prox += 1
            ids_grupo.append(gid)
    # Grupos anteriores sem correspondente somem, salvo os identificados, os que têm rostos postos pelo analista
    # e os fundidos num grupo que continua (a fusão precisa deles para valer no próximo agrupamento).
    com_fixos = {r[0] for r in conn.execute("SELECT DISTINCT grupo_id FROM rosto_membros WHERE fixo = 1")}
    for gid, r in antigos.items():
        if gid in usados or r["estado"] == "confirmada" or gid in com_fixos:
            continue
        if r["estado"] == "fundida" and destino(gid) in usados | com_fixos:
            continue
        conn.execute("DELETE FROM rosto_grupos WHERE id = ?", (gid,))

    fixos = {r[0] for r in conn.execute("SELECT rosto_id FROM rosto_membros WHERE fixo = 1")}
    exclusoes = {(r[0], r[1]) for r in conn.execute("SELECT rosto_id, grupo_id FROM rosto_exclusoes")}
    conn.execute("DELETE FROM rosto_membros WHERE fixo = 0")
    lote = []
    for i, r in enumerate(rows):
        if r["id"] in fixos or rot[i] < 0:
            continue
        gid = ids_grupo[rot[i]]
        if (r["id"], gid) not in exclusoes:
            lote.append((r["id"], gid, round(float(sim[i]), 4)))
    conn.executemany("INSERT INTO rosto_membros(rosto_id, grupo_id, similaridade) VALUES (?,?,?)", lote)
    # Rostos que o analista tirou ou pôs noutro grupo podem deixar um grupo automático abaixo do mínimo: ele some
    # (os que tiveram decisão do analista, ou recebem fundidos, ficam).
    for g in conn.execute(
        """
            SELECT g.id FROM rosto_grupos g WHERE g.estado = 'sem_identidade' AND g.decidido_por IS NULL
              AND NOT EXISTS (SELECT 1 FROM rosto_membros m WHERE m.grupo_id = g.id AND m.fixo = 1)
              AND NOT EXISTS (SELECT 1 FROM rosto_grupos f WHERE f.fundido_em = g.id)
              AND ((SELECT count(*) FROM rosto_membros m WHERE m.grupo_id = g.id) < ?
                   OR (SELECT count(DISTINCT r.arquivo_id) FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id
                       WHERE m.grupo_id = g.id) < ?)""",
        (cfg.min_rostos, cfg.min_arquivos),
    ).fetchall():
        conn.execute("DELETE FROM rosto_membros WHERE grupo_id = ?", (g[0],))
        conn.execute("DELETE FROM rosto_grupos WHERE id = ?", (g[0],))
        ids_grupo = [i for i in ids_grupo if i != g[0]]
        herdados -= g[0] in usados
    recontar(conn)
    n_sug = sugerir(conn, cfg)
    conn.commit()
    com_grupo = conn.execute("SELECT count(*) FROM rosto_membros").fetchone()[0]
    return Resultado(len(rows), com_grupo, len(ids_grupo), herdados, n_sug, motor)


def recontar(conn: sqlite3.Connection, grupo_id: int | None = None) -> None:
    """Totais, coesão e capa (o rosto mais típico entre os de qualidade boa) dos grupos."""
    filtro, p = ("WHERE id = ?", (grupo_id,)) if grupo_id is not None else ("", ())
    conn.execute(
        f"""UPDATE rosto_grupos SET
        n_rostos = (SELECT count(*) FROM rosto_membros m WHERE m.grupo_id = rosto_grupos.id),
        n_arquivos = (SELECT count(DISTINCT r.arquivo_id) FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id
                      WHERE m.grupo_id = rosto_grupos.id),
        n_conversas = (SELECT count(DISTINCT a.conversa_id) FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id
                       JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id JOIN anexos x ON x.id = o.anexo_id
                       JOIN audios a ON a.id = x.audio_id WHERE m.grupo_id = rosto_grupos.id),
        coesao = (SELECT round(avg(similaridade), 4) FROM rosto_membros m WHERE m.grupo_id = rosto_grupos.id),
        capa_id = (SELECT r.id FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id
                   WHERE m.grupo_id = rosto_grupos.id
                   ORDER BY r.qualidade = 'boa' DESC, coalesce(m.similaridade, 1) * min(r.lado_px, 160) DESC, r.id
                   LIMIT 1) {filtro}""",
        p,
    )


def atualizar_centro(conn: sqlite3.Connection, grupo_id: int) -> None:
    vs = [
        np.frombuffer(r[0], np.float32)
        for r in conn.execute(
            "SELECT r.vetor FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id WHERE m.grupo_id = ?", (grupo_id,)
        )
    ]
    if vs:
        c = np.sum(vs, axis=0)
        c = (c / max(float(np.linalg.norm(c)), 1e-12)).astype(np.float32)
        conn.execute("UPDATE rosto_grupos SET centro = ? WHERE id = ?", (c.tobytes(), grupo_id))


# ─── Sugestões de identidade ─────────────────────────────────────────────────


class _Centros:
    """Grupo de um rosto: o grupo em que ele está ou, fora de grupo, o de centro mais parecido (faixa provável ou
    alta, à frente do segundo)."""

    def __init__(self, conn: sqlite3.Connection, cfg: Rostos):
        self.cfg = cfg
        rows = conn.execute(
            "SELECT id, centro FROM rosto_grupos WHERE estado != 'fundida' AND n_rostos > 0 "
            "AND centro IS NOT NULL ORDER BY id"
        ).fetchall()
        self.ids = [r[0] for r in rows]
        self.m = np.array([np.frombuffer(r[1], np.float32) for r in rows], float) if rows else np.zeros((0, 512))
        self.membro = {
            r[0]: (r[1], r[2]) for r in conn.execute("SELECT rosto_id, grupo_id, similaridade FROM rosto_membros")
        }

    def de(self, rosto_id: int, vetor: bytes) -> tuple[int, float, bool] | None:
        """(grupo, semelhança, é membro) ou None."""
        if rosto_id in self.membro:
            g, s = self.membro[rosto_id]
            return g, s if s is not None else 1.0, True
        if not self.ids:
            return None
        s = self.m @ np.frombuffer(vetor, np.float32)
        ordem = np.argsort(-s)
        melhor = float(s[ordem[0]])
        segundo = float(s[ordem[1]]) if len(ordem) > 1 else -1.0
        if melhor >= self.cfg.faixa_provavel and melhor - segundo >= MARGEM:
            return self.ids[int(ordem[0])], melhor, False
        return None


def _como(sim: float, membro: bool, cfg: Rostos) -> str:
    if membro:
        return "está neste grupo"
    nomes = {"alta": "alta", "provavel": "provável", "fraca": "fraca"}
    return f"é parecido com este grupo (semelhança {sim:.2f}, faixa {nomes[faixa(sim, cfg)]})".replace(".", ",")


def nome_do_documento(texto: str | None) -> str | None:
    """Nome escrito no documento ("NOME FULANO DE TAL"), se o texto lido o mostra."""
    m = _NOME_DOC.search(texto or "")
    if not m:
        return None
    nome = re.sub(r"\s+", " ", m.group(1)).strip()
    return nome.title() if len(nome.split()) >= 2 else None


def _nomes_da_pessoa(conn: sqlite3.Connection, entidade_id: int) -> set[str]:
    from kinsight.entidades import norm_id

    nomes = {
        r[0]
        for r in conn.execute(
            "SELECT valor_norm FROM entidade_ids WHERE entidade_id = ? AND tipo IN "
            "('nome', 'apelido') AND estado != 'rejeitado'",
            (entidade_id,),
        )
    }
    e = conn.execute("SELECT nome FROM entidades WHERE id = ?", (entidade_id,)).fetchone()
    return nomes | ({norm_id("nome", e[0])} if e and e[0] else set())


def _mesmo_nome(a: str, b: str) -> bool:
    """Iguais, ou o mais curto (com nome e sobrenome) contido no mais longo ("Teodoro Lima" × "Teodoro Exemplo
    Lima")."""
    if a == b:
        return True
    x, y = sorted((a.split(), b.split()), key=len)
    return len(x) >= 2 and set(x) <= set(y)


def relacao(conn: sqlite3.Connection, telefone: str | None, nome: str | None, entidade_id: int | None) -> str | None:
    """Como uma sugestão se relaciona com a pessoa confirmada no grupo: ``concorda`` (mesmo telefone ou nome),
    ``conflita`` (o telefone é de outra pessoa cadastrada, ou o documento tem outro nome) ou None (não diz: número
    sem dono cadastrado)."""
    from kinsight.entidades import norm_id

    if entidade_id is None:
        return None
    if telefone:
        if conn.execute(
            "SELECT 1 FROM entidade_ids WHERE entidade_id = ? AND tipo = 'telefone' AND valor_norm = ? "
            "AND estado != 'rejeitado'",
            (entidade_id, telefone),
        ).fetchone():
            return "concorda"
        dono = _entidade_do_telefone(conn, telefone)
        return None if dono is None else ("concorda" if dono == entidade_id else "conflita")
    if nome:
        n = norm_id("nome", nome)
        return "concorda" if any(_mesmo_nome(n, x) for x in _nomes_da_pessoa(conn, entidade_id)) else "conflita"
    return None


def sugerir(conn: sqlite3.Connection, cfg: Rostos) -> int:
    """Refaz as sugestões ainda não decididas (as aceitas e rejeitadas ficam)."""
    from kinsight.ingest.ufdr import telefone_do_id
    from kinsight.vozes.remetentes import chave

    conn.execute("DELETE FROM rosto_sugestoes WHERE estado = 'sugerida'")
    decididas = {
        (r[0], r[1], r[2] or "")
        for r in conn.execute("SELECT grupo_id, tipo, coalesce(telefone, nome) FROM rosto_sugestoes")
    }
    centros = _Centros(conn, cfg)
    confirmados = dict(conn.execute("SELECT id, entidade_id FROM rosto_grupos WHERE estado = 'confirmada'"))
    agora = now_iso()
    n = 0

    def add(grupo_id, tipo, telefone, nome, rosto_id, apoio, total, just) -> None:
        nonlocal n
        if (grupo_id, tipo, telefone or nome or "") in decididas:
            return
        decididas.add((grupo_id, tipo, telefone or nome or ""))
        # grupo já identificado: o que concorda com a pessoa entra como aceito (apoio da identificação)
        estado = "aceita" if relacao(conn, telefone, nome, confirmados.get(grupo_id)) == "concorda" else "sugerida"
        conn.execute(
            "INSERT INTO rosto_sugestoes(grupo_id, tipo, telefone, nome, entidade_id, rosto_id, apoio, "
            "total, justificativa, estado, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                grupo_id,
                tipo,
                telefone,
                nome,
                _entidade_do_telefone(conn, telefone) or (confirmados.get(grupo_id) if estado == "aceita" else None),
                rosto_id,
                apoio,
                total,
                just,
                estado,
                agora,
            ),
        )
        n += estado == "sugerida"

    fora = ",".join("?" * len(MARCAS_FORA))
    # perfil: fotos de perfil com um só rosto
    for r in conn.execute(
        f"""
            SELECT f.chave, f.titular, min(r.id) AS rosto_id, r.vetor FROM fotos_perfil f
            JOIN rosto_origens o ON o.foto_id = f.id JOIN rostos r ON r.arquivo_id = o.arquivo_id
            WHERE r.marca IS NULL OR r.marca NOT IN ({fora})
            GROUP BY f.id HAVING count(*) = 1""",
        MARCAS_FORA,
    ).fetchall():
        tel = telefone_do_id(r["chave"])
        g = centros.de(r["rosto_id"], r["vetor"]) if tel else None
        if g:
            quem = "do titular da conta " if r["titular"] else ""
            add(
                g[0],
                "perfil",
                tel,
                None,
                r["rosto_id"],
                None,
                None,
                f"O rosto da foto de perfil {quem}{format_phone(tel)} {_como(g[1], g[2], cfg)}. A foto de perfil "
                "pode ser de outra pessoa (cônjuge, filho, artista).",
            )

    # documento: imagem com texto (ou descrição) de documento de identidade; o maior rosto é o da foto do documento
    docs: dict[int, list[tuple[int, str, str]]] = defaultdict(list)
    for r in conn.execute("""SELECT o.arquivo_id, e.anexo_id, e.tipo, e.texto FROM extracoes e
                             JOIN rosto_origens o ON o.anexo_id = e.anexo_id
                             JOIN rosto_arquivos a ON a.id = o.arquivo_id
                             WHERE e.em_uso = 1 AND e.status = 'ok' AND e.texto IS NOT NULL AND a.tipo = 'imagem'
                               AND a.n_rostos > 0 AND e.tipo IN ('ocr', 'descricao')"""):
        if DOCUMENTO.search(r["texto"]):
            docs[r["arquivo_id"]].append((r["anexo_id"], r["tipo"], r["texto"]))
    for arquivo_id, textos in docs.items():
        rosto = conn.execute(
            f"SELECT id, vetor FROM rostos WHERE arquivo_id = ? AND (marca IS NULL OR marca NOT IN "
            f"({fora})) ORDER BY lado_px DESC LIMIT 1",
            (arquivo_id, *MARCAS_FORA),
        ).fetchone()
        g = centros.de(rosto["id"], rosto["vetor"]) if rosto else None
        if not g:
            continue
        nome = next((nm for _, t, tx in textos if t == "ocr" and (nm := nome_do_documento(tx))), None)
        anexo = textos[0][0]
        lido = "pelo texto lido" if any(t == "ocr" for _, t, _ in textos) else "pela descrição da IA"
        add(
            g[0],
            "documento",
            None,
            nome,
            rosto["id"],
            None,
            None,
            f"O rosto de uma imagem que parece documento de identidade ({lido}, anexo #{anexo}) "
            f"{_como(g[1], g[2], cfg)}." + (f" Nome no documento: {nome}." if nome else ""),
        )

    # selfie: fotos com um só rosto, grande, enviadas pelo mesmo número
    envios: dict[int, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    exemplo: dict[tuple[int, str], int] = {}
    for r in conn.execute("""
            SELECT m.grupo_id, r.id AS rosto_id, r.arquivo_id, r.caixa, a.remetente, a.de_titular,
                   ct.numero AS conta_numero
            FROM rosto_membros m JOIN rostos r ON r.id = m.rosto_id JOIN rosto_arquivos ra ON ra.id = r.arquivo_id
            JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id JOIN anexos x ON x.id = o.anexo_id
            JOIN audios a ON a.id = x.audio_id LEFT JOIN contas ct ON ct.id = a.conta_id
            WHERE ra.tipo = 'imagem' AND ra.n_rostos = 1 AND coalesce(a.encaminhada, 0) = 0"""):
        x1, y1, x2, y2 = json.loads(r["caixa"])
        if max(x2 - x1, y2 - y1) < SELFIE_LADO:
            continue
        k = chave(r["remetente"], r["de_titular"], r["conta_numero"])
        envios[r["grupo_id"]][k or ""].add(r["arquivo_id"])
        exemplo.setdefault((r["grupo_id"], k or ""), r["rosto_id"])
    for gid, por in envios.items():
        com_autor = {k: v for k, v in por.items() if k}
        total = len(set().union(*com_autor.values())) if com_autor else 0
        if not total:
            continue
        k, arqs = max(com_autor.items(), key=lambda kv: (len(kv[1]), kv[0]))
        tel = k if k.isdigit() else None
        if tel and len(arqs) >= SELFIE_MIN and len(arqs) >= SELFIE_FRACAO * total:
            add(
                gid,
                "selfie",
                tel,
                None,
                exemplo[(gid, k)],
                len(arqs),
                total,
                f"{len(arqs)} de {total} fotos deste grupo com um só rosto, grande, foram enviadas por "
                f"{format_phone(tel)} (sem marca de encaminhada); quem manda a própria foto tende a ser quem "
                "aparece nela.",
            )
    return n
