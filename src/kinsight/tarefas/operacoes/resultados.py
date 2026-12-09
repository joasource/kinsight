"""Pacote de resultados: leva só o que a análise produziu (transcrições, texto das mídias, classificações da IA,
fatos, temas, dossiês e fios da síntese, vozes, rostos e, se pedidos, as decisões do analista e os embeddings) de
um computador para outro e mescla no caso sem apagar nada (ver ``kinsight.resultados``)."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, field_validator, model_validator

from kinsight import resultados
from kinsight.api.respostas.operacoes import entregas as resp
from kinsight.casos import ConfigCaso, pasta_saida
from kinsight.db import audit, caminho_do_banco, copia_seguranca
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.comum import Diretorio, _caminho, ler_identificadores


class _Dominios(BaseModel):
    transcricoes: bool = Field(
        default=True,
        title="Transcrições",
        description="Versões de transcrição (ex.: whisper:large-v3). Chegam sem adotar: adotar é uma decisão sua, "
        "na Central de processamento.",
    )
    extracoes: bool = Field(
        default=True,
        title="Texto das mídias",
        description="OCR, fala dos vídeos e descrição por IA. Resultados do tipo 'sem arquivo' ou 'erro' não vão.",
    )
    classificacoes: bool = Field(
        default=True,
        title="Classificações da IA",
        description="Triagem: relevância, categorias, resumo, trechos e menções, com modelo e prompt de origem. "
        "Só entram em itens que este caso ainda não classificou; a sua revisão (confirmar/descartar) não viaja.",
    )
    fatos: bool = Field(
        default=True,
        title="Fatos da síntese",
        description="Transações, bens, eventos e vínculos extraídos das conversas, presos ao item da citação. Chegam "
        "como sugeridos, sem a sua decisão; a citação é conferida de novo com o texto daqui.",
    )
    temas: bool = Field(
        default=True,
        title="Temas da síntese",
        description="Os grupos de assuntos com os itens de cada um. Só entram num caso que ainda não tem temas, "
        "para não misturar dois agrupamentos.",
    )
    dossies: bool = Field(
        default=True,
        title="Dossiês das conversas",
        description="O dossiê de cada conversa, com os itens que sustentam cada entrada. Só entra em conversa que "
        "ainda não tem dossiê, e chega sem a sua revisão.",
    )
    fios: bool = Field(
        default=True,
        title="Fios abertos",
        description="Assuntos pendentes de cada conversa. Chegam como pendentes, sem a sua decisão.",
    )
    decisoes: bool = Field(
        default=False,
        title="Decisões do analista",
        description="Ajustes que você fez na análise da IA, confirmar/ajustar/descartar, revisão de relevância e a "
        "decisão sobre fatos e fios. Só entram onde este caso ainda não decidiu; nada do que já está aqui é "
        "sobrescrito.",
    )
    vozes: bool = Field(
        default=True,
        title="Vozes",
        description="Vetor de voz de cada áudio, sem os grupos: agrupar vozes no outro computador é rápido.",
    )
    rostos: bool = Field(
        default=True,
        title="Rostos",
        description="Detecções, vetores e recortes, sem os grupos nem as suas marcas.",
    )
    embeddings: bool = Field(
        default=False, title="Embeddings da busca semântica", description="Pesados: milhares de vetores."
    )

    def escolhidos(self) -> list[str]:
        return [d for d in resultados.DOMINIOS if getattr(self, d)]

    @model_validator(mode="after")
    def _algum(self):
        if not self.escolhidos():
            raise ValueError("Escolha ao menos um tipo de resultado.")
        return self


class ParamsExportarResultados(_Dominios):
    destino: Diretorio | None = Field(
        default=None, title="Pasta de destino", description="Padrão: exports/resultados/ do caso."
    )

    @field_validator("destino")
    @classmethod
    def _dest(cls, v: str | None) -> str | None:
        return _caminho(v, diretorio=True)


@registrar
class ExportarResultados(Operacao):
    nome = "exportar_resultados"
    titulo = "Exportar resultados da análise (.zip)"
    descricao = (
        "Um .zip pequeno com só o que a análise produziu (transcrições, texto das mídias, classificações da IA, fatos, "
        "temas, dossiês e fios da síntese, vozes, rostos e, se pedido, as suas decisões e os embeddings), sem "
        "mensagens nem mídias, para mesclar no mesmo caso em outro computador. "
        "Ex.: transcrever no computador com GPU e levar o resultado para o outro."
    )
    Params = ParamsExportarResultados
    Resultado = resp.ResultadoExportarResultados
    exclusiva = False  # só lê o caso

    def executar(self, ctx: Contexto, p: ParamsExportarResultados) -> dict:
        destino = Path(p.destino) if p.destino else pasta_saida(ctx.caso, ctx.config) / resultados.PASTA
        r = resultados.exportar(
            ctx.conn,
            destino,
            p.escolhidos(),
            caso=ctx.caso.nome,
            usuario=ctx.usuario,
            etapa=lambda nome, total=None: ctx.etapa(nome, total),
        )
        for d, n in r["linhas"].items():
            ctx.log(f"{resultados.DOMINIOS[d].titulo}: {n} registros")
            if r["fora_do_pacote"][d]:
                ctx.log(resultados.aviso_fora_do_pacote(d, r["fora_do_pacote"][d]), "aviso")
        mb = r["tamanho"] / 1e6
        ctx.log(f"{r['arquivo']} · {mb:.1f} MB · SHA-256 {r['sha256']}")
        audit(
            ctx.conn,
            ctx.usuario or "cli",
            "resultados_exportar",
            r["nome"],
            f"{sum(r['linhas'].values())} registros · sha256 {r['sha256']}",
        )
        return r


class ParamsImportarResultados(_Dominios):
    arquivo: Annotated[str, Field(json_schema_extra={"formato": "arquivo", "extensoes": [".zip"]})] = Field(
        title="Pacote de resultados (.zip)"
    )
    motivo: str = Field(default="Resultados trazidos de outro computador", title="Motivo", max_length=500)

    @field_validator("arquivo")
    @classmethod
    def _arq(cls, v: str) -> str:
        return _caminho(v, diretorio=False) or v


@registrar
class ImportarResultados(Operacao):
    nome = "importar_resultados"
    titulo = "Importar resultados da análise (.zip)"
    descricao = (
        "Mescla no caso o pacote gerado em outro computador: só acrescenta o que falta; o que já existe com texto "
        "diferente fica como está aqui. Transcrições chegam sem adotar. Os itens são casados pelo SHA-256 da fonte e "
        "pelo id do item, e o que não casa é pulado e contado. A prévia mostra os números exatos antes de gravar; "
        "antes de gravar, uma cópia de segurança do banco vai para backups/."
    )
    Params = ParamsImportarResultados
    Previa = resp.PreviaImportarResultados
    Resultado = resp.ResultadoImportarResultados
    papel = "admin"
    tem_previa = True

    def validar(self, p: ParamsImportarResultados, conn: sqlite3.Connection) -> None:
        resultados.ler_manifesto(p.arquivo, conferir=False)

    def prever(self, p: ParamsImportarResultados, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        resultados.ler_manifesto(p.arquivo)  # confere o SHA-256 de cada arquivo
        return resultados.mesclar(conn, p.arquivo, p.escolhidos(), gravar=False)

    def executar(self, ctx: Contexto, p: ParamsImportarResultados) -> dict:
        ctx.log(f"Motivo: {p.motivo}")
        ctx.etapa("Conferindo o SHA-256 do pacote")
        m = resultados.ler_manifesto(p.arquivo)
        ctx.log(
            f"Pacote de {m.get('caso')} gerado em {m.get('gerado_em')} por {m.get('gerado_por') or '?'} "
            f"({m.get('computador')}, kinsight {m.get('kinsight')})"
        )
        ctx.etapa("Gravando cópia de segurança do banco")
        bak = copia_seguranca(
            ctx.conn,
            caminho_do_banco(ctx.conn).parent / "backups" / f"caso.antes-resultados-{datetime.now():%Y%m%d-%H%M%S}.bak",
        )
        ctx.log(f"Cópia de segurança: {bak}")
        r = resultados.mesclar(
            ctx.conn,
            p.arquivo,
            p.escolhidos(),
            gravar=True,
            etapa=lambda nome, total=None: ctx.etapa(nome, total),
            progresso=lambda f, t: ctx.progresso(f, t),
        )
        ctx.conn.commit()
        for f in r["fontes"]:
            if not f["no_caso"]:
                nome = f["rotulo"] or f["arquivo"] or f["sha256"][:12]
                ctx.log(f"A fonte {nome} não está neste caso: seus registros foram pulados.", "aviso")
        for d, st in r["por_dominio"].items():
            ctx.log(
                f"{resultados.DOMINIOS[d].titulo}: {st['novos']} novos · {st['iguais']} já existiam · "
                f"{st['conflitos']} em conflito (ficou o do caso) · {st['sem_correspondencia']} sem item correspondente"
                + (f" · {st['arquivo_diferente']} de arquivo diferente" if st["arquivo_diferente"] else ""),
                "aviso" if st["conflitos"] or st["sem_correspondencia"] else "info",
            )
        audit(
            ctx.conn,
            ctx.usuario or "cli",
            "resultados_importar",
            m.get("caso"),
            f"motivo: {p.motivo} · "
            + " · ".join(f"{d}: {s['novos']} novos, {s['conflitos']} conflitos" for d, s in r["por_dominio"].items()),
        )
        if r["por_dominio"].get("extracoes", {}).get("novos"):
            ler_identificadores(ctx)
        pendencias = resultados.pendencias(r["por_dominio"])
        for t in pendencias:
            ctx.log(t, "aviso")
        return r | {"backup": str(bak), "pendencias": pendencias}
