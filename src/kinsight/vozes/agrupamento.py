"""Agrupamento dos áudios pela voz e sugestões de identidade.

**Agrupamento** (determinístico): os áudios com mais fala entram primeiro; cada um vai para a voz
cujo centro é mais parecido, se a semelhança passar do ``limiar``, ou abre uma voz nova. Depois,
algumas rodadas de reatribuição estabilizam os grupos. Grupos com menos de ``min_audios`` áudios
não viram voz ("sem voz definida"). Conteúdo repetido entra uma vez e todas as ocorrências herdam.

**Fusão**: comparado um a um com o centro, um áudio costuma ficar pouco acima do limiar, e o mesmo
falante (outro microfone, outro ambiente) acaba dividido em vários grupos cujos centros são quase
iguais entre si — muito mais parecidos do que os de pessoas diferentes. Os grupos são então fundidos
por semelhança média entre centros (``fusao``) e os áudios, reatribuídos aos centros fundidos.

**Identidade entre execuções**: cada grupo herda a voz anterior cujo centro é quase o mesmo; grupos
que herdam a mesma voz ficam juntos, e a voz final fica com a identidade e as decisões dela. Vozes
que o analista fundiu continuam juntas; vozes que ele separou, ou identificou como pessoas
diferentes, nunca são fundidas. Áudios postos numa voz pelo analista continuam nela; áudios tirados
de uma voz não voltam a ela.

**Sugestões**:
- *titular*: a voz presente no maior número de conversas de uma conta (só conteúdo não repetido na
  conta, para um áudio encaminhado não contar várias vezes), bem à frente da segunda;
- *contato*: numa conversa individual com um número, a voz que mais aparece e não é a do titular
  (nem a do titular de outra conta, salvo na conversa com o número dessa conta);
- *remetente* (fontes com base de mensagens): a voz da maioria dos áudios originais enviados por um número
  (ver ``vozes.remetentes``). Onde há remetente, titular e contato não são estimados: a autoria declarada
  é evidência melhor que a frequência. Vale também nos grupos.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from kinsight.config import Vozes
from kinsight.db import now_iso
from kinsight.ingest.paths import format_phone

RODADAS = 3
BACKUP_MIN_NOTAS = 20  # notas de voz da voz para sugeri-la titular num backup sem conversas
BACKUP_MIN_FRACAO = 0.25
HERDAR_MIN = 0.85  # semelhança entre centros para uma voz nova herdar a identidade da anterior
TITULAR_MIN_CONVERSAS = 5
TITULAR_MIN_FRACAO = 0.2
TITULAR_VANTAGEM = 2.0  # a voz do titular aparece em pelo menos o dobro de conversas que a segunda
CONTATO_MIN_AUDIOS = 2
CONTATO_MIN_FRACAO = 0.5


def _norm(m: np.ndarray) -> np.ndarray:
    return m / np.maximum(np.linalg.norm(m, axis=-1, keepdims=True), 1e-12)


def fundir_grupos(
    centros: np.ndarray,
    fusao: float,
    juntar: list[tuple[int, int]] = (),
    separar: set[frozenset[int]] = frozenset(),
    pesos: np.ndarray | None = None,
) -> np.ndarray:
    """Fusão hierárquica pelo centro de cada grupo, ponderado pelo número de áudios (``pesos``).

    Junta, enquanto houver, o par de grupos cujos centros têm semelhança ≥ ``fusao``. Devolve o grupo
    (0..g-1) de cada centro. ``juntar``: pares que ficam juntos (decisões anteriores); ``separar``: pares
    que nunca se juntam. Ponderar pelo tamanho evita que um grupo pequeno e ruidoso impeça a união óbvia
    de dois grandes.
    """
    k = len(centros)
    if not k:
        return np.zeros(0, int)
    somas = centros * (np.ones(k) if pesos is None else np.asarray(pesos, float))[:, None]
    proibido = np.zeros((k, k), bool)
    for par in separar:
        i, j = tuple(par)
        proibido[i, j] = proibido[j, i] = True
    ativo = np.ones(k, bool)
    dono = np.arange(k)

    def unir(a: int, b: int) -> None:
        somas[a] += somas[b]
        proibido[a, :] |= proibido[b, :]
        proibido[:, a] |= proibido[:, b]
        ativo[b] = False
        dono[dono == b] = a

    for i, j in juntar:
        a, b = sorted((int(dono[i]), int(dono[j])))
        if a != b and not proibido[a, b]:
            unir(a, b)
    while True:
        c = _norm(somas)
        s = c @ c.T
        s[~ativo, :] = -np.inf
        s[:, ~ativo] = -np.inf
        s[proibido] = -np.inf
        np.fill_diagonal(s, -np.inf)
        a, b = np.unravel_index(int(np.argmax(s)), s.shape)
        if s[a, b] < fusao:
            break
        unir(*sorted((int(a), int(b))))
    return np.unique(dono, return_inverse=True)[1]


def consolidar(
    x: np.ndarray, rot0: np.ndarray, grupo: np.ndarray, limiar: float, min_audios: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Rótulos finais depois da fusão: cada áudio fica no grupo fundido do seu fragmento; os que ficaram sem
    fragmento vão para o centro fundido mais parecido, se passar do ``limiar``. Sem reatribuir tudo de novo:
    recalcular os centros a cada rodada os desloca e recria grupos quase iguais.

    Devolve (rótulo de cada vetor ou -1, similaridade ao centro, centros, índice final de cada grupo ou -1).
    """
    n = len(x)
    if not len(grupo):
        return np.full(n, -1), np.zeros(n), np.zeros((0, x.shape[1] if x.ndim == 2 else 0)), np.zeros(0, int)
    g = int(grupo.max()) + 1
    rot = np.where(rot0 >= 0, grupo[np.maximum(rot0, 0)], -1)
    centros = np.array([_norm(x[rot == k].sum(0)) for k in range(g)])
    sem = np.where(rot < 0)[0]
    if len(sem):
        s = x[sem] @ centros.T
        melhor = np.argmax(s, axis=1)
        rot[sem] = np.where(s[np.arange(len(sem)), melhor] >= limiar, melhor, -1)
    tam = np.bincount(rot[rot >= 0], minlength=g)
    usados = sorted((k for k in range(g) if tam[k] >= min_audios), key=lambda k: (-tam[k], k))
    mapa = np.full(g, -1)
    mapa[usados] = np.arange(len(usados))
    rot = np.where(rot >= 0, mapa[np.maximum(rot, 0)], -1)
    centros = np.array([_norm(x[rot == k].sum(0)) for k in range(len(usados))]) if usados else np.zeros((0, x.shape[1]))
    sim = np.array([float(x[i] @ centros[r]) if r >= 0 else 0.0 for i, r in enumerate(rot)])
    return rot, sim, centros, mapa


