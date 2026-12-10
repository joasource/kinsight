"""Relatório em DOCX (editável), em três arquivos: o relatório que se lê (``principal``), o anexo de provas (cada
item citado com conteúdo, remetente, referência de origem, arquivos e contexto; apagados destacados) e o anexo
técnico (metodologia, pessoas, dossiês, fatos, linha do tempo, fios, temas, cadeia de custódia, ajustes do
administrador, visão geral, rostos e rede). Casos do IPED falam de "áudios"; os com mensagens, de "itens"."""

from __future__ import annotations

from pathlib import Path

from kinsight import DESENVOLVEDOR, EMAIL_DESENVOLVEDOR
from kinsight.export.relatorio.documento.analise import _Analise
from kinsight.export.relatorio.documento.anexos import _Anexos
from kinsight.export.relatorio.documento.base import _linha_hash, _membro
from kinsight.export.relatorio.documento.inicio import _Inicio
from kinsight.export.relatorio.documento.marcados import _Marcados
from kinsight.export.relatorio.documento.painel import _Painel
from kinsight.export.relatorio.documento.principal import RelatorioPrincipal
from kinsight.versao import VERSAO_COMPLETA

__all__ = ["Relatorio", "RelatorioPrincipal", "_linha_hash", "_membro"]


class Relatorio(_Inicio, _Analise, _Marcados, _Anexos, _Painel):
    """Os dois anexos do relatório: o de provas (Anexo I, item a item) e o técnico (todo o resto)."""

    def provas(self, destino: Path, *, gerado_por: str | None, copias: dict) -> Path:
        self._abrir("Anexo de provas")
        if self.m:
            self.anexo_itens(copias)
        else:
            self.anexo_audios(copias)
        return self._salvar(destino, gerado_por)

    def tecnico(
        self,
        destino: Path,
        *,
        gerado_por: str | None,
        parametros: dict,
        copias_rostos: dict | None = None,
    ) -> Path:
        self._abrir("Anexo técnico")
        self.capa(gerado_por)
        self.metodologia()
        self.pessoas()
        if not self.d.so_marcadores:
            self.dossies()
            self.fatos()
            self.linha_do_tempo()
            self.fios()
            self.temas()
        self.anexo_custodia(gerado_por, parametros)
        if self.d.anexo_ajustes:
            self.anexo_ajustes()
        numeros = iter(("III", "IV", "V", "VI", "VII"))
        if self.d.anexo_ajustes:
            next(numeros)
        if self.d.cadastral:
            self.anexo_cadastral(next(numeros))
        if self.d.visao:
            self.anexo_visao(next(numeros))
        if self.d.rostos:
            self.anexo_rostos(next(numeros), copias_rostos or {})
        if self.d.rede:
            self.anexo_rede(next(numeros))
        return self._salvar(destino, gerado_por)

    def _abrir(self, parte: str) -> None:
        self.parte = parte
        self._cabecalho_rodape()

    def _salvar(self, destino: Path, gerado_por: str | None) -> Path:
        cp = self.doc.core_properties
        cp.title = f"{self.parte} — {self.d.caso}"
        cp.author = gerado_por or "kinsight"
        cp.version = VERSAO_COMPLETA
        cp.comments = (
            f"Gerado pelo kinsight {VERSAO_COMPLETA}, desenvolvido por {DESENVOLVEDOR} ({EMAIL_DESENVOLVEDOR})"
        )
        self.doc.save(destino)
        return destino
