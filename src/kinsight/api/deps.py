"""Dependências compartilhadas da API: configuração, bancos, usuário, caso e filtros.

O caso de cada requisição vem do cabeçalho ``X-Kinsight-Caso`` (ou do parâmetro ``caso``,
usado por links diretos: player de áudio, downloads e SSE).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request, status
from pydantic import AfterValidator

from kinsight.auth import nivel_acesso, usuario_da_sessao
from kinsight.casos import Caso, CasoErro, ConfigCaso, abrir_caso, ler_config, obter_caso
from kinsight.config import Config, get_config
from kinsight.db import audit, connect
from kinsight.query import HASH_RE, MAX_TEXTO, ROTINA_RE, CombinadoInvalido, Filtros, ler_combinado, ler_pastas
from kinsight.rede.montagem import gravar_mantendo_rede

ROTINA_PADRAO = f"^{ROTINA_RE.pattern}$"

COOKIE = "kinsight_sessao"
CASO_HEADER = "x-kinsight-caso"


def _dia_valido(dia: str | None) -> str | None:
    """Recusa data que tem o formato certo e não existe (31 de fevereiro): sem isto a consulta quebrava com 500."""
    if dia:
        date.fromisoformat(dia)
    return dia


Dia = Annotated[str | None, Query(pattern=r"^\d{4}-\d{2}-\d{2}$"), AfterValidator(_dia_valido)]


def get_cfg() -> Config:
    return get_config()


Cfg = Annotated[Config, Depends(get_cfg)]


def get_inst(cfg: Cfg) -> Iterator[sqlite3.Connection]:
    conn = connect(cfg.instancia_db)
    try:
        yield conn
    finally:
        conn.close()


Inst = Annotated[sqlite3.Connection, Depends(get_inst)]


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def current_user(request: Request, inst: Inst) -> sqlite3.Row:
    u = usuario_da_sessao(inst, request.cookies.get(COOKIE))
    if u is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão expirada ou inexistente.")
    request.state.usuario = u["login"]  # para o log de erros internos
    return u


User = Annotated[sqlite3.Row, Depends(current_user)]


def require(*papeis: str):
    def dep(u: User) -> sqlite3.Row:
        if u["papel"] not in papeis:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta ação.")
        return u

    return Depends(dep)


SoAdmin = require("admin")


# ─── Caso da requisição ──────────────────────────────────────────────────────


def get_caso(
    request: Request,
    inst: Inst,
    _u: User,
    caso: Annotated[str | None, Query(description="Slug do caso (alternativa ao cabeçalho)")] = None,
) -> Caso:
    slug = request.headers.get(CASO_HEADER) or caso
    if not slug:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nenhum caso selecionado.")
    try:
        caso = obter_caso(inst, slug)
    except CasoErro as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    # Sem acesso, o caso "não existe" para o usuário (não revela que ele está na instância).
    nivel = nivel_acesso(inst, _u, caso.id)
    if nivel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Caso não encontrado: {slug}")
    request.state.acesso = nivel
    return caso


CasoAtual = Annotated[Caso, Depends(get_caso)]


def acesso_caso(request: Request, _caso: CasoAtual) -> str:
    """Nível do usuário no caso da requisição: "leitura" ou "escrita"."""
    return request.state.acesso


Acesso = Annotated[str, Depends(acesso_caso)]


def _pode_editar(u: User, acesso: Acesso) -> sqlite3.Row:
    if acesso != "escrita":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Você tem só acesso de leitura a este caso.")
    return u


PodeEditar = Depends(_pode_editar)  # escrita no caso da requisição


def _escreve_em_algum(u: User, inst: Inst) -> sqlite3.Row:
    if (
        u["papel"] != "admin"
        and not inst.execute(
            "SELECT 1 FROM acessos_caso WHERE usuario_id=? AND nivel='escrita' LIMIT 1", (u["id"],)
        ).fetchone()
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para esta ação.")
    return u


EscreveEmAlgum = Depends(_escreve_em_algum)  # ações fora de um caso (navegar nas pastas do servidor)


def get_conn(caso: CasoAtual) -> Iterator[sqlite3.Connection]:
    try:
        conn = abrir_caso(caso)
    except CasoErro as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e
    try:
        yield conn
    finally:
        conn.close()


Conn = Annotated[sqlite3.Connection, Depends(get_conn)]


def get_config_caso(conn: Conn, caso: CasoAtual) -> ConfigCaso:
    return ler_config(conn, caso.nome)


CfgCaso = Annotated[ConfigCaso, Depends(get_config_caso)]


class Auditor:
    """Registra ações do usuário corrente na trilha de auditoria do caso."""

    def __init__(self, request: Request, conn: Conn, u: User):
        self.conn, self.u, self.ip = conn, u, client_ip(request)

    def __call__(self, acao: str, alvo: str | None = None, detalhes: str | None = None) -> None:
        # a rede não lê a auditoria: sem isto, abrir um anexo ou ouvir um áudio a fazia montar de novo
        gravar_mantendo_rede(self.conn, lambda: audit(self.conn, self.u["login"], acao, alvo, detalhes, self.ip))


class AuditorGlobal(Auditor):
    """Ações que não pertencem a um caso (usuários, criação de casos): auditoria da instância."""

    def __init__(self, request: Request, inst: Inst, u: User):
        self.conn, self.u, self.ip = inst, u, client_ip(request)

    def __call__(self, acao: str, alvo: str | None = None, detalhes: str | None = None) -> None:
        audit(self.conn, self.u["login"], acao, alvo, detalhes, self.ip)


Audit = Annotated[Auditor, Depends(Auditor)]
AuditGlobal = Annotated[AuditorGlobal, Depends(AuditorGlobal)]


# ─── Filtros ─────────────────────────────────────────────────────────────────


def lista_int(v: str | None) -> list[int]:
    return [int(x) for x in v.split(",") if x.strip().isdigit()] if v else []


def _lista_str(v: str | None) -> list[str]:
    return [x.strip() for x in v.split(",") if x.strip()] if v else []


def get_filtros(
    conn: Conn,
    contas: Annotated[str | None, Query(description="IDs separados por vírgula")] = None,
    conversas: Annotated[str | None, Query()] = None,
    fontes: Annotated[str | None, Query(description="IDs de fontes separados por vírgula")] = None,
    tipos: Annotated[str | None, Query(description="individual,grupo,lid,…")] = None,
    pastas: Annotated[
        str | None,
        Query(
            max_length=8000,
            description="Pastas dentro das fontes, somadas a fontes (OU): <fonte>:<pasta> (com subpastas) ou "
            "<fonte>=<pasta> (só ela); vírgula entre entradas, cada uma com encodeURIComponent próprio",
        ),
    ] = None,
    itens: Annotated[
        str | None, Query(description="Tipos de item: audio,texto,imagem,video,documento,…,midia_ausente")
    ] = None,
    conteudo: Annotated[str | None, Query(description="Natureza: conversa,email,ligacao,arquivos,fotos,…")] = None,
    de: Dia = None,
    ate: Dia = None,
    q: str | None = None,
    status_transcricao: Annotated[str | None, Query(alias="status")] = None,
    origem: str | None = None,
    dur_min: float | None = None,
    dur_max: float | None = None,
    espelhado: bool | None = None,
    localizado: bool | None = None,
    verificado: bool | None = None,
    relevancia_min: Annotated[int | None, Query(ge=0, le=3)] = None,
    tag: Annotated[str | None, Query(description="Marcadores separados por vírgula (qualquer um)")] = None,
    hora_de: Annotated[int | None, Query(ge=0, le=23)] = None,
    hora_ate: Annotated[int | None, Query(ge=0, le=23)] = None,
    dia_semana: Annotated[
        str | None, Query(pattern=r"^[0-6](,[0-6])*$", description="0=domingo … 6=sábado, vírgula: qualquer um")
    ] = None,
    rotina: Annotated[
        str | None,
        Query(
            max_length=400,
            pattern=ROTINA_PADRAO,
            description='Recortes dia×hora do mapa da Rotina, "dias:de-até;…" (qualquer um deles)',
        ),
    ] = None,
    sha256: Annotated[str | None, Query(pattern=HASH_RE, description="MD5 ou SHA-256 do item ou anexo")] = None,
    llm_rel_min: Annotated[int | None, Query(ge=0, le=3)] = None,
    categoria: Annotated[str | None, Query(max_length=400, description="Categorias da IA (vírgula: qualquer)")] = None,
    triagem: Annotated[
        str | None,
        Query(
            pattern="^(pendente|confirmado|ajustado|descartado)(,(pendente|confirmado|ajustado|descartado))*$",
            description="Decisão da triagem, vírgula: qualquer uma",
        ),
    ] = None,
    analisado: bool | None = None,
    entidade: Annotated[int | None, Query(description="Áudios que citam a entidade ou com ela conversam")] = None,
    identificador: Annotated[
        str | None, Query(max_length=300, description="Itens que citam o identificador, como tipo:valor normalizado")
    ] = None,
    com_midia: Annotated[bool | None, Query(description="Com texto extraído das mídias anexadas")] = None,
    voz_remetente: Annotated[
        str | None, Query(pattern="^(confere|diverge)$", description="Voz igual (ou diferente) à do remetente")
    ] = None,
    transcricao_manual: Annotated[bool | None, Query(description="Com transcrição do analista")] = None,
    compartilhado: Annotated[
        bool | None, Query(description="Arquivo do Drive com link público ou compartilhado com pessoas ou grupos")
    ] = None,
    apagado: Annotated[bool | None, Query(description="Apagado no aparelho (recuperado pela extração)")] = None,
    so_miniatura: Annotated[
        bool | None, Query(description="Só a miniatura veio no backup do WhatsApp (false: sem essas miniaturas)")
    ] = None,
    remetentes: Annotated[
        str | None, Query(max_length=4000, description="Chaves dos remetentes ou titular (vírgula: qualquer um)")
    ] = None,
    com_remetente: Annotated[bool | None, Query(description="Tem remetente (ou é do titular)")] = None,
    com_tag: Annotated[bool | None, Query(description="Tem algum marcador")] = None,
    com_relevancia: Annotated[bool | None, Query(description="O analista deu relevância")] = None,
    possivel_menor: Annotated[
        str | None, Query(description="Prioridade de revisão: marcado, sem_marca, nao_avaliado (vírgula)")
    ] = None,
    na_imagem: Annotated[
        str | None, Query(description="A IA de visão viu na mídia (arma,droga,…; vírgula: qualquer uma)")
    ] = None,
    tipo_imagem: Annotated[
        str | None, Query(description="Tipo de imagem dado pela IA de visão (foto,captura_de_tela,…; vírgula)")
    ] = None,
    e_na_imagem: Annotated[str | None, Query(description="Na imagem: tem que ter cada um (vírgula)")] = None,
    e_tipo_imagem: Annotated[str | None, Query(description="Tipo de imagem: tem que ter cada um (vírgula)")] = None,
    e_categoria: Annotated[
        str | None, Query(max_length=400, description="Categorias da IA: tem que ter cada uma (vírgula)")
    ] = None,
    e_tag: Annotated[str | None, Query(description="Marcadores: tem que ter cada um (vírgula)")] = None,
    e_lugar_reconhecido: Annotated[
        str | None, Query(max_length=4000, description="Lugares reconhecidos: tem que ter cada um (vírgula)")
    ] = None,
    nao_na_imagem: Annotated[str | None, Query(description="Na imagem: não pode ter nenhum (vírgula)")] = None,
    nao_tipo_imagem: Annotated[str | None, Query(description="Tipo de imagem: não pode ter nenhum (vírgula)")] = None,
    nao_categoria: Annotated[
        str | None, Query(max_length=400, description="Categorias da IA: não pode ter nenhuma (vírgula)")
    ] = None,
    nao_tag: Annotated[str | None, Query(description="Marcadores: não pode ter nenhum (vírgula)")] = None,
    nao_lugar_reconhecido: Annotated[
        str | None, Query(max_length=4000, description="Lugares reconhecidos: não pode ter nenhum (vírgula)")
    ] = None,
    nao_itens: Annotated[str | None, Query(description="Tipos de item que ficam de fora (vírgula)")] = None,
    categoria_gmail: Annotated[
        str | None, Query(max_length=200, description="Categorias do Gmail ou Enviados (vírgula: qualquer uma)")
    ] = None,
    atividade: Annotated[
        str | None,
        Query(max_length=200, description="Minha Atividade do Google: grupos da ação (vírgula: qualquer um)"),
    ] = None,
    lugar_consultado: Annotated[bool | None, Query(description="Atividade do Google com um lugar consultado")] = None,
    lugar_reconhecido: Annotated[
        str | None,
        Query(max_length=4000, description="Google Fotos: lugares reconhecidos na imagem (vírgula: qualquer um)"),
    ] = None,
    com_lugar_reconhecido: Annotated[
        bool | None, Query(description="Google Fotos: com lugar reconhecido na imagem (palpite, não localização)")
    ] = None,
    fora_da_triagem: Annotated[
        bool, Query(description="Sem análise de texto ou com relevância < 2 (não aparece na Triagem)")
    ] = False,
    rostos: Annotated[
        str | None, Query(max_length=600, description="Filtro por rosto: ids de buscas (vírgula: qualquer uma)")
    ] = None,
    e_rostos: Annotated[
        str | None, Query(max_length=600, description="Filtro por rosto: tem que ter cada um (ids de buscas)")
    ] = None,
    pendente: Annotated[
        str | None,
        Query(
            pattern="^(transcricao|midia|texto_imagens|texto_documentos|fala_videos|descricao|classificacao)$",
            description="Só os itens que faltam nesta etapa da central de processamento",
        ),
    ] = None,
    duplicatas: Annotated[
        str,
        Query(
            pattern="^(ocultar|so|todas)$",
            description="Mesma mensagem em mais de uma fonte: ocultar (cada uma uma vez), só as duplicatas ou todas",
        ),
    ] = "ocultar",
    combinado: Annotated[
        str | None,
        Query(max_length=MAX_TEXTO, description="Filtro combinado: E/OU/NÃO entre blocos de filtros (JSON)"),
    ] = None,
) -> Filtros:
    expressao = None
    if combinado:
        try:
            expressao = ler_combinado(combinado)
        except CombinadoInvalido as e:
            raise HTTPException(422, str(e)) from None
    try:
        lista_pastas = ler_pastas(pastas or "")
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    ids = None
    if pendente:
        from kinsight.processamento import pendentes

        ids = pendentes(conn, pendente, lista_int(conversas) or None)
    return Filtros(
        contas=lista_int(contas),
        conversas=lista_int(conversas),
        fontes=lista_int(fontes),
        pastas=lista_pastas,
        tipos_conversa=_lista_str(tipos),
        tipos_item=_lista_str(itens),
        conteudo=_lista_str(conteudo),
        de=de,
        ate=ate,
        q=q or None,
        status=_lista_str(status_transcricao),
        origem=_lista_str(origem),
        duracao_min=dur_min,
        duracao_max=dur_max,
        espelhado=espelhado,
        localizado=localizado,
        verificado=verificado,
        relevancia_min=relevancia_min,
        tag=_lista_str(tag),
        hora_de=hora_de,
        hora_ate=hora_ate,
        dia_semana=lista_int(dia_semana),
        rotina=rotina,
        sha256=sha256,
        llm_rel_min=llm_rel_min,
        categoria=_lista_str(categoria),
        triagem=_lista_str(triagem),
        categoria_gmail=_lista_str(categoria_gmail),
        atividade=_lista_str(atividade),
        lugar_consultado=lugar_consultado,
        lugar_reconhecido=_lista_str(lugar_reconhecido),
        com_lugar_reconhecido=com_lugar_reconhecido,
        analisado=analisado,
        entidade=entidade,
        identificador=identificador,
        com_midia=com_midia,
        voz_remetente=voz_remetente,
        transcricao_manual=transcricao_manual,
        compartilhado=compartilhado,
        apagado=apagado,
        so_miniatura=so_miniatura,
        remetentes=_lista_str(remetentes),
        com_remetente=com_remetente,
        com_tag=com_tag,
        com_relevancia=com_relevancia,
        na_imagem=_lista_str(na_imagem),
        possivel_menor=_lista_str(possivel_menor),
        tipo_imagem=_lista_str(tipo_imagem),
        e_na_imagem=_lista_str(e_na_imagem),
        e_tipo_imagem=_lista_str(e_tipo_imagem),
        e_categoria=_lista_str(e_categoria),
        e_tag=_lista_str(e_tag),
        e_lugar_reconhecido=_lista_str(e_lugar_reconhecido),
        nao_na_imagem=_lista_str(nao_na_imagem),
        nao_tipo_imagem=_lista_str(nao_tipo_imagem),
        nao_categoria=_lista_str(nao_categoria),
        nao_tag=_lista_str(nao_tag),
        nao_lugar_reconhecido=_lista_str(nao_lugar_reconhecido),
        nao_itens=_lista_str(nao_itens),
        fora_da_triagem=fora_da_triagem,
        rostos=lista_int(rostos),
        e_rostos=lista_int(e_rostos),
        ids=ids,
        duplicatas=None if duplicatas == "todas" else duplicatas,
        combinado=expressao,
    )


Filt = Annotated[Filtros, Depends(get_filtros)]