def agrupar_vetores(
    x: np.ndarray, fala: np.ndarray, limiar: float, min_audios: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Devolve (rótulo de cada vetor ou -1, similaridade ao centro, centros)."""
    n = len(x)
    if not n:
        return np.full(0, -1), np.zeros(0), np.zeros((0, x.shape[1] if x.ndim == 2 else 0))
    ordem = np.argsort(-fala, kind="stable")
    somas = np.zeros((min(n, 1024), x.shape[1]))
    centros = np.zeros_like(somas)
    k = 0
    rot = np.full(n, -1)
    for i in ordem:
        if k:
            s = centros[:k] @ x[i]
            j = int(np.argmax(s))
            if s[j] >= limiar:
                somas[j] += x[i]
                centros[j] = somas[j] / np.linalg.norm(somas[j])
                rot[i] = j
                continue
        if k == len(somas):
            somas = np.vstack([somas, np.zeros_like(somas)])
            centros = np.vstack([centros, np.zeros_like(centros)])
        somas[k] = x[i]
        centros[k] = x[i]
        rot[i] = k
        k += 1
    centros = centros[:k]
    for _ in range(RODADAS):
        tam = np.bincount(rot[rot >= 0], minlength=len(centros))
        validos = np.where(tam >= min_audios)[0]
        if not len(validos):
            return np.full(n, -1), np.zeros(n), np.zeros((0, x.shape[1]))
        s = x @ centros[validos].T
        melhor = np.argmax(s, axis=1)
        sim = s[np.arange(n), melhor]
        novo = np.where(sim >= limiar, validos[melhor], -1)
        centros = np.array(
            [_norm(x[novo == j].sum(0)) if (novo == j).any() else centros[j] for j in range(len(centros))]
        )
        if np.array_equal(novo, rot):
            break
        rot = novo
    tam = np.bincount(rot[rot >= 0], minlength=len(centros))
    rot = np.where((rot >= 0) & (tam[np.maximum(rot, 0)] >= min_audios), rot, -1)
    usados = sorted({int(r) for r in rot if r >= 0}, key=lambda j: -tam[j])
    mapa = {j: i for i, j in enumerate(usados)}
    rot2 = np.array([mapa.get(int(r), -1) for r in rot])
    centros2 = centros[usados] if usados else np.zeros((0, x.shape[1]))
    sim = np.array([float(x[i] @ centros2[r]) if r >= 0 else 0.0 for i, r in enumerate(rot2)])
    return rot2, sim, centros2


@dataclass
class Resultado:
    audios_com_voz: int
    vozes: int
    sem_voz: int
    sugestoes: int
    herdadas: int


def agrupar(conn: sqlite3.Connection, cfg: Vozes, modelo: str) -> Resultado:
    rows = conn.execute(
        """
        SELECT a.id, a.sha256, a.conta_id, a.conversa_id, v.vetor, v.fala_s FROM voz_vetores v
        JOIN audios a ON a.id = v.audio_id WHERE v.modelo = ? AND v.situacao = 'ok' ORDER BY a.id""",
        (modelo,),
    ).fetchall()
    # uma entrada por conteúdo
    rep: dict[str, int] = {}
    unicos, grupo_de = [], {}
    for r in rows:
        chave = r["sha256"] or f"id{r['id']}"
        if chave not in rep:
            rep[chave] = len(unicos)
            unicos.append(r)
        grupo_de[r["id"]] = rep[chave]
    x = (
        np.array([np.frombuffer(r["vetor"], np.float32) for r in unicos], dtype=np.float64)
        if unicos
        else np.zeros((0, 192))
    )
    fala = np.array([r["fala_s"] or 0 for r in unicos])
    rot0, _, frags = agrupar_vetores(x, fala, cfg.limiar, cfg.min_audios)

    # Cada fragmento aponta para a voz anterior de centro quase igual (seguindo as fusões do analista).
    agora = now_iso()
    antigas = {r["id"]: r for r in conn.execute("SELECT * FROM vozes WHERE centro IS NOT NULL")}
    ids_antigas = list(antigas)
    m_antigas = (
        np.array([np.frombuffer(antigas[i]["centro"], np.float32) for i in ids_antigas], float)
        if ids_antigas
        else np.zeros((0, x.shape[1] if x.ndim == 2 else 0))
    )

    def destino(vid: int) -> int:
        vistos = set()
        while antigas[vid]["estado"] == "fundida" and antigas[vid]["fundida_em"] in antigas and vid not in vistos:
            vistos.add(vid)
            vid = antigas[vid]["fundida_em"]
        return vid

    # Herança pela atribuição anterior (a voz em que estava a maioria dos áudios do fragmento); sem ela, pelo
    # centro quase igual. A atribuição é mais firme: o centro de uma voz fundida mistura as partes.
    anterior = dict(conn.execute("SELECT audio_id, voz_id FROM voz_audios"))
    votos: list[Counter] = [Counter() for _ in frags]
    membros = np.zeros(len(frags), int)
    for r in rows:
        f = rot0[grupo_de[r["id"]]]
        if f >= 0:
            membros[f] += 1
            if anterior.get(r["id"]) in antigas:
                votos[f][destino(anterior[r["id"]])] += 1
    alvo: list[int | None] = []
    for f, c in enumerate(frags):
        if votos[f]:
            vid, n = votos[f].most_common(1)[0]
            if n * 2 > membros[f]:
                alvo.append(vid)
                continue
        if len(m_antigas):
            s_ = m_antigas @ c
            j = int(np.argmax(s_))
            alvo.append(destino(ids_antigas[j]) if s_[j] >= HERDAR_MIN else None)
        else:
            alvo.append(None)
    juntar = [
        (i, j)
        for i in range(len(frags))
        for j in range(i + 1, len(frags))
        if alvo[i] is not None and alvo[i] == alvo[j]
    ]
    separadas = {frozenset(r) for r in conn.execute("SELECT a, b FROM voz_separacoes")}
    pessoa = {
        i: antigas[a]["entidade_id"]
        for i, a in enumerate(alvo)
        if a is not None and antigas[a]["estado"] == "confirmada"
    }
    separar = {
        frozenset((i, j))
        for i in range(len(frags))
        for j in range(i + 1, len(frags))
        if (
            alvo[i] is not None
            and alvo[j] is not None
            and alvo[i] != alvo[j]
            and frozenset((alvo[i], alvo[j])) in separadas
        )
        or (i in pessoa and j in pessoa and pessoa[i] != pessoa[j])
    }
    peso = np.bincount(rot0[rot0 >= 0], minlength=len(frags))
    grupo = fundir_grupos(frags, cfg.fusao, juntar, separar, peso)
    rot, sim, centros, mapa = consolidar(x, rot0, grupo, cfg.limiar, cfg.min_audios)
    final_de = mapa[grupo] if len(frags) else np.zeros(0, int)  # voz final de cada fragmento (-1: descartada)

    # A voz final fica com a voz anterior dos seus fragmentos: a identificada primeiro, depois a de mais áudios.
    ids_voz: list[int] = []
    herdadas = 0
    usadas: set[int] = set()
    prox = (conn.execute("SELECT max(id) FROM vozes").fetchone()[0] or 0) + 1
    for k, c in enumerate(centros):
        cands = Counter()
        for f in range(len(frags)):
            if final_de[f] == k and alvo[f] is not None and alvo[f] not in usadas:
                cands[alvo[f]] += int(peso[f])
        herda = max(cands, key=lambda v: (antigas[v]["estado"] == "confirmada", cands[v], -v)) if cands else None
        if herda is not None:
            usadas.add(herda)
            ids_voz.append(herda)
            herdadas += 1
            conn.execute(
                "UPDATE vozes SET centro = ?, atualizado_em = ?, fundida_em = NULL, estado = CASE "
                "WHEN estado = 'fundida' THEN 'sem_identidade' ELSE estado END WHERE id = ?",
                (c.astype(np.float32).tobytes(), agora, herda),
            )
        else:
            vid = conn.execute(
                "INSERT INTO vozes(id, rotulo, centro, criado_em, atualizado_em) VALUES (?,?,?,?,?)",
                (prox, f"Voz {prox}", c.astype(np.float32).tobytes(), agora, agora),
            ).lastrowid
            prox += 1
            ids_voz.append(vid)
    # Vozes anteriores sem correspondente somem, salvo as identificadas pelo analista e as que ele fundiu
    # numa voz que continua existindo (a fusão precisa delas para valer no próximo agrupamento).
    for vid, r in antigas.items():
        if vid in usadas or r["estado"] == "confirmada":
            continue
        if r["estado"] == "fundida" and destino(vid) in usadas:
            continue
        conn.execute("DELETE FROM vozes WHERE id = ?", (vid,))

    fixos = {r[0]: r[1] for r in conn.execute("SELECT audio_id, voz_id FROM voz_audios WHERE fixo = 1")}
    exclusoes = {(r[0], r[1]) for r in conn.execute("SELECT audio_id, voz_id FROM voz_exclusoes")}
    conn.execute("DELETE FROM voz_audios WHERE fixo = 0")
    for r in rows:
        if r["id"] in fixos:
            continue
        g = grupo_de[r["id"]]
        if rot[g] < 0:
            continue
        vid = ids_voz[rot[g]]
        if (r["id"], vid) in exclusoes:
            continue
        conn.execute(
            "INSERT INTO voz_audios(audio_id, voz_id, similaridade) VALUES (?,?,?)",
            (r["id"], vid, round(float(sim[g]), 4)),
        )
    conn.execute("""UPDATE vozes SET
        n_audios = (SELECT count(*) FROM voz_audios va WHERE va.voz_id = vozes.id),
        n_conversas = (SELECT count(DISTINCT a.conversa_id) FROM voz_audios va JOIN audios a ON a.id = va.audio_id
                       WHERE va.voz_id = vozes.id),
        coesao = (SELECT round(avg(similaridade), 4) FROM voz_audios va WHERE va.voz_id = vozes.id)""")
    n_sug = sugerir(conn)
    conn.commit()
    com_voz = conn.execute("SELECT count(*) FROM voz_audios").fetchone()[0]
    return Resultado(com_voz, len(ids_voz), len(rows) - com_voz, n_sug, herdadas)


# ─── Sugestões de identidade ─────────────────────────────────────────────────


def _entidade_do_telefone(conn: sqlite3.Connection, numero: str | None) -> int | None:
    if not numero:
        return None
    r = conn.execute(
        "SELECT e.id FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id WHERE i.tipo = "
        "'telefone' AND i.valor_norm = ? AND i.estado != 'rejeitado' AND e.estado IN ('ativa', "
        "'sugerida') ORDER BY e.estado = 'ativa' DESC LIMIT 1",
        (numero,),
    ).fetchone()
    return r[0] if r else None


def titulares(conn: sqlite3.Connection) -> dict[int, tuple[int, int, int]]:
    """conta_id → (voz_id, conversas em que a voz aparece, conversas da conta com voz identificada)."""
    rows = conn.execute("""
        SELECT a.conta_id, a.conversa_id, va.voz_id, a.sha256 FROM voz_audios va JOIN audios a ON a.id = va.audio_id
        WHERE a.conta_id IS NOT NULL""").fetchall()
    repetidos = Counter((r["conta_id"], r["sha256"]) for r in rows if r["sha256"])
    presenca: dict[int, dict[int, set[int]]] = defaultdict(lambda: defaultdict(set))
    conversas: dict[int, set[int]] = defaultdict(set)
    for r in rows:
        if r["sha256"] and repetidos[(r["conta_id"], r["sha256"])] > 1:
            continue  # encaminhado ou repetido dentro da conta
        presenca[r["conta_id"]][r["voz_id"]].add(r["conversa_id"])
        conversas[r["conta_id"]].add(r["conversa_id"])
    out = {}
    for conta, vozes in presenca.items():
        ordem = sorted(vozes.items(), key=lambda kv: -len(kv[1]))
        vid, convs = ordem[0]
        segunda = len(ordem[1][1]) if len(ordem) > 1 else 0
        total = len(conversas[conta])
        if (
            len(convs) >= TITULAR_MIN_CONVERSAS
            and len(convs) >= TITULAR_MIN_FRACAO * total
            and len(convs) >= TITULAR_VANTAGEM * segunda
        ):
            out[conta] = (vid, len(convs), total)
    return out


def titulares_de_backup(conn: sqlite3.Connection) -> dict[int, tuple[int, int, int]]:
    """Conta que só tem os blocos de um backup sem contato (WhatsApp no Google Drive): a presença em conversas não
    existe, então vale a voz que mais aparece nas notas de voz. conta_id → (voz_id, notas dela, notas com voz)."""
    rows = conn.execute("""
        SELECT a.conta_id, va.voz_id, a.sha256, c.jid LIKE 'backup_google:%' AS bloco,
               json_extract(a.detalhes, '$.backup_google.tipo') = 'Voice Notes' AS nota
        FROM voz_audios va JOIN audios a ON a.id = va.audio_id JOIN conversas c ON c.id = a.conversa_id
        WHERE a.conta_id IS NOT NULL""").fetchall()
    com_conversa = {r["conta_id"] for r in rows if not r["bloco"]}
    notas: dict[int, dict] = defaultdict(dict)  # por conteúdo: a cópia da mesma nota não conta duas vezes
    for r in rows:
        if r["nota"] and r["conta_id"] not in com_conversa:
            notas[r["conta_id"]][r["sha256"]] = r["voz_id"]
    out = {}
    for conta, por_sha in notas.items():
        ordem = sorted(Counter(por_sha.values()).items(), key=lambda kv: (-kv[1], kv[0]))
        vid, n = ordem[0]
        empate = len(ordem) > 1 and ordem[1][1] == n
        if n >= BACKUP_MIN_NOTAS and n >= BACKUP_MIN_FRACAO * len(por_sha) and not empate:
            out[conta] = (vid, n, len(por_sha))
    return out


def sugerir(conn: sqlite3.Connection) -> int:
    """Refaz as sugestões ainda não decididas (as aceitas e rejeitadas ficam)."""
    conn.execute("DELETE FROM voz_sugestoes WHERE estado = 'sugerida'")
    decididas = {(r[0], r[1], r[2] or "") for r in conn.execute("SELECT voz_id, tipo, telefone FROM voz_sugestoes")}
    agora = now_iso()
    n = 0

    def add(voz_id, tipo, telefone, conta_id, conversa_id, apoio, total, just) -> None:
        nonlocal n
        if (voz_id, tipo, telefone or "") in decididas:
            return
        conn.execute(
            "INSERT INTO voz_sugestoes(voz_id, tipo, telefone, entidade_id, conta_id, conversa_id, apoio, "
            "total, justificativa, criado_em) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                voz_id,
                tipo,
                telefone,
                _entidade_do_telefone(conn, telefone),
                conta_id,
                conversa_id,
                apoio,
                total,
                just,
                agora,
            ),
        )
        n += 1

    from kinsight.vozes import remetentes as rm

    dom, autor = rm.atualizar(conn)
    for s in rm.sugestoes(conn, dom, autor):
        add(s["voz_id"], "remetente", s["telefone"], s["conta_id"], None, s["apoio"], s["total"], s["justificativa"])
    # Onde a fonte diz quem enviou, as estimativas por frequência não são feitas.
    com_autor = (
        {
            r[0]: r[1]
            for r in conn.execute(
                "SELECT conversa_id, conta_id FROM audios WHERE id IN (SELECT value FROM json_each(?))",
                (json.dumps(list(autor)),),
            )
        }
        if autor
        else {}
    )
    contas_com_autor = set(com_autor.values())

    tit = {k: v for k, v in titulares(conn).items() if k not in contas_com_autor}
    contas = {r["id"]: r["numero"] for r in conn.execute("SELECT id, numero FROM contas")}
    for conta, (vid, apoio, total) in tit.items():
        add(
            vid,
            "titular",
            contas.get(conta),
            conta,
            None,
            apoio,
            total,
            f"Voz presente em {apoio} de {total} conversas da conta {format_phone(contas.get(conta))} "
            "(sem contar áudios repetidos ou encaminhados); a voz que mais se repete numa conta tende a ser a do "
            "titular.",
        )
    for conta, (vid, apoio, total) in titulares_de_backup(conn).items():
        if conta in tit or conta in contas_com_autor:
            continue
        add(
            vid,
            "titular",
            contas.get(conta),
            conta,
            None,
            apoio,
            total,
            f"Voz que mais aparece nas notas de voz do backup da conta {format_phone(contas.get(conta))} "
            f"({apoio} de {total}). O backup não diz quem gravou cada nota: ouça a amostra antes de aceitar.",
        )
    voz_da_conta = {vid: contas.get(conta) for conta, (vid, _, _) in tit.items()}
    for c in conn.execute(
        "SELECT id, conta_id, numero FROM conversas WHERE tipo = 'individual' AND numero IS NOT NULL"
    ).fetchall():
        dono = tit.get(c["conta_id"], (None,))[0]
        if contas.get(c["conta_id"]) == c["numero"] or c["id"] in com_autor:
            continue
        cont = Counter(
            r[0]
            for r in conn.execute(
                "SELECT va.voz_id FROM voz_audios va JOIN audios a ON a.id = va.audio_id WHERE a.conversa_id = ?",
                (c["id"],),
            )
        )
        # a voz do titular de outra conta só é "contato" na conversa com o número dessa conta
        outros = {
            v: k for v, k in cont.items() if v != dono and (v not in voz_da_conta or voz_da_conta[v] == c["numero"])
        }
        if not outros:
            continue
        vid, k = max(outros.items(), key=lambda kv: kv[1])
        total = sum(outros.values())
        if k >= CONTATO_MIN_AUDIOS and k >= CONTATO_MIN_FRACAO * total:
            add(
                vid,
                "contato",
                c["numero"],
                c["conta_id"],
                c["id"],
                k,
                total,
                f"Na conversa individual com {format_phone(c['numero'])}, {k} dos {total} áudios que não são da voz "
                "do titular da conta têm esta voz.",
            )
    return n


def validacao(conn: sqlite3.Connection) -> list[dict]:
    """Conversas entre duas contas apreendidas: cada áudio só pode ser de um dos dois titulares
    (salvo encaminhados). Mede quanto o agrupamento explica esses áudios."""
    tit = titulares(conn)
    contas = {r["numero"]: r["id"] for r in conn.execute("SELECT id, numero FROM contas")}
    out = []
    for c in conn.execute("SELECT id, conta_id, numero FROM conversas WHERE tipo = 'individual'").fetchall():
        outra = contas.get(c["numero"])
        if outra is None or outra == c["conta_id"]:
            continue
        va, vb = tit.get(c["conta_id"], (None,))[0], tit.get(outra, (None,))[0]
        cont = Counter()
        for r in conn.execute(
            """
                SELECT va.voz_id, vv.situacao FROM audios a LEFT JOIN voz_audios va ON va.audio_id = a.id
                LEFT JOIN voz_vetores vv ON vv.audio_id = a.id WHERE a.conversa_id = ?""",
            (c["id"],),
        ):
            if r[1] != "ok":
                cont["sem_vetor"] += 1
            elif r[0] is None:
                cont["sem_voz"] += 1
            elif r[0] in (va, vb):
                cont["titular_a" if r[0] == va else "titular_b"] += 1
            else:
                cont["outra_voz"] += 1
        com_vetor = sum(v for k, v in cont.items() if k != "sem_vetor")
        out.append(
            {
                "conversa_id": c["id"],
                "conta_id": c["conta_id"],
                "outra_conta_id": outra,
                "voz_titular": va,
                "voz_outro_titular": vb,
                **cont,
                "com_vetor": com_vetor,
                "explicado": round((cont["titular_a"] + cont["titular_b"]) / com_vetor, 3) if com_vetor else None,
            }
        )
    return out
