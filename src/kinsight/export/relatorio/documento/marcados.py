"""Itens marcados pelo analista (marcadores da página Análise): metodologia e seção com uma tabela por marcador.

O detalhe de cada item (conteúdo integral, referência de origem, arquivos e hash) fica no Anexo I, junto dos citados.
"""

from __future__ import annotations

from docx.enum.text import WD_ALIGN_PARAGRAPH

from kinsight.export.relatorio.documento.base import _Base

MAX_TRECHO = 220  # caracteres do conteúdo na tabela da seção; o integral está no Anexo I


def _trecho(a: dict, mensagens: bool) -> str:
    if mensagens:
        t = next((b["texto"] for b in a["conteudo"] if not b.get("ia")), "") or f"({a['tipo_rotulo']} sem texto)"
    else:
        t = a["transcricao"] or "(sem transcrição)"
    t = " ".join(t.split())
    return t[:MAX_TRECHO] + ("…" if len(t) > MAX_TRECHO else "")


class _Marcados(_Base):
    def _metodo_marcadores(self) -> None:
        d = self.d
        n = len({i for m in d.marcadores for i in m["itens"]})
        par = self.p(
            f"O analista marcou itens do material com marcadores (página Análise do kinsight). Este relatório traz "
            f"os {n} {self.as_} com os marcadores escolhidos ("
            + ", ".join(f"“{m['nome']}”" for m in d.marcadores)
            + ")"
            + (f", dentro das {len(d.conversas_filtro)} conversa(s) do escopo" if d.conversas_filtro else "")
            + ". A seleção é do analista, não da IA: os itens entram mesmo que não tenham sido citados pela "
            "síntese"
            + (" e mesmo no relatório só com o que foi revisado" if d.so_revisado else "")
            + ". No relatório, cada marcador é um tópico dos Achados; o conteúdo integral e a referência de origem "
            "de cada um estão no Anexo I"
            + (", junto dos itens citados pela síntese (sem repetição)." if not d.so_marcadores else ".")
            + (
                " Este relatório não traz a síntese da IA (dossiês, fatos, linha do tempo, fios e temas)."
                if d.so_marcadores
                else ""
            ),
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
