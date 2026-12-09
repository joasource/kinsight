"""Consultas de chaves PIX importadas de CSV (sistema de busca do PIX): um complemento de informação.

O CSV pode ser importado quantas vezes for preciso, com consultas novas ou refeitas. Cada importação guarda
a foto de cada chave (``pix_chaves``); a mais recente de cada chave é a que vale na tela. O histórico da
chave (coluna "Eventos da Chave", em HTML) vira uma lista cronológica de eventos, da qual saem os
períodos de titularidade: quem era o titular da chave durante o período dos áudios de cada número.

Os titulares atuais viram **sugestões** de identidade (origem "pix") para o analista confirmar na tela
Pessoas; cada titular é proposto uma única vez por chave, então uma rejeição não volta a aparecer.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
from datetime import datetime

from kinsight.db import audit, now_iso
from kinsight.entidades import adicionar_id, criar, normalizar_telefone
from kinsight.ingest.paths import format_phone

COLUNAS = {  # coluna do CSV → campo de pix_chaves
    "Chave": "chave",
    "CPF/CNPJ": "cpf_cnpj",
    "Nome": "nome",
    "Nome Fantasia": "nome_fantasia",
    "Status": "status",
    "CNPJ Instituição Financeira": "instituicao",
    "Agência": "agencia",
    "Número da Conta": "conta",
    "Tipo de Conta": "tipo_conta",
    "Data de Abertura da Conta": "abertura_conta",
    "Data da Criação": "criacao_chave",
    "Proprietário da chave desde": "dono_desde",
    "Última Modificação": "ultima_modificacao",
    "Data Abertura Reivindicação": "reivindicacao",
}
DATAS = ("abertura_conta", "criacao_chave", "dono_desde", "ultima_modificacao", "reivindicacao")
# Campos que, se mudarem entre duas consultas, fazem a chave contar como "atualizada".
COMPARAR = (
    "cpf_cnpj",
    "nome",
    "nome_fantasia",
    "status",
    "instituicao",
    "agencia",
    "conta",
    "tipo_conta",
    "dono_desde",
    "ultima_modificacao",
    "eventos",
)
CAMPOS = ("importacao_id", "tipo_chave", "numero", *COLUNAS.values(), "eventos", "bruto")
LIMITE_BYTES = 50 * 1024 * 1024


class PixErro(ValueError):
    pass


# ─── Leitura do CSV ──────────────────────────────────────────────────────────


def _data(valor: str | None) -> str | None:
    """ "17/12/2025 13:30:01" → "2025-12-17 13:30:01" (o formato de ``audios.ts_local``)."""
    v = (valor or "").strip()
    if not v or v.lower() == "null":
        return None
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(v, fmt).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    return v


def _vazio(v: str | None) -> str | None:
    v = (v or "").strip()
    return None if not v or v.lower() == "null" else v


def ler_eventos(html: str) -> list[dict]:
    """Eventos da chave, em ordem cronológica.

    O sistema lista os eventos (em geral) do mais novo para o mais antigo, mas não de forma estrita; por
    isso a ordem vem da data e, no empate (ex.: EXCLUIDO e CRIADO no mesmo segundo, numa portabilidade),
    da posição inversa na lista.
    """
    eventos = []
    for pos, bloco in enumerate(re.split(r"<b>\s*\d+\)\s*</b>", html or "")[1:]):
        m = re.search(r"Tipo Evento:\s*([A-Z_]+)", bloco)
        campos: dict[str, str] = {}
        for k, v in re.findall(r"<li>\s*([^:<]+?)\s*:\s*([^<]*?)\s*</li>", bloco):
            campos.setdefault(k, v)
        eventos.append(
            {
                "pos": pos,
                "tipo": m.group(1) if m else "DESCONHECIDO",
                "data": _data(campos.get("Data do Evento") or campos.get("Data do evento")),
                "motivo": _vazio(campos.get("Motivo Evento") or campos.get("Motivo do evento")),
                "cpf_cnpj": _vazio(campos.get("CPF/CNPJ")),
                "instituicao": _vazio(campos.get("CNPJ Instituição Financeira")),
                "agencia": _vazio(campos.get("Agencia") or campos.get("Agência")),
                "conta": _vazio(campos.get("Número da conta")),
                "tipo_conta": _vazio(campos.get("Tipo da conta")),
                "nome_fantasia": _vazio(campos.get("Nome Fantasia")),
            }
        )
    eventos.sort(key=lambda e: (e["data"] or "", -e["pos"]))
    for e in eventos:
        del e["pos"]
    return eventos


def ler_csv(dados: bytes) -> list[dict]:
    if not dados.strip():
        raise PixErro("O arquivo está vazio.")
    try:
        texto = dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = dados.decode("latin-1")
    amostra = texto[:4096]
    delim = ";" if amostra.count(";") > amostra.count(",") else ","
    leitor = csv.DictReader(io.StringIO(texto, newline=""), delimiter=delim)
    faltam = {"Chave", "CPF/CNPJ", "Nome"} - set(leitor.fieldnames or [])
    if faltam:
        raise PixErro(f"Não parece um CSV de consulta PIX: faltam as colunas {', '.join(sorted(faltam))}.")
    linhas = []
    for bruto in leitor:
        chave = (bruto.get("Chave") or "").strip()
        if not chave:
            continue
        d = {campo: _vazio(bruto.get(col)) for col, campo in COLUNAS.items()}
        d["chave"] = chave
        for k in DATAS:
            d[k] = _data(d[k])
        d["tipo_chave"] = _vazio(bruto.get("Tipo da chave")) or _vazio(bruto.get("tipoChaveComputed"))
        d["eventos"] = ler_eventos(bruto.get("Eventos da Chave") or "")
        d["bruto"] = {k: v for k, v in bruto.items() if k}
        linhas.append(d)
    if not linhas:
        raise PixErro("Nenhuma chave encontrada no arquivo.")
    return linhas


# ─── Importação ──────────────────────────────────────────────────────────────


def _numeros_do_caso(conn: sqlite3.Connection) -> set[str]:
    return {
        r[0]
        for r in conn.execute("SELECT numero FROM conversas WHERE numero IS NOT NULL UNION SELECT numero FROM contas")
    }


def numero_no_caso(chave: str, numeros: set[str]) -> str | None:
    """Número do caso que corresponde à chave de telefone (também sem o 9 inicial dos celulares)."""
    d = normalizar_telefone(chave)
    if d in numeros:
        return d
    if len(d) == 13 and d.startswith("55") and d[4] == "9" and d[:4] + d[5:] in numeros:
        return d[:4] + d[5:]
    return None


def _eh_telefone(d: dict) -> bool:
    return (d["tipo_chave"] or "").upper() in ("TELEFONE", "PHONE", "CELULAR") or bool(
        re.fullmatch(r"\+\d{10,15}", d["chave"])
    )


def _ultima(conn: sqlite3.Connection, chave: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM pix_chaves WHERE chave = ? ORDER BY importacao_id DESC LIMIT 1", (chave,)
    ).fetchone()


def importar(
    conn: sqlite3.Connection, dados: bytes, arquivo: str, *, usuario: str | None, ip: str | None = None
) -> dict:
    """Importa um CSV de consulta PIX. Um arquivo idêntico a outro já importado não é importado de novo."""
    if len(dados) > LIMITE_BYTES:
        raise PixErro("Arquivo grande demais (máximo 50 MB).")
    sha = hashlib.sha256(dados).hexdigest()
    anterior = conn.execute("SELECT * FROM pix_importacoes WHERE sha256 = ? ORDER BY id LIMIT 1", (sha,)).fetchone()
    if anterior is not None:
        return {"repetido": True, "importacao": dict(anterior)}
    linhas = ler_csv(dados)
    numeros = _numeros_do_caso(conn)
    agora = now_iso()
    imp = conn.execute(
        "INSERT INTO pix_importacoes(arquivo, sha256, tamanho, registros, importado_em, importado_por) "
        "VALUES (?,?,?,?,?,?)",
        (arquivo, sha, len(dados), len(linhas), agora, usuario),
    ).lastrowid
    cont = {"novas": 0, "atualizadas": 0, "sem_mudanca": 0, "fora_do_caso": 0}
    vistas: set[str] = set()
    for d in linhas:
        if d["chave"] in vistas:  # a mesma chave duas vezes no arquivo: vale a primeira
            continue
        vistas.add(d["chave"])
        d["numero"] = numero_no_caso(d["chave"], numeros) if _eh_telefone(d) else None
        if d["numero"] is None:
            cont["fora_do_caso"] += 1
        novo = {
            **d,
            "importacao_id": imp,
            "eventos": json.dumps(d["eventos"], ensure_ascii=False),
            "bruto": json.dumps(d["bruto"], ensure_ascii=False),
        }
        ult = _ultima(conn, d["chave"])
        if ult is None:
            cont["novas"] += 1
        elif any(ult[k] != novo[k] for k in COMPARAR):
            cont["atualizadas"] += 1
        else:
            cont["sem_mudanca"] += 1
        conn.execute(
            f"INSERT INTO pix_chaves({', '.join(CAMPOS)}) VALUES ({', '.join('?' * len(CAMPOS))})",
            [novo[c] for c in CAMPOS],
        )
    sugestoes = sugerir_identidades(conn, usuario=usuario)
    conn.execute(
        "UPDATE pix_importacoes SET novas=?, atualizadas=?, sem_mudanca=?, fora_do_caso=?, sugestoes=? WHERE id=?",
        (*cont.values(), sugestoes, imp),
    )
    audit(
        conn,
        usuario,
        "pix_importar",
        f"importação PIX #{imp}",
        json.dumps(
            {"arquivo": arquivo, "sha256": sha, "registros": len(linhas), **cont, "sugestoes": sugestoes},
            ensure_ascii=False,
        ),
        ip,
    )
    conn.commit()
    return {
        "repetido": False,
        "importacao": dict(conn.execute("SELECT * FROM pix_importacoes WHERE id = ?", (imp,)).fetchone()),
    }


def importacoes(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM pix_importacoes ORDER BY id DESC")]


# ─── Titularidade ────────────────────────────────────────────────────────────


def _abre(tipo: str) -> bool:
    return tipo.startswith("CRIADO") or tipo in ("REATIVADO", "REIVINDICADO", "PORTADO", "REIVINDICACAO_CONCLUIDA")


def _fecha(tipo: str) -> bool:
    return "EXCLU" in tipo or "DESATIV" in tipo


def titularidades(eventos: list[dict]) -> list[dict]:
    """Períodos em que a chave esteve registrada para cada CPF/CNPJ (``fim`` None = até a consulta)."""
    periodos: list[dict] = []
    aberto: dict | None = None
    for e in eventos:
        tipo = e["tipo"]
        if aberto is not None and (_fecha(tipo) or (_abre(tipo) and e["cpf_cnpj"] != aberto["cpf_cnpj"])):
            aberto["fim"] = e["data"]
            aberto = None
        if _abre(tipo) and aberto is None:
            aberto = {
                "cpf_cnpj": e["cpf_cnpj"],
                "inicio": e["data"],
                "fim": None,
                "instituicao": e["instituicao"],
                "conta": e["conta"],
                "tipo_conta": e["tipo_conta"],
            }
            periodos.append(aberto)
    return periodos


def _sobrepoe(p: dict, inicio: str | None, fim: str | None) -> bool:
    if not inicio or not fim:
        return False
    return (p["inicio"] or "") <= fim and (p["fim"] is None or p["fim"] >= inicio)


def alertas(atual: dict, periodos: list[dict], inicio: str | None, fim: str | None) -> list[str]:
    out = []
    if not atual.get("cpf_cnpj"):
        out.append("sem_titular")
    if inicio and fim:
        no_periodo = [p for p in periodos if _sobrepoe(p, inicio, fim)]
        if not no_periodo:
            out.append("sem_chave_no_periodo")
        elif any(p["cpf_cnpj"] != atual.get("cpf_cnpj") for p in no_periodo):
            out.append("outro_titular_no_periodo")
    return out


def _nomes_conhecidos(conn: sqlite3.Connection) -> dict[str, str]:
    """CPF/CNPJ → nome, pelo que as consultas importadas mostram como titular atual de alguma chave."""
    return {
        r[0]: r[1]
        for r in conn.execute(
            "SELECT cpf_cnpj, nome FROM pix_chaves WHERE cpf_cnpj IS NOT NULL AND nome IS NOT NULL ORDER BY id"
        )
    }


def _atuais(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("""
        SELECT p.*, i.importado_em AS consultado_em, i.arquivo FROM pix_chaves p
        JOIN pix_importacoes i ON i.id = p.importacao_id
        WHERE p.id = (SELECT id FROM pix_chaves q WHERE q.chave = p.chave ORDER BY q.importacao_id DESC LIMIT 1)
    """).fetchall()


def anexar_participantes(conn: sqlite3.Connection, participantes: list[dict]) -> None:
    """Acrescenta ``pix`` (titular atual e alertas) a cada participante com chave PIX consultada."""
    por_numero: dict[str, list[sqlite3.Row]] = {}
    for r in _atuais(conn):
        if r["numero"]:
            por_numero.setdefault(r["numero"], []).append(r)
    escolhas = {r["numero"]: _escolha_publica(r) for r in conn.execute("SELECT * FROM pix_titular_escolhido")}
    for d in participantes:
        rows = por_numero.get(d["numero"])
        if not rows:
            continue
        r = max(rows, key=lambda x: x["importacao_id"])
        per = titularidades(json.loads(r["eventos"]))
        d["pix"] = {
            "chave": r["chave"],
            "nome": r["nome"],
            "nome_fantasia": r["nome_fantasia"],
            "cpf_cnpj": r["cpf_cnpj"],
            "status": r["status"],
            "instituicao": r["instituicao"],
            "tipo_conta": r["tipo_conta"],
            "consultado_em": r["consultado_em"],
            "titulares": len({p["cpf_cnpj"] for p in per}),
            "alertas": alertas(dict(r), per, d.get("inicio"), d.get("fim")),
            "escolhido": escolhas.get(d["numero"]),
        }


def detalhe(conn: sqlite3.Connection, numero: str, inicio: str | None = None, fim: str | None = None) -> dict:
    """Tudo o que as consultas dizem sobre as chaves ligadas a um número do caso."""
    nomes = _nomes_conhecidos(conn)
    chaves = []
    for (chave,) in conn.execute("SELECT DISTINCT chave FROM pix_chaves WHERE numero = ? ORDER BY chave", (numero,)):
        fotos = conn.execute(
            """
            SELECT p.*, i.importado_em AS consultado_em, i.arquivo FROM pix_chaves p
            JOIN pix_importacoes i ON i.id = p.importacao_id WHERE p.chave = ? ORDER BY p.importacao_id DESC""",
            (chave,),
        ).fetchall()
        atual = dict(fotos[0])
        eventos = json.loads(atual.pop("eventos"))
        atual.pop("bruto")
        per = titularidades(eventos)
        for p in per:
            p["nome"] = nomes.get(p["cpf_cnpj"])
            p["no_periodo"] = _sobrepoe(p, inicio, fim)
        for e in eventos:
            e["no_periodo"] = bool(inicio and fim and e["data"] and inicio <= e["data"] <= fim)
        chaves.append(
            {
                **atual,
                "eventos": eventos,
                "titularidades": per,
                "alertas": alertas(atual, per, inicio, fim),
                "consultas": [
                    {
                        "importacao_id": f["importacao_id"],
                        "consultado_em": f["consultado_em"],
                        "arquivo": f["arquivo"],
                        "nome": f["nome"],
                        "cpf_cnpj": f["cpf_cnpj"],
                        "status": f["status"],
                    }
                    for f in fotos
                ],
            }
        )
    esc = conn.execute("SELECT * FROM pix_titular_escolhido WHERE numero = ?", (numero,)).fetchone()
    return {
        "numero": numero,
        "telefone": format_phone(numero),
        "inicio": inicio,
        "fim": fim,
        "chaves": chaves,
        "escolhido": _escolha_publica(esc) if esc else None,
    }


# ─── Sugestões de identidade ─────────────────────────────────────────────────


def _entidade_por_id(conn: sqlite3.Connection, tipo: str, valor_norm: str) -> int | None:
    r = conn.execute(
        "SELECT e.id FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id WHERE i.tipo = ? "
        "AND i.valor_norm = ? AND i.estado != 'rejeitado' AND e.estado IN ('ativa', 'sugerida') "
        "ORDER BY e.estado = 'ativa' DESC, e.id LIMIT 1",
        (tipo, valor_norm),
    ).fetchone()
    return r[0] if r else None


def _outro_documento(conn: sqlite3.Connection, entidade_id: int, doc: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM entidade_ids WHERE entidade_id = ? AND tipo = 'documento' AND "
            "estado = 'confirmado' AND valor_norm != ?",
            (entidade_id, doc),
        ).fetchone()
        is not None
    )


def formatar_documento(doc: str | None) -> str:
    d = re.sub(r"\D", "", doc or "")
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return doc or ""


def sugerir_identidades(conn: sqlite3.Connection, *, usuario: str | None) -> int:
    """Propõe o titular atual de cada chave de telefone do caso como identidade do número (uma vez só)."""
    n = 0
    for r in _atuais(conn):
        doc = re.sub(r"\D", "", r["cpf_cnpj"] or "")
        if not r["numero"] or not doc or not r["nome"]:
            continue
        if conn.execute("SELECT 1 FROM pix_titular_escolhido WHERE numero = ?", (r["numero"],)).fetchone():
            continue  # o analista já escolheu o titular deste número
        if conn.execute("SELECT 1 FROM pix_sugestoes WHERE chave = ? AND cpf_cnpj = ?", (r["chave"], doc)).fetchone():
            continue
        periodo = conn.execute(
            "SELECT min(a.ts_local), max(a.ts_local) FROM audios a JOIN conversas c ON c.id = a.conversa_id "
            "WHERE c.numero = ?",
            (r["numero"],),
        ).fetchone()
        avisos = alertas(dict(r), titularidades(json.loads(r["eventos"])), periodo[0], periodo[1])
        just = (
            f"Titular atual da chave PIX {r['chave']} ({formatar_documento(doc)}), segundo a consulta "
            f"importada em {r['consultado_em'][:10]} ({r['arquivo']})."
        )
        if "outro_titular_no_periodo" in avisos:
            just += " Atenção: no período dos áudios a chave esteve registrada para outro CPF/CNPJ."
        elif "sem_chave_no_periodo" in avisos:
            just += " Atenção: a chave não estava registrada no período dos áudios."
        eid = _entidade_por_id(conn, "documento", doc)
        if eid is None:
            eid = _entidade_por_id(conn, "telefone", r["numero"])
            if eid is not None and _outro_documento(conn, eid, doc):
                eid = None
        if eid is None:
            eid = criar(
                conn,
                "empresa" if len(doc) == 14 else "pessoa",
                r["nome"],
                usuario=usuario,
                origem="pix",
                estado="sugerida",
                justificativa=just,
                descricao=r["nome_fantasia"],
                ids=[("telefone", r["numero"]), ("documento", doc)],
            )
        else:
            for tipo, valor in (("nome", r["nome"]), ("documento", doc), ("telefone", r["numero"])):
                adicionar_id(conn, eid, tipo, valor, origem="pix", estado="sugerido", usuario=usuario)
        conn.execute(
            "INSERT INTO pix_sugestoes(chave, cpf_cnpj, entidade_id, criado_em) VALUES (?,?,?,?)",
            (r["chave"], doc, eid, now_iso()),
        )
        n += 1
    return n


# ─── Titular escolhido pelo analista ─────────────────────────────────────────


def _escolha_publica(r: sqlite3.Row) -> dict:
    return {k: r[k] for k in ("cpf_cnpj", "nome", "observacao", "entidade_id", "escolhido_por", "escolhido_em")}


def titulares_do_numero(conn: sqlite3.Connection, numero: str) -> dict[str, str | None]:
    """CPF/CNPJ → nome (se conhecido) de todos os titulares que as consultas mostram para o número."""
    nomes = _nomes_conhecidos(conn)
    docs: dict[str, str | None] = {}
    for r in conn.execute("SELECT cpf_cnpj, eventos FROM pix_chaves WHERE numero = ?", (numero,)):
        for d in [r["cpf_cnpj"], *(e["cpf_cnpj"] for e in json.loads(r["eventos"]))]:
            d = re.sub(r"\D", "", d or "")
            if d:
                docs[d] = nomes.get(d)
    return docs


def _estado_id(conn: sqlite3.Connection, entidade_id: int, tipo: str, valor_norm: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, estado FROM entidade_ids WHERE entidade_id = ? AND tipo = ? AND valor_norm = ?",
        (entidade_id, tipo, valor_norm),
    ).fetchone()


def _confirmar_id(conn: sqlite3.Connection, eid: int, tipo: str, valor: str, usuario: str | None, alt: dict) -> None:
    """Deixa o identificador confirmado, guardando o estado anterior em ``alt`` (para desfazer)."""
    from kinsight.entidades import norm_id

    antes = _estado_id(conn, eid, tipo, norm_id(tipo, valor))
    if antes is None:
        novo = adicionar_id(
            conn, eid, tipo, valor, origem="analista", estado="confirmado", usuario=usuario, auditar=False
        )
        if novo:
            alt["ids_criados"].append(novo)
    elif antes["estado"] != "confirmado":
        conn.execute(
            "UPDATE entidade_ids SET estado='confirmado', decidido_por=?, decidido_em=? WHERE id=?",
            (usuario, now_iso(), antes["id"]),
        )
        alt["ids_estado"].append([antes["id"], antes["estado"]])


def escolher_titular(
    conn: sqlite3.Connection,
    numero: str,
    cpf_cnpj: str,
    *,
    nome: str | None = None,
    observacao: str | None = None,
    usuario: str | None,
    ip: str | None = None,
) -> dict:
    """Define o titular do número entre os titulares da chave PIX e confirma a identificação em Pessoas.

    A pessoa com esse CPF/CNPJ (criada se não existir) recebe o telefone e o documento como confirmados; o
    vínculo desse telefone com outras pessoas vindo do PIX é rejeitado. Tudo é desfeito por
    :func:`desfazer_titular`.
    """
    doc = re.sub(r"\D", "", cpf_cnpj or "")
    titulares = titulares_do_numero(conn, numero)
    if doc not in titulares:
        raise PixErro("Este CPF/CNPJ não aparece nas consultas PIX deste número.")
    nome = " ".join((nome or "").split()) or titulares[doc]
    observacao = (observacao or "").strip() or None
    if conn.execute("SELECT 1 FROM pix_titular_escolhido WHERE numero = ?", (numero,)).fetchone():
        desfazer_titular(conn, numero, usuario=usuario, ip=ip, auditar=False)
    alt: dict = {"entidade_criada": None, "entidade_estado": None, "ids_criados": [], "ids_estado": []}
    eid = _entidade_por_id(conn, "documento", doc)
    if eid is None:
        eid = criar(
            conn,
            "empresa" if len(doc) == 14 else "pessoa",
            nome or f"Titular {formatar_documento(doc)}",
            usuario=usuario,
            origem="analista",
            ids=[("telefone", numero), ("documento", doc)],
            descricao=f"Titular do número {format_phone(numero)} escolhido entre os titulares da chave PIX.",
        )
        alt["entidade_criada"] = eid
    else:
        e = conn.execute("SELECT estado FROM entidades WHERE id = ?", (eid,)).fetchone()
        if e["estado"] != "ativa":
            conn.execute("UPDATE entidades SET estado='ativa', atualizado_em=? WHERE id=?", (now_iso(), eid))
            alt["entidade_estado"] = e["estado"]
        for tipo, valor in (("telefone", numero), ("documento", doc), *([("nome", nome)] if nome else [])):
            _confirmar_id(conn, eid, tipo, valor, usuario, alt)
    for r in conn.execute(
        "SELECT id, estado FROM entidade_ids WHERE tipo = 'telefone' AND valor_norm = ? AND "
        "entidade_id != ? AND origem = 'pix' AND estado != 'rejeitado'",
        (numero, eid),
    ).fetchall():
        conn.execute(
            "UPDATE entidade_ids SET estado='rejeitado', decidido_por=?, decidido_em=? WHERE id=?",
            (usuario, now_iso(), r["id"]),
        )
        alt["ids_estado"].append([r["id"], r["estado"]])
    conn.execute(
        "INSERT OR IGNORE INTO pix_sugestoes(chave, cpf_cnpj, entidade_id, criado_em) "
        "SELECT DISTINCT chave, ?, ?, ? FROM pix_chaves WHERE numero = ?",
        (doc, eid, now_iso(), numero),
    )
    conn.execute(
        "INSERT INTO pix_titular_escolhido(numero, cpf_cnpj, nome, observacao, entidade_id, alteracoes, "
        "escolhido_por, escolhido_em) VALUES (?,?,?,?,?,?,?,?)",
        (numero, doc, nome, observacao, eid, json.dumps(alt), usuario, now_iso()),
    )
    audit(
        conn,
        usuario,
        "pix_titular_escolher",
        numero,
        json.dumps({"cpf_cnpj": doc, "nome": nome, "observacao": observacao, "entidade_id": eid}, ensure_ascii=False),
        ip,
    )
    conn.commit()
    return _escolha_publica(conn.execute("SELECT * FROM pix_titular_escolhido WHERE numero = ?", (numero,)).fetchone())


def desfazer_titular(
    conn: sqlite3.Connection, numero: str, *, usuario: str | None, ip: str | None = None, auditar: bool = True
) -> None:
    """Remove a escolha e devolve Pessoas ao estado anterior a ela."""
    r = conn.execute("SELECT * FROM pix_titular_escolhido WHERE numero = ?", (numero,)).fetchone()
    if r is None:
        raise KeyError("Nenhum titular escolhido para este número.")
    alt = json.loads(r["alteracoes"])
    for id_, estado in alt.get("ids_estado", []):
        decidido = (None, None) if estado == "sugerido" else (usuario, now_iso())
        conn.execute(
            "UPDATE entidade_ids SET estado=?, decidido_por=?, decidido_em=? WHERE id=?", (estado, *decidido, id_)
        )
    for id_ in alt.get("ids_criados", []):
        conn.execute("DELETE FROM entidade_ids WHERE id = ?", (id_,))
    if alt.get("entidade_estado"):
        conn.execute(
            "UPDATE entidades SET estado=?, atualizado_em=? WHERE id=?",
            (alt["entidade_estado"], now_iso(), r["entidade_id"]),
        )
    if alt.get("entidade_criada"):
        conn.execute(
            "UPDATE entidades SET estado='descartada', atualizado_em=? WHERE id=?", (now_iso(), alt["entidade_criada"])
        )
    conn.execute("DELETE FROM pix_titular_escolhido WHERE numero = ?", (numero,))
    if auditar:
        audit(
            conn,
            usuario,
            "pix_titular_desfazer",
            numero,
            json.dumps({"cpf_cnpj": r["cpf_cnpj"], "entidade_id": r["entidade_id"]}),
            ip,
        )
        conn.commit()


# ─── Usar o PIX em lote ──────────────────────────────────────────────────────

OBS_LOTE = "Em lote: o mesmo titular durante todo o período dos áudios (sem advertência)."


def usar_em_lote(conn: sqlite3.Connection, numeros: list[str], *, usuario: str | None, ip: str | None = None) -> dict:
    """Para cada número: rótulo = nome do titular e titular confirmado em Pessoas.

    Só vale para números sem advertência (o titular atual da chave foi o mesmo em todo o período dos áudios)
    ou com titular já escolhido pelo analista (aí só o rótulo muda). Os demais são ignorados.
    """
    from kinsight import stats

    ps = {p["numero"]: p for p in stats.participantes(conn)}
    anexar_participantes(conn, list(ps.values()))
    feitos, titulares, ignorados = [], 0, []
    for numero in dict.fromkeys(numeros):
        px = ps.get(numero, {}).get("pix")
        if not px:
            ignorados.append(numero)
            continue
        esc = px["escolhido"]
        if esc is None:
            if px["alertas"] or not px["nome"] or not px["cpf_cnpj"]:
                ignorados.append(numero)
                continue
            esc = escolher_titular(
                conn, numero, px["cpf_cnpj"], nome=px["nome"], observacao=OBS_LOTE, usuario=usuario, ip=ip
            )
            titulares += 1
        if not esc["nome"]:
            ignorados.append(numero)
            continue
        conn.execute("UPDATE conversas SET rotulo = ? WHERE numero = ?", (esc["nome"], numero))
        conn.execute("UPDATE contas SET rotulo = ? WHERE numero = ?", (esc["nome"], numero))
        audit(
            conn,
            usuario,
            "rotular_participante",
            numero,
            json.dumps({"rotulo": esc["nome"], "origem": "pix_lote"}, ensure_ascii=False),
            ip,
        )
        feitos.append(numero)
    conn.commit()
    return {"rotulados": len(feitos), "titulares_confirmados": titulares, "ignorados": ignorados}
