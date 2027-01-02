"""Arquivo (PDF, Office, zip) protegido por senha: detecção, verificação real de uma senha candidata, e catálogo
de senhas do caso (uma senha que abriu um conteúdo é testada de graça nos próximos, antes de cogitar quebra).

Fonte única para quem precisa saber se um arquivo tem senha: a capa do PDF (midia.arquivos), a extração de texto
(midia.textos) e as operações de senha manual (tarefas.operacoes.senhas.AplicarSenha) e de dicionário
(AcharSenha, midia.dicionario). Nunca confiar só na saída de uma ferramenta externa para dizer que uma senha
funciona: ``abrir`` sempre tenta decifrar o arquivo de verdade.

Um zip comum (não Office) com senha é detectado e aberto pelo mesmo catálogo: mais um formato cru dentro de
``_formato``/``detectar``/``abrir``, sem rota própria (não é um "produto" com leitura de conteúdo — só mais um
caso de "protegido" em extracoes, como o Office)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from kinsight.db import now_iso

FORMATOS = ("pdf", "office", "zip")

# Acima disto, não descomprime para conferir a senha de um zip: um tamanho declarado tão grande ou é zip bomb
# (arquivo forjado, poucos KB comprimidos "inflando" para muito mais) ou um anexo legítimo grande demais para
# valer o risco de memória só para confirmar uma senha — nos dois casos, trata como "não confirmado".
_ZIP_TAMANHO_MAX_VERIFICAR = 10 * 1024**3


class FaltaBiblioteca(RuntimeError):
    """pikepdf, msoffcrypto-tool ou pyzipper ausente: não dá para dizer se o arquivo está protegido."""


def _cabeca(caminho: str | Path) -> bytes:
    with open(caminho, "rb") as f:
        return f.read(8)


def _formato(cabeca: bytes) -> str | None:
    if cabeca.startswith(b"%PDF"):
        return "pdf"
    if cabeca[:4] == b"\xd0\xcf\x11\xe0" or cabeca[:2] == b"PK":
        # OLE/CFB (Office 97-2003, ou Office moderno com senha, que vira um "pacote" dentro de um CFB) ou ZIP
        # (Office moderno sem senha, ou qualquer outro zip — confirmado de verdade pelo msoffcrypto-tool abaixo).
        return "office"
    return None


def detectar(caminho: str | Path) -> str | None:
    """ "pdf", "office" ou "zip" se o arquivo está protegido por senha; None se não está, ou não é um desses
    formatos. Um PK (Office moderno sem senha, ou um zip qualquer) que o msoffcrypto-tool não reconhece como Office
    protegido ainda pode ser um zip comum protegido (não um pacote Office): conferido à parte, pelo próprio zip."""
    try:
        cabeca = _cabeca(caminho)
    except OSError:
        return None
    formato = _formato(cabeca)
    if formato == "pdf":
        return "pdf" if _pdf_protegido(caminho) else None
    if formato == "office":
        if _office_protegido(caminho):
            return "office"
        return "zip" if _zip_protegido(caminho) else None
    return None


def _pdf_protegido(caminho: str | Path) -> bool:
    try:
        import pikepdf
    except ImportError as e:
        raise FaltaBiblioteca("pikepdf ausente. Instale com: pip install pikepdf") from e
    try:
        with pikepdf.open(caminho):
            return False  # abre sem senha: não está protegido (só senha de dono, que já abre, ou sem senha)
    except pikepdf.PasswordError:
        return True
    except pikepdf.PdfError:
        return False  # corrompido, truncado etc.: não é "protegido", é outro problema (fica "ilegivel")


def _office_protegido(caminho: str | Path) -> bool:
    try:
        import msoffcrypto
    except ImportError as e:
        raise FaltaBiblioteca("msoffcrypto-tool ausente. Instale com: pip install msoffcrypto-tool") from e
    try:
        with open(caminho, "rb") as f:
            return msoffcrypto.OfficeFile(f).is_encrypted()
    except Exception:
        return False  # não é um Office reconhecido (zip comum, CFB de outro programa…)


def _zip_protegido(caminho: str | Path) -> bool:
    try:
        import pyzipper
    except ImportError as e:
        raise FaltaBiblioteca("pyzipper ausente. Instale com: pip install pyzipper") from e
    try:
        with pyzipper.AESZipFile(caminho) as z:
            return any(info.flag_bits & 0x1 for info in z.infolist())
    except (pyzipper.BadZipFile, OSError):
        return False  # corrompido, truncado etc.: não é "protegido", é outro problema


def abrir(caminho: str | Path, senha: str, formato: str | None = None) -> bool:
    """Confere de verdade se ``senha`` abre o arquivo (nunca só pela saída de uma ferramenta de quebra). Sem
    ``formato``, usa ``detectar`` (não só o cabeçalho cru): um zip comum e um Office moderno sem senha têm o
    mesmo ``PK``, então só o cabeçalho não bastaria para escolher certo entre "office" e "zip"."""
    formato = formato or detectar(caminho)
    if formato == "pdf":
        import pikepdf

        try:
            with pikepdf.open(caminho, password=senha):
                return True
        except pikepdf.PasswordError:
            return False
    if formato == "office":
        import io

        import msoffcrypto

        try:
            with open(caminho, "rb") as f:
                arquivo = msoffcrypto.OfficeFile(f)
                arquivo.load_key(password=senha)
                arquivo.decrypt(io.BytesIO())
            return True
        except Exception:
            return False
    if formato == "zip":
        import pyzipper

        try:
            with pyzipper.AESZipFile(caminho) as z:
                z.setpassword(senha.encode("utf-8"))
                membro = next((i for i in z.infolist() if i.flag_bits & 0x1), None)
                if membro is None or membro.file_size > _ZIP_TAMANHO_MAX_VERIFICAR:
                    return False
                z.read(membro)
            return True
        except (RuntimeError, pyzipper.BadZipFile):
            return False
    return False


# ─── Catálogo do caso (tabela "senhas") e estado por conteúdo (tabela "protecoes") ──────────────────────────────


def senhas_conhecidas(conn: sqlite3.Connection) -> list[str]:
    """As senhas já vistas neste caso, mais recentes primeiro (mais chance de repetir entre arquivos do mesmo
    cofre ou do mesmo aparelho)."""
    return [r[0] for r in conn.execute("SELECT senha FROM senhas ORDER BY id DESC")]


def registrar_senha(conn: sqlite3.Connection, senha: str, origem: str, usuario: str | None) -> int:
    """Acrescenta ao catálogo (ou devolve a existente, se já estava lá)."""
    conn.execute(
        "INSERT INTO senhas(senha, origem, criado_em, criado_por) VALUES (?,?,?,?) ON CONFLICT(senha) DO NOTHING",
        (senha, origem, now_iso(), usuario),
    )
    return conn.execute("SELECT id FROM senhas WHERE senha = ?", (senha,)).fetchone()[0]


def tentar_lista(caminho: str | Path, formato: str, senhas: tuple[str, ...] | list[str]) -> str | None:
    """A primeira destas senhas que abrir o arquivo; None se nenhuma abrir. Função pura (não toca no banco): quem
    chama já leu o catálogo antes (``senhas_conhecidas``), por exemplo fora de uma thread de extração."""
    for senha in senhas:
        if abrir(caminho, senha, formato):
            return senha
    return None


def tentar_catalogo(conn: sqlite3.Connection, caminho: str | Path, formato: str) -> str | None:
    """A primeira senha do catálogo do caso que abrir o arquivo (de graça, antes de cogitar quebra)."""
    return tentar_lista(caminho, formato, senhas_conhecidas(conn))


def consultar(conn: sqlite3.Connection, chave: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM protecoes WHERE chave = ?", (chave,)).fetchone()


def marcar_protegido(conn: sqlite3.Connection, chave: str, formato: str) -> None:
    """Primeira vez que este conteúdo aparece como protegido (não mexe se já havia um registro — uma tentativa
    de quebra em andamento, ou já aberto, não volta para "protegido")."""
    conn.execute(
        "INSERT INTO protecoes(chave, formato, estado, detectado_em) VALUES (?,?,'protegido',?) "
        "ON CONFLICT(chave) DO NOTHING",
        (chave, formato, now_iso()),
    )


def marcar_aberto(conn: sqlite3.Connection, chave: str, formato: str, senha_id: int) -> None:
    conn.execute(
        "INSERT INTO protecoes(chave, formato, estado, senha_id, detectado_em, tentado_em) "
        "VALUES (?,?,'aberto',?,?,?) "
        "ON CONFLICT(chave) DO UPDATE SET estado='aberto', senha_id=excluded.senha_id, tentado_em=excluded.tentado_em",
        (chave, formato, senha_id, now_iso(), now_iso()),
    )


def marcar_sem_sucesso(conn: sqlite3.Connection, chave: str, formato: str) -> None:
    """Uma ou mais senhas do catálogo foram tentadas de verdade e nenhuma abriu — distinto de "protegido" (que
    também cobre o caso de o catálogo estar vazio, sem nenhuma tentativa real). Nunca derruba "aberto" (corrida
    com outra tentativa que já achou a senha)."""
    conn.execute(
        "INSERT INTO protecoes(chave, formato, estado, detectado_em, tentado_em) VALUES (?,?,'sem_sucesso',?,?) "
        "ON CONFLICT(chave) DO UPDATE SET estado='sem_sucesso', tentado_em=excluded.tentado_em "
        "WHERE protecoes.estado != 'aberto'",
        (chave, formato, now_iso(), now_iso()),
    )


_SQL_IDS_PROTEGIDOS = (
    "SELECT DISTINCT anexo_id FROM extracoes WHERE em_uso = 1 AND status = 'protegido' AND tipo = 'documento'"
)


def anexos_protegidos(conn: sqlite3.Connection, anexo_id: int | None = None) -> list[dict]:
    """Os anexos (PDF/Office, com a ``origem`` dos bytes resolvida): um só, se ``anexo_id`` for dado, senão
    todos os do caso que a última extração marcou como protegidos (tenham ou não senha já aberta)."""
    from kinsight.midia.registro import selecionar

    ids = [anexo_id] if anexo_id is not None else [r[0] for r in conn.execute(_SQL_IDS_PROTEGIDOS)]
    return selecionar(conn, tipos=["documento"], anexos=ids) if ids else []


def contar_pendentes(conn: sqlite3.Connection, chaves: set[str]) -> int:
    """Quantas destas chaves ainda não têm senha conhecida que abriu de verdade — "protegidos" nas prévias de
    ``aplicar_senha``, ``achar_senha`` e ``forcar_senha`` (as três contam do mesmo jeito: um Office/zip cuja senha
    do catálogo já abriu, mas que por não ter leitor de texto continua com ``extracoes.status='protegido'``, não
    entra aqui de novo)."""
    return sum(1 for c in chaves if not ((r := consultar(conn, c)) and r["estado"] == "aberto"))


def situacao_protecao(conn: sqlite3.Connection) -> dict:
    """Quantos conteúdos do caso estão protegidos por senha, por estado (para a Central de processamento; a ação
    de informar senha sempre tenta no caso todo, sem filtro por fonte)."""
    contagem = dict(conn.execute("SELECT estado, COUNT(*) FROM protecoes GROUP BY estado"))
    return {
        "protegidos": contagem.get("protegido", 0),
        "sem_sucesso": contagem.get("sem_sucesso", 0),
        "abertos": contagem.get("aberto", 0),
    }


def listar(conn: sqlite3.Connection) -> list[dict]:
    """Cada anexo protegido por senha, com a senha que o abriu (se alguma): o que a Central mostra em "Ver
    arquivos". O mesmo conteúdo em vários itens aparece uma vez por item; os abertos primeiro."""
    from kinsight.midia.arquivos import chave_do_arquivo

    registros = {
        r["chave"]: r
        for r in conn.execute(
            "SELECT p.chave, p.formato, p.estado, s.senha, s.origem FROM protecoes p "
            "LEFT JOIN senhas s ON s.id = p.senha_id"
        )
    }
    if not registros:
        return []
    saida = []
    for a in conn.execute("SELECT id, audio_id, sha256, nome FROM anexos ORDER BY audio_id, seq"):
        if r := registros.get(chave_do_arquivo(a["sha256"], a["id"])):
            saida.append(
                {
                    "item": a["audio_id"],
                    "anexo_id": a["id"],
                    "nome": a["nome"],
                    "formato": r["formato"],
                    "estado": r["estado"],
                    "senha": r["senha"],
                    "origem": r["origem"],
                }
            )
    return sorted(saida, key=lambda x: x["estado"] != "aberto")
