"""Análise de vídeo por modelo de visão (quadros + fala)."""

from __future__ import annotations

import base64
import re
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path

from kinsight.llm.provedores import ErroConfiguracao
from kinsight.log import logger
from kinsight.midia import motores, paralelo
from kinsight.midia.arquivos import PASTA_QUADROS, mmss, pasta_do_caso
from kinsight.midia.falas import _fala_em_uso, _texto_da_fala
from kinsight.midia.itens import (
    CATEGORIAS,
    IDADE,
    MARCA_ARMA,
    SEM_IDADE,
    SEM_MARCA,
    _linha_itens,
    itens_validos,
    marca_prioridade,
    sem_idade_com_nudez,
    sem_marca_de_arma,
)
from kinsight.midia.registro import Estatisticas, Heranca, Registro, _falha, _sha, atualizar_busca, feitos, gravar
from kinsight.midia.visao import (
    REGRA_ARMA,
    REGRA_DROGA,
    REGRA_NUDEZ,
    ROTEIRO_VERSAO,
    _chave_sha,
    _descrever_imagem,
    com_prioridade,
    pede_prioridade,
    versao_visao,
)

log = logger(__name__)

# ─── Análise de vídeo por modelo de visão ────────────────────────────────────

# v3: droga e apetrechos; v5: sem marca de arma; v6: simulacro; v7: haxixe e outras formas (midia.visao.REGRA_*)
ROTEIRO_VIDEO = "video-v9"
LADO_QUADRO_IA = 896
SISTEMA_VIDEO = (
    "Você analisa vídeos apreendidos em uma investigação, para triagem por um analista. Recebe alguns quadros do "
    "vídeo, na ordem e com o instante de cada um, o texto lido por OCR nos quadros e a transcrição automática da "
    "fala. Seja objetivo e factual, em português do Brasil: descreva só o que é visível ou audível, sem supor "
    "identidade nem intenção. O OCR e a transcrição têm erros; em vídeo sem fala, a transcrição automática "
    'às vezes inventa frases curtas ("tchau", "obrigado"): se a fala não combina com nada do vídeo, diga isso. '
    "Em quadros, descreva o que se vê em cada quadro recebido (um por quadro, pelo número), sem repetir o instante. "
    "A conclusão diz primeiro o que o vídeo mostra (cenas, pessoas, objetos, telas, texto) e depois o que a fala "
    "acrescenta. Não invente nem complete texto: em texto_visivel transcreva exatamente o que se lê nos quadros "
    "(valores, nomes, placas); o que estiver cortado fica cortado. Em itens, liste apenas elementos de interesse "
    "que aparecem ou são ditos de fato (documento pessoal, comprovante financeiro com valor, dinheiro, arma, droga, "
    "veículo, placa, nudez ou ato sexual, "
    "pessoa, local reconhecível, conversa em tela), com os instantes (segundos) em que aparecem; "
    "não liste categorias ausentes; lista vazia se não houver nenhum. "
    + REGRA_DROGA
    + " "
    + REGRA_ARMA
    + " "
    + REGRA_NUDEZ
)
SCHEMA_VIDEO = {
    "type": "object",
    "additionalProperties": False,
    "required": ["quadros", "conclusao", "coerencia_fala_imagem", "texto_visivel", "itens"],
    "properties": {
        "quadros": {
            "type": "array",
            "description": "uma descrição por quadro recebido",
            "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["quadro", "descricao"],
                "properties": {
                    "quadro": {"type": "integer", "description": "número do quadro (1…)"},
                    "descricao": {"type": "string", "description": "1 ou 2 frases", "maxLength": 400},
                },
            },
        },
        "conclusao": {
            "type": "string",
            "description": "3 a 5 frases unindo imagem, texto visível e fala",
            "maxLength": 1500,
        },
        "coerencia_fala_imagem": {
            "type": "string",
            "description": "1 frase: a fala combina com a imagem?",
            "maxLength": 300,
        },
        "texto_visivel": {"type": "string", "maxLength": 1500},
        "itens": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["categoria", "detalhe", "instantes"],
                "properties": {
                    "categoria": {"type": "string", "enum": list(CATEGORIAS)},
                    "detalhe": {"type": "string", "maxLength": 200},
                    "instantes": {"type": "array", "maxItems": 10, "items": {"type": "number"}},
                },
            },
        },
    },
}


_INSTANTE = re.compile(
    r"^\s*(quadro\s*\d+\s*)?([(\[]?\d{1,2}:\d{2}(:\d{2})?[)\]]?\s*)*(\(\s*[\d.,]+\s*s\s*\)\s*)?"
    r"[-–—:.]?\s*",
    re.I,
)
_AUSENTE = re.compile(r"^\s*(n[ãa]o\s+(identificad|h[áa]|aparece|vis[íi]ve)|nenhum|ausente|n/?a\b|-?\s*$)", re.I)


