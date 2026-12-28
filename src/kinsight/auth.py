"""Usuários, senhas (Argon2), sessões e acesso aos casos."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from kinsight.db import audit, get_meta, now_iso, set_meta

PAPEIS = ("admin", "usuario")  # admin acessa todos os casos; usuario, só os de acessos_caso
NIVEIS = ("leitura", "escrita")
_ph = PasswordHasher()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def validar_senha(senha: str) -> None:
    if len(senha) < 10:
        raise ValueError("A senha deve ter pelo menos 10 caracteres.")


def criar_usuario(
    conn: sqlite3.Connection, login: str, senha: str, papel: str = "usuario", nome: str | None = None
) -> int:
    if papel not in PAPEIS:
        raise ValueError(f"Papel inválido: {papel}. Use: {', '.join(PAPEIS)}")
    validar_senha(senha)
    cur = conn.execute(
        "INSERT INTO usuarios(login, nome, senha_hash, papel, criado_em) VALUES (?,?,?,?,?)",
        (login.strip().lower(), nome, _ph.hash(senha), papel, now_iso()),
    )
    conn.commit()
    return cur.lastrowid


def alterar_senha(conn: sqlite3.Connection, login: str, senha: str) -> None:
    validar_senha(senha)
    login = login.strip().lower()
    n = conn.execute("UPDATE usuarios SET senha_hash=? WHERE login=?", (_ph.hash(senha), login)).rowcount
    if not n:
        raise ValueError("Usuário não encontrado.")
    conn.execute("DELETE FROM sessoes WHERE usuario_id=(SELECT id FROM usuarios WHERE login=?)", (login,))
    conn.commit()


def autenticar(conn: sqlite3.Connection, login: str, senha: str) -> sqlite3.Row | None:
    u = conn.execute("SELECT * FROM usuarios WHERE login=? AND ativo=1", (login.strip().lower(),)).fetchone()
    if u is None:
        _ph.hash(senha)  # custo constante: não revela se o login existe
        return None
    try:
        _ph.verify(u["senha_hash"], senha)
    except (VerifyMismatchError, InvalidHashError):
        return None
    if _ph.check_needs_rehash(u["senha_hash"]):
        conn.execute("UPDATE usuarios SET senha_hash=? WHERE id=?", (_ph.hash(senha), u["id"]))
        conn.commit()
    return u


def criar_sessao(conn: sqlite3.Connection, usuario_id: int, horas: int, ip: str | None, user_agent: str | None) -> str:
    token = secrets.token_urlsafe(32)
    expira = (datetime.now(UTC) + timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO sessoes(token_hash, usuario_id, criado_em, expira_em, ip, user_agent) VALUES (?,?,?,?,?,?)",
        (_hash_token(token), usuario_id, now_iso(), expira, ip, (user_agent or "")[:300]),
    )
    conn.execute("DELETE FROM sessoes WHERE expira_em < ?", (now_iso(),))
    conn.commit()
    return token


def usuario_da_sessao(conn: sqlite3.Connection, token: str | None) -> sqlite3.Row | None:
    if not token:
        return None
    return conn.execute(
        """
        SELECT u.* FROM sessoes s JOIN usuarios u ON u.id = s.usuario_id
        WHERE s.token_hash = ? AND s.expira_em > ? AND u.ativo = 1
    """,
        (_hash_token(token), now_iso()),
    ).fetchone()


def inicio_sessao(conn: sqlite3.Connection, token: str | None) -> str | None:
    """Quando a sessão começou (``criado_em``, UTC), para o que se audita "uma vez por sessão"."""
    if not token:
        return None
    r = conn.execute("SELECT criado_em FROM sessoes WHERE token_hash = ?", (_hash_token(token),)).fetchone()
    return r[0] if r else None


def encerrar_sessao(conn: sqlite3.Connection, token: str | None) -> None:
    if token:
        conn.execute("DELETE FROM sessoes WHERE token_hash=?", (_hash_token(token),))
        conn.commit()


# ─── Gestão (admin) ──────────────────────────────────────────────────────────

LOGIN_RE = r"^[a-zA-Z0-9._-]{3,40}$"


def _admins_ativos(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM usuarios WHERE papel='admin' AND ativo=1").fetchone()[0]


def _checar_perda_admin(conn: sqlite3.Connection, alvo: sqlite3.Row, ator_id: int | None, acao: str) -> None:
    """Impede que alguém tire o próprio acesso de admin ou deixe a instância sem admin ativo."""
    if alvo["id"] == ator_id:
        raise PermissionError(f"Você não pode {acao} o próprio usuário enquanto está conectado com ele.")
    if alvo["papel"] == "admin" and alvo["ativo"] and _admins_ativos(conn) <= 1:
        raise PermissionError(f"Não é possível {acao} o último administrador ativo.")


def login_ja_apagado(conn: sqlite3.Connection, login: str) -> bool:
    """O login já pertenceu a um usuário apagado? (a trilha de auditoria guarda o nome como texto)."""
    return (
        conn.execute(
            "SELECT 1 FROM auditoria WHERE acao='usuario_apagar' AND alvo=? LIMIT 1", (login.strip().lower(),)
        ).fetchone()
        is not None
    )


def editar_usuario(
    conn: sqlite3.Connection,
    uid: int,
    *,
    ator_id: int | None = None,
    login: str | None = None,
    nome: str | None = None,
    papel: str | None = None,
    ativo: bool | None = None,
    senha: str | None = None,
) -> dict:
    """Edita um usuário; devolve o que mudou ({campo: [antes, depois]}; a senha só como marcador).

    Renomear o login, desativar ou trocar a senha encerra as sessões do usuário. Registros antigos
    (auditoria, tarefas) guardam o login como texto e continuam com o nome anterior.
    """
    alvo = conn.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
    if alvo is None:
        raise LookupError("Usuário não encontrado.")
    mud: dict = {}
    if login is not None:
        login = login.strip().lower()
        if not re.match(LOGIN_RE, login):
            raise ValueError("Login inválido: 3 a 40 caracteres entre letras, números, ponto, hífen e sublinhado.")
        if login != alvo["login"]:
            if conn.execute("SELECT 1 FROM usuarios WHERE login=? AND id<>?", (login, uid)).fetchone():
                raise FileExistsError("Login já existe.")
            mud["login"] = [alvo["login"], login]
    if nome is not None and (nome.strip() or None) != alvo["nome"]:
        mud["nome"] = [alvo["nome"], nome.strip() or None]
    if papel is not None and papel != alvo["papel"]:
        if papel not in PAPEIS:
            raise ValueError(f"Papel inválido: {papel}. Use: {', '.join(PAPEIS)}")
        mud["papel"] = [alvo["papel"], papel]
    if ativo is not None and int(ativo) != alvo["ativo"]:
        mud["ativo"] = [bool(alvo["ativo"]), bool(ativo)]
    if senha:
        validar_senha(senha)
    desativa = ativo is False and "ativo" in mud
    if "papel" in mud or desativa:
        _checar_perda_admin(conn, alvo, ator_id, "rebaixar ou desativar")
    for campo in ("login", "nome", "papel"):
        if campo in mud:
            conn.execute(f"UPDATE usuarios SET {campo}=? WHERE id=?", (mud[campo][1], uid))
    if mud.get("papel", [None, None])[1] == "admin":
        # Token limitado sem lista era "os casos que o usuário enxerga": congela os de agora, senão a promoção o
        # abriria para todos os casos.
        slugs = [
            r[0]
            for r in conn.execute(
                "SELECT c.slug FROM acessos_caso a JOIN casos c ON c.id = a.caso_id WHERE a.usuario_id=? ORDER BY 1",
                (uid,),
            )
        ]
        conn.execute(
            "UPDATE tokens_acesso SET casos=? WHERE usuario_id=? AND tipo='limitado' AND casos IS NULL",
            (json.dumps(slugs), uid),
        )
        # Admin acessa tudo; acessos antigos não devem reaparecer se ele voltar a ser usuário.
        conn.execute("DELETE FROM acessos_caso WHERE usuario_id=?", (uid,))
    if "ativo" in mud:
        conn.execute("UPDATE usuarios SET ativo=? WHERE id=?", (int(ativo), uid))
    if senha:
        conn.execute("UPDATE usuarios SET senha_hash=? WHERE id=?", (_ph.hash(senha), uid))
        mud["senha"] = "redefinida"
    if senha or "login" in mud or desativa:
        conn.execute("DELETE FROM sessoes WHERE usuario_id=?", (uid,))
    conn.commit()
    return mud


def apagar_usuario(conn: sqlite3.Connection, uid: int, *, ator_id: int | None = None) -> sqlite3.Row:
    """Apaga o usuário de vez (as sessões caem em cascata). Devolve o registro apagado."""
    alvo = conn.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
    if alvo is None:
        raise LookupError("Usuário não encontrado.")
    _checar_perda_admin(conn, alvo, ator_id, "apagar")
    conn.execute("DELETE FROM sessoes WHERE usuario_id=?", (uid,))
    _guardar_maior_id(conn)  # os tokens do usuário caem junto, em cascata
    conn.execute("DELETE FROM usuarios WHERE id=?", (uid,))
    conn.commit()
    return alvo


# ─── Acesso aos casos ────────────────────────────────────────────────────────


def nivel_acesso(conn: sqlite3.Connection, usuario: sqlite3.Row, caso_id: int) -> str | None:
    """ "escrita", "leitura" ou None (o usuário nem enxerga o caso). Admin tem escrita em todos."""
    if usuario["papel"] == "admin":
        return "escrita"
    r = conn.execute(
        "SELECT nivel FROM acessos_caso WHERE usuario_id=? AND caso_id=?", (usuario["id"], caso_id)
    ).fetchone()
    return r["nivel"] if r else None


def acessos_visiveis(conn: sqlite3.Connection, usuario: sqlite3.Row) -> dict[int, str] | None:
    """{caso_id: nível} dos casos que o usuário enxerga; None para admin (enxerga todos)."""
    if usuario["papel"] == "admin":
        return None
    return {
        r["caso_id"]: r["nivel"]
        for r in conn.execute("SELECT caso_id, nivel FROM acessos_caso WHERE usuario_id=?", (usuario["id"],))
    }


def definir_acesso(conn: sqlite3.Connection, uid: int, caso_id: int, nivel: str | None, ator: str | None) -> str | None:
    """Concede, altera (nivel) ou remove (None) o acesso de um usuário a um caso. Devolve o nível anterior."""
    if nivel is not None and nivel not in NIVEIS:
        raise ValueError(f"Nível inválido: {nivel}. Use: {', '.join(NIVEIS)} (ou nenhum).")
    alvo = conn.execute("SELECT papel FROM usuarios WHERE id=?", (uid,)).fetchone()
    if alvo is None:
        raise LookupError("Usuário não encontrado.")
    if alvo["papel"] == "admin":
        raise ValueError("Administradores já acessam todos os casos; o acesso por caso vale só para usuários.")
    r = conn.execute("SELECT nivel FROM acessos_caso WHERE usuario_id=? AND caso_id=?", (uid, caso_id)).fetchone()
    antes = r["nivel"] if r else None
    if nivel is None:
        conn.execute("DELETE FROM acessos_caso WHERE usuario_id=? AND caso_id=?", (uid, caso_id))
    elif nivel != antes:
        conn.execute(
            "INSERT INTO acessos_caso(usuario_id, caso_id, nivel, concedido_por, concedido_em) "
            "VALUES (?,?,?,?,?) ON CONFLICT(usuario_id, caso_id) DO UPDATE SET nivel=excluded.nivel, "
            "concedido_por=excluded.concedido_por, concedido_em=excluded.concedido_em",
            (uid, caso_id, nivel, ator, now_iso()),
        )
    conn.commit()
    return antes


def acao_acesso(antes: str | None, depois: str | None) -> str:
    """Nome da ação na auditoria."""
    return "acesso_remover" if depois is None else "acesso_conceder" if antes is None else "acesso_alterar"


# ─── Tokens de acesso pessoal (cliente MCP) ──────────────────────────────────

PREFIXO_TOKEN = "kst_"
VALIDADE_TOKEN_DIAS = 90
TIPOS_TOKEN = ("admin", "limitado")  # admin: tudo, em todos os casos, inclusive os que ainda vão existir
# O que um token limitado pode fazer. "cruzar" ainda não tem ferramenta: a escolha fica guardada.
PERMISSOES_TOKEN = {
    "ler": "Ler mensagens e itens",
    "imagens": "Ver imagens e vídeos",
    "rede": "Rede, identificadores e análise",
    "biometria": "Vozes e rostos",
    "sugestoes": "Sugestões da IA",
    "cruzar": "Cruzar casos",
}
# Token sem a lista gravada (criado antes da v5) faz o que já fazia: tudo, menos o que veio depois.
PERMISSOES_PADRAO = tuple(p for p in PERMISSOES_TOKEN if p != "cruzar")
_SUSPENSOS = "tokens_suspensos_em"  # chave em meta: "Suspender todos"
_MAIOR_ID = "tokens_maior_id"  # chave em meta: maior id de token que já existiu
MANTER = object()  # editar_token: campo que não muda (None tem sentido próprio em casos e dias)


def token_e_admin(usuario, token) -> bool:
    """O token vale como admin só enquanto o dono é administrador: rebaixado, vale o acesso que o usuário tem."""
    return token["tipo"] == "admin" and usuario["papel"] == "admin"


def permissoes_do_token(token) -> tuple[str, ...]:
    """Permissões de um token limitado (o admin não as consulta)."""
    if token["permissoes"] is None:
        return PERMISSOES_PADRAO
    gravadas = set(json.loads(token["permissoes"]))
    return tuple(p for p in PERMISSOES_TOKEN if p in gravadas)


def casos_do_token(token) -> list[str] | None:
    """Slugs a que o token se limita; None = sem limite além do acesso do usuário. Lista vazia = nenhum caso."""
    return None if token["casos"] is None else json.loads(token["casos"])


def _nome_token(nome: str) -> str:
    if not nome.strip():
        raise ValueError("Dê um nome ao token (por exemplo, o cliente em que ele será usado).")
    return nome.strip()


def _casos_json(conn: sqlite3.Connection, casos: list[str] | None) -> str | None:
    if casos is None:
        return None
    for slug in casos:
        if conn.execute("SELECT 1 FROM casos WHERE slug=?", (slug,)).fetchone() is None:
            raise ValueError(f"Caso não encontrado: {slug}")
    return json.dumps(sorted(set(casos)))


def _permissoes_json(permissoes: list[str] | None) -> str:
    escolhidas = set(PERMISSOES_PADRAO if permissoes is None else permissoes)
    if invalidas := sorted(escolhidas - set(PERMISSOES_TOKEN)):
        raise ValueError(f"Permissão inválida: {', '.join(invalidas)}. Use: {', '.join(PERMISSOES_TOKEN)}")
    return json.dumps([p for p in PERMISSOES_TOKEN if p in escolhidas])


def _exigir_dono_admin(papel: str, tipo: str) -> None:
    if tipo not in TIPOS_TOKEN:
        raise ValueError(f"Tipo de token inválido: {tipo}. Use: {', '.join(TIPOS_TOKEN)}")
    if tipo == "admin" and papel != "admin":
        raise ValueError("Token admin só pode ser de um usuário administrador.")


def _expiracao(dias: int | None) -> str | None:
    return (datetime.now(UTC) + timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%SZ") if dias else None


def _nova_chave() -> str:
    return PREFIXO_TOKEN + secrets.token_urlsafe(32)


def criar_token(
    conn: sqlite3.Connection,
    login: str,
    nome: str,
    casos: list[str] | None = None,
    dias: int | None = VALIDADE_TOKEN_DIAS,
    ator: str | None = None,
    *,
    tipo: str = "limitado",
    permissoes: list[str] | None = None,
) -> tuple[int, str]:
    """Cria um token para o usuário e devolve (id, token). O token só existe agora: no banco fica o hash.

    ``tipo="admin"`` alcança tudo e ignora ``casos`` e ``permissoes``. No limitado, ``casos`` são os slugs a que o
    token se limita (None = todos os que o usuário enxerga; [] = nenhum). Limitado de administrador exige a lista,
    porque ele enxerga todos os casos: quem quer isso cria um token admin."""
    u = conn.execute("SELECT id, papel FROM usuarios WHERE login=? AND ativo=1", (login.strip().lower(),)).fetchone()
    if u is None:
        raise ValueError("Usuário não encontrado.")
    nome = _nome_token(nome)
    _exigir_dono_admin(u["papel"], tipo)
    if tipo == "admin":
        casos_json = permissoes_json = None
    else:
        if u["papel"] == "admin" and not casos:
            raise ValueError(
                "Token limitado de administrador precisa limitar os casos (--casos a,b), porque ele enxerga todos; "
                "para um token que alcança tudo, crie um token admin (--admin)."
            )
        casos_json, permissoes_json = _casos_json(conn, casos), _permissoes_json(permissoes)
    token = _nova_chave()
    # O id vem daqui, e não do SQLite: ele reusaria o de um token apagado, e a auditoria dos casos cita o id.
    cur = conn.execute(
        "INSERT INTO tokens_acesso(id, usuario_id, nome, token_hash, casos, criado_em, criado_por, expira_em, tipo, "
        "permissoes, final) VALUES (1 + MAX(COALESCE((SELECT MAX(id) FROM tokens_acesso), 0), "
        "COALESCE((SELECT CAST(valor AS INTEGER) FROM meta WHERE chave=?), 0)), ?,?,?,?,?,?,?,?,?,?)",
        (
            _MAIOR_ID,
            u["id"],
            nome,
            _hash_token(token),
            casos_json,
            now_iso(),
            ator,
            _expiracao(dias),
            tipo,
            permissoes_json,
            token[-4:],
        ),
    )
    conn.commit()
    return cur.lastrowid, token


def obter_token(conn: sqlite3.Connection, token_id: int) -> sqlite3.Row:
    """O registro do token com o login e o papel do dono (LookupError se não existe)."""
    t = conn.execute(
        "SELECT t.*, u.login, u.papel FROM tokens_acesso t JOIN usuarios u ON u.id = t.usuario_id WHERE t.id=?",
        (token_id,),
    ).fetchone()
    if t is None:
        raise LookupError("Token não encontrado.")
    return t


def _token_vivo(conn: sqlite3.Connection, token_id: int) -> sqlite3.Row:
    t = obter_token(conn, token_id)
    if t["revogado_em"]:
        raise ValueError("Token revogado não volta: crie outro.")
    return t


def editar_token(
    conn: sqlite3.Connection,
    token_id: int,
    *,
    nome: str | None = None,
    tipo: str | None = None,
    casos=MANTER,
    permissoes: list[str] | None = None,
    dias=MANTER,
) -> dict:
    """Muda o token sem trocar a chave; vale na próxima chamada. Devolve o que mudou ({campo: [antes, depois]}).

    ``casos`` e ``dias`` omitidos não mudam (``casos=None`` = todos os que o usuário enxerga; ``dias=None`` = sem
    validade)."""
    t = _token_vivo(conn, token_id)
    novo_tipo = tipo or t["tipo"]
    novo: dict = {}
    if nome is not None:
        novo["nome"] = _nome_token(nome)
    if tipo is not None and tipo != t["tipo"]:
        _exigir_dono_admin(t["papel"], tipo)
        novo["tipo"] = tipo
    if novo_tipo == "admin":
        if t["tipo"] != "admin":
            novo["casos"] = novo["permissoes"] = None
    else:
        virou = t["tipo"] == "admin"  # deixa de ser admin: os casos têm de ser ditos
        if casos is not MANTER or virou:
            lista = None if casos is MANTER else casos
            if lista is None and t["papel"] == "admin":
                raise ValueError("Token limitado de administrador precisa limitar os casos.")
            novo["casos"] = _casos_json(conn, lista)
        if permissoes is not None or virou:
            novo["permissoes"] = _permissoes_json(permissoes)
    if dias is not MANTER:
        novo["expira_em"] = _expiracao(dias)
    mud = {k: [t[k], v] for k, v in novo.items() if t[k] != v}
    for campo, (_, valor) in mud.items():
        conn.execute(f"UPDATE tokens_acesso SET {campo}=? WHERE id=?", (valor, token_id))
    conn.commit()
    return mud


def pausar_token(conn: sqlite3.Connection, token_id: int, pausar: bool = True) -> bool:
    """Pausa (ou retoma) o token; devolve se mudou alguma coisa."""
    t = _token_vivo(conn, token_id)
    if bool(t["pausado_em"]) == pausar:
        return False
    conn.execute("UPDATE tokens_acesso SET pausado_em=? WHERE id=?", (now_iso() if pausar else None, token_id))
    conn.commit()
    return True


def trocar_chave(conn: sqlite3.Connection, token_id: int) -> str:
    """Chave nova no mesmo registro (casos, permissões e validade continuam); a antiga para na hora."""
    _token_vivo(conn, token_id)
    token = _nova_chave()
    conn.execute(
        "UPDATE tokens_acesso SET token_hash=?, final=?, ultimo_uso_em=NULL WHERE id=?",
        (_hash_token(token), token[-4:], token_id),
    )
    conn.commit()
    return token


def revogar_token(conn: sqlite3.Connection, token_id: int) -> bool:
    n = conn.execute(
        "UPDATE tokens_acesso SET revogado_em=? WHERE id=? AND revogado_em IS NULL", (now_iso(), token_id)
    ).rowcount
    conn.commit()
    return bool(n)


def _guardar_maior_id(conn: sqlite3.Connection) -> None:
    """Antes de qualquer exclusão de token. Sem commit: vai junto com ela."""
    maior = max(
        conn.execute("SELECT COALESCE(MAX(id), 0) FROM tokens_acesso").fetchone()[0],
        int(get_meta(conn, _MAIOR_ID) or 0),
    )
    set_meta(conn, _MAIOR_ID, str(maior))


def _exigir_motivo(motivo: str) -> str:
    if not motivo.strip():
        raise ValueError("Informe o motivo.")
    return motivo.strip()


def apagar_tokens(
    conn: sqlite3.Connection,
    token_id: int | None = None,
    *,
    usuario: str,
    motivo: str,
    sem_rastro: bool = False,
    ip: str | None = None,
) -> dict:
    """Apaga de vez um token e o registro de uso dele (``token_id=None``: todos os revogados e expirados).

    Não há como desfazer, de propósito: guardar cópia manteria o hash da chave. Fica uma linha na auditoria da
    instância, menos com ``sem_rastro``; a auditoria dos casos não é tocada."""
    motivo = _exigir_motivo(motivo)
    if token_id is None:
        onde, p = "revogado_em IS NOT NULL OR (expira_em IS NOT NULL AND expira_em <= ?)", (now_iso(),)
    else:
        onde, p = "t.id = ?", (token_id,)
    alvos = conn.execute(
        f"SELECT t.id, t.nome, u.login, (SELECT count(*) FROM tokens_uso s WHERE s.token_id = t.id) AS usos "
        f"FROM tokens_acesso t JOIN usuarios u ON u.id = t.usuario_id WHERE {onde} ORDER BY t.id",
        p,
    ).fetchall()
    if not alvos:
        raise LookupError("Nenhum token revogado ou vencido." if token_id is None else "Token não encontrado.")
    _guardar_maior_id(conn)
    conn.executemany("DELETE FROM tokens_acesso WHERE id=?", [(t["id"],) for t in alvos])
    resultado = {"apagados": len(alvos), "registros": sum(t["usos"] for t in alvos)}
    if sem_rastro:
        conn.commit()
    else:
        detalhes = {
            "quantidade": len(alvos),
            "registros_de_uso": resultado["registros"],
            "tokens": [{"id": t["id"], "nome": t["nome"], "login": t["login"]} for t in alvos],
            "motivo": motivo,
        }
        acao, alvo = ("tokens_apagar_inativos", f"{len(alvos)} token(s)")
        if token_id is not None:
            acao, alvo = "token_apagar", alvos[0]["login"]
        audit(conn, usuario, acao, alvo, json.dumps(detalhes, ensure_ascii=False), ip)
    return resultado


def _filtro_uso(token_id: int | None, recusados: bool) -> tuple[list[str], list]:
    onde, p = [], []
    if token_id is not None:
        onde.append("s.token_id = ?")
        p.append(token_id)
    if recusados:
        onde.append("s.recusado = 1")
    return onde, p


def contar_uso(conn: sqlite3.Connection, token_id: int | None = None, recusados: bool = False) -> int:
    onde, p = _filtro_uso(token_id, recusados)
    filtro = f"WHERE {' AND '.join(onde)}" if onde else ""
    return conn.execute(f"SELECT count(*) FROM tokens_uso s {filtro}", p).fetchone()[0]


def apagar_uso(
    conn: sqlite3.Connection,
    *,
    ids: list[int] | None = None,
    token_id: int | None = None,
    recusados: bool = False,
    usuario: str,
    motivo: str,
    sem_rastro: bool = False,
    ip: str | None = None,
) -> int:
    """Apaga de vez registros do que os tokens leram: os ``ids``, os de um filtro ou, sem nada, todos. A auditoria
    dos casos não é tocada. Devolve quantos saíram."""
    motivo = _exigir_motivo(motivo)
    onde, p = _filtro_uso(token_id, recusados)
    if ids is not None:
        onde.append(f"s.id IN ({','.join('?' * len(ids))})")
        p += ids
    filtro = f"WHERE {' AND '.join(onde)}" if onde else ""
    n = conn.execute(f"DELETE FROM tokens_uso AS s {filtro}", p).rowcount
    if not n:
        raise LookupError("Nenhum registro corresponde à seleção.")
    if sem_rastro:
        conn.commit()
        return n
    detalhes: dict = {"quantidade": n, "motivo": motivo}
    if ids is not None:
        detalhes["registros"] = sorted(ids)
    if recusados:
        detalhes["so_recusas"] = True
    alvo = "todos os tokens"
    if token_id is not None:
        t = conn.execute("SELECT nome FROM tokens_acesso WHERE id=?", (token_id,)).fetchone()
        detalhes |= {"id": token_id, "nome": t["nome"] if t else None}
    if ids is not None or token_id is not None or recusados:
        alvo = f"{n} registro(s)"
    audit(conn, usuario, "tokens_uso_apagar", alvo, json.dumps(detalhes, ensure_ascii=False), ip)
    return n


def tokens_suspensos_em(conn: sqlite3.Connection) -> str | None:
    return get_meta(conn, _SUSPENSOS)


def suspender_tokens(conn: sqlite3.Connection, suspender: bool) -> bool:
    """Para (ou retoma) todos os tokens de uma vez, sem mexer em cada um; devolve se mudou."""
    if bool(tokens_suspensos_em(conn)) == suspender:
        return False
    if suspender:
        set_meta(conn, _SUSPENSOS, now_iso())
    else:
        conn.execute("DELETE FROM meta WHERE chave=?", (_SUSPENSOS,))
    conn.commit()
    return True


def usuario_do_token(conn: sqlite3.Connection, token: str | None) -> tuple[sqlite3.Row, sqlite3.Row] | None:
    """(usuário, token) se o token existe, não foi revogado, pausado nem expirou, os tokens não estão suspensos e o
    usuário está ativo; senão None."""
    if not token or not token.startswith(PREFIXO_TOKEN) or tokens_suspensos_em(conn):
        return None
    t = conn.execute(
        "SELECT * FROM tokens_acesso WHERE token_hash=? AND revogado_em IS NULL AND pausado_em IS NULL "
        "AND (expira_em IS NULL OR expira_em > ?)",
        (_hash_token(token), now_iso()),
    ).fetchone()
    if t is None:
        return None
    u = conn.execute("SELECT * FROM usuarios WHERE id=? AND ativo=1", (t["usuario_id"],)).fetchone()
    if u is None:
        return None
    agora = now_iso()
    # Marca o uso no máximo uma vez por minuto: o MCP faz várias chamadas em sequência.
    if not t["ultimo_uso_em"] or t["ultimo_uso_em"][:16] != agora[:16]:
        conn.execute("UPDATE tokens_acesso SET ultimo_uso_em=? WHERE id=?", (agora, t["id"]))
        conn.commit()
    return u, t


def esquecer_caso(conn: sqlite3.Connection, slug: str) -> None:
    """Tira o slug das listas dos tokens quando o caso sai da instância: um caso novo com o mesmo nome herdaria o
    acesso. Não faz commit (vai junto com a remoção do caso)."""
    for t in conn.execute("SELECT id, casos FROM tokens_acesso WHERE casos IS NOT NULL").fetchall():
        casos = json.loads(t["casos"])
        if slug in casos:
            resto = json.dumps([c for c in casos if c != slug])
            conn.execute("UPDATE tokens_acesso SET casos=? WHERE id=?", (resto, t["id"]))


def listar_tokens(conn: sqlite3.Connection) -> list[dict]:
    """Todos os tokens, sem o hash. ``casos`` e ``permissoes`` vêm como gravados (JSON)."""
    return [
        dict(r)
        for r in conn.execute(
            "SELECT t.id, t.usuario_id, u.login, u.papel, u.ativo AS dono_ativo, t.nome, t.tipo, t.casos, "
            "t.permissoes, t.criado_em, t.criado_por, t.expira_em, t.ultimo_uso_em, t.revogado_em, t.pausado_em, "
            "t.final FROM tokens_acesso t JOIN usuarios u ON u.id = t.usuario_id ORDER BY t.id"
        )
    ]


def registrar_uso(
    conn: sqlite3.Connection,
    token_id: int,
    caso: str | None,
    ferramenta: str,
    n_itens: int = 0,
    motivo: str | None = None,
) -> None:
    """Uma chamada do MCP (ou a recusa dela, com ``motivo``). Só o que se fez e quanto saiu: nunca conteúdo nem
    parâmetros de busca (isso fica na auditoria do caso)."""
    conn.execute(
        "INSERT INTO tokens_uso(token_id, ts, caso, ferramenta, n_itens, recusado, motivo) VALUES (?,?,?,?,?,?,?)",
        (token_id, now_iso(), caso, ferramenta, n_itens, int(motivo is not None), motivo),
    )
    conn.commit()


def listar_uso(
    conn: sqlite3.Connection, token_id: int | None = None, recusados: bool = False, limite: int = 200
) -> list[dict]:
    """Os usos mais recentes primeiro."""
    onde, p = _filtro_uso(token_id, recusados)
    filtro = f"WHERE {' AND '.join(onde)}" if onde else ""
    return [
        dict(r) | {"recusado": bool(r["recusado"])}
        for r in conn.execute(
            "SELECT s.id, s.ts, s.token_id, t.nome AS token_nome, s.caso, c.nome AS caso_nome, s.ferramenta, "
            "s.n_itens, s.recusado, s.motivo FROM tokens_uso s JOIN tokens_acesso t ON t.id = s.token_id "
            f"LEFT JOIN casos c ON c.slug = s.caso {filtro} ORDER BY s.id DESC LIMIT ?",
            [*p, limite],
        )
    ]
