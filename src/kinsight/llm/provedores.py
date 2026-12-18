"""Provedores de LLM: Ollama (API nativa), servidores compatíveis com a API da OpenAI e Azure OpenAI.

Os dois recebem as mesmas mensagens e o mesmo JSON Schema de saída e devolvem uma
``Resposta`` com o JSON já decodificado e a contagem de tokens. Falhas transitórias
(tempo esgotado, 429, 5xx) são repetidas com espera exponencial.
"""

from __future__ import annotations

import ipaddress
import json
import os
import random
import re
import socket
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

from kinsight.config import PerfilLLM
from kinsight.llm import uso

_CGNAT = ipaddress.ip_network("100.64.0.0/10")  # Tailscale e similares


class ErroLLM(Exception):
    """Falha do provedor (mensagem para o usuário)."""


class ErroDefinitivo(ErroLLM):
    """Erro que não adianta repetir (credencial, modelo inexistente, pedido inválido)."""


class ErroConfiguracao(ErroDefinitivo):
    """Erro do perfil, não do pedido (chave ausente ou recusada, deployment ou modelo inexistente): todo pedido
    seguinte falharia igual, então a tarefa para em vez de gravar uma falha por item."""


class ErroFiltro(ErroLLM):
    """O filtro de conteúdo do provedor (Azure) barrou o pedido ou a resposta. Não adianta repetir — o mesmo conteúdo
    é barrado de novo —, mas também não interrompe a tarefa: só aquele pedido falha, com o motivo."""


class ErroCortado(ErroLLM):
    """A resposta passou do limite de tokens de saída (em geral o modelo entrou em repetição)."""

    def __init__(self, tokens_saida: int = 0, raciocinio: int = 0, final: str = "", *, repeticao: bool = False):
        partes = [f"{tokens_saida} tokens"] if tokens_saida else []
        if raciocinio:
            partes.append(f"{raciocinio} caracteres de raciocínio")
        msg = (
            ("Resposta em repetição" if repeticao else "Resposta cortada pelo limite de tokens de saída")
            + (f" ({', '.join(partes)})" if partes else "")
            + "."
        )
        final = " ".join(final.split())[-160:]
        self.tokens_saida = tokens_saida
        self.medida = False  # já registrada no consumo de IA (laço visto na resposta completa, com a entrada)
        super().__init__(msg + (f" Final: «…{final}»" if final else ""))


@dataclass
class Resposta:
    texto: str
    dados: Any
    tokens_entrada: int = 0
    tokens_saida: int = 0
    duracao_s: float = 0.0
    modelo: str = ""
    motivo_fim: str | None = None
    bruto: dict = field(default_factory=dict, repr=False)


