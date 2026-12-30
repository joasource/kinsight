"""Itens: o que as páginas Análise e Explorador mostram em volta da tabela — contagens (facetas), linha do tempo,
rotina, o que aparece nas imagens, filtros prontos e as contagens do filtro combinado.

As rotas entram no router de ``audios`` (mesmo prefixo) no ponto em que ficavam lá: antes de ``/{audio_id}``,
que pegaria ``/facetas`` e as demais."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query

from kinsight import midia
from kinsight.api.deps import CfgCaso, Conn, Filt, User
from kinsight.api.respostas import contrato
from kinsight.api.respostas.itens import Facetas, LinhaTempo, NaImagem, Pastas, Rotina
from kinsight.api.respostas.marcadores import ContagemCombinado, FiltrosProntos
from kinsight.ingest.paths import format_phone
from kinsight.query import (
    BASE_FROM,
    FONTES_FORA,
    JSON_LUGAR_RECONHECIDO,
    MIDIA_AUSENTE,
    SEM_CAMINHO,
    SQL_CONTEUDO,
    SQL_LUGAR_RECONHECIDO,
    SQL_MIDIA_AUSENTE,
    SQL_PASTA,
    SQL_PRIORIDADE,
    SQL_TIPO_IMAGEM,
    SQL_TRANSCRICAO_MANUAL,
    Filtros,
    ativa,
    blocos_do_combinado,
    cond_fontes,
    cond_hash,
    filtros_de_parametros,
    sql_nome_lugar,
    sql_pasta,
)

router = APIRouter()


# Contagens da página Análise: nome (o parâmetro da URL que a opção preenche) → (campo de ``Filtros`` que sai da
# conta, expressão do valor, junção extra). Os de relação muitos-para-um contam itens distintos.
FACETAS: dict[str, tuple[str, str, str]] = {
    "itens": ("tipos_item", "a.tipo", ""),
    "conteudo": ("conteudo", SQL_CONTEUDO, ""),
    "fontes": ("fontes", "a.fonte_id", ""),
    "tag": ("tag", "t.tag", "JOIN audio_tags t ON t.audio_id = a.id"),
    "com_tag": (
        "com_tag",
        "CASE WHEN EXISTS (SELECT 1 FROM audio_tags t1 WHERE t1.audio_id = a.id) THEN 'true' ELSE 'false' END",
        "",
    ),
    "categoria": ("categoria", "lc.categoria", "JOIN llm_item_categorias lc ON lc.audio_id = a.id"),
    "na_imagem": ("na_imagem", "m.categoria", "JOIN midia_itens m ON m.audio_id = a.id"),
    "possivel_menor": ("possivel_menor", SQL_PRIORIDADE, ""),
    "tipo_imagem": ("tipo_imagem", "ti.tipo", f"JOIN ({SQL_TIPO_IMAGEM}) ti ON ti.audio_id = a.id"),
    "categoria_gmail": ("categoria_gmail", "json_extract(a.detalhes, '$.gmail.categoria')", ""),
    "lugar_reconhecido": ("lugar_reconhecido", sql_nome_lugar("lr"), f"JOIN json_each({JSON_LUGAR_RECONHECIDO}) lr"),
    "com_lugar_reconhecido": (
        "com_lugar_reconhecido",
        f"CASE WHEN {SQL_LUGAR_RECONHECIDO} THEN 'true' ELSE 'false' END",
        "",
    ),
    "triagem": (
        "triagem",
        "CASE WHEN l.audio_id IS NULL THEN NULL ELSE coalesce(l.triagem, 'pendente') END",
        "",
    ),
    "analisado": ("analisado", "CASE WHEN l.audio_id IS NULL THEN 'false' ELSE 'true' END", ""),
    "llm_rel_min": ("llm_rel_min", "l.relevancia", ""),
    "relevancia_min": ("relevancia_min", "r.relevancia", ""),
    "verificado": ("verificado", "CASE WHEN coalesce(r.verificado, 0) = 1 THEN 'true' ELSE 'false' END", ""),
    # Os demais campos do painel "Filtros" da barra, para ele contar o resultado atual e não o caso todo.
    "tipos": ("tipos_conversa", "c.tipo", ""),
    "origem": ("origem", "a.origem", ""),
    "status": ("status", "a.status_transcricao", ""),
    "dia_semana": ("dia_semana", "CAST(strftime('%w', a.ts_local) AS INTEGER)", ""),
    "apagado": ("apagado", "CASE WHEN a.deleted = 1 OR a.carved = 1 THEN 'true' ELSE 'false' END", ""),
    "transcricao_manual": (
        "transcricao_manual",
        f"CASE WHEN {SQL_TRANSCRICAO_MANUAL} THEN 'true' ELSE 'false' END",
        "",
    ),
    "so_miniatura": (
        "so_miniatura",
        "CASE WHEN a.estado_origem = 'so_miniatura' THEN 'true' ELSE 'false' END",
        "",
    ),
    "com_midia": ("com_midia", "CASE WHEN a.midia IS NOT NULL THEN 'true' ELSE 'false' END", ""),
    "espelhado": (
        "espelhado",
        "CASE WHEN a.n_ocorrencias > 1 THEN 'true' WHEN a.n_ocorrencias <= 1 THEN 'false' END",
        "",
    ),
    "fora_da_triagem": ("fora_da_triagem", "CASE WHEN l.audio_id IS NULL OR l.relevancia < 2 THEN 'true' END", ""),
    "voz_remetente": (
        "voz_remetente",
        "CASE vz.confere_remetente WHEN 1 THEN 'confere' WHEN 0 THEN 'diverge' END",
        "JOIN voz_audios vz ON vz.audio_id = a.id",
    ),
}


# Campos com muitos valores (conversas, remetentes): a lista vem só com os mais frequentes, e o funil do cabeçalho
# acha os demais pela ``busca``.
LIMITE_FACETA = 500
TITULAR = "titular"


@router.get("/facetas", **contrato(Facetas))
def facetas(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    campos: Annotated[str | None, Query(description="Nomes separados por vírgula (padrão: todos)")] = None,
    modo: Literal["exata", "semantica", "hibrida"] = "exata",
    busca: Annotated[
        str | None, Query(max_length=200, description="Só valores com este texto (conversas, remetentes)")
    ] = None,
) -> dict:
    """Quantos itens do resultado atual têm cada valor, campo a campo. Cada campo é contado sem o próprio filtro:
    marcar "Imagem" em Tipos não zera os outros tipos, que continuam somáveis (como as árvores do IPED)."""
    sem_busca = bool(f.q and f.q.strip() and modo != "exata")
    if sem_busca:
        f = replace(f, q=None)
    nomes = [*FACETAS, *_FACETAS_CABECALHO]
    pedidos = [c for c in (campos.split(",") if campos else FACETAS) if c in nomes]
    saida: dict[str, list[dict]] = {}
    limitados: list[str] = []
    juntos = _facetas_juntas(conn, cc, f, pedidos)
    for nome in pedidos:
        if nome in juntos:
            saida[nome] = juntos[nome]
            continue
        if nome in _FACETAS_CABECALHO:
            saida[nome] = _FACETAS_CABECALHO[nome](conn, cc, f, (busca or "").strip())
            if len(saida[nome]) > LIMITE_FACETA:
                saida[nome] = saida[nome][:LIMITE_FACETA]
                limitados.append(nome)
            continue
        if nome == "fontes":
            saida[nome] = _faceta_fontes(conn, cc, f)
            continue
        campo, expr, juncao = FACETAS[nome]
        vazio = [] if isinstance(getattr(f, campo), list) else None
        # Sai o filtro do próprio campo (o OU e o NÃO); o E fica: a contagem diz quantos restam com cada valor.
        sem = {campo: vazio, **({f"nao_{nome}": []} if hasattr(f, f"nao_{nome}") else {})}
        where, p = replace(f, **sem).sql(cc.timezone)
        if nome == "itens":
            contagem: Counter = Counter()
            for tipo, ma, n in conn.execute(
                f"SELECT a.tipo, CASE WHEN {SQL_MIDIA_AUSENTE} THEN 1 ELSE 0 END, count(DISTINCT a.id) "
                f"{BASE_FROM} WHERE {where} GROUP BY 1, 2",
                p,
            ):
                if tipo is not None:
                    contagem[tipo] += n
                if ma:
                    contagem[MIDIA_AUSENTE] += n
            saida[nome] = [
                {"valor": str(v), "n": n} for v, n in sorted(contagem.items(), key=lambda x: (-x[1], str(x[0])))
            ]
            continue
        rows = conn.execute(
            f"SELECT {expr} AS v, count(DISTINCT a.id) {BASE_FROM} {juncao} WHERE {where} AND {expr} IS NOT NULL "
            "GROUP BY v ORDER BY count(DISTINCT a.id) DESC, v",
            p,
        ).fetchall()
        saida[nome] = [{"valor": str(r[0]), "n": r[1]} for r in rows]
    return {"campos": saida, "sem_busca": sem_busca, "limitados": limitados}


def _facetas_juntas(conn, cc, f: Filtros, pedidos: list[str]) -> dict[str, list[dict]]:
    """Os campos sem filtro próprio no momento (e sem junção) têm todos o mesmo ``WHERE``: conta-os numa passada
    só, agrupando pelas combinações de valores. O painel Filtros pede 18 campos; um a um, eram segundos num caso
    de centenas de milhares de itens sem filtro."""

    def livre(campo: str) -> bool:  # relevância mínima 0 é filtro: não basta ``not valor``
        v = getattr(f, campo)
        return v is None or v is False or v == []

    nomes = [
        n
        for n in pedidos
        if n in FACETAS
        and n != "fontes"
        and not FACETAS[n][2]
        and livre(FACETAS[n][0])
        and not getattr(f, f"nao_{n}", None)
    ]
    if len(nomes) < 2:
        return {}
    where, p = f.sql(cc.timezone)
    colunas: list[str] = []
    grupos: list[str] = []
    itens_idx: int | None = None
    ma_idx: int | None = None
    for i, n in enumerate(nomes):
        colunas.append(f"{FACETAS[n][1]} AS v{i}")
        grupos.append(f"v{i}")
        if n == "itens":
            itens_idx = i
    if itens_idx is not None:
        ma_idx = len(colunas)
        colunas.append(f"CASE WHEN {SQL_MIDIA_AUSENTE} THEN 1 ELSE 0 END AS v{ma_idx}")
        grupos.append(f"v{ma_idx}")
    contagens: list[Counter] = [Counter() for _ in nomes]
    for row in conn.execute(
        f"SELECT {', '.join(colunas)}, count(DISTINCT a.id) {BASE_FROM} WHERE {where} GROUP BY {', '.join(grupos)}", p
    ):
        n = row[-1]
        for idx, c in enumerate(contagens):
            v = row[idx]
            if v is not None:
                c[v] += n
        if itens_idx is not None and ma_idx is not None and row[ma_idx]:
            contagens[itens_idx][MIDIA_AUSENTE] += n
    return {
        nome: [{"valor": str(v), "n": n} for v, n in sorted(c.items(), key=lambda x: (-x[1], str(x[0])))]
        for nome, c in zip(nomes, contagens, strict=True)
    }


def _faceta_conversas(conn, cc, f, busca: str) -> list[dict]:
    """Uma conta por conversa, como se só ela estivesse marcada. Sem filtro de conversa, a cópia de uma mensagem
    que outra fonte também tem fica escondida; com a conversa marcada, só some se a principal for da mesma conversa
    (e das fontes marcadas) — a mesma regra de ``Filtros.sql``, aplicada linha a linha."""
    if f.duplicatas == "ocultar":
        where, p = replace(f, conversas=[], duplicatas=None).sql(cc.timezone)
        cond = ["dp.id = a.duplicata_de", "dp.conversa_id = a.conversa_id"]
        if not f.fora_do_caso:
            cond.append(ativa("dp.fonte_id"))
        recorte, params_recorte = cond_fontes("dp", f.fontes, f.pastas)
        if recorte:
            cond.append(recorte)
            p = [*p, *params_recorte]
        if f.sha256:
            cond_h, params_h = cond_hash("dp", f.sha256)
            cond.append(cond_h)
            p = [*p, *params_h]
        where += f" AND (a.duplicata_de IS NULL OR NOT EXISTS (SELECT 1 FROM audios dp WHERE {' AND '.join(cond)}))"
    else:
        where, p = replace(f, conversas=[]).sql(cc.timezone)
    if busca:
        where += " AND (coalesce(c.rotulo, c.nome, nfc.nome_fonte) LIKE ? OR c.numero LIKE ? OR c.jid LIKE ?)"
        p = [*p, *[f"%{busca}%"] * 3]
    rows = conn.execute(
        f"SELECT a.conversa_id, count(*), max(c.rotulo), max(coalesce(c.nome, nfc.nome_fonte)), max(c.numero), "
        f"max(c.tipo), max(c.jid) {BASE_FROM} WHERE {where} AND a.conversa_id IS NOT NULL "
        f"GROUP BY a.conversa_id ORDER BY count(*) DESC, a.conversa_id LIMIT {LIMITE_FACETA + 1}",
        p,
    ).fetchall()
    return [{"valor": str(r[0]), "rotulo": _nome_conversa(*r[2:]), "n": r[1]} for r in rows]


def _nome_conversa(rotulo, nome, numero, tipo, jid) -> str:
    """O nome que a interface mostra (``nomeConversa`` em web/src/lib/format.ts)."""
    if rotulo or nome:
        return rotulo or nome
    if tel := format_phone(numero):
        return tel
    base = (jid or "").split("@")[0]
    if tipo == "grupo":
        return f"Grupo {base[-10:]}"
    if tipo == "lid":
        return f"LID {base[-8:]}"
    if tipo == "export":
        return f"Export {(jid or '').replace('export:', '')[:8]}"
    return jid or "—"


def _faceta_remetentes(conn, cc, f, busca: str) -> list[dict]:
    """Remetentes do resultado (o titular da conta junto, como "titular"), sem o próprio filtro."""
    where, p = replace(f, remetentes=[], com_remetente=None).sql(cc.timezone)
    chave = f"CASE WHEN coalesce(a.de_titular, 0) = 1 THEN '{TITULAR}' ELSE a.remetente END"
    nome = "coalesce(nfr.nome_fonte, a.remetente_nome)"
    if busca:
        where += f" AND ({nome} LIKE ? OR a.remetente LIKE ?)"
        p = [*p, f"%{busca}%", f"%{busca}%"]
    rows = conn.execute(
        f"SELECT {chave} AS v, max({nome}), count(*) {BASE_FROM} WHERE {where} AND {chave} IS NOT NULL "
        f"GROUP BY v ORDER BY count(*) DESC, v LIMIT {LIMITE_FACETA + 1}",
        p,
    ).fetchall()
    return [
        {"valor": r[0], "rotulo": "Titular da conta" if r[0] == TITULAR else r[1] or r[0].split("@")[0], "n": r[2]}
        for r in rows
    ]


def _faceta_mes(conn, cc, f, _busca: str) -> list[dict]:
    """Itens por mês no fuso do caso (o mesmo do filtro de/até), sem o filtro de período."""
    where, p = replace(f, de=None, ate=None).sql(cc.timezone)
    instantes = [
        r[0] for r in conn.execute(f"SELECT a.ts_epoch {BASE_FROM} WHERE {where} AND a.ts_epoch IS NOT NULL", p)
    ]
    if not instantes:
        return []
    meses = _intervalos(ZoneInfo(cc.timezone), min(instantes), max(instantes), "mes")
    bordas = [m[0].timestamp() for m in meses]
    contagem = Counter(bisect_right(bordas, t) - 1 for t in instantes)
    return [
        {"valor": m[0].strftime("%Y-%m"), "n": contagem[i]} for i, m in reversed(list(enumerate(meses))) if contagem[i]
    ]


Granularidade = Literal["hora", "dia", "semana", "mes"]
GRANULARIDADES: tuple[Granularidade, ...] = ("hora", "dia", "semana", "mes")
LIMITE_INTERVALOS = 3000  # acima disso a linha do tempo passa à granularidade seguinte (hora em anos de conversa)


def _intervalos(zi: ZoneInfo, tmin: float, tmax: float, gran: Granularidade) -> list[tuple[datetime, date, date]]:
    """Intervalos (começo, primeiro dia, último dia) que cobrem de ``tmin`` a ``tmax`` no fuso ``zi``. Os dias
    começam à meia-noite local, como no filtro de/até (``Filtros.sql``); a semana começa na segunda-feira."""
    ini = datetime.fromtimestamp(tmin, zi).replace(minute=0, second=0, microsecond=0)
    if gran != "hora":
        ini = ini.replace(hour=0)
    if gran == "semana":
        ini -= timedelta(days=ini.weekday())
    elif gran == "mes":
        ini = ini.replace(day=1)
    saida = []
    while ini.timestamp() <= tmax:
        if gran == "hora":
            prox = datetime.fromtimestamp(ini.timestamp() + 3600, zi)
            saida.append((ini, ini.date(), ini.date()))
        else:
            if gran == "mes":
                prox = (ini + timedelta(days=32)).replace(day=1)
            else:
                prox = ini + timedelta(days=7 if gran == "semana" else 1)
            saida.append((ini, ini.date(), prox.date() - timedelta(days=1)))
        ini = prox
    return saida


def _granularidade_auto(tmin: float, tmax: float) -> Granularidade:
    dias = (tmax - tmin) / 86400
    return "hora" if dias <= 3 else "dia" if dias <= 120 else "semana" if dias <= 730 else "mes"


def _prefixos(pasta: str) -> list[str]:
    """Os nós da árvore que contêm ``pasta``, da raiz ("") até ela."""
    partes = pasta.split("/")[:-1]
    return ["", *("/".join(partes[: i + 1]) + "/" for i in range(len(partes)))]


@router.get("/pastas", **contrato(Pastas))
def pastas(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    modo: Literal["exata", "semantica", "hibrida"] = "exata",
) -> dict:
    """A árvore de pastas de cada fonte (página Análise, aba Fontes), com quantos itens do resultado atual há em cada
    nó. Como em ``_faceta_fontes``, conta sem o filtro de fontes/pastas e cada fonte como se só ela estivesse marcada:
    o número de um nó é o total da lista ao filtrar por ele."""
    sem_busca = bool(f.q and f.q.strip() and modo != "exata")
    if sem_busca:
        f = replace(f, q=None)
    ativas = [r[0] for r in conn.execute(f"SELECT id FROM fontes WHERE id NOT IN {FONTES_FORA}")]
    existentes = {r[0] for r in conn.execute("SELECT id FROM fontes")}
    ids = sorted(set(ativas) | (set(f.fontes) & existentes))
    where, p = replace(f, fontes=[], pastas=[], fora_do_caso=True, duplicatas=None).sql(cc.timezone)
    if f.duplicatas == "so":
        where += " AND a.duplicata_de IS NOT NULL"
    where += f" AND a.fonte_id IN ({','.join('?' * len(ids))})"
    p = [*p, *ids]
    # A cópia só se esconde quando a principal está no mesmo nó que ela (a mesma regra de ``Filtros.sql``, que aplica
    # às duas o filtro de fontes e pastas): traz a pasta da principal da mesma fonte e desconta nó a nó.
    juncao, p_juncao, pasta_principal = "", [], "NULL"
    if f.duplicatas == "ocultar":
        cond = ["dp.id = a.duplicata_de", "dp.fonte_id = a.fonte_id"]
        if not f.fora_do_caso:
            cond.append(ativa("dp.fonte_id"))
        if f.conversas:
            cond.append(f"dp.conversa_id IN ({','.join('?' * len(f.conversas))})")
            p_juncao = list(f.conversas)
        if f.sha256:
            cond_h, params_h = cond_hash("dp", f.sha256)
            cond.append(cond_h)
            p_juncao += params_h
        juncao = f"LEFT JOIN audios dp ON {' AND '.join(cond)}"
        pasta_principal = f"CASE WHEN dp.id IS NOT NULL THEN {sql_pasta('dp')} END"
    rows = conn.execute(
        f"SELECT a.fonte_id, {SQL_PASTA}, {pasta_principal}, count(*) {BASE_FROM} {juncao} WHERE {where} "
        "GROUP BY 1, 2, 3 ORDER BY 1, 2, 3",
        [*p_juncao, *p],
    ).fetchall()

    def no(nome: str) -> dict:
        return {"nome": nome, "n": 0, "diretos": 0, "filhos": {}}

    raizes = {i: no("") for i in ids}
    for fonte, pasta, da_principal, n in rows:
        atual = raizes[fonte]
        # fonte fora do caso: só a raiz (filtrar por uma pasta dela não mostra nada, vale o filtro ``fontes``)
        caminho = _prefixos(pasta) if fonte in ativas else [""]
        for i, prefixo in enumerate(caminho):
            if i:
                atual = atual["filhos"].setdefault(prefixo, no(prefixo[len(caminho[i - 1]) : -1]))
            if da_principal is None or not da_principal.startswith(prefixo):
                atual["n"] += n
        if fonte not in ativas:
            atual["diretos"] = atual["n"]
        elif da_principal != pasta:
            atual["diretos"] += n

    def ordenar(x: dict) -> list[dict]:
        filhos = sorted(x["filhos"].items(), key=lambda i: (i[0] == SEM_CAMINHO, i[1]["nome"].casefold(), i[1]["nome"]))
        # o que só tem cópias escondidas não mostra nada ao ser clicado
        return [{**v, "filhos": ordenar(v)} for _, v in filhos if v["n"]]

    fontes = [{"fonte_id": i, "n": r["n"], "diretos": r["diretos"], "filhos": ordenar(r)} for i, r in raizes.items()]
    return {"fontes": fontes, "sem_busca": sem_busca}


@router.get("/linha-tempo", **contrato(LinhaTempo))
def linha_tempo(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    granularidade: Literal["auto", "hora", "dia", "semana", "mes"] = "auto",
    serie: Literal["tipo", "fonte"] = "tipo",
    modo: Literal["exata", "semantica", "hibrida"] = "exata",
) -> dict:
    """Linha do tempo da página Análise: itens do resultado atual por hora, dia, semana ou mês no fuso do caso,
    separados por tipo de item ou por fonte. Sem o filtro de período (o gráfico mostra o recorte e deixa mudá-lo) e,
    como as contagens da esquerda, sem a busca por significado."""
    sem_busca = bool(f.q and f.q.strip() and modo != "exata")
    if sem_busca:
        f = replace(f, q=None)
    where, p = replace(f, de=None, ate=None).sql(cc.timezone)
    chave = "a.tipo" if serie == "tipo" else "a.fonte_id"
    rows = conn.execute(f"SELECT a.ts_epoch, {chave} {BASE_FROM} WHERE {where}", p).fetchall()
    datados = [(t, str(k) if k is not None else "outro") for t, k in rows if t is not None]
    saida = {"serie": serie, "intervalos": [], "total": len(datados), "sem_data": len(rows) - len(datados)}
    saida["sem_busca"] = sem_busca
    if not datados:
        return {**saida, "granularidade": "dia" if granularidade == "auto" else granularidade}
    zi = ZoneInfo(cc.timezone)
    tmin, tmax = min(t for t, _ in datados), max(t for t, _ in datados)
    gran = _granularidade_auto(tmin, tmax) if granularidade == "auto" else granularidade
    blocos = _intervalos(zi, tmin, tmax, gran)
    while len(blocos) > LIMITE_INTERVALOS and gran != "mes":
        gran = GRANULARIDADES[GRANULARIDADES.index(gran) + 1]
        blocos = _intervalos(zi, tmin, tmax, gran)
    bordas = [b[0].timestamp() for b in blocos]
    series: list[Counter] = [Counter() for _ in blocos]
    for t, k in datados:
        series[bisect_right(bordas, t) - 1][k] += 1
    saida["intervalos"] = [
        {
            "inicio": ini.strftime("%Y-%m-%dT%H:%M"),
            "t": int(ini.timestamp()),
            "de": de.isoformat(),
            "ate": ate.isoformat(),
            "n": sum(c.values()),
            "series": dict(c),
        }
        for (ini, de, ate), c in zip(blocos, series, strict=True)
    ]
    return {**saida, "granularidade": gran}


@router.get("/rotina", **contrato(Rotina))
def rotina(
    conn: Conn,
    cc: CfgCaso,
    _u: User,
    f: Filt,
    modo: Literal["exata", "semantica", "hibrida"] = "exata",
) -> dict:
    """Mapa de calor da página Análise: itens do resultado atual por dia da semana × hora, no total e por fonte. Sem
    os filtros de dia e hora (o mapa mostra o recorte e deixa mudá-lo) e, como a linha do tempo, sem a busca por
    significado."""
    sem_busca = bool(f.q and f.q.strip() and modo != "exata")
    if sem_busca:
        f = replace(f, q=None)
    where, p = replace(f, dia_semana=[], hora_de=None, hora_ate=None, rotina=None).sql(cc.timezone)
    rows = conn.execute(
        f"""SELECT CAST(strftime('%w', a.ts_local) AS INTEGER) AS d, CAST(strftime('%H', a.ts_local) AS INTEGER) AS h,
                   a.fonte_id, count(*)
            {BASE_FROM} WHERE {where} GROUP BY d, h, a.fonte_id""",
        p,
    ).fetchall()

    def vazia() -> list[list[int]]:
        return [[0] * 24 for _ in range(7)]

    grade, por_fonte, sem_data = vazia(), {}, 0
    for d, h, fonte, n in rows:
        if d is None or h is None:
            sem_data += n
            continue
        grade[d][h] += n
        if fonte is not None:
            por_fonte.setdefault(fonte, vazia())[d][h] += n
    return {
        "grade": grade,
        "fontes": [{"fonte": k, "grade": v} for k, v in sorted(por_fonte.items())],
        "total": sum(map(sum, grade)),
        "sem_data": sem_data,
        "sem_busca": sem_busca,
    }


_FACETAS_CABECALHO = {"conversas": _faceta_conversas, "remetentes": _faceta_remetentes, "mes": _faceta_mes}


def _faceta_fontes(conn, cc, f) -> list[dict]:
    """Uma conta por fonte, como se só ela estivesse marcada: sem filtro de fonte, a cópia de uma mensagem que outra
    fonte também tem fica escondida, e a contagem não bateria com o que aparece ao marcar a fonte."""
    ids = [r[0] for r in conn.execute(f"SELECT id FROM fontes WHERE id NOT IN {FONTES_FORA}")]
    saida = []
    for fid in dict.fromkeys([*ids, *f.fontes]):
        where, p = replace(f, fontes=[fid], pastas=[]).sql(cc.timezone)
        n = conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {where}", p).fetchone()[0]
        if n:
            saida.append({"valor": str(fid), "n": n})
    return sorted(saida, key=lambda x: -x["n"])


@router.get("/na-imagem", **contrato(NaImagem))
def na_imagem(conn: Conn, cc: CfgCaso, _u: User, f: Filt) -> dict:
    """Quantos itens do recorte têm cada categoria vista pela IA de visão (sem os itens que ela mesma nega) e
    quantos desses ainda não aparecem na Triagem. O próprio filtro "na_imagem" não entra na contagem."""
    where, p = replace(f, na_imagem=[], nao_na_imagem=[]).sql(cc.timezone)
    rows = conn.execute(
        f"""
        SELECT m.categoria, count(DISTINCT a.id),
               count(DISTINCT CASE WHEN l.audio_id IS NULL OR l.relevancia < 2 THEN a.id END)
        {BASE_FROM} JOIN midia_itens m ON m.audio_id = a.id WHERE {where} GROUP BY m.categoria""",
        p,
    ).fetchall()
    ordem = {c: i for i, c in enumerate(midia.CATEGORIAS)}
    return {
        "categorias": [
            {"categoria": r[0], "n": r[1], "fora_da_triagem": r[2]}
            for r in sorted(rows, key=lambda r: ordem.get(r[0], len(ordem)))
        ]
    }


@router.get("/filtros-prontos", **contrato(FiltrosProntos))
def filtros_prontos(conn: Conn, cc: CfgCaso, _u: User) -> dict:
    """Os filtros prontos da página Análise, com quantos itens do caso (fontes ativas) cada um mostra."""
    from kinsight.api.deps import get_filtros
    from kinsight.filtros_prontos import FILTROS, valor

    saida = []
    for fid, nome, dica, params, requer in FILTROS:
        if requer and not conn.execute(f"SELECT {requer}").fetchone()[0]:
            continue
        f = get_filtros(conn, **{k: valor(v) for k, v in params.items()})
        where, p = f.sql(cc.timezone)
        n = conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {where}", p).fetchone()[0]
        saida.append({"id": fid, "nome": nome, "dica": dica, "filtros": params, "n": n})
    return {"filtros": saida}


@router.get("/combinado", **contrato(ContagemCombinado))
def contar_combinado(conn: Conn, cc: CfgCaso, _u: User, f: Filt) -> dict:
    """Contagens do editor do filtro combinado: o resultado com a barra, só o combinado e cada bloco sozinho."""
    if not f.combinado:
        raise HTTPException(422, "Falta o filtro combinado.")

    def contar(filtro: Filtros) -> int:
        where, p = filtro.sql(cc.timezone)
        return conn.execute(f"SELECT count(*) {BASE_FROM} WHERE {where}", p).fetchone()[0]

    return {
        "total": contar(f),
        "sem_barra": contar(Filtros(combinado=f.combinado)),
        "blocos": [contar(filtros_de_parametros(b["f"])) for b in blocos_do_combinado(f.combinado)],
    }
