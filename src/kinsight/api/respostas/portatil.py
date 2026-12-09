"""Caso portátil: os pacotes já gerados."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class ConteudoPacotePortatil(Resposta):
    conversas: int
    conversas_sem_mensagem_no_recorte: int
    itens: int
    emails: int | None = None  # pacotes anteriores ao módulo E-mails não trazem
    emails_html: int | None = None
    emails_anexos: int | None = None
    emails_eml: int | None = None
    itens_analisados: int
    copias_de_outra_fonte: int | None = None  # pacotes antigos não trazem
    mensagens_fora_do_recorte: int
    fatos: int
    fatos_fora_do_recorte: int
    dossies: int
    blocos_de_dados: int
    palavras_indexadas: int
    videos_fora_por_tamanho: int
    arquivos_copiados: int
    videos_com_copia_navegador: int
    fotos_heic_com_copia_jpeg: int
    fotos_perfil: int
    # pacotes anteriores ao modo de mídia não trazem estes (eram só originais)
    midia: str | None = None
    tipos_midia: list[str] | None = None
    miniaturas: int | None = None
    anexos_so_miniatura: int | None = None
    anexos_fora_por_tipo: int | None = None


class PacotePortatil(Resposta):
    nome: str
    gerado_em: str | None
    gerado_por: str | None
    modulos: list[str]
    conteudo: ConteudoPacotePortatil | None
    manifesto_sha256: str
    bytes: int


class PacotesPortatil(Resposta):
    itens: list[PacotePortatil]
