"""Análise por LLM: perfis, janela de contexto, panorama do caso, execuções, blocos e memória das conversas."""

from __future__ import annotations

from typing import Any, Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.itens import TipoConversa

TipoProvedor = Literal["ollama", "openai_compat", "azure"]


class PerfilLlm(Resposta):
    """Perfil do config.yaml, sem a chave (só se a variável de ambiente dela está definida)."""

    nome: str
    tipo: TipoProvedor
    modelo: str
    base_url: str
    remoto: bool
    allow_remote: bool
    max_concorrencia: int
    context_window: int
    api_key_env: str | None
    chave_presente: bool | None  # None: o perfil não usa chave
    preco_entrada: int | float | None  # US$ por milhão de tokens
    preco_saida: int | float | None
    detectado: bool  # modelo do Ollama sem perfil no config.yaml (nome ollama/<modelo>)
    herda_de: str | None  # detectado: perfil Ollama de onde vêm janela, temperatura etc.
    apelidos: list[str]  # outros nomes do mesmo arquivo no Ollama (ex.: gemma4:latest)


class PerfilCriado(Resposta):
    perfil: str
    modelo: str
    copia: str  # cópia de segurança do config.yaml


class PerfisLlm(Resposta):
    perfis: list[PerfilLlm]
    padrao: str  # o perfil que o caso usa por padrão
    autorizacao_externo: bool  # o caso registrou autorização para enviar conteúdo a provedor externo


# ─── Janela de contexto ──────────────────────────────────────────────────────


class ValoresJanela(Resposta):
    context_window: int
    max_tokens_saida: int


class JanelaAnterior(Resposta):
    context_window: int | None
    max_tokens_saida: int | None


class JanelaAplicada(Resposta):
    perfil: str  # num perfil detectado, o perfil novo criado no config.yaml com a janela
    copia: str  # cópia de segurança do config.yaml
    antes: JanelaAnterior
    depois: ValoresJanela


class ModeloCarregado(Resposta):
    tamanho: int  # bytes
    na_gpu: int
    fracao_gpu: float | None
    context_length: int | None  # janela com que o Ollama carregou o modelo


class AssinaturaCalibracao(Resposta):
    """Modelo e placa no momento da calibração (mudou: a calibração fica desatualizada)."""

    modelo: str | None = None
    bilhoes: int | float | None = None
    quantizacao: str | None = None
    gpu: str | None = None
    vram_total: int | None = None


class UltimaCalibracao(Resposta):
    tarefa: int
    caso_id: int
    em: str | None
    assinatura: AssinaturaCalibracao
    maximo: ValoresJanela | None
    recomendacao: ValoresJanela | None
    motivo: str | None
    com_qualidade: bool
    desatualizada: bool
    motivos: list[str]


class RefsInvalidas(Resposta):
    atual: int
    candidata: int


class UltimaComparacao(Resposta):
    """Última comparação em conversas reais da janela recomendada (aplicar janela maior pede uma que aprove)."""

    tarefa: int
    caso_id: int
    em: str | None
    conversas: int
    desatualizada: bool  # feita com prompts da síntese anteriores aos atuais: não vale para aplicar
    aprovada: bool
    motivos: list[str]
    refs_invalidas: RefsInvalidas


class DeteccaoJanela(Resposta):
    perfil: str
    tipo: TipoProvedor
    modelo: str
    context_window: int
    max_tokens_saida: int
    janela_modelo: int | None  # o máximo que o modelo aceita (o Ollama informa; openai_compat não)
    carregado: ModeloCarregado | None
    calibracao: UltimaCalibracao | None
    comparacao: UltimaComparacao | None
    avisos: list[str]


class TestePerfil(Resposta):
    """Chamada curta com texto sintético. Falha: só ``ok`` e ``erro``."""

    ok: bool
    erro: str | None = None
    refs: list[int] | None = None
    segundos: int | float | None = None
    modelo: str | None = None
    tokens_entrada: int | None = None
    tokens_saida: int | None = None
    resposta: dict[str, Any] | None = None  # o JSON que o modelo devolveu


# ─── Panorama da análise ─────────────────────────────────────────────────────


class ConversaSintese(Resposta):
    id: int
    itens: int  # itens relevantes para a síntese
    nome: str | None
    tipo: TipoConversa


class CategoriaAnalisada(Resposta):
    chave: str
    descricao: str | None  # None: categoria que não está mais no caso
    n: int
    n_alta: int  # com relevância 2 ou 3


class MencaoResumo(Resposta):
    tipo: str
    valor: str
    n: int


