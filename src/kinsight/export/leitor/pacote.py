"""Leitor: o pacote para abrir sem servidor (prévia, geração, lista, ZIP)."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from kinsight import colecoes as col
from kinsight.anexos_io import Origem, pasta_cache, referencia_da_linha, tem_arquivo_sql
from kinsight.casos import ConfigCaso
from kinsight.db import audit, caso_uid, now_iso
from kinsight.export.comum import copiar_arquivo, entregas_geradas, localizar_entrega, zipar_pasta
from kinsight.export.leitor import midia_pacote as mp
from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.recorte import Recorte
from kinsight.ingest import sha256_arquivo
from kinsight.midia import arquivos as midia_arquivos
from kinsight.midia import exibicao, legivel
from kinsight.query import ativa
from kinsight.versao import VERSAO_COMPLETA

from .consulta import _por_ids, info
from .itens import conversa
from .pagina import pagina

PREFIXO = "leitor-"


def conversas_padrao(conn: sqlite3.Connection) -> list[int]:
    """Conversas com algum item analisado pela IA."""
    return [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT a.conversa_id FROM llm_itens l JOIN audios a "
            f"ON a.id = l.audio_id WHERE a.conversa_id IS NOT NULL AND {ativa()} "
            "ORDER BY 1"
        )
    ]


def conversas_do_pacote(conn: sqlite3.Connection, conversas: list[int] | None, recorte: Recorte) -> list[int]:
    """Conversas do pacote: as escolhidas mais as das mensagens escolhidas; sem conversa escolhida e com marcadores,
    as dos itens marcados; sem nada, as analisadas pela IA."""
    ids = list(conversas or [])
    if recorte.itens:
        ids = sorted(set(ids) | set(rc.conversas_dos_itens(conn, recorte.itens)))
    if recorte.marcadores and not conversas:
        marcados = rc.itens_marcados(conn, recorte.marcadores)
        ids = sorted(set(ids) | set(rc.conversas_dos_itens(conn, sorted(marcados))))
        return ids
    return ids or conversas_padrao(conn)


def _grande(tamanho: int | None, recorte: Recorte) -> bool:
    return bool(recorte.video_max_mb) and (tamanho or 0) > recorte.video_max_mb * 1024 * 1024


def _video(tipo_item: str | None, tipo_anexo: str | None) -> bool:
    """O que o limite de tamanho de vídeo alcança. Pelo anexo também: o vídeo da Live Photo é anexo de um item
    ``imagem`` e passava sempre."""
    return "video" in (tipo_item, tipo_anexo)


def previa_com_midia(
    conn: sqlite3.Connection,
    conversas: list[int] | None,
    colecoes: list[str] | None = None,
    recorte: Recorte | None = None,
    modo: str = mp.ORIGINAIS,
    tipos: tuple[str, ...] | None = None,
    so_dialogos: bool = False,
) -> dict:
    """O que o pacote levaria. ``arquivos``/``bytes``: os originais que vão (conforme ``modo`` e ``tipos``);
    ``miniaturas``/``bytes_miniaturas``: as miniaturas (tamanho estimado); ``por_tipo``: o que há no caso de cada
    categoria de mídia dentro do recorte (``arquivos``/``bytes``/``miniaturas``), para a página mostrar o peso de cada
    tipo antes de o analista desmarcá-lo."""
    r = recorte or Recorte()
    colecoes = list(colecoes or [])
    ids = conversas_do_pacote(conn, conversas, r)
    ids_email = rc.conversas_de_email(conn, ids) if so_dialogos else []
    ids_acervo = rc.conversas_de_acervo(conn, ids) if so_dialogos else []
    emails_fora = sum(len(v) for v in rc.selecionar(conn, ids_email, [], r).values()) if ids_email else 0
    acervos_fora = sum(len(v) for v in rc.selecionar(conn, ids_acervo, [], r).values()) if ids_acervo else 0
    ids = [c for c in ids if c not in set(ids_email) | set(ids_acervo)]
    vazio = {
        "emails_fora": emails_fora,
        "acervos_fora": acervos_fora,
        "conversas": 0,
        "colecoes": 0,
        "itens": 0,
        "itens_total": 0,
        "arquivos": 0,
        "bytes": 0,
        "sem_arquivo": 0,
        "fotos": 0,
        "videos_fora": 0,
        "alvos_vazios": 0,
        "marcados": 0,
        "miniaturas": 0,
        "bytes_miniaturas": 0,
        "sem_miniatura": 0,
        "por_tipo": {},
    }
    if not ids and not colecoes:
        return vazio
    sel = rc.selecionar(conn, ids, colecoes, r)
    itens = sorted({i for lst in sel.values() for i in lst})
    total = sum(
        conn.execute(
            f"SELECT count(*) FROM audios a WHERE conversa_id IN ({','.join('?' * len(lote))}) AND {ativa()}", lote
        ).fetchone()[0]
        for lote in (ids[i : i + 500] for i in range(0, len(ids), 500))
    )
    total += sum(
        len(col.itens(conn, k, "a.id", "FROM audios a LEFT JOIN conversas c ON c.id = a.conversa_id")) for k in colecoes
    )
    escolhidos = mp.normalizar_tipos(tipos)
    por_tipo = {t: {"arquivos": 0, "bytes": 0, "miniaturas": 0} for t in mp.TIPOS_MIDIA}
    ori = {"com": 0, "bytes": 0, "fora": 0}  # os originais que vão
    mini = 0
    sem_arquivo = 0
    for i in range(0, len(itens), 500):
        lote = itens[i : i + 500]
        marca = ",".join("?" * len(lote))
        for sql in (
            f"""SELECT {tem_arquivo_sql("x")}, x.tamanho, coalesce(a.tipo, 'audio'), x.tipo
                                   FROM anexos x JOIN audios a ON a.id = x.audio_id
                                   WHERE x.audio_id IN ({marca}) AND x.tipo != 'link'""",
            f"""SELECT {tem_arquivo_sql("a", "audios")}, a.tamanho, 'audio', 'audio' FROM audios a
                                   WHERE a.id IN ({marca}) AND a.tipo = 'audio'
                                   AND NOT EXISTS (SELECT 1 FROM anexos x WHERE x.audio_id = a.id)""",
        ):
            for com, tam, tipo_item, tipo_anexo in conn.execute(sql, lote):
                if not com:
                    sem_arquivo += 1
                    continue
                cat = mp.categoria(tipo_item, tipo_anexo)
                por_tipo[cat]["arquivos"] += 1
                por_tipo[cat]["bytes"] += tam or 0
                if cat not in escolhidos:
                    continue
                if mp.leva_original(modo):
                    if _video(tipo_item, tipo_anexo) and _grande(tam, r):
                        ori["fora"] += 1
                    else:
                        ori["com"] += 1
                        ori["bytes"] += tam or 0
                if mp.leva_miniatura(modo) and cat in mp.COM_MINIATURA:
                    mini += 1
                    por_tipo[cat]["miniaturas"] += 1
    # o que o modo "só miniaturas" deixa sem nada: áudio, e o que não tem arquivo para gerar a miniatura
    sem_miniatura = por_tipo["audio"]["arquivos"] if modo == mp.MINIATURAS and "audio" in escolhidos else 0
    return {
        "emails_fora": emails_fora,
        "acervos_fora": acervos_fora,
        "conversas": sum(1 for k in sel if not col.eh_chave(k)),
        "colecoes": sum(1 for k in sel if col.eh_chave(k)),
        "itens": len(itens),
        "itens_total": total,
        "arquivos": ori["com"],
        "bytes": ori["bytes"],
        "sem_arquivo": sem_arquivo,
        "videos_fora": ori["fora"],
        "miniaturas": mini,
        "bytes_miniaturas": mini * mp.BYTES_MINIATURA,
        "sem_miniatura": sem_miniatura,
        "por_tipo": por_tipo,
        "fotos": conn.execute("SELECT count(*) FROM fotos_perfil WHERE arquivo_local IS NOT NULL").fetchone()[0],
        "alvos_vazios": len(ids) + len(colecoes) - len(sel),
        "marcados": len(set(itens) & rc.itens_marcados(conn, r.marcadores)),
        "padrao": not conversas and not r.itens and not r.marcadores,
        "recorte": r.descrever(_nomes_rem(conn, ids, r)),
    }


_SO_PORTATIL = ("miniaturas", "bytes_miniaturas", "sem_miniatura", "por_tipo")


def previa(
    conn: sqlite3.Connection,
    conversas: list[int] | None,
    colecoes: list[str] | None = None,
    recorte: Recorte | None = None,
) -> dict:
    """A prévia do pacote do leitor (sempre os originais, todos os tipos): os contadores de ``previa_com_midia`` sem
    os do modo de mídia, que são do Caso portátil."""
    return {
        k: v
        for k, v in previa_com_midia(conn, conversas, colecoes, recorte, so_dialogos=True).items()
        if k not in _SO_PORTATIL
    }


def _nomes_rem(conn: sqlite3.Connection, conversas: list[int], r: Recorte) -> dict[str, str]:
    return {x["id"]: x["nome"] for x in rc.remetentes(conn, conversas)} if r.remetentes else {}


def _copiar(origem: Origem, pasta: Path, relativo: str, sha_ref: str | None) -> dict:
    falta = {"situacao": "arquivo não localizado", "arquivo": None}
    destino = pasta / relativo
    if origem.arquivo:
        if not origem.disponivel():
            return falta
        destino.parent.mkdir(parents=True, exist_ok=True)
        copiar_arquivo(origem.arquivo, destino)
    else:  # dentro de um zip: os bytes saem direto da fatia, sem passar por uma cópia temporária
        # Uma abertura só: conferir antes com disponivel() abria o zip duas vezes por anexo (milissegundos cada
        # num disco do Windows, minutos num pacote de dezenas de milhares de arquivos).
        try:
            src = origem.abrir()  # origem vazia também cai aqui (ArquivoIndisponivel)
        except OSError:
            return falta
        with src:
            destino.parent.mkdir(parents=True, exist_ok=True)
            with open(destino, "wb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
    h = sha256_arquivo(destino)
    confere = bool(sha_ref) and h.lower() == sha_ref.lower()
    return {
        "arquivo": relativo,
        "sha256_copia": h,
        "confere": confere,
        "situacao": ("hash confere com a extração" if confere else "HASH DIVERGE da extração")
        if sha_ref
        else "sem hash de referência na extração",
    }


def _copia_navegador(conn: sqlite3.Connection, pasta: Path, x: dict, item_id: int, copias: dict[str, dict]) -> None:
    """Vídeo que o navegador não toca (HEVC do iPhone…): leva também a cópia H.264 (faz agora, se faltar). O
    leitor toca a cópia; o original segue no pacote, com o hash conferido."""
    if exibicao.preparar(conn, x["id"])["situacao"] != "pronto" or (p := exibicao.copia(conn, x["id"])) is None:
        return
    relativo = f"midia/{item_id}_{x['seq']}.navegador.mp4"
    destino = pasta / relativo
    copiar_arquivo(p, destino)
    copias[f"exibicao:{x['id']}"] = {
        "arquivo": relativo,
        "sha256_copia": sha256_arquivo(destino),
        "situacao": f"cópia H.264 para assistir no navegador, feita pelo kinsight a partir de {x['arquivo']}",
    }
    x["exibicao"] = relativo


def _copia_jpeg(origem: Origem, cache: str | None, pasta: Path, x: dict, item_id: int, copias: dict[str, dict]) -> None:
    """Foto HEIC (iPhone/iCloud): o navegador não abre. Leva também uma cópia JPEG ao lado do original, que segue no
    pacote com o hash conferido (a prova é o HEIC). A conversão falhando, o pacote sai sem ela e o leitor avisa."""
    try:
        with origem.abrir() as f:
            r = legivel.converter(f, cache)
    except OSError as e:  # HeicIlegivel também é OSError
        copias[f"imagem:{x['id']}"] = {"arquivo": None, "situacao": f"cópia JPEG não gerada ({e})"}
        return
    if r is None:
        return
    relativo = f"midia/{item_id}_{x['seq']}.navegador.jpg"
    destino = pasta / relativo
    destino.write_bytes(r[0])
    copias[f"imagem:{x['id']}"] = {
        "arquivo": relativo,
        "sha256_copia": sha256_arquivo(destino),
        "situacao": f"cópia JPEG para ver no navegador, feita pelo kinsight a partir de {x['arquivo']} (HEIC)",
    }
    x["exibicao"] = relativo


def _copia_miniatura(conn: sqlite3.Connection, pasta: Path, x: dict, item_id: int, copias: dict[str, dict]) -> bool:
    """Leva a miniatura do anexo (JPEG de até 256 px: a foto reduzida, um quadro do vídeo ou a capa do PDF, do cache do
    caso) para ``midia/<item>_<seq>.mini.jpg``. É derivada pelo kinsight, **não é o original**: tem hash próprio e a
    situação diz isso. Devolve False se não deu para gerar (o original é que manda; o anexo fica como não incluído)."""
    if (feita := copias.get(f"miniatura:{x['id']}")) is not None:  # mesmo item numa coleção
        x["miniatura"] = feita["arquivo"]
        return bool(feita["arquivo"])
    origem = midia_arquivos.miniatura(conn, x["id"])
    if origem is None:
        copias[f"miniatura:{x['id']}"] = {"arquivo": None, "situacao": "miniatura não gerada (arquivo ilegível)"}
        return False
    relativo = f"midia/{item_id}_{x['seq']}.mini.jpg"
    destino = pasta / relativo
    destino.parent.mkdir(parents=True, exist_ok=True)
    copiar_arquivo(origem, destino)
    copias[f"miniatura:{x['id']}"] = {
        "arquivo": relativo,
        "sha256_copia": sha256_arquivo(destino),
        "derivada": True,
        "situacao": f"miniatura derivada pelo kinsight a partir de {x.get('nome') or 'o anexo'}: "
        "NÃO é o original (o SHA-256 do original está no banco do caso)",
    }
    x["miniatura"] = relativo
    return True


# O que o navegador só mostra ou entrega ao programa do computador, sem executar nada.
_SUFIXOS_INERTES = frozenset(
    [
        ".pdf",
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".webp",
        ".bmp",
        ".tif",
        ".tiff",
        ".heic",
        ".heif",
        ".mp3",
        ".mp4",
        ".m4a",
        ".aac",
        ".ogg",
        ".opus",
        ".wav",
        ".mov",
        ".avi",
        ".mkv",
        ".3gp",
        ".amr",
        ".webm",
        ".txt",
        ".csv",
        ".doc",
        ".docx",
        ".xls",
        ".xlsx",
        ".ppt",
        ".pptx",
        ".odt",
        ".ods",
        ".odp",
        ".rtf",
        ".zip",
        ".rar",
        ".7z",
        ".ics",
        ".vcf",
        ".p7s",
        ".p7m",
        ".json",
        ".eml",
    ]
)
_SUFIXOS_ATIVOS = frozenset(
    [
        ".html",
        ".htm",
        ".xhtml",
        ".xht",
        ".shtml",
        ".svg",
        ".xml",
        ".xsl",
        ".mht",
        ".mhtml",
    ]
)


def sufixo_inerte(sufixo: str) -> str:
    """Anexo de e-mail é conteúdo hostil: um ``.html`` aberto do disco rodaria script. Os bytes não mudam (o SHA-256
    confere), só o nome: marcação vira texto (``.html.txt``) e o que não está na lista vira ``.bin``."""
    if sufixo in _SUFIXOS_INERTES:
        return sufixo
    limpo = sufixo if re.fullmatch(r"\.[a-z0-9]{1,8}", sufixo) else ""
    return limpo + (".txt" if limpo in _SUFIXOS_ATIVOS else ".bin")


_ASSINATURAS = ((b"%PDF-", ".pdf"), (b"\x89PNG\r\n\x1a\n", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF8", ".gif"))


def _nomear_pelo_conteudo(pasta: Path, cp: dict, mime: str | None) -> None:
    """Anexo sem extensão aproveitável (imagem embutida sem nome, "Contrato v.1 assinado") ficava ``.bin`` e o
    navegador baixava em vez de mostrar, mesmo sendo imagem ou PDF. Só os formatos que não executam nada, pela
    assinatura do próprio arquivo; os bytes (e o SHA-256) não mudam.

    Sem assinatura, o que o e-mail declara como texto ou parte de mensagem (aviso de devolução) vira ``.txt``, que o
    navegador só mostra. Byte nulo no começo desmente a declaração e fica ``.bin``."""
    if not cp["arquivo"]:
        return
    atual = pasta / cp["arquivo"]
    with open(atual, "rb") as f:
        inicio = f.read(4096)
    sufixo = next((s for assinatura, s in _ASSINATURAS if inicio.startswith(assinatura)), None)
    declarado = (mime or "").lower()
    if not sufixo and (declarado == "text/plain" or declarado.startswith(("message/", "multipart/"))):
        sufixo = None if b"\0" in inicio else ".txt"
    if sufixo:
        novo = atual.with_suffix(sufixo)
        atual.rename(novo)
        cp["arquivo"] = novo.relative_to(pasta).as_posix()


def _sem_arquivo(x: dict) -> None:
    """O anexo que o banco dava como presente e não abriu na cópia (membro sumido do zip…): sai como sem arquivo."""
    x["tem_arquivo"] = False
    x["fmt"] = None
    x.pop("arquivo", None)


def _copiar_midias(
    conn: sqlite3.Connection,
    pasta: Path,
    dados_conv: dict[str, dict],
    r: Recorte,
    etapa_: Callable[[str, int | None], None],
    progresso: Callable[[int, int], None] | None,
    *,
    copias: dict[str, dict] | None = None,
    fotos_usadas: dict[int, str | None] | None = None,
    videos_fora: set[int] | None = None,
    modo: str = mp.ORIGINAIS,
    tipos: tuple[str, ...] | None = None,
    inertes: bool = False,
) -> tuple[dict[str, dict], dict[int, str | None], set[int]]:
    """Copia e confere as mídias e as fotos de perfil das conversas para o pacote; devolve as cópias feitas (com a
    situação do hash), as fotos usadas e os vídeos que ficaram fora pelo limite de tamanho. Os três acumuladores
    opcionais deixam quem chama (Caso portátil) copiar conversa por conversa sem refazer o que já foi copiado.

    ``modo`` (``midia_pacote``): original, miniatura, os dois ou nada; ``tipos``: as categorias que entram (None:
    todas). O anexo que não vai marca o porquê em ``fora``: ``tipo`` (desmarcado), ``tamanho`` (limite de vídeo, só
    do original) ou ``sem_miniatura`` (o modo só leva miniatura e o tipo não tem, ou não deu para gerar); com só a
    miniatura, ``so_miniatura``. O padrão desta função (original, todos os tipos) é o do leitor.

    ``inertes`` (anexo de e-mail): o nome da cópia não deixa o navegador executar o arquivo (``sufixo_inerte``)."""
    copias = {} if copias is None else copias
    fotos_usadas = {} if fotos_usadas is None else fotos_usadas
    videos_fora = set() if videos_fora is None else videos_fora
    alvos = [(c, it) for c in dados_conv.values() for it in c["itens"]]
    etapa_("Copiando e conferindo as mídias", len(alvos))
    locais = {
        r["id"]: r
        for r in _por_ids(
            conn,
            "SELECT id, arquivo_local, contentor_id, sha256 FROM anexos",
            [x["id"] for _, it in alvos for x in it.get("anexos", [])],
        )
    }
    audios = {
        r["id"]: r
        for r in _por_ids(
            conn,
            "SELECT id, arquivo_local, contentor_id, nome, sha256, ext FROM audios",
            [it["id"] for _, it in alvos if it.get("tem_arquivo")],
        )
    }
    for n, (_, it) in enumerate(alvos):
        if progresso:  # a cada item: é aqui que o Cancelar é visto, e um item pode levar segundos
            progresso(n, len(alvos))
        for x in it.get("anexos", []):
            if not x["tem_arquivo"]:
                continue
            cat = mp.categoria(it.get("tipo"), x["tipo"])
            if tipos is not None and cat not in tipos:  # tipo desmarcado: nem original nem miniatura
                x["fora"] = "tipo"
                continue
            original = mp.leva_original(modo)
            if original and _video(it.get("tipo"), x["tipo"]) and _grande(x.get("tamanho"), r):  # limite (o original)
                x["fora"] = "tamanho"
                videos_fora.add(x["id"])
                original = False
            if original:
                if (feita := copias.get(f"anexo:{x['id']}")) is not None:  # mesmo item numa coleção
                    if not feita["arquivo"]:
                        _sem_arquivo(x)
                        continue
                    x["arquivo"] = feita["arquivo"]
                else:
                    loc = locais[x["id"]]
                    sufixo = Path(loc["arquivo_local"] or x.get("nome") or "").suffix.lower()
                    if inertes:
                        sufixo = sufixo_inerte(sufixo)
                    cp = _copiar(
                        referencia_da_linha(conn, loc), pasta, f"midia/{it['id']}_{x['seq']}{sufixo}", loc["sha256"]
                    )
                    if inertes and sufixo == ".bin":  # só o sem extensão: um ".exe.bin" continua como está
                        _nomear_pelo_conteudo(pasta, cp, x.get("mime"))
                    copias[f"anexo:{x['id']}"] = cp
                    if not cp["arquivo"]:
                        _sem_arquivo(x)
                        continue
                    x["arquivo"] = cp["arquivo"]
                    if x["tipo"] == "video" and cp["arquivo"]:
                        _copia_navegador(conn, pasta, x, it["id"], copias)
                    elif x.get("fmt") == "heic" and cp["arquivo"]:
                        origem_heic = referencia_da_linha(conn, loc)
                        _copia_jpeg(origem_heic, pasta_cache(conn), pasta, x, it["id"], copias)
            if mp.leva_miniatura(modo) and cat in mp.COM_MINIATURA:
                feita = _copia_miniatura(conn, pasta, x, it["id"], copias)
                if feita and not x.get("arquivo"):
                    x["arquivo"] = None
                    x["so_miniatura"] = True
            if not x.get("arquivo") and not x.get("miniatura") and "fora" not in x and not original:
                x["fora"] = "sem_miniatura"
        if it.get("tem_arquivo"):  # o áudio do próprio item (nunca tem miniatura)
            if tipos is not None and "audio" not in tipos:
                it["fora"] = "tipo"
            elif not mp.leva_original(modo):
                it["fora"] = "sem_miniatura"
            elif (feita := copias.get(f"item:{it['id']}")) is not None:
                it["arquivo"] = feita["arquivo"]
            else:
                a = audios[it["id"]]
                ext = Path(a["arquivo_local"] or a["nome"] or "").suffix.lower() or (f".{a['ext']}" if a["ext"] else "")
                cp = _copiar(referencia_da_linha(conn, a, "audios"), pasta, f"midia/{it['id']}{ext}", a["sha256"])
                copias[f"item:{it['id']}"] = cp
                it["arquivo"] = cp["arquivo"]
            if "arquivo" in it and not it["arquivo"]:  # não abriu na cópia: o item sai como sem arquivo
                for campo in ("tem_arquivo", "fmt", "arquivo"):
                    it.pop(campo, None)
    fotos = {r["id"]: r for r in conn.execute("SELECT id, arquivo_local, sha256 FROM fotos_perfil")}
    for c in dados_conv.values():
        for fid in c["fotos"].values():
            if fid not in fotos_usadas and fid in fotos:
                cp = _copiar(
                    Origem(arquivo=fotos[fid]["arquivo_local"]), pasta, f"fotos/{fid}.jpg", fotos[fid]["sha256"]
                )
                copias[f"foto:{fid}"] = cp
                fotos_usadas[fid] = cp["arquivo"]
    return copias, fotos_usadas, videos_fora


def _dados_da_pagina(
    conn: sqlite3.Connection,
    config: ConfigCaso,
    dados_conv: dict[str, dict],
    ids: list[int],
    r: Recorte,
    usuario: str | None,
    omitidas: int,
    pacote_id: str,
) -> tuple[dict, dict, str, str | None]:
    """Os dados embutidos na página do pacote; devolve (dados, cabeçalho, descrição do recorte, título do modelo)."""
    cab = info(conn, config)
    if not r.tem("ia"):
        cab["categorias"] = {}
    if not any(r.tem(k) for k in ("ia", "fatos", "dossie", "memoria", "perguntas")):
        cab["analises"] = []
    if not r.tem("comentarios"):
        cab["descricao"] = None
    cab["marcadores"] = _marcadores_do_pacote(cab["marcadores"], dados_conv) if r.tem("marcadores") else []
    descricao = r.descrever(_nomes_rem(conn, ids, r))
    modelo = rc.MODELOS[r.modelo]["titulo"] if r.modelo else None
    dados = {
        "modo": "pacote",
        **cab,
        # Quem abre o pacote pode marcar mensagens (guardadas só no navegador, por pacote_id) e levar essas marcas em
        # arquivo para o caso ("Importar marcas…") ou para outro pacote do mesmo caso; `levar_marcas` mostra os botões.
        "pacote_id": pacote_id,
        "fuso": config.timezone,  # datas dos detalhes (UTC) no fuso do caso
        "caso_uid": caso_uid(conn),
        "levar_marcas": True,
        "gerado_em": now_iso(),
        "gerado_por": usuario,
        "recorte": {
            "parcial": bool(descricao),
            "descricao": descricao,
            "modelo": modelo,
            "mensagens_fora": omitidas,
            "camadas": r.camadas,
        },
        "lista": [
            {
                k: v
                for k, v in c.items()
                if k not in ("itens", "fatos", "dossie", "memoria", "notas", "perguntas", "zips_google")
            }
            | {"fatos": len(c["fatos"]), "dossie": bool(c["dossie"])}
            | ({"marcas": _marcas_da_conversa(c)} if r.tem("marcadores") else {})
            for c in sorted(
                dados_conv.values(),
                key=lambda c: (
                    c.get("tipo") != "colecao",
                    -c.get("altas", 0),
                    -c.get("medias", 0),
                    -c.get("analisados", 0),
                ),
            )
        ],
        "conversas": dados_conv,
    }
    return dados, cab, descricao, modelo


def gerar(
    conn: sqlite3.Connection,
    config: ConfigCaso,
    base: Path,
    *,
    usuario: str | None,
    conversas: list[int] | None = None,
    colecoes: list[str] | None = None,
    copiar: bool = True,
    recorte: Recorte | None = None,
    etapa: Callable[[str, int | None], None] | None = None,
    progresso: Callable[[int, int], None] | None = None,
) -> dict:
    """Gera o pacote do leitor em ``base/leitor-AAAAMMDD-HHMMSS/`` e registra o SHA-256 do manifesto na auditoria."""

    def _etapa(nome: str, total: int | None = None) -> None:
        if etapa:
            etapa(nome, total)

    r = recorte or Recorte()
    r.validar()
    rc.validar_marcadores(conn, r.marcadores)
    colecoes = list(colecoes or [])
    ids = conversas_do_pacote(conn, conversas, r)
    # E-mail tem página própria (/emails) e, no Caso portátil, módulo próprio; acervo (Drive, Fotos, Atividade, Notas,
    # Calendário) tampouco é diálogo: o leitor exportado não os leva.
    fora = set(rc.conversas_de_email(conn, ids)) | set(rc.conversas_de_acervo(conn, ids))
    ids = [c for c in ids if c not in fora]
    if r.marcadores and not ids and not colecoes:
        raise ValueError("Nenhum item com os marcadores escolhidos.")
    if not ids and not colecoes:
        raise ValueError(
            "Nenhuma conversa para o leitor (o caso ainda não tem itens analisados pela IA; escolha as conversas)."
        )
    parametros = {
        "conversas": list(conversas or []),
        "colecoes": colecoes,
        "copiar_arquivos": copiar,
        "recorte": r.como_dict(),
    }
    publicos = {**parametros, "recorte": r.para_pacote()}  # no pacote: sem a camada, sem o nome dos marcadores
    sel = rc.selecionar(conn, ids, colecoes, r)
    if not sel:
        raise ValueError("Nenhuma mensagem das conversas escolhidas está dentro do recorte.")
    alvos_conv: list[int | str] = [k for k in [*colecoes, *ids] if k in sel]
    _etapa("Reunindo as conversas", len(alvos_conv))
    dados_conv: dict[str, dict] = {}
    fatos_fora = omitidas = 0
    for n, cid in enumerate(alvos_conv):
        if progresso:
            progresso(n, len(alvos_conv))
        dentro = (lambda *_, n=n: progresso(n, len(alvos_conv))) if progresso else None  # Cancelar durante a conversa
        dados_conv[str(cid)], ff = rc.aplicar(conversa(conn, cid, manter=set(sel[cid]), progresso=dentro), sel[cid], r)
        fatos_fora += ff
        if not col.eh_chave(cid):
            omitidas += dados_conv[str(cid)]["omitidos"]
    pasta = base / f"{PREFIXO}{datetime.now():%Y%m%d-%H%M%S}"
    pasta.mkdir(parents=True, exist_ok=False)

    copias: dict[str, dict] = {}
    fotos_usadas: dict[int, str | None] = {}
    videos_fora: set[int] = set()
    if copiar:
        copias, fotos_usadas, videos_fora = _copiar_midias(conn, pasta, dados_conv, r, _etapa, progresso)
    for c in dados_conv.values():  # sem cópia, as fotos (e as mídias) ficam de fora do pacote
        c["fotos"] = {k: v for k, v in c["fotos"].items() if fotos_usadas.get(v)}
        if not fotos_usadas.get(c.get("foto")):
            c["foto"] = None

    _etapa("Montando a página")
    pacote_id = uuid.uuid4().hex
    dados, cab, descricao, modelo = _dados_da_pagina(conn, config, dados_conv, ids, r, usuario, omitidas, pacote_id)
    (pasta / "index.html").write_text(pagina(dados), encoding="utf-8")

    _etapa("Calculando hashes")
    arquivos = sorted(p for p in pasta.rglob("*") if p.is_file())
    hashes = [
        {"arquivo": p.relative_to(pasta).as_posix(), "sha256": sha256_arquivo(p), "bytes": p.stat().st_size}
        for p in arquivos
    ]
    (pasta / "SHA256SUMS").write_text("".join(f"{h['sha256']}  {h['arquivo']}\n" for h in hashes), encoding="utf-8")
    divergentes = sorted(
        k for k, v in copias.items() if v.get("arquivo") and not v.get("confere") and "DIVERGE" in v["situacao"]
    )
    manifesto = {
        "tipo": "leitor_kinsight",
        "caso": config.nome,
        # Identidade do caso (igual em todos os pacotes dele) e deste pacote: base para exportar/importar marcações
        # entre portáteis e servidor sem misturar casos. As fontes levam o SHA-256 do arquivo de origem.
        "caso_uid": caso_uid(conn),
        "pacote_id": pacote_id,
        "gerado_em": dados["gerado_em"],
        "gerado_por": usuario,
        "versao_kinsight": VERSAO_COMPLETA,
        "parametros": publicos,
        "recorte": {**r.para_pacote(), "modelo_titulo": modelo, "descricao": descricao},
        "conteudo": {
            "conversas": sum(1 for k in sel if not col.eh_chave(k)),
            "colecoes": sum(1 for k in sel if col.eh_chave(k)),
            "mensagens_fora_do_recorte": omitidas,
            "fatos_fora_do_recorte": fatos_fora,
            "videos_fora_por_tamanho": len(videos_fora),
            "conversas_sem_mensagem_no_recorte": len(ids) + len(colecoes) - len(sel),
            "itens": sum(len(c["itens"]) for c in dados_conv.values() if c.get("tipo") != "colecao"),
            "itens_colecoes": sum(len(c["itens"]) for c in dados_conv.values() if c.get("tipo") == "colecao"),
            "itens_analisados": sum(
                1 for c in dados_conv.values() if c.get("tipo") != "colecao" for it in c["itens"] if "ia" in it
            ),
            "fatos": sum(len(c["fatos"]) for c in dados_conv.values()),
            "dossies": sum(1 for c in dados_conv.values() if c["dossie"]),
            "arquivos_copiados": sum(
                1 for k, v in copias.items() if v.get("arquivo") and not k.startswith(("exibicao:", "imagem:"))
            ),
            "videos_com_copia_navegador": sum(1 for k in copias if k.startswith("exibicao:")),
            "fotos_heic_com_copia_jpeg": sum(1 for k, v in copias.items() if k.startswith("imagem:") and v["arquivo"]),
            "fotos_perfil": len([f for f in fotos_usadas.values() if f]),
        },
        "conversas": [{"id": c["id"], "nome": c["nome"]} for c in dados_conv.values()],
        "marcadores": cab["marcadores"],
        "fontes": cab["fontes"],
        "aparelhos": cab["aparelhos"],
        "analises_llm": cab["analises"],
        "copias": copias,
        "copias_divergentes": divergentes,
        "arquivos": hashes,
    }
    (pasta / "manifesto.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=1), encoding="utf-8")
    sha_manifesto = sha256_arquivo(pasta / "manifesto.json")
    audit(
        conn,
        usuario,
        "leitor_pacote",
        pasta.name,
        json.dumps({"manifesto_sha256": sha_manifesto, "parametros": parametros}, ensure_ascii=False),
    )
    return {
        "pasta": str(pasta),
        "nome": pasta.name,
        "manifesto_sha256": sha_manifesto,
        **manifesto["conteudo"],
        "copias_divergentes": len(divergentes),
        "nao_localizados": sum(1 for v in copias.values() if not v.get("arquivo")),
    }


def _marcadores_do_pacote(todos: list[dict], dados_conv: dict[str, dict]) -> list[dict]:
    """Os marcadores que aparecem nos itens do pacote, cada um com os seus itens (cronológicos, sem repetir o item
    que está também numa coleção) e a contagem do que está no pacote."""
    itens: dict[str, dict[int, str]] = {}
    for c in dados_conv.values():
        for it in c["itens"]:
            for nome in it.get("marcadores", []):
                itens.setdefault(nome, {})[it["id"]] = it.get("ts") or ""
    return [
        {
            "nome": m["nome"],
            "cor": m["cor"],
            "comentario": m["comentario"],
            "n": len(itens[m["nome"]]),
            "itens": sorted(itens[m["nome"]], key=lambda i: (itens[m["nome"]][i], i)),
        }
        for m in todos
        if m["nome"] in itens
    ]


def _marcas_da_conversa(c: dict) -> dict[str, int]:
    """Marcador → quantos itens da conversa o pacote leva com ele (para o chip "Com marcador…" da lista). Conta só o
    que ficou depois do recorte: marcador cujos itens saíram não aparece."""
    n: dict[str, int] = {}
    for it in c["itens"]:
        for nome in it.get("marcadores", []):
            n[nome] = n.get(nome, 0) + 1
    return dict(sorted(n.items()))


def listar(base: Path) -> list[dict]:
    """Pacotes do leitor já gerados no caso (mais recentes primeiro)."""
    return [
        comum | {"parametros": m.get("parametros"), "bytes": sum(a.get("bytes", 0) for a in m.get("arquivos", []))}
        for _, m, comum in entregas_geradas(base, PREFIXO)
    ]


def pasta_pacote(base: Path, nome: str) -> Path:
    return localizar_entrega(base, nome, PREFIXO)


def zipar(pasta: Path, destino: Path) -> Path:
    return zipar_pasta(pasta, destino)
