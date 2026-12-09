"""Usuário comum com acesso a um caso (o papel global agora é só admin | usuario)."""

from kinsight.auth import criar_usuario, definir_acesso


def usuario(inst, login: str, caso, nivel: str | None) -> int:
    uid = criar_usuario(inst, login, "senha-forte-123", "usuario")
    if nivel:
        definir_acesso(inst, uid, caso.id, nivel, "teste")
    return uid
