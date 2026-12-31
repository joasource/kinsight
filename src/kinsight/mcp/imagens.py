"""Ferramentas visuais do MCP: fotos de perfil, imagens/miniaturas/capas de anexos e quadros de vídeo.

Todas são somente leitura, passam por ``SessaoCaso`` (mesmas barreiras de token, escopo, acesso, autorização para LLM
externo e auditoria) e normalizam toda imagem de saída em JPEG dentro dos limites ``mcp.max_lado_imagem`` e
``mcp.max_bytes_imagem``.
"""

from __future__ import annotations

import base64
import io
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from kinsight.anexos_io import ArquivoIndisponivel, referencia
from kinsight.export.markdown.formato import hora_local
from kinsight.ingest.ufdr import telefone_do_id
from kinsight.mcp.ferramentas import _cabem
from kinsight.mcp.formato import AVISO, ORIGEM, referencias
from kinsight.mcp.nucleo import Contexto, ErroFerramenta, SessaoCaso, teto
from kinsight.midia.arquivos import caminho_quadro, capa_pdf, miniatura, mmss
from kinsight.midia.registro import quadros_do_anexo
from kinsight.query import ativa, principal

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:  # pragma: no cover
    pass

AVISO_FOTOS = (
    "Fotos em cache no aparelho no momento da extração (data de modificação do arquivo), "
    "não necessariamente a foto atual do contato."
)
AVISO_DESCRICAO_IA = (
    "O campo 'descricao' dos quadros foi gerado automaticamente pela IA de visão (sugestão não revisada). "
    "Confira visualmente o quadro com ler_imagem(..., quadro=N)."
)

MAX_BYTES_ENTRADA = 64 * 1024 * 1024  # 64 MiB: evita OOM ao abrir arquivos corrompidos/anômalos
LADO_PADRAO = 1280
LADO_ALTA = 2048
LADO_MIN_COMPRESSAO = 256
QUALIDADES_JPEG = (85, 75, 65, 55)
VARIANTES_VALIDAS = ("padrao", "alta", "miniatura", "capa")
VARIANTES_QUADRO = ("padrao", "alta", "miniatura")


@dataclass
class SaidaImagem:
    """Resposta binária de imagem + metadados textuais para o servidor MCP montar ``[TextContent, ImageContent]``."""

    meta: dict
    dados: bytes
    mime: str = "image/jpeg"

    @property
    def base64(self) -> str:
        return base64.b64encode(self.dados).decode("ascii")


def _digitos(s: str) -> str:
    return "".join(ch for ch in s if ch.isdigit())


def _normalizar_chave(valor: str) -> tuple[str, str]:
    """(chave em minúsculas, só dígitos)."""
    v = (valor or "").strip().lower().replace("@c.us", "@s.whatsapp.net")
    return v, _digitos(v)


def _chaves_bateram(chave_foto: str, filtro: str) -> bool:
    """Casa por JID exato (case-insensitive) ou por dígitos de telefone (com/sem DDI ou @s.whatsapp.net)."""
    cf, df = _normalizar_chave(chave_foto)
    cv, dv = _normalizar_chave(filtro)
    if not cv:
        return False
    if cf == cv:
        return True
    tel_foto = telefone_do_id(cf) or df
    if dv and tel_foto:
        if tel_foto == dv:
            return True
        # tolera ausência/presença de DDI (ex.: 5527... vs 27...) quando há dígitos suficientes
        if len(dv) >= 8 and len(tel_foto) >= 8 and (tel_foto.endswith(dv) or dv.endswith(tel_foto)):
            return True
    return False


def _ler_bytes_limitados(caminho: Path, max_bytes: int = MAX_BYTES_ENTRADA) -> bytes:
    if not caminho.is_file():
        raise ErroFerramenta("Arquivo de imagem não encontrado em disco.")
    tamanho = caminho.stat().st_size
    if tamanho > max_bytes:
        raise ErroFerramenta(f"Arquivo grande demais ({tamanho} bytes; limite de entrada: {max_bytes}).")
    return caminho.read_bytes()


