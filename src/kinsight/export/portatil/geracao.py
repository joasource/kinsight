"""Caso portátil: prévia e geração do pacote.

O pacote (``portatil-AAAAMMDD-HHMMSS/``) abre em qualquer navegador, sem servidor, sem internet e sem o kinsight:

    index.html            a casca: menu dos módulos, recorte aplicado, integridade
    conversas.html        o leitor de conversas (o mesmo do kinsight), com os dados em arquivos ao lado
    LEIA-ME.html          como abrir, o que contém, como conferir
    app/                  o visualizador compilado
    dados/                manifesto-modulos.js, leitor-base.js, conversas/<id>.js e <id>-<n>.js, busca/<hex>.js,
                          busca-itens/<hex>.js
    midia/  fotos/        as mídias e as fotos de perfil (SHA-256 reconferido na cópia)
    SHA256SUMS  manifesto.json  verificar.py

Uma conversa por arquivo (em blocos de ``BLOCO_ITENS`` itens, para as muito grandes: uma só conversa pode ter dezenas
de milhares de itens e dezenas de MB de JSON), carregada só quando alguém a abre. Tudo sai do recorte já aplicado: o
que ficou de fora não existe em arquivo nenhum do pacote."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from kinsight.casos import ConfigCaso
from kinsight.export.comum import entregas_geradas, localizar_entrega
from kinsight.export.leitor import midia_pacote as mp
from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.recorte import Recorte

from . import pagina
from .cofre import Cofre
from .conversas import escrever_conversas
from .dados_modulos import escrever_modulos
from .escrita import Escritor
from .fecho import escrever_paginas_e_manifesto
from .modulos import escolhidos
from .selecao import conversas_escolhidas, recorte_emails, sem_leitor, separar_acervos, separar_emails

PREFIXO = "portatil-"


def gerar(
    conn: sqlite3.Connection,
    config: ConfigCaso,
    base: Path,
    *,
    usuario: str | None,
    modulos: list[str] | None = None,
    conversas: list[int] | None = None,
    copiar: bool | None = None,
    midia: str | None = None,
    tipos_midia: list[str] | None = None,
    recorte: Recorte | None = None,
    predefinicao: str | None = None,
    acessos: bool = True,
    senha: str | None = None,
    nome: str | None = None,
    emails_html: bool = True,
    emails_anexos: bool = True,
    emails_eml: bool = True,
    etapa: Callable[[str, int | None], None] | None = None,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    """Gera o pacote em ``base/portatil-AAAAMMDD-HHMMSS/`` e registra o SHA-256 do manifesto na auditoria.
    ``predefinicao``: só o nome que o analista partiu (vai no manifesto, com o aviso de que foi alterada).
    ``senha``: cifra o conteúdo do pacote (``cofre.py``); nunca vai para arquivo, auditoria nem log, e o pacote
    com senha não leva mídia. ``midia``: ``nenhuma | originais | miniaturas | originais_e_miniaturas`` (padrão: os
    dois) e ``tipos_midia``: as categorias que entram (``midia_pacote``); ``copiar`` é o controle antigo.
    ``emails_html``: com o módulo E-mails, leva também o HTML original higienizado de cada e-mail (padrão: levar).
    ``emails_anexos`` e ``emails_eml``: o arquivo dos anexos e o ``.eml`` de cada e-mail (padrão: levar; no pacote com
    senha ficam de fora, porque seriam arquivos à mostra)."""

    def _etapa(n: str, total: int | None = None) -> None:
        if etapa:
            etapa(n, total)

    modo = mp.resolver_modo(midia, copiar)
    mp.validar(modo, tipos_midia)
    tipos = mp.normalizar_tipos(tipos_midia)
    if senha is not None and modo != mp.NENHUMA:
        raise ValueError(
            "Pacote com senha não leva mídia (o navegador não lê arquivo binário de uma página aberta do disco, "
            "então a mídia ficaria à mostra): gere sem copiar os arquivos."
        )
    cofre = Cofre(senha) if senha is not None else None
    if cofre:
        emails_anexos = emails_eml = False
    r = recorte or Recorte()
    r.validar()
    rc.validar_marcadores(conn, r.marcadores)
    mods = escolhidos(modulos, r.camadas)
    r = sem_leitor(r, mods)
    com_leitor = any(m.chave == "conversas" for m in mods)
    pagina.exigir_visualizador()
    ids_todos = conversas_escolhidas(conn, conversas)
    ids, ids_email = separar_emails(conn, ids_todos, mods)
    ids, ids_acervo = separar_acervos(conn, ids, mods)
    r_email = recorte_emails(r)
    sel = rc.selecionar(conn, ids, [], r) if ids else {}
    sel_acervo = rc.selecionar(conn, ids_acervo, [], r) if ids_acervo else {}
    sel_email = rc.selecionar(conn, ids_email, [], r_email) if ids_email else {}
    if not sel_email and any(m.chave == "emails" for m in mods):
        # sem nenhum e-mail no recorte o módulo ficaria vazio: não entra (a prévia avisa)
        mods = [m for m in mods if m.chave != "emails"]
        if not {"conversas", "explorador"} & {m.chave for m in mods}:  # sem ele não sobra onde ver nada
            raise ValueError("Nenhum e-mail das conversas escolhidas está dentro do recorte.")
    if not sel and not sel_email and not sel_acervo:
        raise ValueError("Nenhuma mensagem das conversas escolhidas está dentro do recorte.")
    sel = {**sel, **sel_acervo, **sel_email}
    ids = sorted([*ids, *ids_acervo, *ids_email])
    conv_acervo = set(ids_acervo)  # contam nos módulos (Análise, Explorador), mas não entram em Conversas
    conv_email = set(ids_email)  # com o módulo E-mails: contam nos módulos, mas não entram em Conversas
    alvos = [cid for cid in ids if cid in sel]
    parametros = {
        "modulos": [m.chave for m in mods],
        "conversas": list(conversas or []),
        "copiar_arquivos": modo != mp.NENHUMA,
        "midia": modo,
        "tipos_midia": list(tipos),
        "recorte": r.como_dict(),
    }
    pasta = base / (nome or f"{PREFIXO}{datetime.now():%Y%m%d-%H%M%S}")
    if not nome:  # dois pacotes no mesmo segundo (um depois do outro, por script) não podem se sobrepor
        n = 1
        while pasta.exists():
            n += 1
            pasta = base / f"{PREFIXO}{datetime.now():%Y%m%d-%H%M%S}-{n}"
    pasta.mkdir(parents=True, exist_ok=False)
    esc = Escritor(pasta, cofre)
    passada = escrever_conversas(
        conn,
        esc,
        pasta,
        mods=mods,
        r=r,
        r_email=r_email,
        sel=sel,
        alvos=alvos,
        conv_email=conv_email,
        conv_acervo=conv_acervo,
        modo=modo,
        tipos=tipos,
        emails_anexos=emails_anexos,
        com_leitor=com_leitor,
        etapa=_etapa,
        progresso=progresso,
    )
    dados = escrever_modulos(
        conn,
        config,
        esc,
        pasta,
        passada,
        mods=mods,
        r=r,
        r_email=r_email,
        alvos=alvos,
        ids_todos=ids_todos,
        conversas=conversas,
        modo=modo,
        acessos=acessos,
        emails_html=emails_html,
        emails_eml=emails_eml,
        etapa=etapa,
    )
    return escrever_paginas_e_manifesto(
        conn,
        config,
        esc,
        pasta,
        passada,
        dados,
        usuario=usuario,
        mods=mods,
        r=r,
        ids=ids,
        alvos=alvos,
        conv_email=conv_email,
        conv_acervo=conv_acervo,
        modo=modo,
        tipos=tipos,
        predefinicao=predefinicao,
        parametros=parametros,
        cofre=cofre,
        com_leitor=com_leitor,
        emails_html=emails_html,
        emails_anexos=emails_anexos,
        emails_eml=emails_eml,
        etapa=_etapa,
    )


def listar(base: Path) -> list[dict]:
    """Pacotes do Caso portátil já gerados no caso (mais recentes primeiro)."""
    return [
        comum | {"modulos": m.get("modulos", []), "bytes": sum(a.get("bytes", 0) for a in m.get("arquivos", []))}
        for _, m, comum in entregas_geradas(base, PREFIXO)
    ]


def pasta_pacote(base: Path, nome: str) -> Path:
    return localizar_entrega(base, nome, PREFIXO)
