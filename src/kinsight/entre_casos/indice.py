"""Índice de chaves do caso para o cruzamento entre casos (tabela ``cruz_chaves``, v48).

Uma linha por (``tipo``, ``chave``, ``papel``): o telefone, CPF, grupo, arquivo… e **por que** está no caso (titular
de um aparelho, alguém com quem se conversou, um número só citado…). Guarda contagens e período, nunca o conteúdo:
quem comparar casos busca a prova ao vivo no caso de origem. Por isso o índice fica dentro do próprio caso e não
pede autorização; quem a exige (``ConfigCaso.autorizacao_entre_casos``) é o cruzamento.

``tipo``: os de ``identificadores.TIPOS``, mais ``grupo`` (JID do WhatsApp) e ``arquivo`` (SHA-256 em maiúsculas).
Telefone na chave do cruzamento entre fontes (``chave_telefone``: com e sem o 9, com e sem DDI); IMEI com 14
dígitos. Papéis: ``titular``, ``aparelho``, ``grupo``, ``conversa``, ``pessoa``, ``pessoa_sugerida``, ``pix``,
``conta_google``, ``arquivo``, ``citado``, ``membro``, ``agenda``.

Contagens só com fontes ativas e cada mensagem uma vez (``ativa``/``principal``). Titular e grupo existem mesmo que
todos os itens sejam cópias de outra fonte (o segundo aparelho de um diálogo), com contagem zero. Ficam de fora:
nome de pessoa, LID, foto de perfil, correspondentes de e-mail e grupos sem identificador global (fora do WhatsApp
o id é local do aparelho e coincidiria entre casos sem relação).

``sinal``: ``servico`` (só aparece em mensagem de serviço, é 0800/0300/0500/4004/3003 ou CNPJ de banco ou meio de
pagamento), ``circulacao`` (arquivo encaminhado ou em mais de 3 conversas) e ``grupo_grande`` (mais de 200 membros):
não identificam quem tem em comum. ``lista`` (CNPJ citado só em itens com 20 ou mais CNPJs: rede credenciada, relação
de fornecedores) pesa pouco, mas não é ocultado.

Mudou alguma regra: subir ``VERSAO`` (os índices passam a "desatualizado").
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Callable

from kinsight.cruzamento import _ocorrencia_de_arquivo
from kinsight.db import caso_uid, get_meta, now_iso, set_meta
from kinsight.identificadores import SERVICO
from kinsight.identificadores import VERSAO as VERSAO_IDENTIFICADORES
from kinsight.ingest.google.cruzar import imei14, imeis_ufdr, valores_contas
from kinsight.ingest.sobreposicao import chave_telefone, telefone_da_conta
from kinsight.pix import _eh_telefone
from kinsight.query import ativa, principal
from kinsight.stats.painel import nome_instituicao

VERSAO = "2"
OPERACAO = "indexar_cruzamento"
META = "cruz_indice"
# só leem o acervo para gerar uma saída: não envelhecem o índice (operação nova, por cautela, envelhece)
_SO_SAIDA = (
    "empacotar_caso",
    "exportar",
    "exportar_contas_brutas",
    "exportar_markdown",
    "exportar_resultados",
    "leitor",
    "portatil",
    "rascunhar_conclusao",
    "relatorio",
)
MAX_MEMBROS = 200  # acima disso o grupo em comum (ou o membro dele) pouco diz
MAX_CONVERSAS_ARQUIVO = 3
MIN_CNPJS_LISTA = 20  # tantos CNPJs distintos num item só são uma lista, não relação com cada empresa
_SHA_VAZIO = hashlib.sha256(b"").hexdigest().upper()
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

_COLUNAS_BRUTO = "tipo, chave, papel, conversa, n, de, ate, nserv, marca"
# contagem e período só dos itens principais, numa consulta que também vê as cópias (titular e grupo)
_DOS_PRINCIPAIS = (
    f"CASE WHEN sum({principal()}) > 0 THEN a.conversa_id END, sum({principal()}), "
    f"min(CASE WHEN {principal()} THEN a.ts_epoch END), max(CASE WHEN {principal()} THEN a.ts_epoch END), 0, 0"
)


def _email(valor: str | None) -> str | None:
    v = (valor or "").strip().casefold()
    return v if "@" in v else None


def _numero_de_servico(chave: str) -> bool:
    """0800, 0300, 0500, 4004 e 3003 (central de atendimento), na forma da chave: com ou sem 55 e DDD."""
    nacional = chave[2:] if chave.startswith("55") and len(chave) >= 12 else chave
    return (
        nacional.startswith(("0800", "0300", "0500"))
        # escrito com DDI e sem o zero (+55 800…): não há DDD 08, 80, 30 nem 50
        or (len(chave) >= 12 and chave.startswith(("5508", "5580", "5530", "5550")))
        or (len(nacional) == 8 and nacional.startswith(("4004", "3003")))
        or (len(nacional) == 10 and nacional[2:].startswith(("4004", "3003")))
    )


def _de_servico(tipo: str, chave: str) -> bool:
    """O que é de todo mundo pelo próprio valor: central de atendimento, banco ou meio de pagamento."""
    if tipo == "telefone":
        return _numero_de_servico(chave)
    return tipo == "cnpj" and nome_instituicao(chave) is not None


def _funcoes(conn: sqlite3.Connection) -> None:
    for nome, args, f in (
        ("cruz_tel", 1, chave_telefone),
        ("cruz_conta", 1, telefone_da_conta),
        ("cruz_email", 1, _email),
        ("cruz_citado", 2, lambda tipo, valor: imei14(valor) if tipo == "imei" else valor),
        ("cruz_servico", 2, _de_servico),
    ):
        conn.create_function(nome, args, f, deterministic=True)


def _membro_ativo() -> str:
    """O membro vale pela fonte que o trouxe; sem fonte, pela conversa ter item de fonte ativa."""
    return (
        f"((m.fonte_id IS NOT NULL AND {ativa('m.fonte_id')}) OR (m.fonte_id IS NULL AND EXISTS "
        f"(SELECT 1 FROM audios a WHERE a.conversa_id = m.conversa_id AND {ativa()})))"
    )


# ─── Coleta (uma função por origem, gravando em temp.cruz_bruto) ──────────────


def _inserir(conn: sqlite3.Connection, select: str) -> None:
    conn.execute(f"INSERT INTO temp.cruz_bruto({_COLUNAS_BRUTO}) {select}")


def _soltas(conn: sqlite3.Connection, papel: str, chaves: set[tuple[str, str | None]]) -> None:
    """Chaves sem itens próprios (cadastro, decisão do analista, consulta)."""
    conn.executemany(
        f"INSERT INTO temp.cruz_bruto({_COLUNAS_BRUTO}) VALUES (?,?,?,NULL,0,NULL,NULL,0,0)",
        sorted((t, c, papel) for t, c in chaves if c),
    )


def _titulares(conn: sqlite3.Connection) -> None:
    for tipo, chave, filtro in (
        # outros aplicativos usam número de usuário na conta, que não é telefone
        (
            "telefone",
            "cruz_tel(cruz_conta(k.numero))",
            "coalesce(k.app, 'whatsapp') IN ('whatsapp', 'telefone', 'sms')",
        ),
        ("email", "cruz_email(k.email)", "k.email IS NOT NULL"),
    ):
        _inserir(
            conn,
            f"SELECT '{tipo}', {chave}, 'titular', {_DOS_PRINCIPAIS} FROM audios a JOIN contas k ON k.id = a.conta_id "
            f"WHERE {ativa()} AND {filtro} GROUP BY a.conta_id, a.conversa_id",
        )


def _aparelhos(conn: sqlite3.Connection) -> None:
    _soltas(conn, "aparelho", {("imei", imei) for imei in imeis_ufdr(conn)})


def _grupos(conn: sqlite3.Connection) -> None:
    so_whatsapp = "c.tipo = 'grupo' AND c.jid LIKE '%@g.us'"
    _inserir(
        conn,
        f"SELECT 'grupo', c.jid, 'grupo', {_DOS_PRINCIPAIS} FROM audios a JOIN conversas c ON c.id = a.conversa_id "
        f"WHERE {so_whatsapp} AND {ativa()} GROUP BY a.conversa_id",
    )
    # grupo sem mensagem, mas com a lista de participantes
    _inserir(
        conn,
        "SELECT DISTINCT 'grupo', c.jid, 'grupo', c.id, 0, NULL, NULL, 0, 0 FROM conversa_membros m "
        f"JOIN conversas c ON c.id = m.conversa_id WHERE {so_whatsapp} AND {_membro_ativo()}",
    )


def _conversas(conn: sqlite3.Connection) -> None:
    _inserir(
        conn,
        "SELECT 'telefone', cruz_tel(c.numero), 'conversa', a.conversa_id, count(*), min(a.ts_epoch), "
        f"max(a.ts_epoch), sum({SERVICO}), 0 FROM audios a JOIN conversas c ON c.id = a.conversa_id "
        f"WHERE c.tipo = 'individual' AND c.numero IS NOT NULL AND {ativa()} AND {principal()} GROUP BY a.conversa_id",
    )


def _pessoas(conn: sqlite3.Connection) -> None:
    por_papel: dict[str, set] = {"pessoa": set(), "pessoa_sugerida": set()}
    for r in conn.execute(
        "SELECT i.tipo, i.valor_norm, i.estado, e.estado AS entidade FROM entidade_ids i "
        "JOIN entidades e ON e.id = i.entidade_id WHERE e.estado IN ('ativa', 'sugerida') "
        "AND i.estado IN ('confirmado', 'sugerido') AND i.tipo IN ('telefone', 'documento', 'email', 'placa')"
    ):
        if r["estado"] == "confirmado" and r["entidade"] != "ativa":
            continue
        tipo, chave = r["tipo"], r["valor_norm"]
        if tipo == "telefone":
            chave = chave_telefone(chave)
        elif tipo == "documento":
            tipo = {11: "cpf", 14: "cnpj"}.get(len(chave)) if chave.isdigit() else None
        elif tipo == "placa":
            chave = chave.upper()
        if tipo:
            por_papel["pessoa" if r["estado"] == "confirmado" else "pessoa_sugerida"].add((tipo, chave))
    for papel, chaves in por_papel.items():
        _soltas(conn, papel, chaves)


def chaves_do_pix(r: sqlite3.Row) -> set[tuple[str, str]]:
    """As chaves de uma linha de ``pix_chaves`` (a mesma leitura serve ao índice e à prova ao vivo)."""
    chaves: set[tuple[str, str | None]] = set()

    def documento(texto: str | None) -> None:
        # CPF mascarado na consulta (***.123.456-**) não tem os dígitos todos e fica de fora
        d = re.sub(r"[./\s-]", "", texto or "")
        if d.isdigit() and len(d) in (11, 14):
            chaves.add(("cpf" if len(d) == 11 else "cnpj", d))

    c = (r["chave"] or "").strip().lower()
    if "@" in c:
        chaves.add(("email", _email(c)))
    elif _UUID.fullmatch(c):
        chaves.add(("chave_aleatoria", c))
    elif _eh_telefone({"chave": c, "tipo_chave": r["tipo_chave"]}):
        chaves.add(("telefone", chave_telefone(c)))
    else:
        documento(c)
    if r["numero"]:
        chaves.add(("telefone", chave_telefone(r["numero"])))
    documento(r["cpf_cnpj"])
    return {(t, c) for t, c in chaves if c}


def _chaves_pix(conn: sqlite3.Connection) -> None:
    linhas = conn.execute("SELECT chave, tipo_chave, numero, cpf_cnpj FROM pix_chaves")
    _soltas(conn, "pix", {par for r in linhas for par in chaves_do_pix(r)})


def _contas_google(conn: sqlite3.Connection) -> None:
    _soltas(conn, "conta_google", {(v.tipo, v.chave) for v in valores_contas(conn)})


def _arquivos(conn: sqlite3.Connection) -> None:
    """O arquivo do item e os anexos dele, com a regra do cruzamento entre fontes. Imagem de e-mail (assinatura,
    logotipo, rastreador) fica de fora."""
    campos = "a.id AS item, a.conversa_id AS conversa, a.ts_epoch AS ts, coalesce(a.encaminhada, 0) AS encaminhada"
    regra = _ocorrencia_de_arquivo(False)
    email = "coalesce(a.app, '') = 'email'"
    _inserir(
        conn,
        "SELECT 'arquivo', sha, 'arquivo', conversa, count(*), min(ts), max(ts), 0, max(encaminhada) FROM ("
        f"SELECT upper(a.sha256) AS sha, {campos} FROM audios a "
        f"WHERE a.sha256 IS NOT NULL AND {regra} AND NOT ({email} AND a.tipo = 'imagem') "
        # UNION: o mesmo arquivo no item e no anexo dele é uma ocorrência
        f"UNION SELECT upper(x.sha256), {campos} FROM anexos x JOIN audios a ON a.id = x.audio_id "
        f"WHERE x.sha256 IS NOT NULL AND {regra} AND x.tipo != 'figurinha' AND coalesce(x.tamanho, 1) > 0 "
        f"AND NOT ({email} AND x.tipo = 'imagem')) WHERE sha NOT IN ('', '{_SHA_VAZIO}') GROUP BY sha, conversa",
    )


def _citados(conn: sqlite3.Connection) -> None:
    """Em ``marca``, quantos dos itens da chave são lista de CNPJs (o descartado também conta para o tamanho)."""
    listas = (
        "SELECT audio_id FROM identificadores WHERE tipo = 'cnpj' GROUP BY audio_id "
        f"HAVING count(DISTINCT valor_norm) >= {MIN_CNPJS_LISTA}"
    )
    _inserir(
        conn,
        "SELECT i.tipo, cruz_citado(i.tipo, i.valor_norm), 'citado', a.conversa_id, count(DISTINCT i.audio_id), "
        f"min(a.ts_epoch), max(a.ts_epoch), count(DISTINCT CASE WHEN {SERVICO} THEN i.audio_id END), "
        "count(DISTINCT l.audio_id) "
        "FROM identificadores i JOIN audios a ON a.id = i.audio_id LEFT JOIN conversas c ON c.id = a.conversa_id "
        f"LEFT JOIN ({listas}) l ON l.audio_id = i.audio_id AND i.tipo = 'cnpj' "
        f"WHERE {ativa()} AND {principal()} AND (i.tipo, i.valor_norm) NOT IN "
        "(SELECT tipo, valor_norm FROM identificadores_decisoes WHERE decisao = 'descartado') GROUP BY 1, 2, 4",
    )


def _membros(conn: sqlite3.Connection) -> None:
    _inserir(
        conn,
        "SELECT 'telefone', cruz_tel(m.telefone), 'membro', m.conversa_id, 0, NULL, NULL, 0, 0 "
        f"FROM conversa_membros m WHERE m.telefone IS NOT NULL AND {_membro_ativo()}",
    )


def _agenda(conn: sqlite3.Connection) -> None:
    _inserir(
        conn,
        "SELECT i.tipo, CASE i.tipo WHEN 'telefone' THEN cruz_tel(i.valor_norm) ELSE cruz_email(i.valor_norm) END, "
        "'agenda', NULL, 0, NULL, NULL, 0, 0 FROM contato_ids i JOIN contatos c ON c.id = i.contato_id "
        f"WHERE i.tipo IN ('telefone', 'email') AND {ativa('c.fonte_id')}",
    )


_PASSOS = (
    _titulares,
    _aparelhos,
    _grupos,
    _conversas,
    _pessoas,
    _chaves_pix,
    _contas_google,
    _arquivos,
    _citados,
    _membros,
    _agenda,
)


def _agrupar(conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO temp.cruz_novo SELECT tipo, chave, papel, coalesce(sum(n), 0), count(DISTINCT conversa), "
        "min(de), max(ate), CASE "
        f"WHEN papel = 'arquivo' AND (max(marca) = 1 OR count(DISTINCT conversa) > {MAX_CONVERSAS_ARQUIVO}) "
        "THEN 'circulacao' "
        "WHEN sum(n) > 0 AND sum(nserv) = sum(n) THEN 'servico' "
        "WHEN cruz_servico(tipo, chave) THEN 'servico' "
        "WHEN tipo = 'cnpj' AND papel = 'citado' AND sum(n) > 0 AND sum(marca) = sum(n) THEN 'lista' END "
        "FROM temp.cruz_bruto WHERE chave IS NOT NULL AND chave != '' GROUP BY tipo, chave, papel"
    )
    conn.execute(
        "UPDATE temp.cruz_novo SET sinal = 'grupo_grande' WHERE papel = 'grupo' AND chave IN ("
        "SELECT c.jid FROM conversa_membros m JOIN conversas c ON c.id = m.conversa_id "
        f"WHERE c.tipo = 'grupo' AND m.como_saiu IS NULL AND {_membro_ativo()} "
        f"GROUP BY c.jid HAVING count(DISTINCT m.identificador) > {MAX_MEMBROS})"
    )


def _totais(conn: sqlite3.Connection) -> dict:
    return {
        "chaves": conn.execute("SELECT count(*) FROM (SELECT DISTINCT tipo, chave FROM temp.cruz_novo)").fetchone()[0],
        "linhas": conn.execute("SELECT count(*) FROM temp.cruz_novo").fetchone()[0],
        "por_papel": dict(
            conn.execute("SELECT papel, count(*) FROM temp.cruz_novo GROUP BY papel ORDER BY papel").fetchall()
        ),
    }


def montar(conn: sqlite3.Connection, progresso: Callable[[int, int], None] | None = None) -> dict:
    """Refaz o índice e devolve os totais. A coleta lê um retrato só do banco, em tabelas temporárias, sem a trava
    de escrita; a troca é uma transação curta. O que mudar no meio deixa o índice "desatualizado"."""
    _funcoes(conn)
    uid = caso_uid(conn)
    conn.commit()
    passos = len(_PASSOS) + 1
    try:
        conn.execute("BEGIN")
        marca = assinatura(conn)
        conn.execute("DROP TABLE IF EXISTS temp.cruz_bruto")
        conn.execute("DROP TABLE IF EXISTS temp.cruz_novo")
        conn.execute(f"CREATE TEMP TABLE cruz_bruto({_COLUNAS_BRUTO})")
        conn.execute("CREATE TEMP TABLE cruz_novo(tipo, chave, papel, itens, conversas, primeira, ultima, sinal)")
        for i, passo in enumerate(_PASSOS):
            if progresso:
                progresso(i, passos)
            passo(conn)
        if progresso:
            progresso(len(_PASSOS), passos)
        _agrupar(conn)
        totais = _totais(conn)
        conn.commit()

        conn.execute("BEGIN IMMEDIATE")
        conn.execute("DELETE FROM cruz_chaves")
        conn.execute("INSERT INTO cruz_chaves SELECT * FROM temp.cruz_novo ORDER BY tipo, chave, papel")
        estado = {"uid": uid, "versao": VERSAO, "assinatura": marca, "atualizado_em": now_iso(), "totais": totais}
        set_meta(conn, META, json.dumps(estado, ensure_ascii=False))
        conn.commit()
        if progresso:
            progresso(passos, passos)
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.execute("DROP TABLE IF EXISTS temp.cruz_bruto")
        conn.execute("DROP TABLE IF EXISTS temp.cruz_novo")
        conn.commit()
    return totais


# ─── Situação ─────────────────────────────────────────────────────────────────


def assinatura(conn: sqlite3.Connection) -> str:
    """Resumo barato (contagens e últimas mudanças) do que alimenta o índice: mudou, o índice envelheceu."""

    def linhas(sql: str, *params) -> list[list]:
        return [list(r) for r in conn.execute(sql, params)]

    partes = [
        VERSAO,
        VERSAO_IDENTIFICADORES,
        linhas("SELECT id, fora_em, itens, atualizado_em FROM fontes ORDER BY id"),
        linhas("SELECT count(*) FROM audios"),
        linhas("SELECT count(*) FROM audios WHERE duplicata_de IS NOT NULL"),
        linhas("SELECT count(*) FROM contatos"),
        linhas("SELECT count(*) FROM conversa_membros"),
        linhas("SELECT count(*), max(id) FROM pix_chaves"),
        linhas("SELECT count(*) FROM identificadores_lidos"),
        linhas(
            "SELECT decisao, count(*), max(decidido_em) FROM identificadores_decisoes GROUP BY decisao ORDER BY decisao"
        ),
        linhas("SELECT estado, count(*), max(atualizado_em) FROM entidades GROUP BY estado ORDER BY estado"),
        linhas("SELECT estado, count(*), max(decidido_em), max(id) FROM entidade_ids GROUP BY estado ORDER BY estado"),
        # qualquer outra operação que terminou pode ter mexido no acervo (anexos, contas, aparelhos)
        linhas(
            f"SELECT max(id) FROM execucoes WHERE tipo NOT IN ({', '.join('?' * (len(_SO_SAIDA) + 1))})",
            OPERACAO,
            *_SO_SAIDA,
        ),
    ]
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False).encode()).hexdigest()


def situacao(conn: sqlite3.Connection) -> dict:
    """``situacao``: sem_indice | atualizado | desatualizado, com a data e os totais do último índice."""
    estado = json.loads(get_meta(conn, META) or "null")
    if not estado:
        return {"situacao": "sem_indice", "atualizado_em": None, "totais": None}
    em_dia = estado.get("versao") == VERSAO and estado.get("assinatura") == assinatura(conn)
    return {
        "situacao": "atualizado" if em_dia else "desatualizado",
        "atualizado_em": estado.get("atualizado_em"),
        "totais": estado.get("totais"),
    }
