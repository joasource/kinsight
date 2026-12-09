"""Calibração automática da janela de contexto de um perfil Ollama.

Sobe a janela em degraus (o dobro a cada vez), carregando o modelo com um texto fictício curto, e mede em cada
degrau quanto do modelo ficou na GPU (``/api/ps``), a memória de vídeo livre (``nvidia-smi``, se o Ollama é
desta máquina), o tempo de carga e a velocidade. Para no primeiro degrau que não cabe inteiro na GPU (o excesso
iria para a RAM; ir além poderia esgotar a memória do computador) e testa um valor intermediário entre o último
que coube e o que não coube. A recomendação é o maior degrau que coube com folga de memória de vídeo.

Nenhum dado de caso é enviado. No fim, o modelo é descarregado: o próximo uso o carrega com a janela do perfil.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
import yaml

from kinsight.llm.provedores import Ollama, Provedor

PASSO = 4096  # os degraus intermediários são múltiplos disto
FOLGA_MIB = 512  # memória de vídeo que precisa sobrar com o modelo carregado
MIN_JANELA = 4096
TEXTO = "Teste de carga do kinsight (texto fictício). Responda apenas: ok."
ENCHIMENTO = (
    "Registro fictício de teste número {n}: o fornecedor confirmou a entrega no depósito às nove horas e o "
    "pagamento ficou combinado para a semana seguinte, conforme a planilha. "
)


@dataclass
class Medida:
    janela: int
    coube: bool
    fracao_gpu: float | None = None
    livre_mib: int | None = None
    carga_s: float | None = None
    tokens_s: float | None = None
    erro: str | None = None
    prova_tokens: int | None = None  # prova com pedido grande (metade da janela)
    prova_s: float | None = None

    @property
    def com_folga(self) -> bool:
        return self.coube and (self.livre_mib is None or self.livre_mib >= FOLGA_MIB)


def memoria_gpu() -> dict | None:
    """Memória de vídeo desta máquina em MiB (soma das placas) ou None sem ``nvidia-smi``."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        saida = subprocess.run(
            [exe, "--query-gpu=name,memory.total,memory.used,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        linhas = [[x.strip() for x in ln.split(",")] for ln in saida.strip().splitlines() if ln.strip()]
        nums = [[int(x) for x in ln[1:4]] for ln in linhas]
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not linhas:
        return None
    return {
        "nome": " + ".join(ln[0] for ln in linhas),
        "total": sum(x[0] for x in nums),
        "usado": sum(x[1] for x in nums),
        "livre": sum(x[2] for x in nums),
    }


def _local(prov: Provedor) -> bool:
    return (urlparse(prov.perfil.base_url).hostname or "") in ("127.0.0.1", "localhost", "::1")


def _descarregar(prov: Ollama, todos: bool = False) -> int:
    url = prov.perfil.base_url.rstrip("/")
    nomes = [prov.perfil.modelo]
    if todos:
        nomes = [m.get("name") for m in prov._http.get(url + "/api/ps").json().get("models") or []]
    for nome in nomes:
        prov._http.post(url + "/api/generate", json={"model": nome, "keep_alive": 0})
    return len(nomes)


def medir(prov: Ollama, janela: int, gpu: Callable[[], dict | None] = memoria_gpu) -> Medida:
    """Carrega o modelo com ``janela`` tokens de contexto e mede se coube inteiro na GPU."""
    p = prov.perfil
    corpo: dict = {
        "model": p.modelo,
        "prompt": TEXTO,
        "stream": False,
        "keep_alive": "5m",
        "options": {"num_ctx": janela, "num_predict": 32, "temperature": 0},
    }
    if p.think is not None:
        corpo["think"] = p.think
    try:
        r = prov._http.post(p.base_url.rstrip("/") + "/api/generate", json=corpo)
    except httpx.HTTPError as e:
        return Medida(janela, False, erro=f"o Ollama não respondeu: {e}")
    if r.status_code >= 400:
        return Medida(janela, False, erro=f"o Ollama recusou carregar ({r.status_code}): {r.text[:200]}")
    d = r.json()
    carga = (d.get("load_duration") or 0) / 1e9
    ev, dur = d.get("eval_count") or 0, (d.get("eval_duration") or 0) / 1e9
    m = Medida(janela, False, carga_s=round(carga, 1), tokens_s=round(ev / dur, 1) if ev and dur else None)
    carregado = prov.na_memoria()
    if carregado is None:
        m.erro = "o modelo não aparece carregado no Ollama"
        return m
    m.fracao_gpu = carregado["fracao_gpu"]
    ctx = carregado.get("context_length")
    if ctx and ctx < janela:
        m.erro = f"o Ollama limitou a janela a {ctx} tokens (veja OLLAMA_CONTEXT_LENGTH)"
        return m
    if _local(prov) and (g := gpu()):
        m.livre_mib = g["livre"]
    m.coube = m.fracao_gpu is not None and m.fracao_gpu >= 0.99
    return m


def provar(prov: Ollama, janela: int, gpu: Callable[[], dict | None] = memoria_gpu) -> Medida:
    """Pedido de verdade com metade da janela (texto fictício): confere que o modelo segue inteiro na GPU com o
    contexto ocupado e mede quanto tempo um pedido desse tamanho leva."""
    p = prov.perfil
    alvo = janela // 2 * 3  # ~3 caracteres por token em português
    texto, n = [], 0
    while sum(map(len, texto)) < alvo:
        n += 1
        texto.append(ENCHIMENTO.format(n=n))
    corpo: dict = {
        "model": p.modelo,
        "prompt": "".join(texto) + "\nQuantos registros há? Responda só o número.",
        "stream": False,
        "keep_alive": "5m",
        "options": {"num_ctx": janela, "num_predict": 16, "temperature": 0},
    }
    if p.think is not None:
        corpo["think"] = p.think
    m = Medida(janela, False)
    try:
        r = prov._http.post(p.base_url.rstrip("/") + "/api/generate", json=corpo)
    except httpx.HTTPError as e:
        m.erro = f"pedido grande: o Ollama não respondeu: {e}"
        return m
    if r.status_code >= 400:
        m.erro = f"pedido grande recusado ({r.status_code}): {r.text[:200]}"
        return m
    d = r.json()
    m.prova_tokens = d.get("prompt_eval_count")
    m.prova_s = round(((d.get("prompt_eval_duration") or 0) + (d.get("eval_duration") or 0)) / 1e9, 1)
    carregado = prov.na_memoria()
    m.fracao_gpu = carregado["fracao_gpu"] if carregado else None
    if _local(prov) and (g := gpu()):
        m.livre_mib = g["livre"]
    m.coube = m.fracao_gpu is not None and m.fracao_gpu >= 0.99
    if not m.coube:
        m.erro = "com o pedido grande, parte do modelo foi para a CPU"
    return m


def saida_para(janela: int) -> int:
    """Teto de resposta para a janela: um quarto dela, entre 6000 e 16384 (e nunca mais que a metade)."""
    return min(max(6000, janela // 4), 16384, janela // 2)


def maximo(medidas: list[Medida]) -> dict | None:
    """A maior janela que coube inteira na GPU com folga (o que a placa aguenta, não o que é melhor)."""
    ok = [m for m in medidas if m.com_folga]
    if not ok:
        return None
    janela = max(m.janela for m in ok)
    return {"context_window": janela, "max_tokens_saida": saida_para(janela)}


def teto_sem_prova(bilhoes: float | None) -> int:
    """Sem a prova de qualidade: janela máxima prudente pelo porte do modelo."""
    return 65536 if bilhoes and bilhoes > 15 else 32768


def candidatas_qualidade(maximo_janela: int) -> list[int]:
    """Janelas a provar: a de referência e os dobros até o máximo que cabe, só as que mudam os lotes."""
    from kinsight.config import PerfilLLM
    from kinsight.sintese import dossie, fatos
    from kinsight.sintese.base import JANELA_REFERENCIA

    out, vistos, j = [], set(), JANELA_REFERENCIA
    while j <= maximo_janela:
        pw = PerfilLLM(context_window=j, max_tokens_saida=saida_para(j))
        lotes = (fatos.tokens_lote(pw), dossie.tokens_lote(pw))
        if lotes not in vistos:
            vistos.add(lotes)
            out.append(j)
        j *= 2
    return out


def calibrar(
    prov: Provedor,
    teto: int = 131072,
    log: Callable[[str], None] = print,
    verificar: Callable[[], None] = lambda: None,
    gpu: Callable[[], dict | None] = memoria_gpu,
    qualidade: bool = True,
    repeticoes: int = 2,
    fabrica=None,
) -> dict:
    """Mede os degraus de janela do perfil (o que cabe na GPU) e, com ``qualidade``, prova com fatos plantados
    até onde o modelo mantém a qualidade. Devolve as medidas, o máximo que cabe e a recomendação."""
    if not isinstance(prov, Ollama):
        raise ValueError(
            "A calibração automática só vale para perfis Ollama: num provedor de API, a janela é "
            "definida pelo provedor, não pela sua placa."
        )
    p = prov.perfil
    try:
        info = prov.info_modelo() or {}
    except httpx.HTTPError as e:
        raise ValueError(f"O Ollama não respondeu em {p.base_url}: {e}") from e
    janela_modelo = info.get("janela")
    limite = max(MIN_JANELA, min(teto, janela_modelo or teto))
    local = _local(prov)
    gpu_inicial = gpu() if local else None
    n = _descarregar(prov, todos=True)
    if n:
        log(f"{n} modelo(s) descarregado(s) do Ollama para medir com a placa livre.")
    if gpu_inicial:
        g = gpu() or gpu_inicial
        log(f"GPU: {g['livre']} MiB livres de {g['total']} MiB (o restante está com outros programas).")
    elif not local:
        log("Ollama em outra máquina: a memória de vídeo livre não é medida (só a fração na GPU).")
    log(f"Modelo {p.modelo}: aceita até {janela_modelo or '?'} tokens; testando até {limite}.")

    medidas: list[Medida] = []

    def testar(j: int) -> Medida:
        verificar()
        m = medir(prov, j, gpu)
        medidas.append(m)
        if m.erro:
            log(f"Janela {j}: não coube ({m.erro}).")
        else:
            livre = f" · {m.livre_mib} MiB livres" if m.livre_mib is not None else ""
            vel = f" · {m.tokens_s} tokens/s" if m.tokens_s else ""
            log(
                f"Janela {j}: {round((m.fracao_gpu or 0) * 100)}% na GPU{livre} · carga {m.carga_s}s{vel}"
                + ("" if m.coube else " → parte foi para a CPU, não coube.")
            )
        return m

    try:
        # Para cima a partir da janela atual; se a atual já não coube, para baixo até caber.
        j = max(MIN_JANELA, min(p.context_window, limite))
        ok, falhou = None, None
        while True:
            if testar(j).coube:
                ok = j
                prox = min(j * 2, limite)
                if prox == j:
                    break
                j = prox
            else:
                falhou = j
                if ok is not None or j <= MIN_JANELA:
                    break
                j = max(MIN_JANELA, j // 2)
        # Refina entre o último que coube e o primeiro que não coube (até duas vezes).
        for _ in range(2):
            if ok is None or falhou is None or falhou <= ok:
                break
            meio = (ok + falhou) // 2 // PASSO * PASSO
            if meio <= ok or meio >= falhou:
                break
            if testar(meio).coube:
                ok = meio
            else:
                falhou = meio
        # Prova com pedido grande na maior janela; se falhar, desce para a próxima que coube.
        while (mx := maximo(medidas)) is not None:
            verificar()
            j = mx["context_window"]
            log(f"Prova com pedido grande na janela {j} (~{j // 2} tokens de texto fictício)…")
            pr = provar(prov, j, gpu)
            alvo = next(m for m in medidas if m.janela == j)
            alvo.prova_tokens, alvo.prova_s = pr.prova_tokens, pr.prova_s
            if pr.coube and (pr.livre_mib is None or pr.livre_mib >= FOLGA_MIB):
                if pr.livre_mib is not None:
                    alvo.livre_mib = pr.livre_mib if alvo.livre_mib is None else min(alvo.livre_mib, pr.livre_mib)
                log(
                    f"Prova ok: {pr.prova_tokens} tokens processados em {pr.prova_s}s, modelo inteiro na GPU"
                    + (f", {pr.livre_mib} MiB livres." if pr.livre_mib is not None else ".")
                )
                break
            alvo.coube, alvo.fracao_gpu = pr.coube, pr.fracao_gpu
            alvo.livre_mib = pr.livre_mib if pr.livre_mib is not None else alvo.livre_mib
            alvo.erro = pr.erro or f"com o pedido grande sobraram menos de {FOLGA_MIB} MiB na GPU"
            log(f"Janela {j}: {alvo.erro}; descendo.")
        mx = maximo(medidas)

        # Qualidade: até onde o modelo continua achando o que importa com lotes maiores.
        provas: list[dict] = []
        if mx and qualidade:
            from kinsight.sintese.qualidade import provar_janela

            for jq in candidatas_qualidade(mx["context_window"]):
                verificar()
                log(f"Qualidade na janela {jq} (fatos plantados em conversa fictícia, {repeticoes} rodada(s))…")
                provas.append(
                    provar_janela(
                        prov.nome,
                        p,
                        jq,
                        saida_para(jq),
                        repeticoes,
                        log=log,
                        verificar=verificar,
                        **({"fabrica": fabrica} if fabrica else {}),
                    )
                )
    finally:
        with contextlib.suppress(httpx.HTTPError):
            _descarregar(prov)
    rec, motivo = None, ""
    if mx is None:
        log("Nenhuma janela coube com folga na GPU: feche outros programas que usam a placa ou use modelo menor.")
    else:
        if provas:
            from kinsight.sintese.qualidade import escolher

            jr, motivo = escolher(provas)
            jr = min(jr or mx["context_window"], mx["context_window"])
        else:
            jr = min(mx["context_window"], teto_sem_prova(info.get("bilhoes")))
            motivo = (
                f"sem prova de qualidade: teto prudente de {jr} para modelo de "
                f"{info.get('bilhoes') or '?'} bilhões de parâmetros"
            )
        rec = {"context_window": jr, "max_tokens_saida": saida_para(jr)}
        log(
            f"Máximo que cabe na GPU: {mx['context_window']}. Recomendado: context_window {jr} · "
            f"max_tokens_saida {rec['max_tokens_saida']} ({motivo}). Atual: {p.context_window} · "
            f"{p.max_tokens_saida}."
        )
        if janela_modelo and mx["context_window"] < min(teto, janela_modelo) and jr == mx["context_window"]:
            log(
                "A placa limitou a janela. Para ganhar espaço: no contêiner do Ollama, OLLAMA_FLASH_ATTENTION=1 e "
                "OLLAMA_KV_CACHE_TYPE=q8_0 reduzem a memória da janela (reinicie o Ollama e calibre de novo)."
            )
    g = gpu_inicial or {}
    return {
        "perfil": prov.nome,
        "modelo": p.modelo,
        "janela_modelo": janela_modelo,
        "atual": {"context_window": p.context_window, "max_tokens_saida": p.max_tokens_saida},
        "gpu_inicial": gpu_inicial,
        "folga_mib": FOLGA_MIB,
        "assinatura": {
            "modelo": p.modelo,
            "bilhoes": info.get("bilhoes"),
            "quantizacao": info.get("quantizacao"),
            "gpu": g.get("nome"),
            "vram_total": g.get("total"),
        },
        "medidas": [asdict(m) | {"com_folga": m.com_folga} for m in sorted(medidas, key=lambda m: m.janela)],
        "maximo": mx,
        "qualidade": provas,
        "recomendacao": rec,
        "motivo": motivo,
        "sintese_versao": versao_sintese(),
    }


# ─── histórico ───────────────────────────────────────────────────────────────

MUDOU_SINTESE = "a síntese (prompts de fatos e dossiê) mudou desde então"


def versao_sintese() -> str:
    """Versão dos prompts da síntese, gravada na calibração e na comparação: medidas feitas com prompts antigos
    não valem para os atuais (resultado sem versão é anterior às refs curtas)."""
    from kinsight.sintese.base import SINTESE_VERSAO, SINTESE_VERSAO_MSG

    return f"{SINTESE_VERSAO}/{SINTESE_VERSAO_MSG}"


def assinatura_atual(prov: Provedor, gpu: Callable[[], dict | None] | None = None) -> dict | None:
    """Modelo e placa de agora, para comparar com a última calibração (None se não for Ollama ou não responder)."""
    if not isinstance(prov, Ollama):
        return None
    try:
        info = prov.info_modelo() or {}
    except httpx.HTTPError:
        return None
    g = ((gpu or memoria_gpu)() if _local(prov) else None) or {}
    return {
        "modelo": prov.perfil.modelo,
        "bilhoes": info.get("bilhoes"),
        "quantizacao": info.get("quantizacao"),
        "gpu": g.get("nome"),
        "vram_total": g.get("total"),
    }


def ultima_calibracao(inst, perfil: str, atual: dict | None = None) -> dict | None:
    """A calibração concluída mais recente do perfil (qualquer caso) e se ficou desatualizada: o modelo, a
    quantização ou a placa mudaram desde então."""
    for r in inst.execute(
        "SELECT id, caso_id, finalizado_em, resultado FROM tarefas WHERE operacao = "
        "'calibrar_janela' AND estado = 'concluida' ORDER BY id DESC LIMIT 200"
    ):
        try:
            res = json.loads(r["resultado"] or "null")
        except ValueError:
            continue
        if not isinstance(res, dict) or res.get("perfil") != perfil:
            continue
        antes = res.get("assinatura") or {}
        motivos = []
        if res.get("qualidade") and res.get("sintese_versao") != versao_sintese():
            motivos.append(MUDOU_SINTESE)
        if atual:
            nomes = {
                "modelo": "modelo",
                "quantizacao": "quantização",
                "gpu": "placa de vídeo",
                "vram_total": "memória da placa",
            }
            motivos += [
                f"{nomes[k]} mudou ({antes.get(k) or '?'} → {atual.get(k) or '?'})"
                for k in nomes
                if atual.get(k) and antes.get(k) != atual.get(k)
            ]
        rec, motivo = res.get("recomendacao"), res.get("motivo")
        if res.get("qualidade") and res.get("maximo"):
            # a regra de escolha pode ter mudado desde então: refaz a partir das provas guardadas
            from kinsight.sintese.qualidade import escolher

            try:
                jr, motivo = escolher(res["qualidade"])
                jr = min(jr or res["maximo"]["context_window"], res["maximo"]["context_window"])
                rec = {"context_window": jr, "max_tokens_saida": saida_para(jr)}
            except (TypeError, KeyError):
                rec, motivo = res.get("recomendacao"), res.get("motivo")  # resultado em formato antigo
        return {
            "tarefa": r["id"],
            "caso_id": r["caso_id"],
            "em": r["finalizado_em"],
            "assinatura": antes,
            "maximo": res.get("maximo"),
            "recomendacao": rec,
            "motivo": motivo,
            "com_qualidade": bool(res.get("qualidade")),
            "desatualizada": bool(motivos),
            "motivos": motivos,
        }
    return None


def ultima_comparacao(inst, perfil: str, modelo: str, janela: int) -> dict | None:
    """A comparação concluída mais recente (qualquer caso) do perfil, com o mesmo modelo, que testou ``janela`` como
    candidata, e o veredito dela (recalculado pela regra atual)."""
    from kinsight.sintese.comparacao import veredito

    for r in inst.execute(
        "SELECT id, caso_id, finalizado_em, resultado FROM tarefas WHERE operacao = "
        "'comparar_janela' AND estado = 'concluida' ORDER BY id DESC LIMIT 200"
    ):
        try:
            res = json.loads(r["resultado"] or "null")
            if (
                not isinstance(res, dict)
                or res.get("perfil") != perfil
                or res.get("modelo") != modelo
                or res["candidata"]["context_window"] != janela
            ):
                continue
            v = veredito(res["totais"])
        except (ValueError, TypeError, KeyError):
            continue
        return {
            "tarefa": r["id"],
            "caso_id": r["caso_id"],
            "em": r["finalizado_em"],
            "conversas": len(res.get("conversas") or []),
            "desatualizada": res.get("sintese_versao") != versao_sintese(),
            **v,
        }
    return None


def situacao_comparacao(c: dict | None, janela: int) -> str:
    """Uma frase sobre a comparação em conversas reais da janela (para os avisos)."""
    if c is None:
        return f"ainda não foi comparada em conversas do caso (kinsight llm comparar --janela {janela})"
    if c["desatualizada"]:
        return f"a comparação da tarefa #{c['tarefa']} é de antes da mudança na síntese: compare de novo"
    if c["aprovada"]:
        return f"a comparação da tarefa #{c['tarefa']} aprovou"
    return f"a comparação da tarefa #{c['tarefa']} reprovou (" + "; ".join(c["motivos"]) + ")"


def exige_comparacao(inst, perfil: str, modelo: str, atual: int, nova: int) -> str | None:
    """Motivo para NÃO aplicar sem confirmação extra (None se pode): aumentar a janela sem uma comparação em
    conversas reais que aprove a nova. A prova sintética sozinha já recomendou janela que piorava as reais."""
    if nova <= atual:
        return None
    c = ultima_comparacao(inst, perfil, modelo, nova)
    if c is None or c["desatualizada"]:
        antiga = f" (a da tarefa #{c['tarefa']} é de antes da mudança na síntese)" if c else ""
        return (
            f"Nenhuma comparação em conversas do caso aprovou a janela {nova}{antiga}: rode «Comparar em "
            f"conversas do caso» (kinsight llm comparar --janela {nova}) antes de aplicar."
        )
    if not c["aprovada"]:
        return f"A comparação da tarefa #{c['tarefa']} REPROVOU a janela {nova}: " + "; ".join(c["motivos"]) + "."
    return None


def impede_aplicar_comparada(
    inst, perfil: str, modelo: str, atual: int, nova: int, assinatura: dict | None = None, *, gpu: bool = True
) -> str | None:
    """Motivo para NÃO gravar a janela de uma comparação (None se pode). Sem «forçar»: a comparação mais recente
    dessa janela tem de aprovar com os prompts atuais e, se a janela aumenta, a última calibração tem de ter
    mostrado que ela cabe na GPU com folga (o modelo e a placa de agora). ``gpu=False`` (provedor de API: Azure,
    compatível com a OpenAI): a janela não ocupa a placa e a calibração nem roda, então basta a comparação."""
    if nova == atual:
        return f"O perfil já usa a janela {nova}."
    c = ultima_comparacao(inst, perfil, modelo, nova)
    if c is None:
        return f"Nenhuma comparação em conversas do caso testou a janela {nova}."
    if c["desatualizada"]:
        return f"A comparação da tarefa #{c['tarefa']} é de antes da mudança na síntese: compare de novo."
    if not c["aprovada"]:
        return f"A comparação da tarefa #{c['tarefa']} REPROVOU a janela {nova}: " + "; ".join(c["motivos"]) + "."
    if nova < atual or not gpu:
        return None  # janela menor cabe onde a maior cabia
    cal = ultima_calibracao(inst, perfil, assinatura)
    if cal is None:
        return f"Nenhuma calibração mediu a GPU com este perfil: calibre antes (kinsight llm calibrar {perfil})."
    if gpu := [m for m in cal["motivos"] if m != MUDOU_SINTESE]:  # a prova de qualidade não conta aqui
        return f"A calibração da tarefa #{cal['tarefa']} está desatualizada ({'; '.join(gpu)}): calibre de novo."
    mx = (cal.get("maximo") or {}).get("context_window")
    if not mx or nova > mx:
        return (
            f"A calibração da tarefa #{cal['tarefa']} mostrou que cabe na GPU com folga até "
            f"{mx or 'nenhuma janela'}: a janela {nova} deixaria parte do modelo na CPU."
        )
    return None


# ─── gravação no config.yaml ─────────────────────────────────────────────────


def caminho_config() -> Path:
    return Path(os.environ.get("KINSIGHT_CONFIG", "config.yaml")).resolve()


def _bloco(linhas: list[str], *nomes: str) -> tuple[int, int, int]:
    """(início, fim, indentação das chaves) do bloco ``nomes[0].nomes[1]…`` do config.yaml, pelo texto (preserva
    comentários)."""

    def ind(s: str) -> int:
        return len(s) - len(s.lstrip(" "))

    def util(s: str) -> bool:
        return bool(s.strip()) and not s.lstrip().startswith("#")

    def filho(ini: int, fim: int, nome: str) -> tuple[int, int]:
        base = None
        for i in range(ini, fim):
            if not util(linhas[i]):
                continue
            base = ind(linhas[i]) if base is None else base
            if ind(linhas[i]) == base and re.match(rf"^\s*[\"']?{re.escape(nome)}[\"']?\s*:", linhas[i]):
                f = i + 1
                while f < fim and (not util(linhas[f]) or ind(linhas[f]) > base):
                    f += 1
                return i, f
        raise ValueError(f"não achei «{nome}» no config.yaml")

    i, f = -1, len(linhas)
    for nome in nomes:
        i, f = filho(i + 1, f, nome)
    while f > i + 1 and not linhas[f - 1].strip():
        f -= 1
    chaves = [ind(s) for s in linhas[i + 1 : f] if util(s)]
    return i, f, (min(chaves) if chaves else ind(linhas[i]) + 2)


def _bloco_perfil(linhas: list[str], perfil: str) -> tuple[int, int, int]:
    return _bloco(linhas, "llm", "perfis", perfil)


def aplicar_no_config(perfil: str, context_window: int, max_tokens_saida: int, caminho: Path | None = None) -> dict:
    """Grava os dois valores no perfil do config.yaml (só essas linhas; comentários e o resto intactos), com
    cópia de segurança em ``backups/`` ao lado do config.yaml. Devolve os valores anteriores e o caminho da cópia."""
    if not (MIN_JANELA <= context_window <= 2_097_152) or not (256 <= max_tokens_saida < context_window):
        raise ValueError("Valores fora do intervalo aceito para a janela ou para o teto de resposta.")
    caminho = caminho or caminho_config()
    if not caminho.is_file():
        raise ValueError(f"config.yaml não encontrado em {caminho}.")
    texto = caminho.read_text(encoding="utf-8")
    antes = (yaml.safe_load(texto) or {}).get("llm", {}).get("perfis", {}).get(perfil)
    if not isinstance(antes, dict):
        raise ValueError(f"Perfil {perfil} não está no config.yaml.")
    linhas = texto.splitlines(keepends=True)
    ini, fim, ind = _bloco_perfil(linhas, perfil)
    for chave, valor in (("context_window", context_window), ("max_tokens_saida", max_tokens_saida)):
        padrao = re.compile(rf"^(\s*){chave}\s*:\s*[^#\n]*?(\s*#.*)?(\r?\n)?$")
        for i in range(ini + 1, fim):
            m = padrao.match(linhas[i])
            if m and len(m.group(1)) == ind:
                linhas[i] = f"{m.group(1)}{chave}: {valor}{(m.group(2) or '')}{m.group(3) or ''}"
                break
        else:
            linhas.insert(fim, f"{' ' * ind}{chave}: {valor}\n")
            fim += 1
    novo = "".join(linhas)
    depois = (yaml.safe_load(novo) or {}).get("llm", {}).get("perfis", {}).get(perfil) or {}
    esperado = antes | {"context_window": context_window, "max_tokens_saida": max_tokens_saida}
    if depois != esperado:
        raise ValueError("A edição do config.yaml não deu o resultado esperado; nada foi gravado.")
    copia = _gravar(caminho, novo)
    return {
        "perfil": perfil,
        "copia": str(copia),
        "antes": {"context_window": antes.get("context_window"), "max_tokens_saida": antes.get("max_tokens_saida")},
        "depois": {"context_window": context_window, "max_tokens_saida": max_tokens_saida},
    }


def _gravar(caminho: Path, novo: str) -> Path:
    """Cópia de segurança em ``backups/``, troca atômica do config.yaml e recarga da configuração do servidor."""
    copia = caminho.parent / "backups" / f"{caminho.stem}.{datetime.now():%Y%m%d-%H%M%S}.yaml.bak"
    copia.parent.mkdir(exist_ok=True)
    shutil.copy2(caminho, copia)
    tmp = caminho.with_name(caminho.name + ".tmp")
    tmp.write_text(novo, encoding="utf-8")
    os.replace(tmp, caminho)
    from kinsight.config import get_config

    get_config.cache_clear()  # o servidor passa a usar os valores novos sem reiniciar
    return copia


def nome_para_perfil(modelo: str, existentes) -> str:
    """Nome sugerido para fixar um modelo detectado: ``gemma4:e4b`` → ``local-gemma4-e4b`` (único)."""
    base = "local-" + (re.sub(r"[^A-Za-z0-9._-]+", "-", modelo.removesuffix(":latest")).strip("-") or "modelo")
    nome, n = base, 2
    while nome in existentes:
        nome, n = f"{base}-{n}", n + 1
    return nome


# chaves sempre escritas no perfil novo; as demais só se diferem do padrão
_CHAVES_PERFIL = ("tipo", "base_url", "modelo", "context_window", "temperature", "max_tokens_saida", "max_concorrencia")


def criar_perfil_no_config(nome: str, perfil, caminho: Path | None = None) -> dict:
    """Acrescenta o perfil ao fim de ``llm.perfis`` no config.yaml (o resto intacto), com cópia de segurança.
    ``perfil`` é um PerfilLLM (o detectado, com os ajustes herdados). Devolve o nome e o caminho da cópia."""
    from kinsight.config import PerfilLLM

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", nome):
        raise ValueError("Nome de perfil inválido: use letras, números, ponto, hífen ou sublinhado.")
    caminho = caminho or caminho_config()
    if not caminho.is_file():
        raise ValueError(f"config.yaml não encontrado em {caminho}.")
    texto = caminho.read_text(encoding="utf-8")
    perfis = (yaml.safe_load(texto) or {}).get("llm", {}).get("perfis") or {}
    if nome in perfis:
        raise ValueError(f"Já existe o perfil {nome} no config.yaml.")
    padrao, dados = PerfilLLM().model_dump(), perfil.model_dump()
    valores = {k: dados[k] for k in _CHAVES_PERFIL} | {
        k: v for k, v in dados.items() if k not in _CHAVES_PERFIL and v != padrao[k]
    }
    linhas = texto.splitlines(keepends=True)
    if linhas and not linhas[-1].endswith("\n"):
        linhas[-1] += "\n"
    _ini, fim, ind = _bloco(linhas, "llm", "perfis")
    bloco = [f"{' ' * ind}{nome}:\n"] + [
        f"{' ' * (ind + 2)}{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in valores.items()
    ]
    linhas[fim:fim] = bloco
    novo = "".join(linhas)
    depois = (yaml.safe_load(novo) or {}).get("llm", {}).get("perfis") or {}
    if depois.get(nome) != valores or {k: v for k, v in depois.items() if k != nome} != perfis:
        raise ValueError("A edição do config.yaml não deu o resultado esperado; nada foi gravado.")
    return {"perfil": nome, "copia": str(_gravar(caminho, novo)), "modelo": perfil.modelo}