def _descricoes_quadros(brutos, n: int) -> list[str]:
    """Descrição de cada quadro pelo número que o modelo devolveu (ou pela ordem), sem o instante repetido."""
    out = [""] * n
    livres = []
    for k, x in enumerate(brutos or []):
        num, texto = (x.get("quadro"), x.get("descricao")) if isinstance(x, dict) else (None, x)
        texto = _INSTANTE.sub("", str(texto or "")).strip()
        if isinstance(num, int) and 1 <= num <= n and not out[num - 1]:
            out[num - 1] = texto
        else:
            livres.append((k, texto))
    for k, texto in livres:
        if k < n and not out[k]:
            out[k] = texto
    return out


def _texto_video(d: dict, quadros: list[dict]) -> str:
    partes = [(d.get("conclusao") or "").strip()]
    partes.append(_linha_itens(itens_validos(d.get("itens"))))
    if (d.get("texto_visivel") or "").strip():
        partes.append("Texto visível: " + d["texto_visivel"].strip())
    if (d.get("coerencia_fala_imagem") or "").strip():
        partes.append("Fala e imagem: " + d["coerencia_fala_imagem"].strip())
    if quadros:
        partes.append("Quadros: " + " · ".join(f"{mmss(q['tempo'])} {q['descricao']}".strip() for q in quadros))
    return "\n".join(p for p in partes if p)


def _analisar_video(
    caso: Path,
    fala_em_uso: sqlite3.Row | None,
    provedor,
    anexo: sqlite3.Row,
    sonda: motores.Sonda,
    sha: str,
    versao: str,
    parametros: dict,
    idiomas: str,
    arquivo: str,
) -> Registro:
    """Sem banco (roda em outra thread): a pasta do caso e a fala em uso vêm lidas de antes."""
    t0 = time.monotonic()
    rel = PASTA_QUADROS / sha[:2] / sha[:16]
    destino = caso / rel
    if destino.exists():  # refazer: os quadros da execução anterior saem
        for f in destino.glob("q_*.jpg"):
            f.unlink()
    qs = motores.quadros_video(arquivo, sonda, destino)
    if not qs:
        return Registro(
            "descricao",
            versao,
            "vazia",
            dados={"video": True, "quadros": [], "sem_quadros": True},
            parametros=parametros,
            arquivo_sha256=sha,
            duracao_proc=round(time.monotonic() - t0, 2),
        )
    ocrs = []
    for q in qs:
        lido = motores.ocr(str(q.caminho), motores.Sonda("imagem", sonda.largura, sonda.altura), idiomas)
        ocrs.append(lido.texto)
    fala, fala_origem = _texto_da_fala(fala_em_uso, sonda)
    linhas = [
        f"Vídeo de {mmss(sonda.duracao or 0)}. Quadros enviados, na ordem: "
        + ", ".join(f"{n} = {mmss(q.tempo)} ({q.tempo:g} s)" for n, q in enumerate(qs, 1))
        + "."
    ]
    for n, (q, o) in enumerate(zip(qs, ocrs, strict=True), 1):
        if o:
            linhas.append(f"OCR do quadro {n} ({mmss(q.tempo)}): {o[:600]}")
    linhas.append(f"Transcrição automática da fala: {fala}")
    imgs = [base64.b64encode(motores.jpeg_reduzido(str(q.caminho), LADO_QUADRO_IA)).decode() for q in qs]
    pedir = bool(parametros.get("prioridade_revisao"))
    sistema, schema = com_prioridade(SISTEMA_VIDEO, SCHEMA_VIDEO, pedir)
    resp = provedor.gerar(
        [{"role": "system", "content": sistema}, {"role": "user", "content": "\n".join(linhas), "images": imgs}],
        schema,
        "analise_video",
        vigiar_repeticao=True,
    )
    d = resp.dados if isinstance(resp.dados, dict) else {}
    descs = _descricoes_quadros(d.get("quadros"), len(qs))
    quadros = [
        {
            "tempo": q.tempo,
            "arquivo": (rel / q.caminho.name).as_posix(),
            "sha256": q.sha256,
            "nitidez": q.nitidez,
            "descricao": descs[n],
            "ocr": ocrs[n],
        }
        for n, q in enumerate(qs)
    ]
    d["itens"] = [
        i for i in d.get("itens") or [] if isinstance(i, dict) and not _AUSENTE.match(str(i.get("detalhe") or ""))
    ]
    marcas = sem_marca_de_arma(d, ("conclusao", "texto_visivel"))
    if any(i.get("categoria") == "arma" for i in d["itens"]):
        for q in quadros:
            marcas += [m.group(0) for m in MARCA_ARMA.finditer(q["descricao"] or "")]
            q["descricao"] = MARCA_ARMA.sub(SEM_MARCA, q["descricao"] or "")
    idade = sem_idade_com_nudez(d, ("conclusao",))
    if any(i["categoria"] == "nudez" for i in itens_validos(d["itens"])):
        for q in quadros:
            q["descricao"], n = IDADE.subn(SEM_IDADE, q["descricao"] or "")
            idade += n
    marca = marca_prioridade(d, pedir)
    texto = _texto_video(d, quadros)
    return Registro(
        "descricao",
        versao,
        "ok" if (d.get("conclusao") or "").strip() else "vazia",
        texto or None,
        None,
        {
            "video": True,
            "duracao": sonda.duracao,
            "quadros": quadros,
            "itens": d.get("itens") or [],
            "conclusao": d.get("conclusao") or "",
            "coerencia": d.get("coerencia_fala_imagem") or "",
            "texto_visivel": d.get("texto_visivel") or "",
            "fala": fala_origem,
            **({"marcas_tiradas": marcas} if marcas else {}),
            **({"idade_tirada": idade} if idade else {}),
            **marca,
            "tokens": [resp.tokens_entrada, resp.tokens_saida],
        },
        parametros,
        sha,
        round(time.monotonic() - t0, 2),
    )