def _ler_origem_limitada(conn: sqlite3.Connection, anexo_id: int, max_bytes: int = MAX_BYTES_ENTRADA) -> bytes:
    try:
        origem = referencia(conn, anexo_id)
        with origem.abrir() as f:
            dados = f.read(max_bytes + 1)
    except ArquivoIndisponivel:
        raise ErroFerramenta(f"Arquivo do anexo #{anexo_id} indisponível em disco.") from None
    except OSError:
        raise ErroFerramenta(f"Não foi possível ler o arquivo do anexo #{anexo_id}.") from None
    if len(dados) > max_bytes:
        raise ErroFerramenta(f"Arquivo grande demais (limite de entrada: {max_bytes} bytes).")
    return dados


def _achatar_rgb(im: Image.Image) -> Image.Image:
    """Converte para RGB, compondo canal alfa sobre fundo branco (figurinhas/PNG/WebP)."""
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        fundo = Image.new("RGB", rgba.size, (255, 255, 255))
        fundo.paste(rgba, mask=rgba.split()[3])
        return fundo
    if im.mode != "RGB":
        return im.convert("RGB")
    return im


def _preparar_jpeg(dados: bytes, lado_max: int, max_bytes: int) -> tuple[bytes, list[int], list[int]]:
    """Valida e reencoda ``dados`` em JPEG (sem EXIF) respeitando ``lado_max`` e ``max_bytes``.

    Retorna ``(jpeg_bytes, [largura_orig, altura_orig], [largura_env, altura_env])``.
    """
    try:
        with Image.open(io.BytesIO(dados)) as aberta:
            im = ImageOps.exif_transpose(aberta)
            orig = [im.width, im.height]
            im = _achatar_rgb(im)
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, ValueError):
        raise ErroFerramenta("Arquivo não é uma imagem legível.") from None

    lado = max(LADO_MIN_COMPRESSAO, int(lado_max))
    if max(im.width, im.height) > lado:
        im.thumbnail((lado, lado), Image.Resampling.LANCZOS)

    def salvar(img: Image.Image, q: int) -> bytes:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=q, optimize=True)
        return buf.getvalue()

    atual = im
    while True:
        for q in QUALIDADES_JPEG:
            out = salvar(atual, q)
            if len(out) <= max_bytes:
                return out, orig, [atual.width, atual.height]
        maior = max(atual.width, atual.height)
        if maior <= LADO_MIN_COMPRESSAO:
            raise ErroFerramenta(
                f"Não foi possível reduzir a imagem abaixo de {max_bytes} bytes (menor saída: {len(out)} bytes)."
            )
        novo_lado = max(LADO_MIN_COMPRESSAO, int(maior * 0.8))
        atual = atual.copy()
        atual.thumbnail((novo_lado, novo_lado), Image.Resampling.LANCZOS)


def _chaves_da_conversa(conn: sqlite3.Connection, conversa_id: int) -> list[str]:
    """Coleta JIDs e telefones associados a uma conversa (direta, grupo, membros, remetentes e contas titulares)."""
    conv = conn.execute("SELECT id, jid, numero FROM conversas WHERE id = ?", (conversa_id,)).fetchone()
    if conv is None:
        raise ErroFerramenta(f"Conversa não encontrada: #{conversa_id}.")
    chaves: set[str] = set()
    for col in (conv["jid"], conv["numero"]):
        if col:
            chaves.add(col)
    for r in conn.execute("SELECT identificador, telefone FROM conversa_membros WHERE conversa_id = ?", (conversa_id,)):
        if r["identificador"]:
            chaves.add(r["identificador"])
        if r["telefone"]:
            chaves.add(r["telefone"])
    for r in conn.execute(
        f"SELECT DISTINCT a.remetente FROM audios a WHERE a.conversa_id = ? AND {ativa()} AND a.remetente IS NOT NULL",
        (conversa_id,),
    ):
        if r[0]:
            chaves.add(r[0])
    for r in conn.execute(
        "SELECT ct.numero FROM contas ct "
        f"WHERE ct.numero IS NOT NULL AND ct.id IN (SELECT DISTINCT a.conta_id FROM audios a "
        f"WHERE a.conversa_id = ? AND {ativa()} AND a.conta_id IS NOT NULL)",
        (conversa_id,),
    ):
        if r[0]:
            chaves.add(r[0])
    return sorted(chaves)


