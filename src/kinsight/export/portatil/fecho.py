"""As páginas e o manifesto do pacote."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path

from kinsight.casos import ConfigCaso
from kinsight.db import audit, caso_uid, now_iso
from kinsight.export.comum import copiar_arvore
from kinsight.export.leitor import info
from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.pacote import _marcadores_do_pacote, _nomes_rem
from kinsight.export.leitor.recorte import Recorte
from kinsight.rostos import nucleo as nucleo_rostos
from kinsight.versao import VERSAO_COMPLETA

from . import pagina, predefinicoes
from . import servir_pacote as servir
from . import verificar_pacote as verificar
from .cofre import ARQUIVO_CFG, Cofre
from .conversas import Passada
from .dados_modulos import DadosModulos
from .escrita import VERSAO_FORMATO, Escritor, gravar_manifesto, gravar_sums, hashes
from .itens_pacote import TABELA, tabela
from .modulos import MODULOS
from .selecao import nomes_fonte


def escrever_paginas_e_manifesto(
    conn: sqlite3.Connection,
    config: ConfigCaso,
    esc: Escritor,
    pasta: Path,
    p: Passada,
    m_: DadosModulos,
    *,
    usuario: str | None,
    mods: list,
    r: Recorte,
    ids: list[int],
    alvos: list[int],
    conv_email: set[int],
    conv_acervo: set[int],
    modo: str,
    tipos,
    predefinicao: str | None,
    parametros: dict,
    cofre: Cofre | None,
    com_leitor: bool,
    emails_html: bool,
    emails_anexos: bool,
    emails_eml: bool,
    etapa: Callable[[str, int | None], None],
) -> dict:
    """A casca, o leitor, os manifestos, os hashes e a auditoria; devolve o resumo da geração."""
    copias = p.copias
    fotos_usadas = p.fotos_usadas
    videos_fora = p.videos_fora
    ids_itens = p.ids_itens
    lista = p.lista
    itens_email = p.itens_email
    anexos_email = p.anexos_email
    marcados = p.marcados
    so_marcadores = p.so_marcadores
    marcadores_email = p.marcadores_email
    omitidas = p.omitidas
    fatos_fora = p.fatos_fora
    itens_n = p.itens_n
    analisados = p.analisados
    fatos_n = p.fatos_n
    dossies = p.dossies
    blocos_n = p.blocos_n
    n_so_miniatura = p.n_so_miniatura
    n_fora_tipo = p.n_fora_tipo
    fatias = p.fatias
    scripts_dados = m_.scripts_dados
    painel_abas = m_.painel_abas
    sintese_abas = m_.sintese_abas
    contatos_total = m_.contatos_total
    emails_resumo = m_.emails_resumo
    rede_total = m_.rede_total
    cruzamento_resumo = m_.cruzamento_resumo
    biometria_resumo = m_.biometria_resumo
    grupos_resumo = m_.grupos_resumo
    explorador_total = m_.explorador_total
    dados_pessoas = m_.dados_pessoas
    total_ident = m_.total_ident
    etapa("Montando as páginas", None)
    cab = info(conn, config)
    if r.fontes:  # a fonte que ficou de fora não aparece em lista nenhuma do pacote (rótulo, aparelho, IMEI, SHA-256)
        cab["fontes"] = [f for f in cab["fontes"] if f["id"] in r.fontes]
        cab["aparelhos"] = [a for a in cab["aparelhos"] if a["fonte_id"] in r.fontes]
    if not r.tem("ia"):
        cab["categorias"] = {}
    if not any(r.tem(k) for k in ("ia", "fatos", "dossie", "memoria", "perguntas")):
        cab["analises"] = []
    if not r.tem("comentarios"):
        cab["descricao"] = None
    cab["marcadores"] = _marcadores_do_pacote(cab["marcadores"], so_marcadores) if r.tem("marcadores") else []
    descricao = r.descrever(_nomes_rem(conn, ids, r), nomes_fonte(conn, r))
    modelo = rc.MODELOS[r.modelo]["titulo"] if r.modelo else None
    predef = predefinicoes.registro(predefinicao, r.camadas, modo, list(tipos), r.contexto)
    gerado_em = now_iso()
    # identifica esta geração no navegador (as marcações de quem abre ficam por ele; outro pacote, outras).
    # Derivado, não sorteado, para o pacote sair igual quando o pedido e a hora são os mesmos; sem o nome do caso
    pacote_id = hashlib.sha256(f"{config.nome}|{gerado_em}|{usuario}".encode()).hexdigest()[:16]
    recorte_dados = {
        "parcial": bool(descricao),
        "descricao": descricao,
        "modelo": modelo,
        "mensagens_fora": omitidas,
        "camadas": r.camadas,
    }
    esc.dado(
        "dados/leitor-base.js",
        "window.LEITOR",
        {
            "modo": "pacote",
            **cab,
            # o leitor lê daqui as marcações de quem abre o pacote (kinsight.marcas.<pacote_id>)
            "pacote_id": pacote_id,
            "fuso": config.timezone,  # datas dos blocos do Google (UTC) no fuso do caso
            "caso_uid": caso_uid(conn),
            # Nome do formato do pacote (o leitor JS o lê; pacotes já gerados o têm): fica "marcadores_email", mas vale
            # para tudo que está fora da lista de Conversas, e-mail e acervo.
            # ids dos e-mails por marcador do analista (o cabeçalho só conta os das conversas): o leitor copia todos
            # os itens do marcador quando quem abre o pacote o adota (editar, tirar ou apagar), igual à Análise
            "marcadores_email": marcadores_email if r.tem("marcadores") else {},
            "levar_marcas": True,  # Levar/Trazer marcas também em Gerenciar marcadores, sem sair do leitor
            "gerado_em": gerado_em,
            "gerado_por": usuario,
            "recorte": recorte_dados,
            "lista": lista,
            "frag": {
                "ids": [c for c in alvos if c not in conv_email and c not in conv_acervo],
                "prefixos": sorted(fatias),
                "marcados": {str(k): v for k, v in sorted(marcados.items())},
            },
        },
    )
    with tabela(conn, ids_itens):
        # Cópias de outra fonte cuja principal também está no pacote: o leitor mostra as duas, o Painel conta uma.
        copias_de_outra_fonte = conn.execute(
            f"SELECT count(*) FROM audios a JOIN temp.{TABELA} t ON t.id = a.id "
            f"WHERE a.duplicata_de IN (SELECT id FROM temp.{TABELA})"
        ).fetchone()[0]
    divergentes = sorted(
        k for k, v in copias.items() if v.get("arquivo") and not v.get("confere") and "DIVERGE" in v["situacao"]
    )
    conteudo = {
        "conversas": len([c for c in alvos if c not in conv_email and c not in conv_acervo]),
        "conversas_sem_mensagem_no_recorte": len(ids) - len(alvos),
        "emails": len(itens_email),
        "emails_html": emails_resumo["originais_html"] if emails_resumo else 0,
        "emails_anexos": len(anexos_email),
        "emails_eml": emails_resumo["eml"] if emails_resumo else 0,
        "itens": itens_n,
        "copias_de_outra_fonte": copias_de_outra_fonte,
        "itens_analisados": analisados,
        "mensagens_fora_do_recorte": omitidas,
        "fatos": fatos_n,
        "fatos_fora_do_recorte": fatos_fora,
        "dossies": dossies,
        "blocos_de_dados": blocos_n,
        "palavras_indexadas": sum(len(t) for t in fatias.values()),
        "videos_fora_por_tamanho": len(videos_fora),
        "midia": modo,
        "tipos_midia": list(tipos),
        "arquivos_copiados": sum(
            1
            for k, v in copias.items()
            if v.get("arquivo") and not k.startswith(("exibicao:", "imagem:", "miniatura:"))
        ),
        "miniaturas": sum(1 for k, v in copias.items() if k.startswith("miniatura:") and v["arquivo"]),
        "anexos_so_miniatura": n_so_miniatura,
        "anexos_fora_por_tipo": n_fora_tipo,
        "videos_com_copia_navegador": sum(1 for k in copias if k.startswith("exibicao:")),
        "fotos_heic_com_copia_jpeg": sum(1 for k, v in copias.items() if k.startswith("imagem:") and v["arquivo"]),
        "fotos_perfil": len([f for f in fotos_usadas.values() if f]),
    }
    manifesto_modulos = {
        "versao_formato": VERSAO_FORMATO,
        "caso": config.nome,
        # o fuso do caso: as datas do pacote já estão nele; a Análise precisa dele para os instantes (linha do tempo)
        "fuso": config.timezone,
        # identifica esta geração no navegador (as marcações de quem abre ficam por ele; outro pacote, outras).
        # Derivado, não sorteado, para o pacote sair igual quando o pedido e a hora são os mesmos; sem o nome do caso
        # o caso (igual em todos os pacotes dele): marcações só passam entre pacotes do mesmo caso
        "caso_uid": caso_uid(conn),
        "pacote_id": hashlib.sha256(f"{config.nome}|{gerado_em}|{usuario}".encode()).hexdigest()[:16],
        "gerado_em": gerado_em,
        "gerado_por": usuario,
        "versao_kinsight": VERSAO_COMPLETA,
        "recorte": {**recorte_dados, "modelo_titulo": modelo, "predefinicao": predef},
        "modulos": [
            {
                "chave": m.chave,
                "titulo": m.titulo,
                "descricao": m.descricao,
                "fase": m.fase,
                "pronto": m.pronto,
                "presente": m in mods,
                "pagina": "conversas.html" if m.chave == "conversas" else None,
            }
            for m in MODULOS
        ],
        "conteudo": conteudo,
        # conversas de acervo (Drive, Fotos, Notas…) levadas só para a Análise e o Explorador: o link "/conversas/<id>"
        # delas vai para o Explorador (o leitor não as tem). Pacote anterior não traz: nenhuma.
        "conversas_acervo": sorted(conv_acervo),
        "painel_abas": painel_abas,
        "sintese_abas": sintese_abas,
        "contatos": contatos_total,
        "emails": {k: v for k, v in emails_resumo.items() if k != "ids"}
        | {"html": emails_html, "com_anexos": emails_anexos, "com_eml": emails_eml}
        if emails_resumo
        else None,
        "rede": rede_total,
        "cruzamento": cruzamento_resumo,
        "biometria": biometria_resumo,
        "biometria_grupos": grupos_resumo,
        "explorador": explorador_total,
        "pessoas": len(dados_pessoas["/entidades"]["itens"]) if dados_pessoas else 0,
        "identificadores": {"total": total_ident[0], "gravados": total_ident[1]} if total_ident else None,
        "aparelhos": cab["aparelhos"],
        "fontes": cab["fontes"],
        "copias_divergentes": len(divergentes),
    }
    esc.dado(
        "dados/manifesto-modulos.js",
        'window.K=window.K||{dados:{}};window.K.dados["/portatil/manifesto"]',
        manifesto_modulos,
    )
    esc.texto("index.html", pagina.casca(scripts_dados, cofre is not None))
    if com_leitor:
        esc.texto("conversas.html", pagina.leitor(cofre is not None))
    esc.texto("LEIA-ME.html", pagina.leia_me_cofre() if cofre else pagina.leia_me(manifesto_modulos))
    copiar_arvore(pagina.PASTA_WEB / "app", pasta / "app")
    if cofre:
        esc.texto(ARQUIVO_CFG, cofre.configuracao())  # em claro: sal, iterações e a frase que confere a senha
        shutil.copyfile(pagina.ARQUIVO_COFRE_JS, pasta / "app" / "cofre.js")
    shutil.copyfile(Path(verificar.__file__), pasta / "verificar.py")
    shutil.copyfile(Path(servir.__file__), pasta / "servir.py")
    shutil.copyfile(
        Path(nucleo_rostos.__file__), pasta / "rostos_nucleo.py"
    )  # o servir.py procura rosto de foto com ele

    etapa("Calculando hashes", None)
    lista_hashes = hashes(pasta)
    gravar_sums(pasta, lista_hashes)
    derivadas = {v["arquivo"] for k, v in copias.items() if k.startswith("miniatura:") and v["arquivo"]}
    for h in lista_hashes:  # a miniatura tem hash próprio, mas é derivada pelo kinsight: não é o original
        if h["arquivo"] in derivadas:
            h["derivada"] = True
    manifesto = {
        "tipo": "caso_portatil_kinsight",
        "versao_formato": VERSAO_FORMATO,
        "caso": config.nome,
        "gerado_em": gerado_em,
        "gerado_por": usuario,
        "versao_kinsight": VERSAO_COMPLETA,
        "parametros": {
            **parametros,
            "recorte": r.para_pacote(),
        },  # no pacote: sem o nome dos marcadores se a camada saiu
        "recorte": {**r.para_pacote(), "modelo_titulo": modelo, "descricao": descricao},
        "modulos": [m.chave for m in mods],
        "conteudo": conteudo,
        "conversas": [{"id": c["id"], "nome": c["nome"]} for c in lista],
        "marcadores": cab["marcadores"],
        "fontes": cab["fontes"],
        "aparelhos": cab["aparelhos"],
        "copias": copias,
        "copias_divergentes": divergentes,
        "arquivos": lista_hashes,
    }
    if cofre:  # só o que confere a integridade: nome do caso, fontes, conversas e contagens ficam cifrados (ou fora)
        manifesto = {
            k: manifesto[k]
            for k in ("tipo", "versao_formato", "gerado_em", "gerado_por", "versao_kinsight", "arquivos")
        } | {"cifrado": True}
    sha_manifesto = gravar_manifesto(pasta, manifesto)
    audit(
        conn,
        usuario,
        "portatil_pacote",
        pasta.name,
        json.dumps(
            {"manifesto_sha256": sha_manifesto, "parametros": parametros, "com_senha": cofre is not None},
            ensure_ascii=False,
        ),
    )
    return {
        "pasta": str(pasta),
        "nome": pasta.name,
        "manifesto_sha256": sha_manifesto,
        **conteudo,
        "arquivos": len(lista_hashes),
        "bytes": sum(h["bytes"] for h in lista_hashes),
        "copias_divergentes": len(divergentes),
        "nao_localizados": sum(1 for v in copias.values() if not v.get("arquivo")),
    }
