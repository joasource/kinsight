"""Registro de casos. Cada caso tem a própria pasta e o próprio banco (``<pasta>/caso.db``).

O banco da instância (``data/instancia.db``) guarda usuários, sessões, a lista de casos e a
fila de tarefas. Uma pasta de caso é autossuficiente: pode ser copiada, arquivada ou anexada
em outra instalação com ``kinsight caso anexar``.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import threading
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from kinsight.auth import esquecer_caso
from kinsight.config import Config
from kinsight.db import audit, connect, copia_seguranca, get_meta, init_db, init_instancia, now_iso, set_meta

ARQUIVO_DB = "caso.db"


class CasoErro(Exception):
    """Erro de uso (caso inexistente, pasta ocupada…) com mensagem para o usuário."""


class Categoria(BaseModel):
    chave: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_]+$")
    descricao: str = Field(min_length=1, max_length=300)


CATEGORIAS_PADRAO = [
    Categoria(chave="dinheiro_especie", descricao="Dinheiro vivo: contagem, guarda, transporte, entrega ou coleta"),
    Categoria(
        chave="movimentacao_financeira",
        descricao="Pix, transferências, depósitos, boletos, contas bancárias, maquininhas, cripto",
    ),
    Categoria(chave="patrimonio", descricao="Imóveis, veículos, empresas, bens de valor, compra e venda"),
    Categoria(
        chave="ocultacao",
        descricao="Laranjas, empresas de fachada, notas frias, contratos simulados, "
        "fracionamento de valores, bens em nome de terceiros",
    ),
    Categoria(chave="drogas", descricao="Entorpecentes: compra, venda, preço, quantidade, pontos, fornecedores"),
    Categoria(chave="armas", descricao="Armas, munições, acessórios"),
    Categoria(chave="violencia_ameaca", descricao="Ameaças, cobranças violentas, agressões, homicídios"),
    Categoria(chave="logistica", descricao="Encontros, entregas, rotas, horários e locais combinados"),
    Categoria(chave="organizacao", descricao="Hierarquia, funções, ordens, divisão de lucros, recrutamento"),
    Categoria(
        chave="contravigilancia",
        descricao="Preocupação com polícia, grampo, apagar mensagens, trocar telefone, linguagem cifrada",
    ),
    Categoria(chave="justica_prisao", descricao="Prisões, processos, advogados, audiências, tornozeleira"),
]

# Nome de exibição das categorias padrão (as chaves não têm acento).
ROTULO_CATEGORIA = {
    "dinheiro_especie": "Dinheiro em espécie",
    "movimentacao_financeira": "Movimentação financeira",
    "patrimonio": "Patrimônio",
    "ocultacao": "Ocultação",
    "drogas": "Drogas",
    "armas": "Armas",
    "violencia_ameaca": "Violência e ameaça",
    "logistica": "Logística",
    "organizacao": "Organização",
    "contravigilancia": "Contravigilância",
    "justica_prisao": "Justiça e prisão",
}


def rotulo_categoria(chave: str) -> str:
    return ROTULO_CATEGORIA.get(chave) or (chave.replace("_", " ").capitalize())


def fuso_valido(v: str) -> str:
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(f"Fuso horário desconhecido: {v}") from e
    return v


class ConfigCaso(BaseModel):
    """Parâmetros de um caso, guardados no banco do próprio caso."""

    nome: str = Field(min_length=1, max_length=120)
    descricao: str | None = Field(default=None, max_length=2000)
    timezone: str = "America/Sao_Paulo"
    sessao_gap_minutos: int = Field(
        default=60, ge=1, le=24 * 60, description="Intervalo sem áudios que abre uma nova sessão de conversa."
    )
    confianca_baixa: float = Field(
        default=0.5, ge=0, le=1, description="Abaixo deste valor a transcrição é marcada como duvidosa."
    )
    # ─── análise por LLM ─────────────────────────────────────────────────────
    briefing: str | None = Field(
        default=None,
        max_length=20000,
        description="Objetivo da investigação, investigados, apelidos, fatos conhecidos.",
    )
    categorias: list[Categoria] = Field(default_factory=lambda: list(CATEGORIAS_PADRAO), max_length=40)
    glossario_na_analise: bool = Field(
        default=False,
        description="Envia à IA, na análise por LLM, os termos confirmados do glossário do caso (só nos "
        "trechos em que aparecem). Ligue depois de conferir o efeito num experimento da "
        "calibração.",
    )
    glossario_na_transcricao: bool = Field(
        default=False,
        description="O Whisper recebe a grafia dos nomes dos investigados, dos termos confirmados do "
        "glossário e dos apelidos confirmados em Pessoas (só as palavras, até ~200 tokens). "
        "Gera uma versão à parte (…:glossario): compare às cegas antes de adotar.",
    )
    llm_perfil: str | None = Field(
        default=None, max_length=60, description="Perfil de LLM padrão do caso (vazio: o perfil ativo da instalação)."
    )
    autorizacao_llm_externo: str | None = Field(
        default=None,
        max_length=2000,
        description="Registro da autorização para enviar conteúdo do caso a provedor externo (quem autorizou, "
        "documento, data). Vazio: só provedores locais.",
    )
    autorizacao_entre_casos: str | None = Field(
        default=None,
        max_length=2000,
        description="Registro da autorização para comparar este caso com outros (quem autorizou, documento, data). "
        "Vazio: o caso não entra no cruzamento entre casos.",
    )
    # ─── relatório (capa) ────────────────────────────────────────────────────
    orgao: str | None = Field(default=None, max_length=200, description="Órgão ou unidade responsável.")
    procedimento: str | None = Field(
        default=None, max_length=200, description="Número do procedimento (inquérito, IPL, processo)."
    )
    responsavel: str | None = Field(default=None, max_length=200, description="Responsável pelo relatório.")
    numero_relatorio: str | None = Field(default=None, max_length=60, description="Número do relatório.")
    operacao: str | None = Field(default=None, max_length=200, description="Nome da operação.")
    autos: str | None = Field(default=None, max_length=300, description="Autos judiciais.")
    destinatario: str | None = Field(default=None, max_length=300, description="A quem o relatório se destina.")
    cabecalho_relatorio: str | None = Field(
        default=None, max_length=600, description="Linhas do cabeçalho abaixo do órgão (unidade, endereço)."
    )
    introducao: str | None = Field(
        default=None, max_length=10000, description="Introdução do relatório: objeto e contexto. Vazio: texto padrão."
    )
    conclusao: str | None = Field(
        default=None, max_length=10000, description="Conclusão do relatório, escrita pelo analista."
    )
    # ─── saídas ──────────────────────────────────────────────────────────────
    pasta_saida: str | None = Field(
        default=None,
        max_length=1000,
        description="Pasta (no servidor) onde gravar relatórios, pacotes do leitor, exportações e pacotes do caso. "
        "Vazio: a pasta exports/ do caso.",
    )

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str) -> str:
        return fuso_valido(v)

    @field_validator("pasta_saida")
    @classmethod
    def _pasta_saida(cls, v: str | None) -> str | None:
        return normalizar_pasta_saida(v)


def normalizar_pasta_saida(v: str | None) -> str | None:
    """Pasta de saída digitada: vazio vira ``None``; o resto precisa ser caminho absoluto (e sai normalizado)."""
    v = (v or "").strip()
    if not v:
        return None
    if not os.path.isabs(v):
        raise ValueError("A pasta de saída precisa ser um caminho absoluto (ex.: /dados/saidas/caso-x).")
    return os.path.normpath(v)


@dataclass
class Caso:
    id: int
    slug: str
    nome: str
    descricao: str | None
    pasta: Path
    arquivado: bool
    criado_em: str
    criado_por: str | None

    @property
    def db_path(self) -> Path:
        return self.pasta / ARQUIVO_DB

    @property
    def dir_exports(self) -> Path:
        return self.pasta / "exports"

    @property
    def dir_backups(self) -> Path:
        return self.pasta / "backups"

    def publico(self) -> dict:
        return {
            "id": self.id,
            "slug": self.slug,
            "nome": self.nome,
            "descricao": self.descricao,
            "pasta": str(self.pasta),
            "arquivado": self.arquivado,
            "criado_em": self.criado_em,
            "criado_por": self.criado_por,
        }


def _caso(row: sqlite3.Row) -> Caso:
    return Caso(
        id=row["id"],
        slug=row["slug"],
        nome=row["nome"],
        descricao=row["descricao"],
        pasta=Path(row["pasta"]),
        arquivado=bool(row["arquivado"]),
        criado_em=row["criado_em"],
        criado_por=row["criado_por"],
    )


def slugify(texto: str) -> str:
    s = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:48].strip("-") or "caso"


def _privado(pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(pasta, 0o700)


# ─── Instância ───────────────────────────────────────────────────────────────


def abrir_instancia(cfg: Config) -> sqlite3.Connection:
    _privado(cfg.dir_dados)
    conn = connect(cfg.instancia_db)
    init_instancia(conn)
    migrar_legado(cfg, conn)
    return conn


def listar_casos(inst: sqlite3.Connection, incluir_arquivados: bool = True) -> list[Caso]:
    sql = "SELECT * FROM casos" + ("" if incluir_arquivados else " WHERE arquivado = 0") + " ORDER BY nome"
    return [_caso(r) for r in inst.execute(sql)]


def obter_caso(inst: sqlite3.Connection, slug: str) -> Caso:
    row = inst.execute("SELECT * FROM casos WHERE slug = ?", (slug,)).fetchone()
    if row is None:
        raise CasoErro(f"Caso não encontrado: {slug}")
    return _caso(row)


def caso_padrao(inst: sqlite3.Connection) -> str | None:
    return get_meta(inst, "caso_padrao")


def definir_caso_padrao(inst: sqlite3.Connection, slug: str) -> None:
    obter_caso(inst, slug)
    set_meta(inst, "caso_padrao", slug)
    inst.commit()


def resolver_caso(inst: sqlite3.Connection, slug: str | None = None) -> Caso:
    """Caso explícito → variável KINSIGHT_CASO → caso padrão → único caso ativo."""
    slug = slug or os.environ.get("KINSIGHT_CASO") or caso_padrao(inst)
    if slug:
        return obter_caso(inst, slug)
    ativos = listar_casos(inst, incluir_arquivados=False)
    if len(ativos) == 1:
        return ativos[0]
    if not ativos:
        raise CasoErro('Nenhum caso cadastrado. Crie um: kinsight caso criar "Nome do caso"')
    raise CasoErro("Há vários casos; escolha com --caso <slug> ou defina o padrão com: kinsight caso usar <slug>")


def _slug_livre(inst: sqlite3.Connection, base: str) -> str:
    slug, n = base, 2
    while inst.execute("SELECT 1 FROM casos WHERE slug = ?", (slug,)).fetchone():
        slug, n = f"{base}-{n}", n + 1
    return slug


def _registrar(inst: sqlite3.Connection, slug: str, cc: ConfigCaso, pasta: Path, usuario: str | None) -> Caso:
    if inst.execute("SELECT 1 FROM casos WHERE pasta = ?", (str(pasta),)).fetchone():
        raise CasoErro(f"Esta pasta já pertence a um caso cadastrado: {pasta}")
    inst.execute(
        "INSERT INTO casos(slug, nome, descricao, pasta, criado_em, criado_por) VALUES (?,?,?,?,?,?)",
        (slug, cc.nome, cc.descricao, str(pasta), now_iso(), usuario),
    )
    inst.commit()
    return obter_caso(inst, slug)


def fuso_instancia(cfg: Config, inst: sqlite3.Connection) -> str:
    """Fuso de exibição do que não pertence a um caso (auditoria da instância, usuários, tarefas) e
    padrão dos casos novos. Editável na Administração; sem definição, o ``caso.timezone`` do config.yaml."""
    return get_meta(inst, "fuso") or cfg.caso.timezone


def definir_fuso_instancia(
    cfg: Config, inst: sqlite3.Connection, fuso: str, usuario: str | None, ip: str | None = None
) -> tuple[str, str]:
    """Grava o fuso da instalação; devolve (antes, depois)."""
    antes = fuso_instancia(cfg, inst)
    fuso_valido(fuso)
    if fuso != antes:
        set_meta(inst, "fuso", fuso)
        inst.commit()
        audit(inst, usuario, "fuso_instancia", fuso, json.dumps({"antes": antes, "depois": fuso}), ip=ip)
    return antes, fuso


def criar_caso(
    cfg: Config,
    inst: sqlite3.Connection,
    nome: str,
    *,
    pasta: Path | None = None,
    descricao: str | None = None,
    timezone: str | None = None,
    usuario: str | None = None,
    ip: str | None = None,
) -> Caso:
    cc = ConfigCaso(
        nome=nome.strip(),
        descricao=descricao,
        timezone=timezone or fuso_instancia(cfg, inst),
        sessao_gap_minutos=cfg.ingestao.sessao_gap_minutos,
        confianca_baixa=cfg.ingestao.confianca_baixa,
    )
    slug = _slug_livre(inst, slugify(cc.nome))
    pasta = (pasta or cfg.dir_casos / slug).expanduser().resolve()
    if (pasta / ARQUIVO_DB).exists():
        raise CasoErro(f"Já existe um caso em {pasta}. Para registrá-lo, use: kinsight caso anexar {pasta}")
    if pasta.exists() and any(pasta.iterdir()):
        raise CasoErro(f"A pasta {pasta} não está vazia. Escolha uma pasta nova ou vazia.")
    _privado(pasta)
    conn = connect(pasta / ARQUIVO_DB)
    try:
        init_db(conn)
        salvar_config(conn, cc)
        set_meta(conn, "criado_em", now_iso())
        set_meta(conn, "pasta_caso", str(pasta))
        conn.commit()
    finally:
        conn.close()
    caso = _registrar(inst, slug, cc, pasta, usuario)
    audit(inst, usuario or "cli", "caso_criar", slug, str(pasta), ip)
    return caso


def anexar_caso(inst: sqlite3.Connection, pasta: Path, *, usuario: str | None = None, ip: str | None = None) -> Caso:
    """Registra uma pasta de caso já existente (copiada de outra instalação, restaurada…).

    Se a pasta mudou de lugar, os caminhos das mídias gravados no banco são ajustados para ela.
    """
    from kinsight.export.pacote_caso import ajustar_pasta

    pasta = pasta.expanduser().resolve()
    if not (pasta / ARQUIVO_DB).is_file():
        raise CasoErro(f"{pasta} não contém um {ARQUIVO_DB}.")
    if inst.execute("SELECT 1 FROM casos WHERE pasta = ?", (str(pasta),)).fetchone():
        raise CasoErro(f"Esta pasta já pertence a um caso cadastrado: {pasta}")
    conn = connect(pasta / ARQUIVO_DB)
    try:
        init_db(conn)
        ajustar_pasta(conn, pasta)
        cc = ler_config(conn, padrao_nome=pasta.name)
        if cc.autorizacao_entre_casos:  # valia na instalação de origem: aqui precisa ser registrada de novo
            cc.autorizacao_entre_casos = None
            salvar_config(conn, cc)
            alterado = json.dumps({"autorizacao_entre_casos": None})
            audit(conn, usuario or "cli", "caso_configurar", pasta.name, alterado, ip)
    finally:
        conn.close()
    caso = _registrar(inst, _slug_livre(inst, slugify(cc.nome)), cc, pasta, usuario)
    audit(inst, usuario or "cli", "caso_anexar", caso.slug, str(pasta), ip)
    return caso


def criar_caso_para_pacote(
    cfg: Config,
    inst: sqlite3.Connection,
    arquivo: str | Path,
    *,
    pasta_mae: Path | None = None,
    usuario: str | None = None,
    ip: str | None = None,
) -> Caso:
    """Caso novo e vazio, com o nome do caso do pacote, que recebe a importação (tarefa no próprio caso)."""
    from kinsight.export.pacote_caso import ler_pacote

    try:
        meta = ler_pacote(arquivo)
    except (ValueError, OSError) as e:
        raise CasoErro(str(e)) from e
    nome = (meta.get("caso") or {}).get("nome") or Path(arquivo).name
    pasta = None
    if pasta_mae:
        mae = Path(pasta_mae).expanduser()
        if not mae.is_absolute() or not mae.is_dir():
            raise CasoErro(f"Pasta inexistente: {pasta_mae}")
        pasta = mae / _slug_livre(inst, slugify(nome))
    return criar_caso(
        cfg, inst, nome, pasta=pasta, descricao=(meta.get("caso") or {}).get("descricao"), usuario=usuario, ip=ip
    )


def descartar_caso_novo(inst: sqlite3.Connection, caso: Caso) -> None:
    """Desfaz ``criar_caso_para_pacote`` quando a importação nem chegou a começar (pasta só com o banco)."""
    inst.execute("DELETE FROM casos WHERE id = ?", (caso.id,))
    esquecer_caso(inst, caso.slug)
    inst.commit()
    if caso.pasta.is_dir() and all(p.name.startswith(ARQUIVO_DB) for p in caso.pasta.iterdir()):
        for p in caso.pasta.iterdir():
            p.unlink()
        caso.pasta.rmdir()


def arquivar_caso(inst: sqlite3.Connection, slug: str, arquivado: bool = True) -> None:
    obter_caso(inst, slug)
    inst.execute("UPDATE casos SET arquivado = ? WHERE slug = ?", (int(arquivado), slug))
    if arquivado and caso_padrao(inst) == slug:
        inst.execute("DELETE FROM meta WHERE chave = 'caso_padrao'")
    inst.commit()


# Casos sendo movidos para outra pasta (neste processo): ninguém abre o banco até a mudança terminar.
_movendo: set[int] = set()
_trava_movendo = threading.Lock()


@contextlib.contextmanager
def caso_bloqueado(caso_id: int):
    with _trava_movendo:
        _movendo.add(caso_id)
    try:
        yield
    finally:
        with _trava_movendo:
            _movendo.discard(caso_id)


def abrir_caso(caso: Caso) -> sqlite3.Connection:
    with _trava_movendo:
        if caso.id in _movendo:
            raise CasoErro("O caso está sendo movido para outra pasta. Aguarde o fim da cópia.")
    if not caso.db_path.is_file():
        raise CasoErro(f"Banco do caso não encontrado em {caso.db_path} (pasta movida ou disco desconectado?)")
    conn = connect(caso.db_path)
    init_db(conn)
    return conn


def abrir_caso_leitura(caso: Caso) -> sqlite3.Connection:
    """Só leitura e **sem migrar**: para consultar vários casos de uma vez sem subir o esquema de nenhum. O banco pode
    estar numa versão antiga; quem consulta não pode contar com as tabelas novas."""
    with _trava_movendo:
        if caso.id in _movendo:
            raise CasoErro("O caso está sendo movido para outra pasta. Aguarde o fim da cópia.")
    if not caso.db_path.is_file():
        raise CasoErro(f"Banco do caso não encontrado em {caso.db_path} (pasta movida ou disco desconectado?)")
    conn = sqlite3.connect(f"{caso.db_path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


# ─── Configuração do caso ────────────────────────────────────────────────────


def pasta_saida(caso: Caso, cc: ConfigCaso, escolhida: str | None = None) -> Path:
    """Onde gravar as saídas do caso: a pasta escolhida para esta geração (se houver), a das configurações do caso
    ou ``exports/`` do caso."""
    if escolhida:
        return Path(escolhida)
    return Path(cc.pasta_saida) if cc.pasta_saida else caso.dir_exports


def pastas_saida(caso: Caso, cc: ConfigCaso) -> list[Path]:
    """A pasta de saída atual e a padrão (o que foi gerado antes de trocar a pasta continua listado)."""
    return list(dict.fromkeys([pasta_saida(caso, cc), caso.dir_exports]))


def conferir_pasta_saida(v: str | None) -> None:
    """Cria a pasta escolhida, se preciso, e confere se o servidor consegue gravar nela."""
    if not v:
        return
    p = Path(v)
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise ValueError(f"Não foi possível criar a pasta de saída {p}: {e.strerror or e}") from e
    if not os.access(p, os.W_OK | os.X_OK):
        raise ValueError(f"O servidor não tem permissão para gravar em {p}.")


def ler_config(conn: sqlite3.Connection, padrao_nome: str = "Caso sem nome") -> ConfigCaso:
    bruto = get_meta(conn, "config")
    dados = json.loads(bruto) if bruto else {}
    dados.setdefault("nome", padrao_nome)
    if "timezone" not in dados and get_meta(conn, "timezone"):
        dados["timezone"] = get_meta(conn, "timezone")
    return ConfigCaso.model_validate(dados)


def salvar_config(conn: sqlite3.Connection, cc: ConfigCaso) -> None:
    set_meta(conn, "config", cc.model_dump_json())
    conn.commit()


def atualizar_config(
    inst: sqlite3.Connection,
    caso: Caso,
    conn: sqlite3.Connection,
    mudancas: dict,
    usuario: str | None,
    ip: str | None = None,
) -> tuple[ConfigCaso, list[str]]:
    """Aplica mudanças; devolve a nova configuração e os campos que exigem reprocessamento."""
    atual = ler_config(conn, caso.nome)
    nova = ConfigCaso.model_validate(atual.model_dump() | mudancas)
    if nova.pasta_saida != atual.pasta_saida:
        conferir_pasta_saida(nova.pasta_saida)
    salvar_config(conn, nova)
    if (nova.nome, nova.descricao) != (atual.nome, atual.descricao):
        inst.execute("UPDATE casos SET nome = ?, descricao = ? WHERE id = ?", (nova.nome, nova.descricao, caso.id))
        inst.commit()
    alterados = {k: v for k, v in nova.model_dump().items() if getattr(atual, k) != v}
    if alterados:
        audit(conn, usuario, "caso_configurar", caso.slug, json.dumps(alterados, ensure_ascii=False), ip)
    reprocessar = [k for k in ("timezone", "sessao_gap_minutos", "confianca_baixa") if k in alterados]
    return nova, reprocessar


# ─── Migração da Etapa 1 (banco único) ───────────────────────────────────────


def migrar_legado(cfg: Config, inst: sqlite3.Connection) -> Caso | None:
    """Converte ``data/kinsight.db`` (instalação de caso único) no primeiro caso registrado.

    Usuários e sessões vão para o banco da instância; o acervo vai para
    ``data/casos/<slug>/caso.db``. O arquivo antigo é mantido, renomeado, como cópia de segurança.
    """
    legado = cfg.db_legado
    if not legado.is_file() or inst.execute("SELECT count(*) FROM casos").fetchone()[0]:
        return None
    antigo = connect(legado)
    try:
        tabelas = {r[0] for r in antigo.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "audios" not in tabelas:
            return None
        niveis: dict[str, str] = {}  # login → acesso ao caso migrado (papéis antigos)
        if "usuarios" in tabelas:
            for u in antigo.execute("SELECT * FROM usuarios"):
                if u["papel"] != "admin":
                    niveis[u["login"]] = "escrita" if u["papel"] == "analista" else "leitura"
                inst.execute(
                    "INSERT OR IGNORE INTO usuarios(login, nome, senha_hash, papel, ativo, criado_em) "
                    "VALUES (?,?,?,?,?,?)",
                    (
                        u["login"],
                        u["nome"],
                        u["senha_hash"],
                        "admin" if u["papel"] == "admin" else "usuario",
                        u["ativo"],
                        u["criado_em"],
                    ),
                )
            inst.commit()
        cc = ConfigCaso(
            nome=cfg.caso.nome,
            timezone=get_meta(antigo, "timezone") or cfg.caso.timezone,
            sessao_gap_minutos=cfg.ingestao.sessao_gap_minutos,
            confianca_baixa=cfg.ingestao.confianca_baixa,
        )
        slug = _slug_livre(inst, slugify(cc.nome))
        pasta = (cfg.dir_casos / slug).resolve()
        _privado(pasta)
        copia_seguranca(antigo, pasta / ARQUIVO_DB)
    finally:
        antigo.close()
    conn = connect(pasta / ARQUIVO_DB)
    try:
        init_db(conn)  # migra o esquema v1 → atual (com cópia de segurança)
        salvar_config(conn, cc)
    finally:
        conn.close()
    caso = _registrar(inst, slug, cc, pasta, "migracao")
    for login, nivel in niveis.items():
        inst.execute(
            "INSERT OR IGNORE INTO acessos_caso(usuario_id, caso_id, nivel, concedido_por, concedido_em) "
            "SELECT id, ?, ?, 'migracao', ? FROM usuarios WHERE login = ? AND papel <> 'admin'",
            (caso.id, nivel, now_iso(), login),
        )
    set_meta(inst, "caso_padrao", slug)
    inst.commit()
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    for sufixo in ("", "-wal", "-shm"):
        p = Path(str(legado) + sufixo)
        if p.exists():
            p.rename(p.with_name(f"{p.name}.migrado-{marca}"))
    audit(inst, "migracao", "caso_migrar_legado", slug, str(legado))
    return caso
