"""E-mails do caso: a tabela derivada ``emails`` (índice do leitor de e-mails), os fios e as consultas.

O e-mail continua sendo um item de ``audios`` (marcadores, busca, relatório valem como para qualquer item); aqui fica
só o que a página E-mails precisa para listar sem ler o JSON de cada item. Desenho: ``docs/emails.md``."""

from kinsight.emails.fios import montar_fios, normalizar_assunto
from kinsight.emails.indice import NOMES_PASTAS, indexar, pasta_do_item, preencher

__all__ = ["NOMES_PASTAS", "indexar", "montar_fios", "normalizar_assunto", "pasta_do_item", "preencher"]