class AnaliseExec(Resposta):
    id: int
    iniciado_em: str
    finalizado_em: str | None
    estado: str
    perfil: str
    provedor: str
    modelo: str
    remoto: bool
    prompt_versao: str
    conversas: int
    blocos: int
    blocos_cache: int
    blocos_falha: int
    itens: int
    itens_faltando: int
    tokens_entrada: int
    tokens_saida: int
    custo_usd: int | float | None
    usuario: str | None


class LlmResumo(Resposta):
    com_texto: int
    com_mensagens: bool  # caso com mensagens (UFDR): a análise inclui textos e mídias, não só áudios
    analisados: int
    herdados: int
    relevancia: dict[Literal["0", "1", "2", "3"], int]
    triagem: dict[str, int]  # estado da triagem ("pendente" se nenhum) dos itens relevantes
    trechos_divergentes: int
    categorias: list[CategoriaAnalisada]
    mencoes: list[MencaoResumo]
    analises: list[AnaliseExec]
    briefing: bool


class PessoaMemoria(Resposta):
    nome: str
    papel: str


class Memoria(Resposta):
    resumo: str
    pessoas: list[PessoaMemoria]
    fios_abertos: list[str]


class MemoriaConversa(Resposta):
    memoria: Memoria
    atualizado_em: str
    analise_id: int | None


class BlocoAnalise(Resposta):
    """Pedido e resposta exatos de um bloco (auditoria/reprodutibilidade)."""

    id: int
    analise_id: int
    conversa_id: int | None
    seq: int  # negativo: análise avulsa de itens
    audio_ids: list[int]
    entrada_hash: str
    pedido: list[dict[str, Any]] | None  # mensagens enviadas (do bloco reaproveitado, se for reuso)
    resposta: dict[str, Any] | None
    memoria: Memoria | None
    estado: Literal["ok", "parcial", "falha", "cache"]
    reuso_de: int | None
    chamadas: int | None
    tokens_entrada: int | None
    tokens_saida: int | None
    duracao_s: int | float | None
    erro: str | None
    criado_em: str


class VersaoClassificacao(Resposta):
    bloco_id: int
    analise_id: int
    em: str
    modelo: str
    perfil: str
    usuario: str | None
    avulso: bool
    atual: bool
    relevancia: int | None
    categorias: list[str]
    resumo: str | None


# ─── Consumo de IA (uso_ia) ──────────────────────────────────────────────────


class SomasConsumo(Resposta):
    chamadas: int
    falhas: int  # cortadas, barradas pelo filtro ou com erro (também gastam)
    tokens_entrada: int
    tokens_saida: int
    custo_usd: float | None  # None: nenhuma chamada com preço no perfil
    segundos: float


class TotaisConsumo(SomasConsumo):
    remotos: int  # tokens que foram a provedor fora da instituição
    remotas_sem_preco: int  # chamadas externas sem preço no perfil (custo subestimado)
    historicas: int  # chamadas reconstituídas na migração (antes do registro por chamada)
    historico_ate: str | None
    primeira: str | None
    ultima: str | None


class AnteriorConsumo(Resposta):
    chamadas: int
    tokens_entrada: int
    tokens_saida: int
    custo_usd: float | None


class DiaConsumo(SomasConsumo):
    dia: str  # AAAA-MM-DD no fuso de exibição
    tipo: str  # ollama | openai_compat | azure | ? (histórico sem perfil)


class ProvedorConsumo(SomasConsumo):
    perfil: str | None
    tipo: str | None
    modelo: str | None
    remoto: bool | None
    primeira: str
    ultima: str


class FinalidadeConsumo(SomasConsumo):
    finalidade: str


class OrigemConsumo(SomasConsumo):
    origem: str


class TarefaConsumo(SomasConsumo):
    caso: str
    tarefa_id: int | None
    ref: str | None
    origem: str
    usuario: str | None
    primeira: str
    ultima: str
    titulo: str | None
    estado: str | None


class CasoConsumo(SomasConsumo):
    caso: str
    nome: str
    ultima: str | None
    remotos: int


class ConsumoIa(Resposta):
    dias: int | None
    desde: str | None
    fuso: str
    totais: TotaisConsumo
    anterior: AnteriorConsumo | None  # período anterior de mesmo tamanho
    estados: dict[str, int]
    por_dia: list[DiaConsumo]
    provedores: list[ProvedorConsumo]
    finalidades: list[FinalidadeConsumo]
    origens: list[OrigemConsumo]
    tarefas: list[TarefaConsumo]
    casos: list[CasoConsumo]
    sem_registro: list[str]  # casos ainda sem a tabela (não abertos nesta versão) ou ilegíveis
