"""Retorno telemático do Google (LERS): zips dentro de zips, as duas camadas comprimidas, lidos no lugar.

Etapa 1: nomes, PDF de hashes, índice de acesso e inventário. Os itens vêm nas etapas seguintes."""

from kinsight.ingest.google.hashes_pdf import (
    Carta,
    HashesPdf,
    achar_pdf,
    interpretar,
    interpretar_carta,
    ler_carta,
    ler_pdf,
)
from kinsight.ingest.google.inventario import Consulta, ContaGoogle, Entrega, Externo, Interno, Inventario, varrer
from kinsight.ingest.google.nomes import NomeExterno, NomeInterno, analisar_externo, analisar_interno

__all__ = [
    "Carta",
    "Consulta",
    "ContaGoogle",
    "Entrega",
    "Externo",
    "HashesPdf",
    "Interno",
    "Inventario",
    "NomeExterno",
    "NomeInterno",
    "achar_pdf",
    "analisar_externo",
    "analisar_interno",
    "interpretar",
    "interpretar_carta",
    "ler_carta",
    "ler_pdf",
    "varrer",
]
