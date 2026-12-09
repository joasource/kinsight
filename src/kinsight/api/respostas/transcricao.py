"""Versões da transcrição (Whisper) e avaliação às cegas."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta


class VersaoContada(Resposta):
    versao: str
    audios: int
    suspeitas: int  # possível texto inventado (alucinação)
    vazias: int
    atualizado_em: str


class AvaliacaoResumo(Resposta):
    nome: str
    criado_em: str
    itens: int
    avaliados: int
    versao: str


class SituacaoTranscricao(Resposta):
    audios: int
    com_arquivo: int
    versoes: list[VersaoContada]  # as novas (a do IPED fica de fora)
    em_uso: dict[str, int]  # áudios por versão cujo texto está em uso
    modelo_padrao: str
    versao_padrao: str
    avaliacoes: list[AvaliacaoResumo]


class Segmento(Resposta):
    inicio: int | float | None  # nulo na transcrição manual sem tempo
    fim: int | float | None
    texto: str
    sem_fala: int | float | None = None  # só nas automáticas
    logprob: int | float | None = None
    compressao: int | float | None = None


class VersaoTranscricao(Resposta):
    versao: str
    texto: str | None
    segmentos: list[Segmento]
    confianca: float | None
    suspeita: str | None
    criado_em: str | None
    herdado_de: int | None
    em_uso: bool


class VersoesAudio(Resposta):
    versoes: list[VersaoTranscricao]


class AvaliacaoCriada(Resposta):
    nome: str
    audios: list[int]
    relevantes: int
    aleatorios: int


EscolhaAvaliacao = Literal["1", "2", "empate", "ambas_ruins"]


class ItemAvaliacao(Resposta):
    """Item às cegas: os textos "1" e "2" sem dizer de que versão é cada um."""

    audio_id: int
    ordem: int
    texto_1: str | None
    texto_2: str | None
    pronto: bool  # as duas transcrições existem
    iguais: bool  # textos iguais (ignorando caixa, acentos e pontuação): não precisa de voto
    escolha: EscolhaAvaliacao | None


class ContagemAvaliacao(Resposta):
    iped: int
    nova: int
    empate: int
    ambas_ruins: int
    iguais: int
    p_valor: float | None  # teste do sinal, bilateral, sem os empates


class ResultadoAvaliacao(Resposta):
    nome: str
    versao: str
    itens: int
    avaliados: int
    geral: ContagemAvaliacao
    relevantes: ContagemAvaliacao
    aleatorios: ContagemAvaliacao


class Avaliacao(Resposta):
    nome: str
    itens: list[ItemAvaliacao]
    completa: bool
    resultado: ResultadoAvaliacao | None  # só quando todos os itens foram avaliados (às cegas até lá)


class SegmentoManual(Resposta):
    inicio: int | float | None
    fim: int | float | None
    texto: str


class ManualAtual(Resposta):
    texto: str | None
    segmentos: list[SegmentoManual]
    criado_em: str | None


class AnexoVideo(Resposta):
    id: int
    nome: str


class ManualDoItem(Resposta):
    """O que o editor da transcrição manual carrega: a manual (se houver) e a automática em uso (ponto de partida)."""

    audio_id: int
    tipo: str
    anexo_id: int | None  # vídeo: o anexo cuja fala é transcrita
    anexos_video: list[AnexoVideo]  # os vídeos do item (vazio para áudio)
    duracao: int | float | None
    tem_manual: bool
    manual: ManualAtual | None
    base_versao: str | None
    base_texto: str | None
    base_segmentos: list[SegmentoManual]


class ManualSalva(Resposta):
    audio_id: int
    anexo_id: int | None
    texto: str
    segmentos: list[SegmentoManual]
    antes_versao: str | None


class ManualDescartada(Resposta):
    audio_id: int
    versao_em_uso: str | None


class TextoDividido(Resposta):
    segmentos: list[SegmentoManual]


class PreviaTranscricaoImportada(Resposta):
    id: int
    texto: str
    em: str | None
    situacao: str  # novo | igual | conflito | outra_midia | fora_do_caso | nao_e_audio
    acao_sugerida: str  # aplicar | pular
    sha_conferido: bool
    texto_no_caso: str | None = None  # só no conflito
    autor_no_caso: str | None = None
    em_no_caso: str | None = None
    automatica_no_caso: str | None = None  # só no novo


class PreviaImportarTranscricoes(Resposta):
    itens: list[PreviaTranscricaoImportada]
    contagem: dict[str, int]
    sem_sha: int  # novos/conflitos sem o SHA-256 da mídia no arquivo
    pacote: str


class TranscricaoImportada(Resposta):
    id: int
    aplicada: bool
    motivo: str | None  # por que não entrou
    antes_versao: str | None = None
    substituiu_manual: bool | None = None


class TranscricoesImportadas(Resposta):
    itens: list[TranscricaoImportada]
    aplicadas: int
