"""Coleta de tudo o que o relatório precisa do caso, antes de escrever o DOCX e o XLSX."""

from __future__ import annotations

import sqlite3

from kinsight.casos import ConfigCaso
from kinsight.pipeline.conteudo import com_mensagens

from .analise import _ajustes, _contas, _marcados, _ordem_marcados, _pessoas, _rostos, _sintese
from .base import (
    CONTEXTO,
    ESTADOS_APAGADO,
    MAX_TEXTO_CONTEXTO,
    ROTULO_DECODIFICADOR,
    ROTULO_ESTADO,
    ROTULO_VINCULO,
    Dados,
    _no_filtro,
    _valor_id,
    apagado,
    nome_conta,
    partes_texto,
    rotulo_fato,
    texto_ajustes,
)
from .mensagens import (
    _anexos,
    _audios,
    _conteudo,
    _contexto,
    _destinatarios_email,
    _itens_mensagens,
    _nomes_do_aparelho,
    _quadros,
)
from .origem import TELEMATICOS, arquivos_entregues, onde_no_zip, referencia_origem
from .procedencia import _CONV_ATIVA, _DOSSIE_ATIVO, _google, _procedencia

__all__ = [
    "CONTEXTO",
    "ESTADOS_APAGADO",
    "MAX_TEXTO_CONTEXTO",
    "ROTULO_DECODIFICADOR",
    "ROTULO_ESTADO",
    "ROTULO_VINCULO",
    "TELEMATICOS",
    "_CONV_ATIVA",
    "_DOSSIE_ATIVO",
    "Dados",
    "_ajustes",
    "_anexos",
    "_audios",
    "_contas",
    "_conteudo",
    "_contexto",
    "_destinatarios_email",
    "_google",
    "_itens_mensagens",
    "_marcados",
    "_no_filtro",
    "_nomes_do_aparelho",
    "_ordem_marcados",
    "_pessoas",
    "_procedencia",
    "_quadros",
    "_rostos",
    "_sintese",
    "_valor_id",
    "apagado",
    "arquivos_entregues",
    "coletar",
    "nome_conta",
    "onde_no_zip",
    "partes_texto",
    "referencia_origem",
    "rotulo_fato",
    "texto_ajustes",
]


def coletar(
    conn: sqlite3.Connection,
    config: ConfigCaso,
    caso: str,
    *,
    conversas: list[int] | None = None,
    so_revisado: bool = False,
    marcar_ajustes: bool = True,
    anexo_ajustes: bool = True,
    marcadores: list[str] | None = None,
    so_marcadores: bool = False,
    previa: bool = False,
) -> Dados:
    """``previa``: só o que as contagens da janela do relatório usam. Montar tudo levava minutos num caso
    de centenas de milhares de itens (visão geral do painel e cruzamento das fontes), a cada opção marcada."""
    if so_marcadores and not marcadores:
        raise ValueError("Escolha ao menos um marcador para o relatório só com os itens marcados.")
    d = Dados(
        config=config,
        caso=caso,
        so_revisado=so_revisado,
        conversas_filtro=list(conversas or []),
        marcar_ajustes=marcar_ajustes,
        anexo_ajustes=anexo_ajustes,
        mensagens=com_mensagens(conn),
        so_marcadores=so_marcadores,
    )
    citados: set[int] = set()
    marcados = _marcados(conn, d, marcadores or [])
    citados.update(i for ids in marcados.values() for i in ids)
    if not so_marcadores:
        _sintese(conn, d, citados)
        from kinsight import identificadores

        d.identificadores = identificadores.confirmados(conn, d.conversas_filtro or None)
        citados.update(i for x in d.identificadores for i in x["itens_ids"])
    _pessoas(conn, d)
    d.audios = _audios(conn, citados)
    if d.mensagens:
        _itens_mensagens(conn, d.audios)
        _nomes_do_aparelho(conn, d)
    _ordem_marcados(d, marcados)
    if previa:
        return d
    _contas(conn, d)
    _procedencia(conn, d)
    from kinsight.export.google_cadastral import para_relatorio as cadastral

    d.cadastral = cadastral(conn, caso)  # entra também no modo só marcadores: é material examinado
    _rostos(conn, d)
    if marcar_ajustes or anexo_ajustes:
        _ajustes(conn, d)
    from kinsight.stats.painel import para_relatorio

    d.visao = para_relatorio(conn, config, d.conversas_filtro)
    return d
