"""Várias fontes no mesmo caso: conversas ligadas e itens duplicados (schema v20).

**Conversas ligadas** (``conversas.dialogo_id``): a mesma conversa vista de aparelhos diferentes — o grupo
(mesmo JID ``…@g.us``) no aparelho de cada membro, e a conversa individual A↔B no aparelho de A e no de B.
Elas continuam separadas (cada uma é o que aquele aparelho registrou); o ``dialogo_id`` (o menor id do
conjunto) só permite mostrar os dois lados juntos e cruzar. A mesma conta vista em duas fontes (nova
extração do mesmo aparelho, backup e aparelho) já cai na mesma conversa, pela conta e pelo JID.

**Duplicatas** (``audios.duplicata_de`` → o item principal; ``duplicata_criterio``): a mesma mensagem
registrada por mais de uma fonte. Todas ficam no caso, cada uma com a sua origem; as contagens e análises
usam só a principal (``duplicata_de IS NULL``). Critérios, do mais forte ao mais fraco:

- ``sha256_backup``: mídia do backup do WhatsApp no Google Drive (sem identificador nem horário) com o mesmo
  conteúdo (SHA-256) de um item de outra fonte na mesma conta de WhatsApp. A do backup é sempre a duplicata,
  qualquer que seja a ordem de importação;
- ``msg_uid``: mesmo identificador da mensagem no aplicativo (WhatsApp: key_id, igual no aparelho de quem
  envia e no de quem recebe), mesmo aplicativo, remetente compatível e horários a até 1 dia;
- ``sha256_horario``: quando um dos lados não tem identificador (IPED), mesmo conteúdo (SHA-256) na mesma
  conversa ou em conversas ligadas, com horários a até 2 horas;
- ``conteudo_horario``: nenhum dos lados tem identificador (ligações, SMS, outros aplicativos): mesmo tipo,
  texto, conteúdo e duração, na mesma conversa ou em conversas ligadas, no mesmo segundo;
- ``conteudo_ordem``: nem identificador nem horário nos dois lados (decodificador Genie): mesmo tipo, texto e
  conteúdo na mesma conversa, pareados na ordem do relatório.

**Fontes fora do caso** (``fontes.fora_em``, kinsight.fontes_ativas): os itens delas não entram na marcação
nem ligam conversas — a principal passa a ser a da fonte ativa importada antes e, quando a fonte volta, a
remarcação devolve tudo como era (a regra é determinística).

Entre duas **entregas da mesma conta do Google** (fontes com a mesma chave) só vale ``entrega_google``: a
identidade do produto (e-mail, arquivo, evento) **e** o mesmo conteúdo. O que mudou de uma entrega para a outra
(rascunho editado, evento remarcado, arquivo alterado) fica como item próprio: os critérios genéricos, que casam
pelo identificador, o esconderiam.

Nunca se juntam dois itens da mesma fonte (o mesmo arquivo encaminhado duas vezes são duas mensagens), e cada
principal tem no máximo uma duplicata por fonte. A principal é a da fonte importada antes (menor id): importar
uma fonte nova nunca muda a principal de quem já estava no caso. A decisão do analista
(``duplicata_criterio`` = ``analista`` ou ``analista_distinto``) nunca é refeita.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass, field

from kinsight.ingest.sobreposicao import chave_telefone, telefone_da_conta
from kinsight.ingest.ufdr import telefone_do_id
from kinsight.query import FONTES_FORA, ativa

TOLERANCIA_UID_S = 86_400
TOLERANCIA_SHA_S = 7_200
SHA256_VAZIO = "E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855"
DO_ANALISTA = ("analista", "analista_distinto")


@dataclass
class ResultadoDuplicatas:
    dialogos: int = 0  # conjuntos de conversas ligadas
    conversas_ligadas: int = 0
    por_uid: int = 0
    por_sha: int = 0
    por_horario: int = 0
    por_entrega: int = 0
    do_analista: int = 0
    por_fonte: dict[int, int] = field(default_factory=dict)  # fonte → itens marcados como duplicata


def _chave_conta(numero: str | None) -> str | None:
    return chave_telefone(telefone_da_conta(numero))


def ligar_dialogos(conn: sqlite3.Connection) -> tuple[int, int]:
    """Recalcula ``conversas.dialogo_id``. Devolve (conjuntos, conversas ligadas)."""
    pai: dict[int, int] = {}

    def raiz(x: int) -> int:
        while pai.get(x, x) != x:
            pai[x] = pai.get(pai[x], pai[x])
            x = pai[x]
        return x

    por_chave: dict[tuple, int] = {}
    conta_de: dict[int, int | None] = {}
    for c in conn.execute(
        "SELECT c.id, c.conta_id, c.jid, c.tipo, c.numero, coalesce(c.app, 'whatsapp') AS app, "
        "k.numero AS conta FROM conversas c LEFT JOIN contas k ON k.id = c.conta_id "
        "WHERE NOT EXISTS (SELECT 1 FROM audios a WHERE a.conversa_id = c.id) "
        f"OR EXISTS (SELECT 1 FROM audios a WHERE a.conversa_id = c.id AND {ativa()})"
    ):
        conta_de[c["id"]] = c["conta_id"]
        if c["tipo"] == "grupo" and c["jid"].endswith("@g.us"):
            chave: tuple | None = ("g", c["jid"])
        elif c["tipo"] == "individual":
            a, b = _chave_conta(c["conta"]), chave_telefone(c["numero"] or telefone_do_id(c["jid"]))
            chave = ("i", c["app"], *sorted((a, b))) if a and b and a != b else None
        else:
            chave = None
        if chave is None:
            continue
        if chave in por_chave:
            ra, rb = raiz(por_chave[chave]), raiz(c["id"])
            if ra != rb:
                pai[max(ra, rb)] = min(ra, rb)
        else:
            por_chave[chave] = c["id"]
            pai.setdefault(c["id"], c["id"])
    grupos: dict[int, list[int]] = {}
    for cid in pai:
        grupos.setdefault(raiz(cid), []).append(cid)
    # Só é "o outro lado" se vier de outra conta: duas conversas da mesma conta com o mesmo interlocutor (JID e
    # telefone, por exemplo) não são aparelhos diferentes.
    validos = [ids for ids in grupos.values() if len({conta_de[i] for i in ids}) > 1]
    ligados = [(min(ids), cid) for ids in validos for cid in ids]
    conn.execute("UPDATE conversas SET dialogo_id = NULL WHERE dialogo_id IS NOT NULL")
    conn.executemany("UPDATE conversas SET dialogo_id = ? WHERE id = ?", ligados)
    return len(validos), len(ligados)


def _remetente_compativel(a: str | None, b: str | None) -> bool:
    ka, kb = chave_telefone(telefone_do_id(a)), chave_telefone(telefone_do_id(b))
    return not ka or not kb or ka == kb


def _backup_google(conn: sqlite3.Connection, juntar) -> int:
    contas = {r["id"]: _chave_conta(r["numero"]) for r in conn.execute("SELECT id, numero FROM contas")}
    doadores = conn.execute(
        "SELECT b.id, b.fonte_id, b.conta_id, b.sha256 FROM audios b "
        "WHERE json_extract(b.detalhes, '$.backup_google.telefone') IS NOT NULL AND b.sha256 IS NOT NULL "
        f"AND b.sha256 != '{SHA256_VAZIO}' AND b.fonte_id NOT IN {FONTES_FORA} ORDER BY b.fonte_id, b.id"
    ).fetchall()
    feitos = 0
    for b in doadores:
        for a in conn.execute(
            "SELECT a.id, a.fonte_id, a.conta_id FROM audios a WHERE a.sha256 IN (?, ?) AND a.fonte_id != ? "
            f"AND a.fonte_id NOT IN {FONTES_FORA} AND json_extract(a.detalhes, '$.backup_google') IS NULL "
            "ORDER BY a.fonte_id, a.id",
            (b["sha256"].lower(), b["sha256"].upper(), b["fonte_id"]),
        ).fetchall():
            chave = contas.get(b["conta_id"])
            mesma_conta = chave and contas.get(a["conta_id"]) == chave
            if mesma_conta and juntar(a["id"], a["fonte_id"], b["id"], b["fonte_id"], "sha256_backup"):
                feitos += 1
                break
    return feitos


def entregas_google(conn: sqlite3.Connection) -> dict[int, str]:
    """Fontes ativas do Google cuja conta tem mais de uma entrega no caso: fonte → chave da conta."""
    chaves = {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT id, json_extract(parametros, '$.chave') FROM fontes "
            f"WHERE tipo = 'google_telematico' AND id NOT IN {FONTES_FORA} ORDER BY id"
        )
    }
    repetidas = {c for c, n in Counter(chaves.values()).items() if c and n > 1}
    return {f: c for f, c in chaves.items() if c in repetidas}


def origem_das_fontes(conn: sqlite3.Connection) -> dict[int, int]:
    """Entregas da mesma conta são **uma origem só**: fonte → a primeira fonte da conta. Só as fontes que têm outra
    entrega aparecem (as demais são a própria origem). Sem isto o caso acusaria a conta de coincidir com ela mesma:
    arquivo em comum, mesmo IP, mesmo telefone de recuperação."""
    primeira: dict[str, int] = {}
    return {f: primeira.setdefault(c, f) for f, c in entregas_google(conn).items()}


def sql_origem(coluna: str, origem: dict[int, int]) -> str:
    """A coluna da fonte trocada pela origem, em SQL (os valores são inteiros do próprio banco)."""
    casos = " ".join(f"WHEN {int(f)} THEN {int(o)}" for f, o in origem.items() if f != o)
    return f"(CASE {coluna} {casos} ELSE {coluna} END)" if casos else coluna


def sem_repetidos(conn: sqlite3.Connection) -> str:
    """Condição sobre ``acessos_conta x``: o registro que uma entrega anterior da mesma conta já traz não se repete.
    Vale quando se olha o caso; com uma fonte escolhida, mostra-se tudo o que ela tem."""
    anteriores: dict[int, list[int]] = {}
    condicoes = []
    for fonte, origem in origem_das_fontes(conn).items():
        if antes := anteriores.setdefault(origem, []):
            condicoes.append(
                f"NOT (x.fonte_id = {int(fonte)} AND EXISTS (SELECT 1 FROM acessos_conta y "
                f"WHERE y.fonte_id IN ({','.join(str(int(a)) for a in antes)}) AND y.ts_utc = x.ts_utc AND y.ip = x.ip "
                "AND y.tipo = x.tipo AND ifnull(y.android_id, '') = ifnull(x.android_id, '') "
                # o texto dos envios ao Fotos traz a contagem, que muda de uma entrega para outra
                "AND (x.tipo = 'fotos' OR ifnull(y.tipo_original, '') = ifnull(x.tipo_original, ''))))"
            )
        antes.append(fonte)
    return " AND ".join(condicoes) or "1"


def identidade_google(r: sqlite3.Row) -> tuple[tuple, tuple]:
    """(quem é o item, o que ele contém) de um item do retorno do Google, para comparar entregas da mesma conta.

    Recebe as colunas de ``SQL_IDENTIDADE_GOOGLE``."""
    app, sha = r["app"] or "", (r["sha256"] or "").upper()
    texto = r["texto"] or ""
    if app == "email" and r["gmail_id"] is not None:
        # o SHA-256 do e-mail cru muda com os rótulos: valem o texto e os anexos
        return ("email", str(r["gmail_id"])), (texto, r["anexos"] or "")
    if app == "google_atividade":
        return ("atividade", r["origem_id"]), (r["tipo"],)
    if app == "calendario":
        return ("calendario", r["msg_uid"] or r["origem_id"]), (texto, r["ts_epoch"])
    if r["drive_id"] or r["drive_caminho"]:
        # o documento nativo é reexportado com outros bytes: vale a data de modificação
        conteudo = (r["drive_modificado"],) if r["drive_nativo"] else (sha,)
        return ("drive", r["drive_id"] or r["drive_caminho"]), conteudo
    if app == "google_fotos":
        return ("fotos", r["foto_id"] or r["foto_nome"] or r["nome"]), (sha,)
    if r["backup_nome"]:
        return ("backup", r["conta_id"], sha or r["backup_nome"]), (sha or r["tamanho"],)
    return (app, r["tipo"], r["jid"], r["ts_epoch"], sha, texto), ()


SQL_IDENTIDADE_GOOGLE = """
    SELECT a.id, a.fonte_id, a.conta_id, a.app, a.tipo, a.texto, a.sha256, a.tamanho, a.ts_epoch, a.msg_uid,
           a.origem_id, a.nome, a.deleted, a.estado_origem, c.jid,
           json_extract(a.detalhes, '$.gmail.server_id') AS gmail_id,
           json_extract(a.detalhes, '$.drive.id') AS drive_id,
           json_extract(a.detalhes, '$.drive.caminho') AS drive_caminho,
           json_extract(a.detalhes, '$.drive.nativo') AS drive_nativo,
           json_extract(a.detalhes, '$.drive.modificado') AS drive_modificado,
           json_extract(a.detalhes, '$.google_fotos.photo_id') AS foto_id,
           json_extract(a.detalhes, '$.google_fotos.arquivo') AS foto_nome,
           json_extract(a.detalhes, '$.backup_google.nome_no_backup') AS backup_nome,
           (SELECT group_concat(h, ',') FROM (SELECT coalesce(x.sha256, x.nome, '') AS h FROM anexos x
             WHERE x.audio_id = a.id AND a.app = 'email' ORDER BY h)) AS anexos
    FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id WHERE a.fonte_id = ? ORDER BY a.id"""


def _entre_entregas(conn: sqlite3.Connection, fontes: dict[int, str], juntar) -> int:
    """O mesmo item, com o mesmo conteúdo, em duas entregas da conta: conta uma vez, o da entrega mais antiga."""
    primeiros: dict[tuple, list[tuple[int, int]]] = {}  # (conta, identidade, conteúdo) → [(item, fonte)]
    feitos = 0
    for fonte, chave in fontes.items():
        vistos: Counter = Counter()  # o n-ésimo igual de uma fonte casa com o n-ésimo das anteriores
        for r in conn.execute(SQL_IDENTIDADE_GOOGLE, (fonte,)).fetchall():
            quem, conteudo = identidade_google(r)
            k = (chave, quem, conteudo)
            n = vistos[k]
            vistos[k] += 1
            ja = primeiros.setdefault(k, [])
            if n >= len(ja):
                ja.append((r["id"], fonte))
            elif ja[n][1] != fonte and juntar(*ja[n], r["id"], fonte, "entrega_google"):
                feitos += 1
    return feitos


def marcar_duplicatas(conn: sqlite3.Connection) -> ResultadoDuplicatas:
    """Liga as conversas e (re)marca as duplicatas entre fontes. Idempotente; não abre transação."""
    res = ResultadoDuplicatas()
    res.dialogos, res.conversas_ligadas = ligar_dialogos(conn)
    conn.execute(
        "UPDATE audios SET duplicata_de = NULL, duplicata_criterio = NULL "
        f"WHERE duplicata_criterio IS NOT NULL AND duplicata_criterio NOT IN {DO_ANALISTA}"
    )
    fixos = {r[0] for r in conn.execute(f"SELECT id FROM audios WHERE duplicata_criterio IN {DO_ANALISTA}")}
    principal: dict[int, int] = {}  # item → principal
    fonte: dict[int, int] = {}
    fontes_do: dict[int, set[int]] = {}  # principal → fontes já representadas
    for r in conn.execute("SELECT id, fonte_id, duplicata_de FROM audios WHERE duplicata_criterio = 'analista'"):
        fontes_do.setdefault(r["duplicata_de"], set()).add(r["fonte_id"])
    marcados: list[tuple[int, str, int]] = []
    fora = f" AND a.fonte_id NOT IN {FONTES_FORA} AND b.fonte_id NOT IN {FONTES_FORA}"

    entregas = entregas_google(conn)

    def juntar(a: int, fa: int, b: int, fb: int, criterio: str) -> bool:
        if a in fixos or b in fixos or b in principal or fa == fb or len(fontes_do.get(b, ())) > 1:
            return False
        if criterio != "entrega_google" and fa in entregas and entregas.get(fa) == entregas.get(fb):
            return False
        p = principal.get(a, a)
        fp = fonte.get(p, fa)
        ja = fontes_do.setdefault(p, {fp})
        if fb in ja:
            return False
        ja.add(fb)
        fonte.setdefault(p, fp)
        principal[b] = p
        marcados.append((p, criterio, b))
        return True

    # Duplicata é sempre entre fontes: com itens de uma fonte só não há par a procurar. Sem esta saída, as buscas
    # abaixo comparavam cada item com todos os outros (numa fonte grande do
    # retorno da Apple, dezenas de minutos e nenhum par).
    entre_fontes = conn.execute("SELECT count(DISTINCT fonte_id) FROM audios").fetchone()[0] >= 2

    def procurar(sql: str) -> list:
        return conn.execute(sql).fetchall() if entre_fontes else []

    # 1) Mesmo identificador da mensagem (o mais forte).
    pares = procurar(f"""
        SELECT a.id AS a, a.fonte_id AS fa, a.remetente AS ra, b.id AS b, b.fonte_id AS fb, b.remetente AS rb,
               abs(coalesce(a.ts_epoch - b.ts_epoch, 0)) AS dt
        FROM audios a JOIN audios b ON b.msg_uid = a.msg_uid AND b.fonte_id > a.fonte_id
             AND coalesce(b.app, '') = coalesce(a.app, '')
        WHERE a.msg_uid IS NOT NULL{fora}
          -- o mesmo e-mail em contas diferentes não é duplicata: cada caixa postal prova que recebeu ou enviou
          AND NOT (coalesce(a.app, '') = 'email' AND a.conta_id IS NOT b.conta_id)
          AND (a.ts_epoch IS NULL OR b.ts_epoch IS NULL OR abs(a.ts_epoch - b.ts_epoch) <= {TOLERANCIA_UID_S})
        ORDER BY a.fonte_id, b.fonte_id, dt, a.id, b.id""")
    for p in pares:
        if _remetente_compativel(p["ra"], p["rb"]) and juntar(p["a"], p["fa"], p["b"], p["fb"], "msg_uid"):
            res.por_uid += 1
    # 1b) Mídia do backup do WhatsApp no Google Drive = o mesmo arquivo de um item da mesma conta em outra fonte.
    if entre_fontes:
        res.por_sha += _backup_google(conn, juntar)
    # 2) Mesmo conteúdo na mesma conversa (ou ligada), em horário próximo, quando falta o identificador.
    pares = procurar(f"""
        SELECT a.id AS a, a.fonte_id AS fa, b.id AS b, b.fonte_id AS fb, abs(a.ts_epoch - b.ts_epoch) AS dt
        FROM audios a JOIN audios b ON b.sha256 = a.sha256 AND b.fonte_id > a.fonte_id
        JOIN conversas ca ON ca.id = a.conversa_id JOIN conversas cb ON cb.id = b.conversa_id
        WHERE a.sha256 IS NOT NULL AND upper(a.sha256) != '{SHA256_VAZIO}' AND coalesce(a.tamanho, 1) > 0{fora}
          AND (a.msg_uid IS NULL OR b.msg_uid IS NULL)
          AND coalesce(ca.dialogo_id, ca.id) = coalesce(cb.dialogo_id, cb.id)
          AND a.ts_epoch IS NOT NULL AND b.ts_epoch IS NOT NULL
          AND abs(a.ts_epoch - b.ts_epoch) <= {TOLERANCIA_SHA_S}
        ORDER BY a.fonte_id, b.fonte_id, dt, a.id, b.id""")
    for p in pares:
        if juntar(p["a"], p["fa"], p["b"], p["fb"], "sha256_horario"):
            res.por_sha += 1
    # (O INDEXED BY da consulta 3 é de propósito: sem ele o SQLite escolhia o índice do tipo e comparava cada item
    # com todos os do mesmo tipo da outra fonte. Com duas fontes grandes do retorno da Apple,
    # horas nesta etapa; com o índice do horário, menos de um segundo.)
    # 3) Sem identificador nos dois lados (ligações, SMS, nova extração do mesmo aparelho): mesmo tipo, mesmo
    #    texto e conteúdo, na mesma conversa (ou ligada), no mesmo segundo.
    pares = procurar(f"""
        SELECT a.id AS a, a.fonte_id AS fa, a.remetente AS ra, b.id AS b, b.fonte_id AS fb, b.remetente AS rb
        FROM audios a JOIN audios b INDEXED BY ix_audios_ts ON b.ts_epoch BETWEEN a.ts_epoch - 1 AND a.ts_epoch + 1
             AND b.fonte_id > a.fonte_id AND b.tipo = a.tipo
        JOIN conversas ca ON ca.id = a.conversa_id JOIN conversas cb ON cb.id = b.conversa_id
        WHERE a.ts_epoch IS NOT NULL AND a.msg_uid IS NULL AND b.msg_uid IS NULL
          AND coalesce(ca.dialogo_id, ca.id) = coalesce(cb.dialogo_id, cb.id)
          AND coalesce(a.texto, '') = coalesce(b.texto, '')
          AND coalesce(upper(a.sha256), '') = coalesce(upper(b.sha256), '')
          AND coalesce(a.duracao, -1) = coalesce(b.duracao, -1){fora}
        ORDER BY a.fonte_id, b.fonte_id, abs(a.ts_epoch - b.ts_epoch), a.id, b.id""")
    for p in pares:
        if _remetente_compativel(p["ra"], p["rb"]) and juntar(p["a"], p["fa"], p["b"], p["fb"], "conteudo_horario"):
            res.por_horario += 1
    # 4) Sem identificador e sem horário nos dois lados (Genie): mesmo tipo, texto e conteúdo na mesma conversa,
    #    pareados na ordem do relatório (o 1º com o 1º, o 2º com o 2º…).
    pares = procurar(f"""
        SELECT a.id AS a, a.fonte_id AS fa, a.remetente AS ra, b.id AS b, b.fonte_id AS fb, b.remetente AS rb
        FROM audios a JOIN audios b ON b.fonte_id > a.fonte_id AND b.tipo = a.tipo
             AND coalesce(b.texto, '') = coalesce(a.texto, '')
             AND coalesce(upper(b.sha256), '') = coalesce(upper(a.sha256), '')
        JOIN conversas ca ON ca.id = a.conversa_id JOIN conversas cb ON cb.id = b.conversa_id
        WHERE a.ts_epoch IS NULL AND b.ts_epoch IS NULL AND a.msg_uid IS NULL AND b.msg_uid IS NULL
          AND (coalesce(a.texto, '') != '' OR a.sha256 IS NOT NULL)
          AND coalesce(ca.dialogo_id, ca.id) = coalesce(cb.dialogo_id, cb.id){fora}
        ORDER BY a.fonte_id, b.fonte_id, a.id, b.id""")
    for p in pares:
        if _remetente_compativel(p["ra"], p["rb"]) and juntar(p["a"], p["fa"], p["b"], p["fb"], "conteudo_ordem"):
            res.por_horario += 1
    # 5) Entregas da mesma conta do Google. Por último: um item que já é principal de outro não vira duplicata.
    if entregas:
        res.por_entrega = _entre_entregas(conn, entregas, juntar)
    conn.executemany("UPDATE audios SET duplicata_de = ?, duplicata_criterio = ? WHERE id = ?", marcados)
    from kinsight.ingest import atualizar_ocorrencias

    atualizar_ocorrencias(conn)  # a cópia de outra fonte não é "conteúdo repetido" (espelho/encaminhamento)
    res.do_analista = conn.execute(f"SELECT count(*) FROM audios WHERE duplicata_criterio IN {DO_ANALISTA}").fetchone()[
        0
    ]
    res.por_fonte = {
        r[0]: r[1]
        for r in conn.execute("SELECT fonte_id, count(*) FROM audios WHERE duplicata_de IS NOT NULL GROUP BY fonte_id")
    }
    return res