def _nomes_por_chave(conn: sqlite3.Connection) -> dict[str, str]:
    """Mapa auxiliar (chave/telefone -> nome conhecido nas conversas) para rotular fotos sem inventar identidade."""
    nomes: dict[str, str] = {}
    for r in conn.execute("SELECT jid, numero, nome FROM conversas WHERE nome IS NOT NULL AND trim(nome) != ''"):
        if r["jid"]:
            nomes.setdefault(r["jid"].lower(), r["nome"])
        if r["numero"]:
            nomes.setdefault(_digitos(r["numero"]), r["nome"])
    return nomes


def _fotos_ativas(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Fotos de perfil com arquivo local de fontes ativas, ordenadas por modificação crescente (desempate por id)."""
    return conn.execute(
        f"SELECT f.id, f.fonte_id, f.app, f.chave, f.titular, f.sha256, f.tamanho, "
        f"f.modificado_em, f.estado_origem, f.arquivo_local, f.hash_ok "
        f"FROM fotos_perfil f "
        f"WHERE {ativa('f.fonte_id')} AND f.arquivo_local IS NOT NULL "
        f"ORDER BY coalesce(f.modificado_em, ''), f.id"
    ).fetchall()


def _foto_para_dict(r: sqlite3.Row, nomes: dict[str, str], tz: str) -> dict:
    tel = telefone_do_id(r["chave"])
    nome = nomes.get(r["chave"].lower()) or (nomes.get(tel) if tel else None)
    mod_local = hora_local(r["modificado_em"], tz) if r["modificado_em"] else None
    return {
        "foto_id": r["id"],
        "chave": r["chave"],
        "telefone": tel,
        "nome": nome,
        "titular": bool(r["titular"]),
        "fonte_id": r["fonte_id"],
        "modificado_em": mod_local,
        "sha256": r["sha256"],
        "hash_ok": None if r["hash_ok"] is None else bool(r["hash_ok"]),
        "estado_origem": r["estado_origem"],
    }


def _eh_pdf_anexo(mime: str | None, nome: str | None) -> bool:
    return (mime or "").lower() == "application/pdf" or (nome or "").lower().endswith(".pdf")


def _eh_imagem_anexo(tipo: str | None, mime: str | None) -> bool:
    return (tipo or "") in ("imagem", "figurinha") or (mime or "").lower().startswith("image/")


def _eh_video_anexo(tipo: str | None, mime: str | None) -> bool:
    return (tipo or "") == "video" or (mime or "").lower().startswith("video/")


def _resolver_anexo(
    conn: sqlite3.Connection,
    item_id: int | None,
    anexo_id: int | None,
    *,
    exigir_video: bool = False,
) -> tuple[sqlite3.Row, list[dict]]:
    """Valida e devolve ``(linha_do_anexo, outros_anexos_do_item)``, respeitando ``ativa()`` e ``principal()``."""
    if (item_id is None) == (anexo_id is None):
        raise ErroFerramenta("Informe exatamente um entre item_id e anexo_id.")

    if anexo_id is not None:
        r = conn.execute(
            "SELECT x.id, x.audio_id, x.tipo, x.nome, x.mime, x.sha256, x.hash_ok "
            "FROM anexos x JOIN audios a ON a.id = x.audio_id "
            f"WHERE x.id = ? AND {ativa()} AND {principal()}",
            (anexo_id,),
        ).fetchone()
        if r is None:
            raise ErroFerramenta(f"Anexo não encontrado ou indisponível: #{anexo_id}.")
        outros = [
            {"id": o["id"], "tipo": o["tipo"], "nome": o["nome"], "mime": o["mime"]}
            for o in conn.execute(
                "SELECT id, tipo, nome, mime FROM anexos WHERE audio_id = ? AND id != ? ORDER BY seq, id",
                (r["audio_id"], r["id"]),
            )
        ]
        return r, outros

    # item_id informado
    item = conn.execute(
        f"SELECT a.id FROM audios a WHERE a.id = ? AND {ativa()} AND {principal()}",
        (item_id,),
    ).fetchone()
    if item is None:
        raise ErroFerramenta(f"Item não encontrado ou indisponível: #{item_id}.")

    todos = conn.execute(
        "SELECT x.id, x.audio_id, x.tipo, x.nome, x.mime, x.sha256, x.hash_ok "
        "FROM anexos x WHERE x.audio_id = ? ORDER BY x.seq, x.id",
        (item_id,),
    ).fetchall()
    if not todos:
        raise ErroFerramenta(f"O item #{item_id} não possui anexos.")

    if exigir_video:
        candidatos = [x for x in todos if _eh_video_anexo(x["tipo"], x["mime"])]
        rotulo = "de vídeo"
    else:
        candidatos = [
            x
            for x in todos
            if _eh_imagem_anexo(x["tipo"], x["mime"])
            or _eh_pdf_anexo(x["mime"], x["nome"])
            or _eh_video_anexo(x["tipo"], x["mime"])
        ]
        rotulo = "visual (imagem, figurinha, PDF ou vídeo)"

    if not candidatos:
        raise ErroFerramenta(f"O item #{item_id} não possui anexo {rotulo}.")
    if len(candidatos) > 1:
        ids_str = ", ".join(f"#{c['id']} ({c['tipo']}: {c['nome'] or 'sem nome'})" for c in candidatos)
        raise ErroFerramenta(f"O item #{item_id} tem mais de um anexo {rotulo}; informe anexo_id: {ids_str}.")

    escolhido = candidatos[0]
    outros = [
        {"id": o["id"], "tipo": o["tipo"], "nome": o["nome"], "mime": o["mime"]}
        for o in todos
        if o["id"] != escolhido["id"]
    ]
    return escolhido, outros


# ─── Ferramentas MCP ─────────────────────────────────────────────────────────


def listar_fotos_perfil(
    ctx: Contexto,
    caso: str,
    conversa_id: int | None = None,
    chaves: list[str] | None = None,
    busca: str | None = None,
    limite: int = 50,
    offset: int = 0,
) -> dict:
    """Lista/mapeia fotos de perfil do WhatsApp em cache no aparelho (somente fontes ativas com arquivo)."""
    lim = teto(limite, 200)
    off = max(0, int(offset))
    params = {
        "conversa_id": conversa_id,
        "chaves": chaves,
        "busca": busca,
        "limite": lim,
        "offset": off,
    }
    with SessaoCaso(ctx, caso, "listar_fotos_perfil", params) as s:
        filtros_chave: list[str] = []
        if conversa_id is not None:
            filtros_chave.extend(_chaves_da_conversa(s.conn, conversa_id))
        if chaves:
            filtros_chave.extend(c for c in chaves if c and c.strip())

        nomes = _nomes_por_chave(s.conn)
        termo = (busca or "").strip().lower()

        filtradas: list[dict] = []
        for r in _fotos_ativas(s.conn):
            if not Path(r["arquivo_local"]).is_file():
                continue
            if (conversa_id is not None or chaves) and not any(_chaves_bateram(r["chave"], c) for c in filtros_chave):
                continue
            item = _foto_para_dict(r, nomes, s.cc.timezone)
            if termo:
                hay = " ".join(filter(None, [item["chave"], item["telefone"], item["nome"]])).lower()
                if termo not in hay:
                    continue
            filtradas.append(item)

        total = len(filtradas)
        # ``por_chave`` acompanha a página (a do conjunto inteiro passaria do teto) e conta no tamanho dela.
        linhas = [
            {"foto": f, "por_chave": {k: f["foto_id"] for k in (f["chave"], f["telefone"]) if k}}
            for f in filtradas[off : off + lim]
        ]
        linhas = linhas[: _cabem(linhas, ctx.cfg.mcp.max_caracteres)]
        pagina = [x["foto"] for x in linhas]
        por_chave = {k: v for x in linhas for k, v in x["por_chave"].items()}
        prox = off + len(pagina) if off + len(pagina) < total else None
        resp = {
            "aviso": AVISO,
            "aviso_fotos": AVISO_FOTOS,
            "total": total,
            "offset": off,
            "proximo_offset": prox,
            "por_chave": por_chave,
            "fotos": pagina,
        }
        return s.saida(resp, truncado=prox is not None)


def ler_foto_perfil(
    ctx: Contexto,
    caso: str,
    foto_id: int | None = None,
    chave: str | None = None,
) -> SaidaImagem:
    """Devolve a imagem (JPEG) e os metadados de uma foto de perfil, por ``foto_id`` ou ``chave`` (JID/telefone)."""
    if (foto_id is None) == (chave is None):
        raise ErroFerramenta("Informe exatamente um entre foto_id e chave.")
    params = {"foto_id": foto_id, "chave": chave}
    with SessaoCaso(ctx, caso, "ler_foto_perfil", params) as s:
        alvo: sqlite3.Row | None = None
        if foto_id is not None:
            alvo = s.conn.execute(
                f"SELECT f.id, f.fonte_id, f.app, f.chave, f.titular, f.sha256, f.tamanho, "
                f"f.modificado_em, f.estado_origem, f.arquivo_local, f.hash_ok "
                f"FROM fotos_perfil f "
                f"WHERE f.id = ? AND {ativa('f.fonte_id')} AND f.arquivo_local IS NOT NULL",
                (foto_id,),
            ).fetchone()
            if alvo is None:
                raise ErroFerramenta(f"Foto de perfil não encontrada: #{foto_id}.")
        else:
            # ordem crescente: sobrescreve com a mais recente (igual a fotos_perfil.mapa)
            for r in _fotos_ativas(s.conn):
                if _chaves_bateram(r["chave"], chave or ""):
                    alvo = r
            if alvo is None:
                raise ErroFerramenta(f"Foto de perfil não encontrada para a chave: {chave}.")

        bruto = _ler_bytes_limitados(Path(alvo["arquivo_local"]))
        jpeg, dim_orig, dim_env = _preparar_jpeg(bruto, s.ctx.cfg.mcp.max_lado_imagem, s.ctx.cfg.mcp.max_bytes_imagem)
        nomes = _nomes_por_chave(s.conn)
        meta = {
            "aviso": AVISO,
            "aviso_fotos": AVISO_FOTOS,
            **_foto_para_dict(alvo, nomes, s.cc.timezone),
            "mime": "image/jpeg",
            "dimensoes_originais": dim_orig,
            "dimensoes_enviadas": dim_env,
            "bytes_enviados": len(jpeg),
        }
        s.saida(meta, bytes_imagem=len(jpeg))
        return SaidaImagem(meta=meta, dados=jpeg)


def listar_quadros_video(
    ctx: Contexto,
    caso: str,
    item_id: int | None = None,
    anexo_id: int | None = None,
    incluir_sugestoes: bool = False,
) -> dict:
    """Lista os quadros já salvos em ``midia/quadros`` de um vídeo (sem disparar ffmpeg sob demanda)."""
    params = {"item_id": item_id, "anexo_id": anexo_id, "incluir_sugestoes": bool(incluir_sugestoes)}
    with SessaoCaso(ctx, caso, "listar_quadros_video", params) as s:
        anexo, _ = _resolver_anexo(s.conn, item_id, anexo_id, exigir_video=True)
        qs = quadros_do_anexo(s.conn, anexo["id"])
        quadros: list[dict] = []
        for idx, q in enumerate(qs):
            arq = q.get("arquivo") or ""
            disponivel = bool(arq) and caminho_quadro(s.conn, arq) is not None
            tempo = float(q.get("tempo") or 0.0)
            info: dict = {
                "quadro": idx,
                "tempo": tempo,
                "tempo_mmss": mmss(tempo),
                "sha256": q.get("sha256"),
                "nitidez": q.get("nitidez"),
                "disponivel": disponivel,
                "ocr": q.get("ocr"),
            }
            if incluir_sugestoes and q.get("descricao"):
                info["descricao"] = q.get("descricao")
                info["origem_descricao"] = ORIGEM["ia"]
            quadros.append(info)

        resp: dict = {
            "aviso": AVISO,
            "item_id": anexo["audio_id"],
            "anexo_id": anexo["id"],
            "nome": anexo["nome"],
            "sha256_anexo": anexo["sha256"],
            "total_quadros": len(quadros),
            "quadros": quadros,
        }
        if incluir_sugestoes and any("descricao" in q for q in quadros):
            resp["aviso_ia"] = AVISO_DESCRICAO_IA
        return s.saida(resp, ids=[anexo["audio_id"]])


def ler_imagem(
    ctx: Contexto,
    caso: str,
    item_id: int | None = None,
    anexo_id: int | None = None,
    variante: str = "padrao",
    quadro: int | None = None,
    lado_max: int | None = None,
) -> SaidaImagem:
    """Devolve a imagem (JPEG) de um anexo (imagem, figurinha, capa de PDF, miniatura de vídeo) ou de um quadro
    específico de vídeo (``quadro=0..N-1``)."""
    var = (variante or "padrao").strip().lower()
    if var not in VARIANTES_VALIDAS:
        raise ErroFerramenta(f"Variante inválida: {variante}. Use uma entre: {', '.join(VARIANTES_VALIDAS)}.")

    params = {
        "item_id": item_id,
        "anexo_id": anexo_id,
        "variante": var,
        "quadro": quadro,
        "lado_max": lado_max,
    }
    with SessaoCaso(ctx, caso, "ler_imagem", params) as s:
        teto_lado = s.ctx.cfg.mcp.max_lado_imagem
        teto_bytes = s.ctx.cfg.mcp.max_bytes_imagem

        def _lado_efetivo(padrao_variante: int) -> int:
            base = min(padrao_variante, teto_lado)
            if lado_max is None:
                return base
            return max(LADO_MIN_COMPRESSAO, min(int(lado_max), teto_lado))

        anexo, outros = _resolver_anexo(s.conn, item_id, anexo_id, exigir_video=(quadro is not None))
        aid = anexo["id"]
        audio_id = anexo["audio_id"]
        ref_item = referencias(s.conn, [audio_id], s.cc.timezone).get(audio_id)

        quadro_meta: dict | None = None
        if quadro is not None:
            if var not in VARIANTES_QUADRO:
                raise ErroFerramenta(
                    f"Variante '{var}' não se aplica a quadro de vídeo; use: {', '.join(VARIANTES_QUADRO)}."
                )
            idx = int(quadro)
            qs = quadros_do_anexo(s.conn, aid)
            if idx < 0 or idx >= len(qs):
                raise ErroFerramenta(f"Quadro inválido: {idx} (o anexo #{aid} tem {len(qs)} quadro(s) salvo(s)).")
            q = qs[idx]
            rel = q.get("arquivo") or ""
            caminho = caminho_quadro(s.conn, rel) if rel else None
            if caminho is None:
                raise ErroFerramenta(f"Arquivo do quadro {idx} do anexo #{aid} não encontrado em disco.")
            bruto = _ler_bytes_limitados(caminho)
            lado_alvo = _lado_efetivo(256 if var == "miniatura" else LADO_ALTA if var == "alta" else LADO_PADRAO)
            variante_efetiva = var
            tempo = float(q.get("tempo") or 0.0)
            quadro_meta = {
                "indice": idx,
                "total_quadros": len(qs),
                "tempo": tempo,
                "tempo_mmss": mmss(tempo),
                "sha256": q.get("sha256"),
                "nitidez": q.get("nitidez"),
                "ocr": q.get("ocr"),
            }
        elif _eh_pdf_anexo(anexo["mime"], anexo["nome"]):
            if var == "alta":
                raise ErroFerramenta("Para PDF, use variante='capa' (ou 'padrao'/'miniatura').")
            p_capa = capa_pdf(s.conn, aid)
            if p_capa is None:
                raise ErroFerramenta(
                    f"Não foi possível obter a capa do PDF #{aid} (arquivo ausente, com senha ou sem pdftoppm)."
                )
            bruto = _ler_bytes_limitados(p_capa)
            lado_alvo = _lado_efetivo(320 if var != "miniatura" else 256)
            variante_efetiva = "capa"
        elif _eh_video_anexo(anexo["tipo"], anexo["mime"]):
            if var != "miniatura":
                raise ErroFerramenta(
                    f"O anexo #{aid} é um vídeo: use variante='miniatura' ou liste os quadros com "
                    "listar_quadros_video e chame ler_imagem com quadro=N."
                )
            p_mini = miniatura(s.conn, aid)
            if p_mini is None:
                raise ErroFerramenta(
                    f"Não foi possível gerar miniatura do vídeo #{aid} (arquivo ausente ou sem ffmpeg)."
                )
            bruto = _ler_bytes_limitados(p_mini)
            lado_alvo = _lado_efetivo(256)
            variante_efetiva = "miniatura"
        elif _eh_imagem_anexo(anexo["tipo"], anexo["mime"]):
            if var == "capa":
                raise ErroFerramenta("A variante 'capa' é apenas para documentos PDF.")
            if var == "miniatura":
                p_mini = miniatura(s.conn, aid)
                bruto = _ler_bytes_limitados(p_mini) if p_mini is not None else _ler_origem_limitada(s.conn, aid)
                lado_alvo = _lado_efetivo(256)
                variante_efetiva = "miniatura"
            else:
                bruto = _ler_origem_limitada(s.conn, aid)
                lado_alvo = _lado_efetivo(LADO_ALTA if var == "alta" else LADO_PADRAO)
                variante_efetiva = var
        else:
            raise ErroFerramenta(f"O anexo #{aid} (tipo '{anexo['tipo']}') não é imagem, PDF nem vídeo.")

        jpeg, dim_orig, dim_env = _preparar_jpeg(bruto, lado_alvo, teto_bytes)
        meta: dict = {
            "aviso": AVISO,
            "item": ref_item,
            "anexo": {
                "id": aid,
                "tipo": anexo["tipo"],
                "nome": anexo["nome"],
                "mime": anexo["mime"],
                "sha256": anexo["sha256"],
                "hash_ok": None if anexo["hash_ok"] is None else bool(anexo["hash_ok"]),
            },
            "variante_efetiva": variante_efetiva,
            "mime": "image/jpeg",
            "dimensoes_originais": dim_orig,
            "dimensoes_enviadas": dim_env,
            "bytes_enviados": len(jpeg),
        }
        if quadro_meta is not None:
            meta["quadro"] = quadro_meta
        if outros:
            meta["outros_anexos"] = outros
        s.saida(meta, ids=[audio_id], bytes_imagem=len(jpeg))
        return SaidaImagem(meta=meta, dados=jpeg)