def videos_para_analise(
    conn: sqlite3.Connection, anexos: list[sqlite3.Row], refazer: bool = False
) -> list[sqlite3.Row]:
    ja = set() if refazer else feitos(conn, "descricao")
    return [a for a in anexos if a["tipo"] == "video" and a["id"] not in ja]


def analisar_videos(
    conn: sqlite3.Connection,
    provedor,
    anexos: list[sqlite3.Row],
    *,
    refazer: bool = False,
    info_modelo: dict | None = None,
    idiomas: str = "por+eng",
    usuario: str | None = None,
    progresso: Callable[[int, int], None] | None = None,
    cancelado: Callable[[], None] | None = None,
) -> Estatisticas:
    """Vídeo inteiro pelo modelo de visão: até 6 quadros (o mais nítido de cada trecho, guardados no caso com
    instante e SHA-256), o OCR deles e a fala já transcrita vão numa chamada; volta a conclusão, a descrição de
    cada quadro e os itens com os instantes. Gravado como ``descricao`` (sugestão da IA, nunca citação).
    Vídeo que é só um quadro legível é descrito como imagem; miniatura fica de fora."""
    st = Estatisticas()
    versao = versao_visao(provedor)
    idiomas = motores.idiomas_ocr(idiomas)
    fila = videos_para_analise(conn, anexos, refazer)
    heranca = Heranca(conn, "descricao", refazer=refazer)
    param_video = {
        "roteiro": ROTEIRO_VIDEO,
        "temperatura": provedor.perfil.temperature,
        "lado_max": LADO_QUADRO_IA,
        "quadros_max": motores.QUADROS_MAX,
        "ocr": motores.versao_tesseract(),
        "prioridade_revisao": pede_prioridade(provedor),
        **(info_modelo or {}),
    }
    param_imagem = {
        "roteiro": ROTEIRO_VERSAO,
        "temperatura": provedor.perfil.temperature,
        "lado_max": 1280,
        "prioridade_revisao": pede_prioridade(provedor),
        **(info_modelo or {}),
    }
    caso = pasta_do_caso(conn)
    conc = paralelo.concorrencia(provedor, len(fila))
    if conc > 1:
        log.info("Análise dos vídeos: %s pedidos ao mesmo tempo (%s)", conc, provedor.nome)

    def preparar(a: sqlite3.Row) -> Registro | Callable[[], Registro | None] | None:
        h = heranca.copia(_chave_sha(a), a["id"])
        if h is not None:
            return h
        if not a["origem"] or not a["origem"].disponivel():
            return None
        fala = _fala_em_uso(conn, a["id"])
        return lambda: _video_do_anexo(caso, fala, provedor, a, versao, param_video, param_imagem, idiomas)

    def concluir(n: int, a: sqlite3.Row, reg: Registro | None) -> None:
        if reg is not None:
            gravar(conn, a["id"], reg, usuario)
            st.contar(reg)
            if reg.herdado_de is None and reg.status in ("ok", "vazia", "ilegivel"):
                heranca.registrar(reg.arquivo_sha256, a["id"])
            atualizar_busca(conn, [a["audio_id"]])
            conn.commit()

    paralelo.executar(fila, preparar, concluir, conc=conc, chave=_chave_sha, progresso=progresso, cancelado=cancelado)
    conn.commit()
    return st


def _video_do_anexo(
    caso: Path,
    fala: sqlite3.Row | None,
    provedor,
    a: sqlite3.Row,
    versao: str,
    param_video: dict,
    param_imagem: dict,
    idiomas: str,
) -> Registro | None:
    """Fora do banco (roda em outra thread): sonda, quadros, OCR e a chamada à IA."""
    sha = sonda = None
    try:
        sha = _sha(a)
        with a["origem"].caminho_real() as arquivo:
            sonda = motores.sondar(str(arquivo))
            if sonda.tipo == "imagem" and not sonda.miniatura:
                return _descrever_imagem(provedor, str(arquivo), versao, param_imagem, sha)
            if sonda.tipo != "video" or (sonda.largura is None and sonda.tem_audio):
                return None  # miniatura, só áudio ou formato estranho: nada para ver
            return _analisar_video(caso, fala, provedor, a, sonda, sha, versao, param_video, idiomas, str(arquivo))
    except (motores.FaltaPrograma, ErroConfiguracao):
        raise
    except Exception as e:
        return _falha("Anexo %s: falha na análise do vídeo", "descricao", versao, a, sonda, sha, e)
