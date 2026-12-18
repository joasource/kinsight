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

from kinsight.db import now_iso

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


def criar_token(
    conn: sqlite3.Connection,
    login: str,
    nome: str,
    casos: list[str] | None = None,
    dias: int | None = VALIDADE_TOKEN_DIAS,
    ator: str | None = None,
) -> tuple[int, str]:
    """Cria um token para o usuário e devolve (id, token). O token só existe agora: no banco fica o hash.

    ``casos``: slugs a que o token se limita (None = todos os que o usuário enxerga). Administrador exige a lista,
    porque enxerga todos os casos e um token esquecido num cliente não deve valer tanto."""
    u = conn.execute("SELECT id, papel FROM usuarios WHERE login=? AND ativo=1", (login.strip().lower(),)).fetchone()
    if u is None:
        raise ValueError("Usuário não encontrado.")
    if not nome.strip():
        raise ValueError("Dê um nome ao token (por exemplo, o cliente em que ele será usado).")
    if u["papel"] == "admin" and not casos:
        raise ValueError("Token de administrador precisa limitar os casos (--casos a,b): ele enxerga todos.")
    for slug in casos or []:
        if conn.execute("SELECT 1 FROM casos WHERE slug=?", (slug,)).fetchone() is None:
            raise ValueError(f"Caso não encontrado: {slug}")
    token = PREFIXO_TOKEN + secrets.token_urlsafe(32)
    expira = (datetime.now(UTC) + timedelta(days=dias)).strftime("%Y-%m-%dT%H:%M:%SZ") if dias else None
    cur = conn.execute(
        "INSERT INTO tokens_acesso(usuario_id, nome, token_hash, casos, criado_em, criado_por, expira_em) "
        "VALUES (?,?,?,?,?,?,?)",
        (
            u["id"],
            nome.strip(),
            _hash_token(token),
            json.dumps(sorted(set(casos))) if casos else None,
            now_iso(),
            ator,
            expira,
        ),
    )
    conn.commit()
    return cur.lastrowid, token


def usuario_do_token(conn: sqlite3.Connection, token: str | None) -> tuple[sqlite3.Row, sqlite3.Row] | None:
    """(usuário, token) se o token existe, não foi revogado nem expirou e o usuário está ativo; senão None."""
    if not token or not token.startswith(PREFIXO_TOKEN):
        return None
    t = conn.execute(
        "SELECT * FROM tokens_acesso WHERE token_hash=? AND revogado_em IS NULL "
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


def casos_do_token(token: sqlite3.Row) -> list[str] | None:
    """Slugs a que o token se limita; None = sem limite além do acesso do usuário."""
    return json.loads(token["casos"]) if token["casos"] else None


def revogar_token(conn: sqlite3.Connection, token_id: int) -> bool:
    n = conn.execute(
        "UPDATE tokens_acesso SET revogado_em=? WHERE id=? AND revogado_em IS NULL", (now_iso(), token_id)
    ).rowcount
    conn.commit()
    return bool(n)


def listar_tokens(conn: sqlite3.Connection) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT t.id, u.login, t.nome, t.casos, t.criado_em, t.expira_em, t.ultimo_uso_em, t.revogado_em "
            "FROM tokens_acesso t JOIN usuarios u ON u.id = t.usuario_id ORDER BY t.id"
        )
    ]
