"""Texto e descrição das mídias e processamento de itens escolhidos (menu "Processar")."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Literal

from pydantic import BaseModel, Field

from kinsight import caminhos
from kinsight.api.respostas.operacoes import midia as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.analise import (
    AnaliseLLM,
    ParamsAnalise,
    _plano,
    provedor_da_analise,
)
from kinsight.tarefas.operacoes.comum import _avisar_gpu, ler_identificadores
from kinsight.tarefas.operacoes.transcricao import (
    ParamsTranscricao,
    TranscreverWhisper,
    _cfg_transcricao,
    _log_vocabulario,
    _vocabulario,
)

# ─── Texto das mídias (UFDR, Etapa 3) ────────────────────────────────────────

SEGUNDOS_OCR = 1.5  # por imagem legível, por processo (tesseract, CPU)
SEGUNDOS_VIDEO = 20.0  # por vídeo com som (duração típica do WhatsApp ÷ velocidade do Whisper + carga)
SEGUNDOS_PDF = 2.0  # por documento: pdftotext, e OCR nas páginas escaneadas (estimativa, não medida), por processo
SEGUNDOS_VISAO = 15.0  # por imagem, gemma4:12b numa RTX 3060 (estimativa)
SEGUNDOS_VISAO_VIDEO = 25.0  # por vídeo: 6 quadros + OCR + fala numa chamada (estimativa)


class ParamsMidia(BaseModel):
    imagens: bool = Field(default=True, title="Imagens", description="OCR (texto que aparece na imagem).")
    documentos: bool = Field(
        default=True, title="Documentos", description="Texto dos PDFs; páginas escaneadas passam pelo OCR."
    )
    videos: bool = Field(default=True, title="Vídeos", description="Fala do vídeo transcrita com o Whisper (GPU).")
    visao: bool = Field(
        default=False,
        title="Descrever imagens e vídeos com IA",
        description="O modelo de visão do perfil descreve cada imagem legível e, com Vídeos marcado, "
        "analisa cada vídeo (até 6 quadros + texto na tela + fala) e aponta itens de "
        "interesse com o instante. "
        "Lento (alguns segundos por imagem) e não calibrado: é sugestão para revisar.",
    )
    perfil: str | None = Field(
        default=None,
        title="Perfil de LLM (visão)",
        description="Vazio: o perfil padrão do caso. Precisa aceitar imagens. "
        'A marca "possível menor" só é pedida a modelo local.',
        json_schema_extra={"formato": "perfil_llm"},
    )
    conversas: list[int] = Field(
        default_factory=list, title="Conversas", description="Vazio: todas.", json_schema_extra={"formato": "conversas"}
    )
    anexos: list[int] = Field(default_factory=list, max_length=100_000, title="Anexos (IDs)")
    limite: int | None = Field(default=None, ge=1, title="Limite de anexos")
    refazer: bool = Field(
        default=False,
        title="Refazer",
        description="Processa de novo mesmo o que já foi extraído (a correção do analista é mantida).",
    )

    def tipos(self) -> list[str]:
        return [
            t for t, sim in (("imagem", self.imagens), ("documento", self.documentos), ("video", self.videos)) if sim
        ]


def _provedor_visao(perfil_nome: str | None, config: ConfigCaso):
    from kinsight.config import get_config
    from kinsight.llm.provedores import criar_provedor, perfil_por_nome
    from kinsight.midia import verificar_visao

    nome, perfil = perfil_por_nome(get_config(), perfil_nome or config.llm_perfil)
    prov = criar_provedor(nome, perfil)
    try:
        info = verificar_visao(prov, config.autorizacao_llm_externo)
    except BaseException:
        prov.fechar()
        raise
    return prov, info


def _processar_midia(
    ctx: Contexto,
    anexos: list,
    *,
    tipos_texto: set[str],
    falas: bool,
    visao: bool,
    videos_ia: bool,
    refazer: bool,
    perfil: str | None,
    anexos_visao: list | None = None,
) -> dict:
    """OCR/PDF (``tipos_texto``), fala dos vídeos (Whisper), descrição das imagens e análise dos vídeos pela IA de
    visão, nesta ordem, só nos ``anexos`` dados. Atualiza a busca dos itens. Devolve o resumo por etapa.
    ``anexos_visao``: os anexos que a IA de visão vê, quando não são os mesmos do texto (o menu Processar pode pedir
    só o OCR das imagens e, junto, a descrição de tudo); ``None`` = os mesmos ``anexos``, lista vazia = nenhum."""
    from kinsight.midia import (
        analisar_videos,
        atualizar_busca,
        descrever,
        extrair_falas,
        extrair_textos,
        motores,
        videos_pendentes,
    )

    conn = ctx.conn
    out: dict = {}
    para_visao = anexos if anexos_visao is None else anexos_visao
    # Caso levado de outro computador ou disco desmontado: sem isto a tarefa "concluía" em 1 s sem tocar em nada.
    if aviso := caminhos.avisar_origens([*anexos, *para_visao], "mídias"):
        ctx.log(aviso, "aviso")

    def relatar(nome: str, st) -> None:
        ctx.log(
            f"{nome}: {st.com_texto} com texto · {st.vazias} sem texto · {st.miniaturas} miniaturas · "
            f"{st.herdados} com o mesmo conteúdo de outro · {st.sem_arquivo} sem arquivo"
            + (f" · {st.nao_suportados} formato não suportado" if st.nao_suportados else "")
            + (f" · {st.ilegiveis} arquivos ilegíveis (corrompidos)" if st.ilegiveis else "")
            + (f" · {st.falhas} falhas" if st.falhas else ""),
            "aviso" if st.falhas else "info",
        )
        for e in st.erros:
            ctx.log(e, "aviso")
        out[nome.lower()] = {k: v for k, v in vars(st).items() if k != "erros"} | {"erros": len(st.erros)}

    textos = [a for a in anexos if a["tipo"] in ("imagem", "documento") and a["tipo"] in tipos_texto]
    if textos:
        ctx.etapa("Lendo texto das imagens e documentos", len(textos))
        st = extrair_textos(
            conn,
            textos,
            refazer=refazer,
            usuario=ctx.usuario,
            cancelado=ctx.verificar_cancelamento,
            progresso=lambda f, t: ctx.progresso(f, t, f"{f} de {t}"),
        )
        ctx.log(f"OCR: {motores.versao_tesseract()} ({motores.idiomas_ocr()}) · PDF: {motores.versao_pdftotext()}")
        relatar("Imagens e documentos", st)

    videos = videos_pendentes(conn, [a for a in anexos if a["tipo"] == "video"], refazer) if falas else []
    if videos:
        from kinsight.transcricao import Transcritor

        cfg, t = _cfg_transcricao()
        _avisar_gpu(ctx)
        ctx.etapa(f"Carregando o Whisper ({t.modelo})")
        tr = Transcritor(t, cfg.resolve(t.dir_modelos), _vocabulario(ctx))
        try:
            _log_vocabulario(ctx, tr)
            ctx.etapa("Transcrevendo a fala dos vídeos", len(videos))
            st = extrair_falas(
                conn,
                tr,
                videos,
                refazer=refazer,
                usuario=ctx.usuario,
                cancelado=ctx.verificar_cancelamento,
                progresso=lambda f, tot: ctx.progresso(f, tot, f"{f} de {tot}"),
            )
        finally:
            tr.fechar()  # libera a GPU antes do modelo de visão
        relatar("Vídeos", st)

    if visao or videos_ia:
        prov, info = _provedor_visao(perfil, ctx.config)
        try:
            imgs = [a for a in para_visao if a["tipo"] in ("imagem", "documento")] if visao else []
            if imgs:
                ctx.etapa(f"Descrevendo as imagens ({info['modelo']})", len(imgs))
                ctx.log("As descrições são sugestões da IA (não calibradas): revise antes de usar.", "aviso")
                st = descrever(
                    conn,
                    prov,
                    imgs,
                    refazer=refazer,
                    info_modelo=info,
                    usuario=ctx.usuario,
                    cancelado=ctx.verificar_cancelamento,
                    progresso=lambda f, tot: ctx.progresso(f, tot, f"{f} de {tot}"),
                )
                relatar("Descrições", st)
            vids = [a for a in para_visao if a["tipo"] == "video"] if videos_ia else []
            if vids:
                ctx.etapa(f"Analisando os vídeos: quadros, texto na tela e fala ({info['modelo']})", len(vids))
                st = analisar_videos(
                    conn,
                    prov,
                    vids,
                    refazer=refazer,
                    info_modelo=info,
                    usuario=ctx.usuario,
                    cancelado=ctx.verificar_cancelamento,
                    progresso=lambda f, tot: ctx.progresso(f, tot, f"{f} de {tot}"),
                )
                relatar("Vídeos (IA)", st)
        finally:
            prov.fechar()

    atualizar_busca(conn, {a["audio_id"] for a in [*anexos, *para_visao]})
    conn.commit()
    return out


@registrar
class ExtrairMidia(Operacao):
    nome = "extrair_midia"
    titulo = "Extrair texto das mídias"
    descricao = (
        "Lê o texto das imagens (OCR), dos documentos (PDF) e a fala dos vídeos (Whisper), tudo local. "
        "Opcionalmente, o modelo de visão do perfil descreve as imagens e analisa os vídeos (quadros, texto "
        "na tela e fala juntos). Miniaturas (só a prévia do WhatsApp) "
        "são identificadas e puladas; figurinhas ficam de fora. O texto entra na busca e aparece nas "
        "conversas; o analista pode corrigir."
    )
    Params = ParamsMidia
    Previa = resp.PreviaMidia
    Resultado = resp.ResultadoMidia
    tem_previa = True
    exclusiva = False  # grava só nas próprias tabelas e na coluna de busca, em transações curtas

    def rotulo(self, p: ParamsMidia) -> str:
        nomes = {"imagem": "imagens", "documento": "documentos", "video": "vídeos"}
        alvo = ", ".join(nomes[t] for t in p.tipos()) or "nada"
        return f"Extrair texto das mídias · {alvo}" + (" · com IA" if p.visao else "")

    def validar(self, p: ParamsMidia, conn: sqlite3.Connection) -> None:
        from kinsight.midia import motores

        if not p.tipos() and not p.visao:
            raise ValueError("Escolha ao menos um tipo de mídia.")
        if p.imagens or p.documentos or p.videos:
            motores.idiomas_ocr()  # tesseract com português instalado
        if p.documentos:
            motores.versao_pdftotext()

    def prever(self, p: ParamsMidia, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.midia import resumo

        tipos = p.tipos() or (["imagem"] if p.visao else [])
        r = resumo(
            conn, tipos, conversas=p.conversas or None, anexos=p.anexos or None, refazer=p.refazer, visao=p.visao
        )
        img, doc, vid = (r.get(t, {}) for t in ("imagem", "documento", "video"))
        imagens = img.get("conteudos_distintos", 0) - img.get("provaveis_miniaturas", 0)
        documentos = doc.get("conteudos_distintos", 0) - doc.get("provaveis_miniaturas", 0)
        videos = vid.get("conteudos_distintos", 0) - vid.get("provaveis_miniaturas", 0)
        seg = (
            SEGUNDOS_OCR * max(imagens, 0) / 4 + SEGUNDOS_PDF * max(documentos, 0) / 4 + SEGUNDOS_VIDEO * max(videos, 0)
        )
        if p.visao:
            seg += SEGUNDOS_VISAO * max(img.get("descricao_pendentes", 0) - img.get("provaveis_miniaturas", 0), 0)
            seg += SEGUNDOS_VISAO_VIDEO * vid.get("descricao_pendentes", 0)
        return {"por_tipo": r, "segundos": int(seg) + 15, "visao": p.visao}

    def executar(self, ctx: Contexto, p: ParamsMidia) -> dict:
        from kinsight.midia import selecionar

        conn = ctx.conn
        anexos = selecionar(
            conn,
            p.tipos() or ["imagem", "documento"],
            conversas=p.conversas or None,
            anexos=p.anexos or None,
            limite=p.limite,
        )
        ctx.log(f"{len(anexos)} anexos no escopo")
        out = _processar_midia(
            ctx,
            anexos,
            tipos_texto={t for t in p.tipos() if t != "video"},
            falas=p.videos,
            visao=p.visao,
            videos_ia=p.visao and p.videos,
            refazer=p.refazer,
            perfil=p.perfil,
        )
        audit(
            conn,
            ctx.usuario,
            "extrair_midia",
            None,
            json.dumps({"parametros": p.model_dump(), "resultado": out}, ensure_ascii=False),
        )
        ler_identificadores(ctx)
        return out


# ─── Processar itens escolhidos (menu "Processar" das telas) ─────────────────

PASSOS_ITENS = ("texto", "descricao", "classificar")


class ParamsItens(BaseModel):
    itens: list[int] = Field(min_length=1, max_length=100_000, title="Itens (IDs)")
    passos: list[Literal["texto", "descricao", "classificar"]] = Field(
        min_length=1,
        title="Passos",
        description="texto = transcrever o áudio (Whisper), ler o texto da imagem ou do documento (OCR/PDF) e "
        "transcrever a fala do vídeo; descricao = descrever a imagem e analisar o vídeo com a IA de "
        "visão; classificar = triagem por IA, com as mensagens anteriores da conversa como contexto. "
        "Rodam nesta ordem.",
    )
    refazer: bool = Field(
        default=True,
        title="Refazer",
        description="Processa de novo mesmo o que já foi feito; o resultado novo substitui o anterior (fica só o "
        "original da fonte, a correção do analista e a versão em uso que a nova não substituiu).",
    )
    usar_transcricao: bool = Field(
        default=True,
        title="Usar a transcrição nova",
        description="Passa a usar o texto do Whisper nos áudios transcritos (o original da fonte fica guardado e "
        "pode voltar em Transcrições). Transcrições suspeitas de texto inventado não são adotadas.",
    )
    perfil: str | None = Field(
        default=None,
        title="Perfil de LLM (classificação)",
        description="Vazio: o perfil padrão do caso.",
        json_schema_extra={"formato": "perfil_llm"},
    )
    paralelo: int | None = Field(
        default=None,
        ge=1,
        le=64,
        title="Em paralelo (classificação)",
        description="Conversas classificadas ao mesmo tempo. Vazio: o valor do perfil.",
    )
    perfil_visao: str | None = Field(
        default=None,
        title="Perfil de LLM (visão)",
        description="Vazio: o perfil padrão do caso.",
        json_schema_extra={"formato": "perfil_llm"},
    )
    tipos: list[Literal["audio", "imagem", "documento", "video"]] | None = Field(
        default=None,
        title="Tipos de mídia do passo texto",
        description="Restringe só o passo texto: audio = transcrição, imagem = OCR, documento = texto do PDF, "
        "video = fala do vídeo. Vazio: todos. A descrição pela IA de visão não é afetada.",
    )


@registrar
class ProcessarItens(Operacao):
    nome = "processar_itens"
    titulo = "Processar itens"
    descricao = (
        "Processa só os itens escolhidos, em sequência: transcrição ou texto (áudio, imagem, documento, "
        "fala do vídeo), descrição pela IA de visão e classificação pela IA. É o que o menu Processar das "
        "telas lança."
    )
    Params = ParamsItens
    Resultado = resp.ResultadoItens
    exclusiva = False  # grava só nos itens escolhidos, em transações curtas

    def parcial(self, resultado: dict) -> str | None:
        return AnaliseLLM().parcial(resultado.get("classificacao") or {})

    def rotulo(self, p: ParamsItens) -> str:
        nomes = {"texto": "texto", "descricao": "descrição por IA", "classificar": "classificação"}
        passos = " → ".join(nomes[x] for x in PASSOS_ITENS if x in p.passos)
        alvo = f"item #{p.itens[0]}" if len(p.itens) == 1 else f"{len(p.itens)} itens"
        restrito = ""
        if p.tipos is not None and "texto" in p.passos:
            rotulos = {"audio": "áudios", "imagem": "imagens", "documento": "documentos", "video": "vídeos"}
            restrito = " (" + ", ".join(rotulos[t] for t in rotulos if t in p.tipos) + ")"
        return f"Processar {alvo} · {passos}{restrito}"

    def validar(self, p: ParamsItens, conn: sqlite3.Connection) -> None:
        from kinsight.casos import ler_config

        ids = sorted(set(p.itens))
        achados = sum(
            conn.execute(f"SELECT count(*) FROM audios WHERE id IN ({','.join('?' * len(lote))})", lote).fetchone()[0]
            for lote in (ids[i : i + 900] for i in range(0, len(ids), 900))
        )
        if achados < len(ids):
            raise ValueError(f"{len(ids) - achados} item(ns) não existem neste caso.")
        if "classificar" in p.passos:
            provedor_da_analise(ParamsAnalise(perfil=p.perfil), ler_config(conn)).fechar()

    def executar(self, ctx: Contexto, p: ParamsItens) -> dict:
        from kinsight import midia, transcricao
        from kinsight.db import now_iso
        from kinsight.midia import EXTRACAO_DO_ANEXO, selecionar
        from kinsight.transcricao import adotar

        conn = ctx.conn
        inicio = now_iso()  # refazer sobrescreve: o que foi gravado antes disto e tem versão nova sai
        ids = sorted(set(p.itens))
        tipos: dict[int, str] = {}
        for i in range(0, len(ids), 900):
            lote = ids[i : i + 900]
            tipos |= {
                r[0]: r[1] or "audio"
                for r in conn.execute(f"SELECT id, tipo FROM audios WHERE id IN ({','.join('?' * len(lote))})", lote)
            }
        audios = [i for i in ids if tipos.get(i) == "audio"]
        # ``tipos`` restringe só o passo texto (quem pediu só o OCR das imagens não quer o Whisper nos áudios).
        so_tipos = None if p.tipos is None else set(p.tipos)
        if so_tipos is not None and "audio" not in so_tipos:
            audios = []
        if not p.refazer:  # só o que falta: áudios ainda sem texto
            audios = [
                i
                for i in audios
                if not conn.execute("SELECT trim(coalesce(transcricao, '')) FROM audios WHERE id = ?", (i,)).fetchone()[
                    0
                ]
            ]
        anexos = []
        for i in range(0, len(ids), 900):
            anexos += selecionar(conn, ["imagem", "documento", "video"], itens=ids[i : i + 900])
        # Texto e descrição veem anexos diferentes quando ``tipos`` restringe: a visão fica com todos.
        anexos_texto = anexos if so_tipos is None else [a for a in anexos if a["tipo"] in so_tipos]
        ctx.log(f"{len(ids)} item(ns): {len(audios)} áudio(s), {len(anexos)} mídia(s) com arquivo anexo")
        out: dict = {"itens": len(ids)}

        if "texto" in p.passos and audios:
            # Cada lote já é adotado ao ser gravado (cancelar ou cair no meio não deixa texto pronto sem uso).
            r = TranscreverWhisper().executar(
                ctx, ParamsTranscricao(audios=audios, refazer=p.refazer, adotar=p.usar_transcricao)
            )
            out["transcricao"] = r
            if p.usar_transcricao and r.get("versao"):
                # Varredura final: pega também o que já tinha a versão gravada de uma tarefa anterior que não
                # chegou a adotar (a transcrição pula quem já tem a versão e não os entregaria ao lote).
                ad = adotar(conn, r["versao"], limiar_confianca=ctx.config.confianca_baixa, audios=audios)
                conn.commit()
                if ad["trocados"]:
                    audit(
                        conn,
                        ctx.usuario,
                        "adotar_transcricao",
                        r["versao"],
                        json.dumps(ad | {"audios": audios, "origem": "processar_itens"}, ensure_ascii=False),
                    )
                ctx.log(
                    f"{ad['trocados'] + r.get('adotados', 0)} áudio(s) passaram a usar {r['versao']}."
                    + (
                        f" {r['suspeitas']} suspeito(s) de texto inventado não foram adotados."
                        if r.get("suspeitas")
                        else ""
                    )
                )
                out["adotados"] = ad["trocados"] + r.get("adotados", 0)
            if p.refazer and (n := transcricao.apagar_anteriores(conn, audios, inicio)):
                ctx.log(f"{n} transcrição(ões) anterior(es) apagada(s): a nova substitui.")
                out["anteriores_apagadas"] = n
        midia_texto = "texto" in p.passos and bool(anexos_texto)
        midia_ia = "descricao" in p.passos and bool(anexos)
        if midia_texto or midia_ia:
            tipos_texto = (
                {t for t in ("imagem", "documento") if so_tipos is None or t in so_tipos} if midia_texto else set()
            )
            falas = midia_texto and (so_tipos is None or "video" in so_tipos)
            out["midia"] = _processar_midia(
                ctx,
                anexos_texto if midia_texto else [],
                tipos_texto=tipos_texto,
                falas=falas,
                visao=midia_ia,
                videos_ia=midia_ia,
                refazer=p.refazer,
                perfil=p.perfil_visao,
                anexos_visao=anexos if midia_ia else [],
            )
            if p.refazer:
                # Só as extrações dos tipos pedidos, e só dos anexos desses tipos: refazer o OCR das imagens não
                # pode levar o texto dos PDFs nem a fala dos vídeos.
                n = 0
                if midia_texto:
                    for t in tipos_texto | ({"video"} if falas else set()):
                        n += midia.apagar_anteriores(
                            conn, [a["id"] for a in anexos_texto if a["tipo"] == t], {EXTRACAO_DO_ANEXO[t]}, inicio
                        )
                if midia_ia:
                    n += midia.apagar_anteriores(conn, [a["id"] for a in anexos], {"descricao"}, inicio)
                if n:
                    ctx.log(f"{n} extração(ões) anterior(es) apagada(s): a nova substitui.")
                    out["anteriores_apagadas"] = out.get("anteriores_apagadas", 0) + n
            audit(
                conn,
                ctx.usuario,
                "extrair_midia",
                None,
                json.dumps(
                    {"itens": ids, "passos": p.passos, "tipos": p.tipos, "resultado": out["midia"]}, ensure_ascii=False
                ),
            )
        elif "descricao" in p.passos and not anexos:
            ctx.log("Nenhum dos itens tem imagem, documento ou vídeo para a IA de visão.", "aviso")
        if midia_texto or midia_ia:  # antes da classificação, que pode demorar (a leitura é de segundos)
            ler_identificadores(ctx)

        if "classificar" in p.passos:
            pa = ParamsAnalise(perfil=p.perfil, itens=ids, reanalisar=p.refazer, paralelo=p.paralelo)
            if not _plano(conn, pa).blocos:
                ctx.log("Nenhum dos itens tem texto para classificar (transcreva ou extraia o texto antes).", "aviso")
            else:
                out["classificacao"] = AnaliseLLM().executar(ctx, pa)
        return out


# ─── Vídeos para o navegador (cópia H.264) ───────────────────────────────────


class ParamsVideos(BaseModel):
    refazer: bool = Field(
        default=False, title="Tentar de novo os que falharam", description="As cópias já feitas ficam."
    )
    google_fotos: bool = Field(
        default=False,
        title="Incluir o Google Fotos e as Live Photos",
        description="Podem ser milhares de vídeos. Útil antes de gerar um Caso portátil com eles.",
    )


@registrar
class PrepararVideos(Operacao):
    nome = "preparar_videos"
    titulo = "Preparar vídeos para o navegador"
    descricao = (
        "Examina os vídeos ainda não examinados e faz a cópia H.264 dos que o navegador não toca (HEVC do "
        "iPhone, MPEG-4 antigo, 10 bits, HDR), só dos que ainda não têm. O original não muda: hash, download e "
        "relatório seguem com ele. Sem esta tarefa, a cópia é feita quando alguém abre o vídeo."
    )
    Params = ParamsVideos
    Resultado = resp.ResultadoVideos
    exclusiva = False  # grava só na própria tabela e em midia/exibicao

    def executar(self, ctx: Contexto, p: ParamsVideos) -> dict:
        from kinsight.midia import exibicao

        conn = ctx.conn
        ids = exibicao.a_preparar(conn, refazer=p.refazer, nuvem=p.google_fotos)
        ctx.etapa("Examinando e preparando os vídeos", len(ids))
        out = {"examinados": len(ids), "ja_tocavam": 0, "preparados": 0, "falhas": 0}
        t0 = time.monotonic()
        for n, anexo_id in enumerate(ids):
            r = exibicao.preparar(conn, anexo_id, refazer=p.refazer)
            if r["situacao"] == "original":
                out["ja_tocavam"] += 1
            elif r["situacao"] == "pronto":
                out["preparados"] += 1
            elif r["situacao"] == "falhou":
                out["falhas"] += 1
                ctx.log(f"anexo {anexo_id}: {r.get('detalhe')}", "aviso")
            ctx.progresso(n + 1, len(ids), f"{out['preparados']} preparados · {out['falhas']} falhas")
        out["segundos"] = round(time.monotonic() - t0, 1)
        ctx.log(
            f"{out['examinados']} examinados · {out['ja_tocavam']} já tocavam · {out['preparados']} cópias feitas"
            + (f" · {out['falhas']} falhas" if out["falhas"] else "")
        )
        audit(conn, ctx.usuario, "preparar_videos", None, json.dumps(out, ensure_ascii=False))
        return out


# ─── Miniaturas da galeria, feitas antes ─────────────────────────────────────

MINIATURAS_POR_SEGUNDO = 10.0  # com 8 ao mesmo tempo, zips em HD e vídeos no meio
BYTES_MINIATURA = 11_000
AVISOS_MAXIMOS = 100  # falhas escritas no log da tarefa


class ParamsMiniaturas(BaseModel):
    fonte_id: int | None = Field(default=None, title="Fonte", description="Vazio: todas as fontes.")
    fontes: list[int] = Field(
        default_factory=list, max_length=500, title="Fontes (IDs)", description="Várias de uma vez (Central)."
    )
    # 8: com zips em HD, cerca de 5 vezes mais fotos por segundo do que uma a uma
    paralelo: int = Field(default=8, ge=1, le=16, title="Ao mesmo tempo", description="Miniaturas em paralelo.")


@registrar
class PrepararMiniaturas(Operacao):
    nome = "preparar_miniaturas"
    titulo = "Preparar miniaturas da galeria"
    descricao = (
        "Faz antes as miniaturas das fotos, dos vídeos e das capas de PDF que a galeria mostra, para a Análise "
        "rolar sem esperar. Sem esta tarefa, cada uma é feita quando aparece na tela. Enquanto ela roda a galeria "
        "pode ficar mais lenta."
    )
    Params = ParamsMiniaturas
    Previa = resp.PreviaMiniaturas
    Resultado = resp.ResultadoMiniaturas
    tem_previa = True
    exclusiva = False  # grava só arquivos em midia/miniaturas e midia/capas

    def prever(self, p: ParamsMiniaturas, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.midia import arquivos

        faltam, prontas, senha = arquivos.faltam_miniaturas(conn, p.fonte_id, p.fontes)
        return {
            "miniaturas": len(faltam),
            "ja_existem": prontas,
            "com_senha": senha,
            "segundos": round(len(faltam) / MINIATURAS_POR_SEGUNDO),
            "bytes": len(faltam) * BYTES_MINIATURA,
        }

    def executar(self, ctx: Contexto, p: ParamsMiniaturas) -> dict:
        from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

        from kinsight.anexos_io import referencia
        from kinsight.midia import arquivos

        conn = ctx.conn
        faltam, prontas, senha = arquivos.faltam_miniaturas(conn, p.fonte_id, p.fontes)
        base = arquivos.pasta_do_caso(conn)
        ctx.etapa("Fazendo as miniaturas", len(faltam))
        out = {"feitas": 0, "ja_existiam": prontas, "com_senha": senha, "falhas": 0}
        t0 = time.monotonic()
        fila = iter(faltam)
        voando: dict = {}
        de_novo: list = []

        def gerar(pedido):  # o banco só é tocado na thread da tarefa; as outras recebem onde estão os bytes
            origem = referencia(conn, pedido.anexo_id)
            return lambda: arquivos.gerar_miniatura(origem, pedido.tipo, pedido.chave, base, guardar_heic=False)

        def andadas() -> int:  # os PDFs com senha já conhecidos não estão em ``faltam``
            return out["feitas"] + out["falhas"] + out["com_senha"] - senha

        def anotar(pedido, fazer, ultima: bool) -> None:
            try:
                erro = None if fazer() else "sem arquivo ou não decodificado"
            except Exception as e:  # uma mídia estragada não para as outras
                erro = f"{type(e).__name__}: {e}"
            protegido = bool(erro) and arquivos.com_senha(base, pedido.chave)
            if erro and not ultima and not protegido:
                de_novo.append(pedido)
                return
            if erro is None:
                out["feitas"] += 1
            elif protegido:  # não é falha: não há o que tentar de novo
                out["com_senha"] += 1
            else:
                out["falhas"] += 1
                if out["falhas"] <= AVISOS_MAXIMOS:
                    ctx.log(f"anexo {pedido.anexo_id}: {erro}", "aviso")
            n = andadas()
            ctx.progresso(n, len(faltam), f"{out['feitas']} feitas · {out['falhas']} falhas")

        executor = ThreadPoolExecutor(p.paralelo)
        try:
            while True:
                for pedido in fila:
                    voando[executor.submit(gerar(pedido))] = pedido
                    if len(voando) >= 2 * p.paralelo:
                        break
                if not voando:
                    break
                for futuro in wait(voando, return_when=FIRST_COMPLETED).done:
                    anotar(voando.pop(futuro), futuro.result, ultima=False)
                ctx.progresso(andadas(), len(faltam))  # cancelamento, mesmo sem nada anotado
        finally:
            executor.shutdown(cancel_futures=True)
        # O que falhou é tentado de novo, um a um, antes de contar como falha (leitura que falha de passagem).
        for pedido in de_novo:
            anotar(pedido, gerar(pedido), ultima=True)
        out["segundos"] = round(time.monotonic() - t0, 1)
        ctx.log(
            f"{out['feitas']} miniaturas feitas · {out['ja_existiam']} já existiam"
            + (f" · {out['com_senha']} PDFs com senha (sem miniatura)" if out["com_senha"] else "")
            + (f" · {out['falhas']} falhas (rodar de novo tenta outra vez)" if out["falhas"] else "")
        )
        audit(conn, ctx.usuario, "preparar_miniaturas", None, json.dumps(out | p.model_dump(), ensure_ascii=False))
        return out
