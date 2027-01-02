"""Texto das mídias (OCR, PDF, fala dos vídeos, IA de visão) e o processamento de itens escolhidos."""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.operacoes.analise import ResultadoAnalise
from kinsight.api.respostas.operacoes.transcricao import ResultadoTranscricao


class MidiaPendente(Resposta):
    anexos: int
    com_arquivo: int
    pendentes: int
    provaveis_miniaturas: int  # pendentes com menos de 12 KB (a prévia do WhatsApp)
    conteudos_distintos: int
    descricao_pendentes: int | None = None  # só com a IA de visão (imagens e vídeos)


class PreviaMidia(Resposta):
    por_tipo: dict[Literal["imagem", "documento", "video"], MidiaPendente]
    segundos: int
    visao: bool


class EtapaExtracaoMidia(Resposta):
    processados: int
    com_texto: int
    vazias: int
    miniaturas: int
    herdados: int
    sem_arquivo: int
    nao_suportados: int
    ilegiveis: int = 0  # arquivo corrompido ou truncado: nenhum motor lê
    protegidas: int = 0  # PDF ou Office com senha (midia.protecao); sem senha conhecida, ninguém lê
    falhas: int
    segundos_video: float
    segundos_proc: float
    erros: int


class ResultadoMidia(Resposta):
    """Uma entrada por etapa que rodou (nomes como aparecem no log da tarefa)."""

    model_config = ConfigDict(serialize_by_alias=True, validate_by_name=True)
    imagens_e_documentos: EtapaExtracaoMidia | None = Field(default=None, alias="imagens e documentos")
    videos: EtapaExtracaoMidia | None = Field(default=None, alias="vídeos")
    descricoes: EtapaExtracaoMidia | None = Field(default=None, alias="descrições")
    videos_ia: EtapaExtracaoMidia | None = Field(default=None, alias="vídeos (ia)")


class ResultadoItens(Resposta):
    itens: int
    transcricao: ResultadoTranscricao | None = None  # só se havia áudio e o passo "texto"
    adotados: int | None = None  # áudios que passaram a usar a transcrição nova
    anteriores_apagadas: int | None = None  # refazer: transcrições/extrações anteriores substituídas pela nova
    midia: ResultadoMidia | None = None  # só se havia mídia e o passo "texto" ou "descrição"
    classificacao: ResultadoAnalise | None = None  # só com o passo "classificar" e texto para classificar


class ResultadoVideos(Resposta):
    """Preparar vídeos para o navegador (contagens por conteúdo)."""

    examinados: int
    ja_tocavam: int  # o navegador toca o original: nada a fazer
    preparados: int  # cópias H.264 feitas agora
    falhas: int
    segundos: float


class PreviaMiniaturas(Resposta):
    miniaturas: int  # a fazer, por conteúdo
    ja_existem: int
    com_senha: int  # PDFs protegidos já conhecidos: fora do que há a fazer
    segundos: int  # estimativa
    bytes: int  # estimativa do espaço na pasta do caso


class ResultadoMiniaturas(Resposta):
    feitas: int
    ja_existiam: int
    com_senha: int  # PDFs protegidos por senha (de antes e desta rodada): não são tentados de novo
    falhas: int  # não ficam gravadas: rodar de novo tenta outra vez
    segundos: float


class PreviaSenhas(Resposta):
    """Quantos arquivos protegidos a operação ``aplicar_senha`` tentaria: um item, ou todos os do caso ainda sem
    senha conhecida (estado ``protegido`` ou ``sem_sucesso`` em ``midia.protecao``)."""

    protegidos: int


class ResultadoSenhas(Resposta):
    """Por conteúdo distinto (o mesmo arquivo em vários itens conta uma vez): quantos foram testados, quantos
    uma das senhas abriu agora (texto, se for PDF, já sai lido na mesma rodada) e quantos continuam sem senha."""

    testados: int
    abertos: int
    sem_sucesso: int


class PreviaDicionario(Resposta):
    """Quantos arquivos protegidos a operação ``achar_senha`` tentaria, e se há lista(s) de palavras configurada(s)
    (config.yaml: ``dicionarios``)."""

    protegidos: int
    listas_disponiveis: list[str]  # nomes de arquivo de fato encontrados na pasta configurada
    pasta_configurada: bool


class PreviaSenhaFatura(Resposta):
    """``senha_fatura``: arquivos ainda sem senha, quantos vieram em e-mail que explica a regra e quantos CPFs/CNPJs
    o caso oferece (só as contagens: os números são senhas em potencial)."""

    protegidos: int
    com_regra: int
    documentos: int


class ResultadoDicionario(Resposta):
    """Por conteúdo distinto: quantos foram tentados, quantos o dicionário abriu agora, quantos tiveram a lista
    inteira tentada sem sucesso e quantos esgotaram o prazo por arquivo antes de terminar a lista."""

    testados: int
    abertos: int
    sem_sucesso: int
    expirados: int
    tentativas: int  # total de senhas testadas, somando todos os arquivos
