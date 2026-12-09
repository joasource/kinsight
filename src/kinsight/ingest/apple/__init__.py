"""Retorno telemático da Apple (iCloud): zips guardados sem compressão, lidos no lugar, nunca extraídos.

Etapa 2: inventário (nomes, diretório central, SHA-256 de cada zip) e conta. Os itens vêm nas etapas seguintes."""

from kinsight.ingest.apple.conta import ContaApple, ler_conta
from kinsight.ingest.apple.gravador import registrar, sha256_manifesto
from kinsight.ingest.apple.inventario import AlvoInventario, Inventario, ZipInventariado, varrer
from kinsight.ingest.apple.nomes import CATEGORIAS, NomeApple, analisar_nome
from kinsight.ingest.apple.zips import Membro, ResumoZip, ZipIlegivel, ler_zip, resumir_zip

__all__ = [
    "CATEGORIAS",
    "AlvoInventario",
    "ContaApple",
    "Inventario",
    "Membro",
    "NomeApple",
    "ResumoZip",
    "ZipIlegivel",
    "ZipInventariado",
    "analisar_nome",
    "ler_conta",
    "ler_zip",
    "registrar",
    "resumir_zip",
    "sha256_manifesto",
    "varrer",
]
