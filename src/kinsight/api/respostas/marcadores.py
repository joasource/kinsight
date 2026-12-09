"""Marcadores do caso (``kinsight.marcadores``) e filtros prontos da página Análise."""

from __future__ import annotations

from kinsight.api.respostas import Resposta


class Marcador(Resposta):
    nome: str
    cor: str  # #RRGGBB
    comentario: str | None
    tecla: str | None  # 0..9
    n: int  # itens das fontes ativas com o marcador


class ListaMarcadores(Resposta):
    marcadores: list[Marcador]
    paleta: list[str]  # cores sugeridas (a do IPED) e cinzas no fim


class MarcasDoCaso(Resposta):
    marcadores: list[Marcador]
    marcas: dict[str, list[str]]  # id do item (texto, por ser chave de JSON) → nomes dos marcadores; só itens marcados


class MarcadorSalvo(Marcador):
    tecla_de: str | None  # a tecla era deste outro marcador e passou para este


class MarcadorApagado(Resposta):
    ok: bool
    n: int  # itens que perderam o marcador


class MarcadoresAplicados(Resposta):
    ok: bool
    ids: list[int]  # itens que mudaram (o Desfazer refaz só estes)


class FiltroPronto(Resposta):
    id: str
    nome: str
    dica: str
    filtros: dict[str, str]  # parâmetros da URL, como no Explorador
    n: int  # itens do caso (fontes ativas) que o filtro mostra


class FiltrosProntos(Resposta):
    filtros: list[FiltroPronto]


class ContagemCombinado(Resposta):
    total: int  # itens com o filtro combinado e os demais filtros da barra
    sem_barra: int  # itens só com o filtro combinado
    blocos: list[int]  # cada bloco sozinho, na ordem em que aparece na expressão


class MarcadorDoArquivo(Resposta):
    nome: str
    cor: str


class ArquivoMarcas(Resposta):
    """O arquivo de marcações (v2), como o pacote do leitor também gera."""

    tipo: str
    versao: int
    caso: str
    pacote: str
    marcadores: list[MarcadorDoArquivo]
    itens: dict[str, list[str]]
    gerado_em: str


class PreviaMarcadorImportado(Resposta):
    nome: str  # como está no arquivo
    cor: str
    nome_no_caso: str  # como ficaria no caso (minúsculas, sem espaços sobrando)
    existe: bool  # o caso já tem um marcador com esse nome
    itens: int  # itens do arquivo que o caso tem
    ja_marcados: int  # destes, quantos já têm o marcador (só quando existe)
    acao_sugerida: str  # criar | juntar


class PreviaImportarMarcas(Resposta):
    marcadores: list[PreviaMarcadorImportado]
    itens_fora_do_caso: int  # marcas de itens que o caso não tem
    pacote: str


class MarcadorImportado(Resposta):
    nome: str
    marcador: str | None  # nome no caso (nulo se pulado)
    acao: str
    criado: bool
    ids: list[int]  # itens que mudaram de fato (o Desfazer tira só estes)


class MarcadoresImportados(Resposta):
    marcadores: list[MarcadorImportado]
    itens_fora_do_caso: int