def _ip_privado(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_loopback or a.is_private or a.is_link_local or (a.version == 4 and a in _CGNAT)


def endpoint_remoto(base_url: str) -> bool:
    """True se o endpoint está fora desta máquina e da rede privada (os dados sairiam da instituição)."""
    host = urlparse(base_url).hostname or ""
    if host in ("localhost", "") or _ip_privado(host):
        return False
    try:
        ips = {i[4][0] for i in socket.getaddrinfo(host, None)}
    except OSError:
        return True
    return not ips or not all(_ip_privado(ip) for ip in ips)


_SURROGATE = re.compile(r"[\ud800-\udfff]")


def _sem_surrogates(v: Any) -> Any:
    """O modelo às vezes corta um emoji ao meio ("\\ud83d" sem o par): o json aceita, o SQLite não grava."""
    if isinstance(v, str):
        return _SURROGATE.sub("\ufffd", v)
    if isinstance(v, list):
        return [_sem_surrogates(x) for x in v]
    if isinstance(v, dict):
        return {_sem_surrogates(k): _sem_surrogates(x) for k, x in v.items()}
    return v


# Laço típico do modelo de visão: "110, 110, 110, …", "100g, 100g, …". A unidade precisa ter letra/dígito e um
# separador, para não pegar "kkkkkkkk" nem linhas de "-----" que existem de verdade no texto.
_LACO = re.compile(r"(\w[^\n]{0,40}?[\s,;|/]+)\1{11,}")


def _laco(v: Any) -> str | None:
    """Primeiro trecho em repetição degenerada em qualquer texto da resposta (None se não houver)."""
    if isinstance(v, str):
        m = _LACO.search(v)
        return m.group(0)[:160] if m else None
    for x in v.values() if isinstance(v, dict) else v if isinstance(v, list) else ():
        if t := _laco(x):
            return t
    return None


def _json_da_resposta(texto: str) -> Any:
    t = texto.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", t, re.S)
    if m:
        t = m.group(1)
    try:
        return _sem_surrogates(json.loads(t))
    except json.JSONDecodeError as e:
        raise ErroLLM(f"O modelo não devolveu JSON válido ({e.msg}, posição {e.pos}).") from e


class Provedor:
    def __init__(self, nome: str, perfil: PerfilLLM):
        self.nome, self.perfil = nome, perfil
        self.remoto = endpoint_remoto(perfil.base_url)
        self._http = httpx.Client(timeout=httpx.Timeout(perfil.timeout_s, connect=15))
        self.ao_avisar: Callable[[str], None] | None = None  # vigia (Ollama): aviso para o log da tarefa
        self._vigiado = False
        self.medidor = uso.atual()  # consumo de IA: a tarefa que criou o provedor (None fora de uma tarefa)

    def fechar(self) -> None:
        self._http.close()
        if self.medidor:
            self.medidor.descarregar()

    @property
    def chave(self) -> str | None:
        env = self.perfil.api_key_env
        return os.environ.get(env) if env else None

    def descrever(self) -> dict:
        p = self.perfil
        return {
            "nome": self.nome,
            "tipo": p.tipo,
            "modelo": p.modelo,
            "base_url": p.base_url,
            "remoto": self.remoto,
            "allow_remote": p.allow_remote,
            "max_concorrencia": p.max_concorrencia,
            "context_window": p.context_window,
            "api_key_env": p.api_key_env,
            "chave_presente": bool(self.chave) if p.api_key_env else None,
            "preco_entrada": p.preco_entrada,
            "preco_saida": p.preco_saida,
        }

    def custo(self, tokens_entrada: int, tokens_saida: int) -> float | None:
        p = self.perfil
        if p.preco_entrada is None or p.preco_saida is None:
            return None
        return (tokens_entrada * p.preco_entrada + tokens_saida * p.preco_saida) / 1_000_000

    # ─── chamada com repetição ───────────────────────────────────────────────
    def gerar(
        self, mensagens: list[dict], schema: dict, nome_schema: str = "saida", *, vigiar_repeticao: bool = False
    ) -> Resposta:
        """Repete falhas transitórias. Resposta cortada pelo limite (ou, com ``vigiar_repeticao``, com um texto em
        laço que os tetos do schema fecharam antes do limite): o mesmo pedido tende a repetir o mesmo laço, então
        há só uma nova tentativa, com penalidade de repetição e temperatura maior."""
        ultimo: Exception | None = None
        ajuste = False
        for tentativa in range(self.perfil.tentativas):
            if tentativa and not isinstance(ultimo, ErroCortado):
                espera = getattr(ultimo, "espera", None) or min(60.0, 2**tentativa + random.random())
                time.sleep(espera)
            t0 = time.monotonic()
            try:
                r = self._gerar(mensagens, schema, nome_schema, ajuste=ajuste)
                if vigiar_repeticao and (laco := _laco(r.dados)):
                    self._medir(nome_schema, "cortada", t0, r.tokens_entrada, r.tokens_saida)
                    cortado = ErroCortado(r.tokens_saida, 0, laco, repeticao=True)
                    cortado.medida = True
                    raise cortado
                self._medir(nome_schema, "ok", t0, r.tokens_entrada, r.tokens_saida)
                return r
            except ErroFiltro:
                self._medir(nome_schema, "filtro", t0)
                raise
            except ErroDefinitivo:
                self._medir(nome_schema, "falha", t0)
                raise
            except ErroCortado as e:
                if not e.medida:
                    self._medir(nome_schema, "cortada", t0, 0, e.tokens_saida)
                if ajuste:
                    raise ErroLLM(f"{self.nome}: {e} (também com o ajuste anti-repetição)") from e
                ultimo, ajuste = e, True
            except (ErroLLM, httpx.TransportError) as e:
                self._medir(nome_schema, "falha", t0)
                ultimo = e
        raise ErroLLM(f"{self.nome}: falhou após {self.perfil.tentativas} tentativas: {ultimo}") from ultimo

    def _medir(self, finalidade: str, estado: str, t0: float, entrada: int = 0, saida: int = 0) -> None:
        if self.medidor:
            self.medidor.registrar(self, finalidade, estado, entrada, saida, time.monotonic() - t0)

    def _post(self, url: str, corpo: dict, headers: dict | None = None) -> dict:
        r = self._http.post(url, json=corpo, headers=headers or {})
        if r.status_code == 429 or r.status_code >= 500:
            e = ErroLLM(f"HTTP {r.status_code}: {r.text[:300]}")
            ra = r.headers.get("retry-after")
            e.espera = float(ra) if ra and ra.replace(".", "", 1).isdigit() else None  # type: ignore[attr-defined]
            raise e
        if r.status_code in (401, 403, 404):
            raise ErroConfiguracao(f"{self.nome}: HTTP {r.status_code}: {r.text[:500]}")
        if r.status_code >= 400:
            raise ErroDefinitivo(f"{self.nome}: HTTP {r.status_code}: {r.text[:500]}")
        return r.json()

    def _gerar(self, mensagens: list[dict], schema: dict, nome_schema: str, *, ajuste: bool = False) -> Resposta:
        raise NotImplementedError

    def modelos(self) -> list[str]:
        raise NotImplementedError


class Ollama(Provedor):
    def _gerar(self, mensagens, schema, nome_schema, *, ajuste=False):
        p = self.perfil
        opcoes: dict[str, Any] = {"num_ctx": p.context_window, "num_predict": p.max_tokens_saida}
        if p.temperature is not None:
            opcoes["temperature"] = p.temperature
        if ajuste:
            opcoes["repeat_penalty"] = 1.15
            opcoes["temperature"] = max(opcoes.get("temperature") or 0.0, 0.6)
        corpo: dict[str, Any] = {
            "model": p.modelo,
            "messages": mensagens,
            "stream": False,
            "format": schema,
            "options": opcoes,
            "keep_alive": "30m",
        }
        if p.think is not None:
            corpo["think"] = p.think
        t0 = time.monotonic()
        d = self._post(p.base_url.rstrip("/") + "/api/chat", corpo)
        texto = (d.get("message") or {}).get("content") or ""
        motivo = d.get("done_reason")
        if motivo == "length":
            raise ErroCortado(d.get("eval_count") or 0, len((d.get("message") or {}).get("thinking") or ""), texto)
        self._vigiar()
        return Resposta(
            texto=texto,
            dados=_json_da_resposta(texto),
            tokens_entrada=d.get("prompt_eval_count") or 0,
            tokens_saida=d.get("eval_count") or 0,
            duracao_s=time.monotonic() - t0,
            modelo=d.get("model") or p.modelo,
            motivo_fim=motivo,
            bruto=d,
        )

    def _vigiar(self) -> None:
        """Depois da primeira resposta da tarefa: o modelo está inteiro na GPU? (a placa pode estar ocupada por
        outro programa agora, mesmo que a calibração tenha dado certo)."""
        if self._vigiado or self.ao_avisar is None:
            return
        self._vigiado = True
        try:
            c = self.na_memoria()
        except (httpx.HTTPError, ValueError):
            return
        if c and c["fracao_gpu"] is not None and c["fracao_gpu"] < 0.99:
            self.ao_avisar(
                f"{round((1 - c['fracao_gpu']) * 100)}% do modelo {self.perfil.modelo} está na memória comum (CPU): "
                "esta tarefa vai ficar bem mais lenta. Outro programa pode estar usando a placa (Whisper, modelo de "
                f"visão) ou a janela do perfil ({self.perfil.context_window}) é grande demais para a memória livre "
                "agora — calibre de novo."
            )

    def modelos(self) -> list[str]:
        r = self._http.get(self.perfil.base_url.rstrip("/") + "/api/tags")
        r.raise_for_status()
        return sorted(m["name"] for m in r.json().get("models", []))

    def info_modelo(self) -> dict | None:
        """Janela máxima, tamanho (bilhões de parâmetros) e quantização do modelo (metadados; não o carrega)."""
        r = self._http.post(self.perfil.base_url.rstrip("/") + "/api/show", json={"model": self.perfil.modelo})
        if r.status_code >= 400:
            return None
        d = r.json()
        info, det = d.get("model_info") or {}, d.get("details") or {}
        vals = [v for k, v in info.items() if k.endswith(".context_length") and isinstance(v, int)]
        bilhoes = info.get("general.parameter_count")
        bilhoes = round(bilhoes / 1e9, 1) if isinstance(bilhoes, (int, float)) and bilhoes else None
        if bilhoes is None and (m := re.match(r"([\d.]+)\s*([BM])", str(det.get("parameter_size") or ""))):
            bilhoes = float(m.group(1)) / (1000 if m.group(2) == "M" else 1)
        return {
            "janela": max(vals) if vals else None,
            "bilhoes": bilhoes,
            "quantizacao": det.get("quantization_level"),
            "familia": det.get("family"),
        }

    def janela_do_modelo(self) -> int | None:
        """Janela máxima que o modelo aceita (metadados do GGUF; não carrega o modelo)."""
        return (self.info_modelo() or {}).get("janela")

    def na_memoria(self) -> dict | None:
        """Se o modelo está carregado agora: tamanho, quanto está na GPU e a janela com que foi carregado."""
        r = self._http.get(self.perfil.base_url.rstrip("/") + "/api/ps")
        r.raise_for_status()
        for m in r.json().get("models") or []:
            if self.perfil.modelo in (m.get("name"), m.get("model")):
                tam, vram = m.get("size") or 0, m.get("size_vram") or 0
                return {
                    "tamanho": tam,
                    "na_gpu": vram,
                    "fracao_gpu": round(vram / tam, 3) if tam else None,
                    "context_length": m.get("context_length"),
                }
        return None


def _com_imagens(m: dict) -> dict:
    """Mensagem no formato do Ollama (``images``: JPEG em base64, como a visão monta) → partes de conteúdo da API da
    OpenAI (texto + ``image_url`` com data URI)."""
    if not m.get("images"):
        return m
    partes: list[dict] = [{"type": "text", "text": m["content"]}] if m.get("content") else []
    partes += [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{i}"}} for i in m["images"]]
    return {k: v for k, v in m.items() if k != "images"} | {"content": partes}


class OpenAICompat(Provedor):
    def _headers(self) -> dict:
        if self.perfil.api_key_env and not self.chave:
            raise ErroConfiguracao(
                f"{self.nome}: variável de ambiente {self.perfil.api_key_env} não definida "
                "(coloque a chave no arquivo .env ao lado do config.yaml)."
            )
        return {"Authorization": f"Bearer {self.chave}"} if self.chave else {}

    def _url(self, caminho: str) -> str:
        return f"{self.perfil.base_url.rstrip('/')}/{caminho}"

    def _gerar(self, mensagens, schema, nome_schema, *, ajuste=False):
        p = self.perfil
        corpo: dict[str, Any] = {
            "model": p.modelo,
            "messages": [_com_imagens(m) for m in mensagens],
            "max_completion_tokens": p.max_tokens_saida,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": nome_schema, "schema": schema, "strict": True},
            },
        }
        if p.temperature is not None:
            corpo["temperature"] = max(p.temperature, 0.6) if ajuste else p.temperature
        if p.reasoning_effort:
            corpo["reasoning_effort"] = p.reasoning_effort
        t0 = time.monotonic()
        d = self._post(self._url("chat/completions"), corpo, self._headers())
        esc = (d.get("choices") or [{}])[0]
        msg = esc.get("message") or {}
        if esc.get("finish_reason") == "content_filter":
            raise ErroFiltro(f"{self.nome}: o filtro de conteúdo do provedor barrou a resposta.")
        if msg.get("refusal"):
            raise ErroDefinitivo(f"{self.nome}: o modelo recusou o pedido: {msg['refusal']}")
        texto = msg.get("content") or ""
        uso = d.get("usage") or {}
        if esc.get("finish_reason") == "length":
            raise ErroCortado(uso.get("completion_tokens") or 0, len(msg.get("reasoning_content") or ""), texto)
        return Resposta(
            texto=texto,
            dados=_json_da_resposta(texto),
            tokens_entrada=uso.get("prompt_tokens") or 0,
            tokens_saida=uso.get("completion_tokens") or 0,
            duracao_s=time.monotonic() - t0,
            modelo=d.get("model") or p.modelo,
            motivo_fim=esc.get("finish_reason"),
            bruto=d,
        )

    def modelos(self) -> list[str]:
        r = self._http.get(self.perfil.base_url.rstrip("/") + "/models", headers=self._headers())
        if r.status_code >= 400:
            raise ErroDefinitivo(f"{self.nome}: HTTP {r.status_code}: {r.text[:300]}")
        return sorted(m["id"] for m in r.json().get("data", []))


class Azure(OpenAICompat):
    """Azure OpenAI / Azure AI Services: a mesma API da OpenAI, com a chave no cabeçalho ``api-key``. Com
    ``api_version``, usa a rota de deployments (``{base}/openai/deployments/{modelo}/…?api-version=…``, como o
    recurso *.cognitiveservices.azure.com do SDK ``AzureOpenAI``); sem ela, a rota v1 (``{base}/openai/v1/…``)."""

    def _headers(self) -> dict:
        if not self.chave:
            raise ErroConfiguracao(
                f"{self.nome}: variável de ambiente {self.perfil.api_key_env or '(api_key_env)'} não definida "
                "(coloque a chave da Azure no arquivo .env ao lado do config.yaml)."
            )
        return {"api-key": self.chave}

    def _url(self, caminho: str) -> str:
        p = self.perfil
        base = p.base_url.rstrip("/")
        if p.api_version:
            return f"{base}/openai/deployments/{p.modelo}/{caminho}?api-version={p.api_version}"
        return f"{base}/openai/v1/{caminho}"

    def _post(self, url: str, corpo: dict, headers: dict | None = None) -> dict:
        try:
            return super()._post(url, corpo, headers)
        except ErroDefinitivo as e:
            # Pedido barrado na entrada: HTTP 400 com o código content_filter (o texto do caso, não a credencial)
            if "content_filter" in str(e):
                raise ErroFiltro(f"{self.nome}: o filtro de conteúdo da Azure barrou o pedido.") from e
            raise

    def modelos(self) -> list[str]:
        # A rota de deployments não lista os deployments (só o portal ou a API de gerenciamento)
        return [self.perfil.modelo] if self.perfil.api_version else super().modelos()


def criar_provedor(nome: str, perfil: PerfilLLM) -> Provedor:
    return {"ollama": Ollama, "azure": Azure}.get(perfil.tipo, OpenAICompat)(nome, perfil)


def detectar(prov: Provedor, inst=None) -> dict:
    """Compara o perfil com o que o modelo aceita, com a situação na GPU e com a última calibração. Só leitura:
    não carrega o modelo. A janela certa sai da calibração (cabe na placa + prova de qualidade)."""
    p = prov.perfil
    out: dict[str, Any] = {
        "perfil": prov.nome,
        "tipo": p.tipo,
        "modelo": p.modelo,
        "context_window": p.context_window,
        "max_tokens_saida": p.max_tokens_saida,
        "janela_modelo": None,
        "carregado": None,
        "calibracao": None,
        "comparacao": None,
        "avisos": [],
    }
    avisos: list[str] = out["avisos"]
    if not isinstance(prov, Ollama):
        avisos.append(
            "Provedor compatível com OpenAI: a API não informa a janela do modelo. Confira na documentação "
            "do provedor e ajuste context_window e max_tokens_saida no config.yaml."
        )
        return out
    try:
        out["janela_modelo"] = janela = prov.janela_do_modelo()
        out["carregado"] = carregado = prov.na_memoria()
    except (httpx.HTTPError, ValueError) as e:
        avisos.append(f"O Ollama não respondeu em {p.base_url}: {e}")
        return out
    if carregado and carregado["fracao_gpu"] is not None and carregado["fracao_gpu"] < 0.99:
        ctx = carregado.get("context_length") or p.context_window
        avisos.append(
            f"{round((1 - carregado['fracao_gpu']) * 100)}% do modelo está na memória comum (CPU), carregado "
            f"com janela de {ctx} tokens: não coube inteiro na GPU e a análise fica bem mais lenta. "
            "Reduza context_window."
        )
    elif carregado:
        avisos.append(f"Modelo carregado inteiro na GPU (janela de {carregado.get('context_length') or '?'} tokens).")
    if janela is None:
        avisos.append("O Ollama não informou a janela máxima deste modelo.")
    elif janela < p.context_window:
        avisos.append(
            f"O perfil pede janela de {p.context_window} tokens, mas o modelo aceita até {janela}: reduza "
            "context_window para não contar com espaço que não existe."
        )
    if inst is not None:
        from kinsight.llm.calibracao import (
            assinatura_atual,
            situacao_comparacao,
            ultima_calibracao,
            ultima_comparacao,
        )

        out["calibracao"] = ult = ultima_calibracao(inst, prov.nome, assinatura_atual(prov))
        if rec := ((ult or {}).get("recomendacao") or {}).get("context_window"):
            # comparação em conversas reais da janela recomendada (aplicar janela maior pede uma que aprove)
            out["comparacao"] = ultima_comparacao(inst, prov.nome, p.modelo, rec)
        if ult is None:
            avisos.append(
                "Este perfil nunca foi calibrado: use «Calibrar automaticamente» para medir até onde a "
                "janela cabe na placa e se o modelo mantém a qualidade com lotes maiores."
            )
        elif ult["desatualizada"]:
            avisos.append("A última calibração está desatualizada: " + "; ".join(ult["motivos"]) + ". Calibre de novo.")
        elif rec not in (None, p.context_window):
            avisos.append(
                f"A última calibração recomendou janela {rec}; o perfil usa {p.context_window}"
                + (f"; {situacao_comparacao(out['comparacao'], rec)}." if rec > p.context_window else ".")
            )
    return out


def aviso_janela(prov: Provedor, inst=None) -> str | None:
    """Linha para o log da tarefa sobre a janela do perfil (None se nada a dizer): sem calibração, ou calibração
    desatualizada (modelo ou placa mudaram), ou perfil diferente do que a calibração recomendou."""
    if not isinstance(prov, Ollama):
        return None
    from kinsight.llm.calibracao import assinatura_atual, situacao_comparacao, ultima_calibracao, ultima_comparacao

    ult = ultima_calibracao(inst, prov.nome, assinatura_atual(prov)) if inst is not None else None
    cw = prov.perfil.context_window
    if ult is None:
        try:
            janela = prov.janela_do_modelo()
        except (httpx.HTTPError, ValueError):
            return None
        if not janela or janela < 2 * cw:
            return None
        return (
            f"O modelo aceita janela de até {janela} tokens e o perfil usa {cw}, mas este perfil nunca foi "
            "calibrado: rode «Calibrar automaticamente» (ou kinsight llm calibrar) para saber se vale mudar."
        )
    if ult["desatualizada"]:
        return (
            f"A calibração do perfil {prov.nome} (tarefa #{ult['tarefa']}) está desatualizada: "
            + "; ".join(ult["motivos"])
            + ". Calibre de novo."
        )
    rec = ult.get("recomendacao") or {}
    if rec.get("context_window") and rec["context_window"] != cw:
        j = rec["context_window"]
        cmp = (
            ("; " + situacao_comparacao(ultima_comparacao(inst, prov.nome, prov.perfil.modelo, j), j)) if j > cw else ""
        )
        return f"O perfil usa janela {cw}; a última calibração (tarefa #{ult['tarefa']}) recomendou {j}{cmp}."
    return None


def perfil_por_nome(cfg, nome: str | None) -> tuple[str, PerfilLLM]:
    """Perfil do config.yaml ou, com nome ``ollama/<modelo>``, perfil detectado no Ollama (herda os ajustes do
    perfil Ollama base). O detectado só é aceito se o modelo ainda está instalado (Ollama fora do ar: aceito, a
    tarefa falha depois com a mensagem do provedor)."""
    nome = nome or cfg.llm.perfil_ativo
    if nome in cfg.llm.perfis:
        return nome, cfg.llm.perfis[nome]
    if nome.startswith(PREFIXO_DETECTADO) and (base := perfil_base_ollama(cfg)):
        modelo = nome[len(PREFIXO_DETECTADO) :]
        try:
            instalados = {_nome_modelo(m["name"]) for m in _tags(base[1].base_url)}
        except (httpx.HTTPError, ValueError, KeyError):
            instalados = None
        if instalados is not None and _nome_modelo(modelo) not in instalados:
            raise ValueError(f"O modelo {modelo} não está mais instalado no Ollama ({base[1].base_url}).")
        return nome, base[1].model_copy(update={"modelo": modelo})
    raise ValueError(f"Perfil de LLM desconhecido: {nome}. Disponíveis: {', '.join(cfg.llm.perfis)}")


# ─── modelos detectados no Ollama ────────────────────────────────────────────

PREFIXO_DETECTADO = "ollama/"
_CACHE_DETECTADOS: dict[str, tuple[float, list[dict]]] = {}
_TTL_DETECTADOS = 30.0


def _nome_modelo(m: str) -> str:
    """``gemma4`` e ``gemma4:latest`` são o mesmo modelo no Ollama."""
    return m if ":" in m else f"{m}:latest"


def _tags(base_url: str) -> list[dict]:
    with httpx.Client(timeout=httpx.Timeout(5, connect=2)) as c:
        r = c.get(base_url.rstrip("/") + "/api/tags")
        r.raise_for_status()
        return r.json().get("models") or []


def perfil_base_ollama(cfg) -> tuple[str, PerfilLLM] | None:
    """Perfil Ollama local de onde os detectados herdam os ajustes: o ativo, se for Ollama; senão o primeiro."""
    cands = [(n, p) for n, p in cfg.llm.perfis.items() if p.tipo == "ollama" and not endpoint_remoto(p.base_url)]
    return next((c for c in cands if c[0] == cfg.llm.perfil_ativo), cands[0] if cands else None)


def modelos_detectados(cfg) -> list[dict]:
    """Modelos de texto do Ollama base que ainda não têm perfil no config.yaml, um por arquivo (nomes que apontam
    para o mesmo arquivo viram ``apelidos``). Os que só fazem embeddings ficam de fora. Ollama fora do ar: lista
    vazia. Guarda o resultado por alguns segundos (a lista é pedida a cada tela que mostra os perfis)."""
    base = perfil_base_ollama(cfg)
    if not base:
        return []
    url = base[1].base_url.rstrip("/")
    com_perfil = {
        _nome_modelo(p.modelo) for p in cfg.llm.perfis.values() if p.tipo == "ollama" and p.base_url.rstrip("/") == url
    }
    chave = f"{url}|{base[0]}|{','.join(sorted(com_perfil))}"
    if (c := _CACHE_DETECTADOS.get(chave)) and time.monotonic() - c[0] < _TTL_DETECTADOS:
        return c[1]
    try:
        tags = _tags(url)
    except (httpx.HTTPError, ValueError):
        return []
    # digest → nomes; o arquivo que já tem perfil (por qualquer nome) não aparece de novo
    por_arquivo: dict[str, list[str]] = {}
    for m in tags:
        if m.get("name"):
            por_arquivo.setdefault(m.get("digest") or m["name"], []).append(_nome_modelo(m["name"]))
    saida = []
    with httpx.Client(timeout=httpx.Timeout(5, connect=2)) as c:
        for nomes in por_arquivo.values():
            if com_perfil & set(nomes):
                continue
            # o nome com versão explícita é o principal (gemma4:e4b, não gemma4:latest)
            nomes = sorted(set(nomes), key=lambda n: (n.endswith(":latest"), n))
            try:
                caps = c.post(url + "/api/show", json={"model": nomes[0]}).json().get("capabilities")
            except (httpx.HTTPError, ValueError):
                caps = None
            if caps is not None and "completion" not in caps:
                continue
            saida.append({"modelo": nomes[0], "apelidos": nomes[1:]})
    saida.sort(key=lambda d: d["modelo"])
    _CACHE_DETECTADOS[chave] = (time.monotonic(), saida)
    return saida


def perfis_detectados(cfg) -> list[tuple[str, PerfilLLM, list[str]]]:
    """(nome ``ollama/<modelo>``, perfil herdado do base, apelidos) de cada modelo detectado."""
    base = perfil_base_ollama(cfg)
    if not base:
        return []
    return [
        (PREFIXO_DETECTADO + d["modelo"], base[1].model_copy(update={"modelo": d["modelo"]}), d["apelidos"])
        for d in modelos_detectados(cfg)
    ]


RECUSA_SEM_AUTORIZACAO = (
    "Este caso não tem autorização registrada para envio de conteúdo a provedor externo. "
    'Registre-a na configuração do caso (campo "Autorização para LLM externo").'
)


def verificar_envio(provedor: Provedor, autorizacao_caso: str | None) -> None:
    """Barreira para dados do caso saírem da instituição."""
    if not provedor.remoto:
        return
    if not provedor.perfil.allow_remote:
        raise ValueError(
            f"O perfil {provedor.nome} aponta para um servidor externo ({provedor.perfil.base_url}) "
            "e não tem allow_remote: true no config.yaml."
        )
    if not (autorizacao_caso or "").strip():
        raise ValueError(RECUSA_SEM_AUTORIZACAO)


def liberar_ollama(cfg) -> int:
    """Descarrega da memória os modelos carregados nos servidores Ollama locais do config.yaml (antes do Whisper,
    para não faltar memória na GPU). Melhor esforço: erros são ignorados. Devolve quantos foram descarregados."""
    n = 0
    urls = {
        p.base_url.rstrip("/")
        for p in cfg.llm.perfis.values()
        if p.tipo == "ollama" and not endpoint_remoto(p.base_url)
    }
    for url in urls:
        try:
            with httpx.Client(timeout=httpx.Timeout(20, connect=3)) as c:
                for m in c.get(url + "/api/ps").json().get("models", []):
                    c.post(url + "/api/generate", json={"model": m["name"], "keep_alive": 0})
                    n += 1
        except (httpx.HTTPError, ValueError, KeyError):
            continue
    return n


def listar_perfis(cfg, extra: str | None = None) -> list[dict]:
    """Perfis do config.yaml e, depois, os detectados no Ollama (``detectado``, ``herda_de``, ``apelidos``), sem
    chaves. ``extra``: um perfil ``ollama/…`` que precisa aparecer mesmo sem estar entre os detectados (o caso o
    escolheu e depois o modelo ganhou perfil próprio)."""
    base = perfil_base_ollama(cfg)
    itens = [(n, p, False, []) for n, p in cfg.llm.perfis.items()]
    itens += [(n, p, True, a) for n, p, a in perfis_detectados(cfg)]
    if extra and extra.startswith(PREFIXO_DETECTADO) and base and extra not in {i[0] for i in itens}:
        itens.append((extra, base[1].model_copy(update={"modelo": extra[len(PREFIXO_DETECTADO) :]}), True, []))
    lista = []
    for nome, perfil, detectado, apelidos in itens:
        prov = criar_provedor(nome, perfil)
        lista.append(
            prov.descrever()
            | {"detectado": detectado, "herda_de": base[0] if detectado and base else None, "apelidos": apelidos}
        )
        prov.fechar()
    return lista
