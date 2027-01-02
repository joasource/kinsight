"""Carregamento e validação da configuração (config.yaml)."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class Caso(BaseModel):
    """Padrões para casos novos (cada caso guarda a própria configuração no seu banco)."""

    nome: str = "Caso sem nome"
    timezone: str = "America/Sao_Paulo"


class Caminhos(BaseModel):
    dados: Path = Path("data")  # instancia.db e, por padrão, casos/<slug>/


class Ingestao(BaseModel):
    sessao_gap_minutos: int = 60
    confianca_baixa: float = 0.5


class Servidor(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
    cookie_secure: bool = False
    sessao_horas: int = 12


class PerfilLLM(BaseModel):
    """Um provedor de LLM. A chave de API nunca fica aqui: só o nome da variável de ambiente."""

    tipo: Literal["ollama", "openai_compat", "azure"] = "ollama"
    base_url: str = "http://127.0.0.1:11434"
    modelo: str = "gemma4:e4b"
    api_key_env: str | None = None
    context_window: int = 16384
    temperature: float | None = 0.2  # None: não envia (modelos de raciocínio só aceitam o padrão)
    max_tokens_saida: int = 4096
    reasoning_effort: str | None = None  # openai_compat/azure: minimal | low | medium | high
    # azure: com versão, rota de deployments (``modelo`` = nome do deployment); sem versão, a rota v1 da Azure
    api_version: str | None = None
    think: bool | None = False  # ollama: desliga o "thinking" de modelos que o suportam
    max_concorrencia: int = Field(default=1, ge=1, le=64)  # conversas analisadas em paralelo
    timeout_s: float = 300
    tentativas: int = Field(default=4, ge=1, le=10)
    preco_entrada: float | None = None  # US$ por 1 milhão de tokens (só para estimar custo)
    preco_saida: float | None = None
    allow_remote: bool = False  # obrigatório para endpoints fora da máquina/rede privada


class Embeddings(BaseModel):
    """Modelo de embeddings (Ollama) da busca semântica. Só endpoints locais são aceitos."""

    base_url: str = "http://127.0.0.1:11434"
    modelo: str = "bge-m3"
    palavras_por_trecho: int = Field(default=200, ge=20, le=2000)
    sobreposicao: int = Field(default=40, ge=0, le=500)
    lote: int = Field(default=32, ge=1, le=512)  # textos por chamada
    timeout_s: float = 300


class Transcricao(BaseModel):
    """Transcrição local com faster-whisper (Etapa 4b)."""

    modelo: str = "large-v3"
    device: str = "cuda"
    compute_type: str = "float16"  # float16 | int8_float16 (menos memória) | int8 (CPU)
    beam_size: int = Field(default=5, ge=1, le=10)
    idioma: str = "pt"
    vad: bool = True
    dir_modelos: Path = Path("data/modelos")


class Vozes(BaseModel):
    """Impressão de voz (Etapa 4a): ECAPA-TDNN do SpeechBrain, local."""

    modelo: str = "speechbrain/spkrec-ecapa-voxceleb"
    device: str = "cuda:0"
    limiar: float = Field(default=0.5, ge=0.1, le=0.95)  # calibrado na conversa entre as contas apreendidas
    min_fala_s: float = Field(default=3.0, ge=0.5)
    janela_s: float = Field(default=60.0, ge=5)  # fala longa: média de janelas (memória da GPU)
    min_audios: int = Field(default=3, ge=2)
    # Fusão de vozes cujos centros são quase iguais (o mesmo falante em microfones/ambientes diferentes).
    fusao: float = Field(default=0.72, ge=0.5, le=0.99)


class Rostos(BaseModel):
    """Rostos nas imagens e vídeos: detector SCRFD e vetor ArcFace (modelos ONNX do InsightFace), locais.
    Pista para orientar a análise, não perícia de comparação facial."""

    dir_modelos: Path = Path("data/modelos/rostos")
    detector: str = "det_10g.onnx"
    vetor: str = "w600k_r50.onnx"
    device: str = "cuda:0"  # cpu: sem GPU (bem mais lento)
    det_limiar: float = Field(default=0.5, ge=0.1, le=0.99)
    min_px: int = Field(default=16, ge=8)  # rosto menor que isso (lado da caixa) não é guardado
    threads: int = Field(default=0, ge=0)  # CPU: 0 = automático
    lado_max: int = Field(default=1920, ge=640)  # a imagem é lida com o maior lado limitado a isso
    video_fps: float = Field(default=1.0, gt=0, le=10)  # quadros por segundo examinados nos vídeos
    video_max_quadros: int = Field(default=300, ge=10)  # vídeo longo: o intervalo cresce
    trilha_limiar: float = Field(default=0.45, ge=0.2, le=0.95)  # o mesmo rosto em quadros seguidos do vídeo
    # Agrupamento ("Rosto N"), calibrado com ArcFace: entre rostos de pessoas diferentes a semelhança fica
    # quase toda abaixo de 0,30; entre os da mesma pessoa, em torno de 0,6–0,7.
    limiar: float = Field(default=0.5, ge=0.2, le=0.95)  # semelhança mínima com o centro do grupo
    fusao: float = Field(default=0.6, ge=0.3, le=0.99)  # junta grupos de centro quase igual
    min_rostos: int = Field(default=2, ge=2)
    min_arquivos: int = Field(default=2, ge=1)  # rostos de um só vídeo não formam grupo
    # Faixas de semelhança mostradas nas comparações e na busca
    faixa_alta: float = Field(default=0.55, ge=0.2, le=0.99)
    faixa_provavel: float = Field(default=0.45, ge=0.2, le=0.99)
    faixa_fraca: float = Field(default=0.35, ge=0.1, le=0.99)
    # Busca por foto (na interface): uma foto por vez, na CPU por padrão para não disputar a GPU com as tarefas
    busca_device: str = "cpu"


class LLM(BaseModel):
    perfil_ativo: str = "local-gemma"
    perfis: dict[str, PerfilLLM] = Field(default_factory=lambda: {"local-gemma": PerfilLLM()})
    embeddings: Embeddings = Field(default_factory=Embeddings)


class Dicionarios(BaseModel):
    """Listas de palavras para o ataque por dicionário a arquivo protegido por senha (PDF, Office; operação
    ``achar_senha``). Sem hashcat/GPU: cada tentativa abre o arquivo de verdade (pikepdf/msoffcrypto-tool), em
    threads — mais lento, mas sem risco de o formato de um hash de quebra estar sutilmente errado."""

    pasta: Path | None = None  # ex.: /media/joaquim/Fucking/Joaquim/dic — onde ficam os .txt (uma palavra por linha)
    padrao: list[str] = Field(
        default_factory=lambda: ["dic-ptbr-utf8.txt", "dic-ptbr-utf8-2.txt", "MrP4p3r.txt", "rockyou.txt"]
    )
    processos: int = Field(default=0, ge=0)  # 0 = automático (núcleos da máquina, menos um)


class MCP(BaseModel):
    """Servidor MCP (rota ``/mcp``): deixa o Claude consultar os casos, só leitura. Desligado por padrão."""

    habilitado: bool = False
    # Mesma barreira do ``allow_remote`` dos perfis de LLM: o conteúdo devolvido ao Claude sai da máquina. Além disto,
    # cada caso precisa ter a autorização para LLM externo registrada.
    allow_remote: bool = False
    max_caracteres: int = Field(default=60000, ge=2000, le=400000)  # teto de texto por resposta
    max_bytes_imagem: int = Field(default=1_500_000, ge=100_000, le=5_000_000)  # teto binário (JPEG) por imagem
    max_lado_imagem: int = Field(default=2048, ge=256, le=4096)  # maior lado permitido (px)
    aceitar_via_tunel: bool = True  # aceita requisições que chegam por túnel (Cloudflare), sempre só com token
    # Ferramentas executando ao mesmo tempo; as demais esperam na fila. Mais que poucas não adianta: as threads se
    # revezam no GIL a cada linha lida do SQLite, e em paralelo o total sai muito mais lento que em fila.
    max_simultaneas: int = Field(default=2, ge=1, le=16)
    espera_maxima_s: int = Field(default=30, ge=1, le=300)  # tempo na fila antes de recusar com "servidor ocupado"


class Config(BaseModel):
    caso: Caso = Field(default_factory=Caso)
    caminhos: Caminhos = Field(default_factory=Caminhos)
    ingestao: Ingestao = Field(default_factory=Ingestao)
    servidor: Servidor = Field(default_factory=Servidor)
    llm: LLM = Field(default_factory=LLM)
    transcricao: Transcricao = Field(default_factory=Transcricao)
    vozes: Vozes = Field(default_factory=Vozes)
    rostos: Rostos = Field(default_factory=Rostos)
    dicionarios: Dicionarios = Field(default_factory=Dicionarios)
    mcp: MCP = Field(default_factory=MCP)

    # Diretório base usado para resolver caminhos relativos.
    base_dir: Path = Path(".")

    def resolve(self, p: Path) -> Path:
        return p if p.is_absolute() else (self.base_dir / p).resolve()

    @property
    def dir_dados(self) -> Path:
        return self.resolve(self.caminhos.dados)

    @property
    def instancia_db(self) -> Path:
        return self.dir_dados / "instancia.db"

    @property
    def dir_casos(self) -> Path:
        return self.dir_dados / "casos"

    @property
    def db_legado(self) -> Path:
        """Banco único da Etapa 1 (antes dos múltiplos casos)."""
        return self.dir_dados / "kinsight.db"


def carregar_env(arquivo: Path) -> None:
    """Carrega segredos de um arquivo .env (CHAVE=valor) sem sobrescrever variáveis já definidas."""
    if not arquivo.is_file():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.removeprefix("export ").split("=", 1)
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        os.environ.setdefault(chave.strip(), valor)


def load_config(path: str | Path | None = None) -> Config:
    """Lê o config.yaml (ou o caminho em KINSIGHT_CONFIG). Sem arquivo, usa os padrões.

    Segredos (chaves de API) ficam num ``.env`` ao lado do config.yaml, fora do git.
    """
    path = Path(path or os.environ.get("KINSIGHT_CONFIG", "config.yaml"))
    carregar_env(path.resolve().parent / ".env")
    data: dict = {}
    if path.exists():
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cfg = Config.model_validate(data)
    cfg.base_dir = path.resolve().parent
    return cfg


@lru_cache(maxsize=1)
def get_config() -> Config:
    return load_config()
