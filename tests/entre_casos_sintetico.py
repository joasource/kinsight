"""Três casos SINTÉTICOS com chaves em comum, para o cruzamento entre casos (consulta, API e MCP).

``alfa`` e ``beta`` são os da analista; ``gama`` tem as mesmas chaves e ela não o acessa."""

from __future__ import annotations

from kinsight import entre_casos
from kinsight import identificadores as idf
from kinsight.casos import Caso, abrir_caso, atualizar_config, criar_caso
from kinsight.db import now_iso

TITULAR = {"alfa": "5527990000001", "beta": "5527990000002", "gama": "5527990000003"}
COMUM = "5527981112222"  # conversa com os três → média
AGENDA = "5527983334444"  # só na agenda dos três → fraca
GRUPO = "120363000000000001@g.us"
CPF = "52998224725"  # citado → média
CENTRAL = "552730031234"  # prefixo de central: serviço
LINK = "https://exemplo.invalid/convite"  # sugestão (peso 0)
ARQUIVO = "AB" * 32  # encaminhado só em alfa → em circulação
FOTO = "CD" * 32  # arquivo comum → média
SHA_FONTE = {"alfa": "1" * 64, "beta": "2" * 64, "gama": "3" * 64}
AUTORIZACAO = "Autorização sintética 1/2026"
SENHA = "senha-forte-123"


def inserir(conn, tabela: str, **dados) -> int:
    marcas = ",".join("?" * len(dados))
    return conn.execute(f"INSERT INTO {tabela}({','.join(dados)}) VALUES ({marcas})", list(dados.values())).lastrowid


def conversa(conn, conta: int, jid: str, tipo: str = "individual", numero: str | None = None, nome=None) -> int:
    return inserir(conn, "conversas", conta_id=conta, jid=jid, tipo=tipo, numero=numero, nome=nome)


def item(conn, fonte: int, conv: int, ts: int = 1_700_000_000, **mais) -> int:
    conta = conn.execute("SELECT conta_id FROM conversas WHERE id = ?", (conv,)).fetchone()[0]
    dados = {"tipo": "texto", "ts_epoch": ts, "ts_utc": "2023-11-14T22:13:20Z", "nome": "i", "conta_id": conta}
    return inserir(conn, "audios", fonte_id=fonte, conversa_id=conv, **(dados | mais))


def povoar(conn, nome: str) -> dict:
    fonte = inserir(
        conn,
        "fontes",
        tipo="ufdr",
        rotulo=f"Celular {nome}",
        caminho=f"/x/{nome}",
        sha256=SHA_FONTE[nome],
        importado_em=now_iso(),
    )
    conta = inserir(conn, "contas", numero=TITULAR[nome])
    x = {"fonte": fonte, "conta": conta}
    x["com"] = conversa(conn, conta, f"{COMUM}@s.whatsapp.net", numero=COMUM)
    x["grupo"] = conversa(conn, conta, GRUPO, "grupo", nome=f"Grupo visto de {nome}")
    x["cita"] = item(conn, fonte, x["com"], texto=f"o CPF é 529.982.247-25, ligue (27) 3003-1234, veja {LINK}")
    item(conn, fonte, x["grupo"], ts=1_700_000_100, texto=f"no grupo, {nome}")
    for sha in (ARQUIVO, FOTO):
        x[sha] = item(
            conn,
            fonte,
            x["com"],
            tipo="imagem",
            sha256=sha,
            tamanho=10,
            nome="foto.jpg",
            path=f"files/{nome}/{sha[:4]}.jpg",
            encaminhada=int(sha == ARQUIVO and nome == "alfa"),
        )
    contato = inserir(conn, "contatos", fonte_id=fonte, nome=f"Contato de {nome}")
    inserir(conn, "contato_ids", contato_id=contato, tipo="telefone", valor=AGENDA, valor_norm=AGENDA)
    if nome == "beta":  # o titular de alfa está na agenda de beta → forte
        c = inserir(conn, "contatos", fonte_id=fonte, nome="Alvo Alfa")
        inserir(conn, "contato_ids", contato_id=c, tipo="telefone", valor=TITULAR["alfa"], valor_norm=TITULAR["alfa"])
    conn.commit()
    return x


def indexar(caso: Caso) -> None:
    conn = abrir_caso(caso)
    try:
        idf.atualizar(conn)
        entre_casos.montar(conn)
    finally:
        conn.close()


def criar(cfg, inst, nome: str, *, autorizado: bool = True) -> tuple[Caso, dict]:
    caso = criar_caso(cfg, inst, nome.capitalize())
    conn = abrir_caso(caso)
    try:
        x = povoar(conn, nome)
        if autorizado:
            atualizar_config(inst, caso, conn, {"autorizacao_entre_casos": AUTORIZACAO}, "admin")
    finally:
        conn.close()
    indexar(caso)
    return caso, x


def cenario(cfg, inst) -> dict:
    """``{"alfa": (caso, ids), …, "admin": linha, "analista": linha}``."""
    from kinsight.auth import criar_usuario, definir_acesso

    x = {nome: criar(cfg, inst, nome) for nome in TITULAR}
    criar_usuario(inst, "admin", SENHA, "admin")
    criar_usuario(inst, "analista", SENHA, "usuario")
    criar_usuario(inst, "leitora", SENHA, "usuario")
    for login, nivel in (("analista", "escrita"), ("leitora", "leitura")):
        uid = inst.execute("SELECT id FROM usuarios WHERE login = ?", (login,)).fetchone()[0]
        for nome in ("alfa", "beta"):
            definir_acesso(inst, uid, x[nome][0].id, nivel, "teste")
    for login in ("admin", "analista", "leitora"):
        x[login] = inst.execute("SELECT * FROM usuarios WHERE login = ?", (login,)).fetchone()
    return x
