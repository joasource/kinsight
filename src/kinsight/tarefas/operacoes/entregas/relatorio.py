"""Relatório e rascunho da conclusão."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter

from pydantic import BaseModel, Field, field_validator, model_validator

from kinsight.api.respostas.operacoes import entregas as resp
from kinsight.casos import ConfigCaso, conferir_pasta_saida, ler_config, normalizar_pasta_saida, pasta_saida
from kinsight.db import audit
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.analise import base as analise_base

# ─── Relatório (Etapa 3d) ────────────────────────────────────────────────────


class ParamsRelatorio(BaseModel):
    conversas: list[int] = Field(
        default_factory=list,
        title="Conversas",
        description="Só os dossiês e fatos destas conversas. Vazio: todo o caso.",
        json_schema_extra={"formato": "conversas"},
    )
    so_revisado: bool = Field(
        default=True,
        title="Só o que foi revisado",
        description="Inclui só dossiês revisados, fatos confirmados e fios marcados para "
        "acompanhar. Sem isso, as sugestões entram marcadas como não revisadas.",
    )
    copiar_audios: bool = Field(
        default=True,
        title="Copiar os arquivos citados",
        description="Copia os arquivos dos itens citados (áudios; no UFDR também imagens, "
        "vídeos e documentos) para a pasta do relatório e reconfere o SHA-256.",
    )
    marcar_ajustes: bool = Field(
        default=True,
        title="Marcar ajustes do administrador",
        description="Áudios e conversas alterados no modo administrador saem marcados "
        "como “ajustado pelo administrador”.",
    )
    anexo_ajustes: bool = Field(
        default=True,
        title="Anexo de ajustes do administrador",
        description="Anexo III: lista das alterações do administrador que continuam "
        "valendo, com data, usuário e motivo.",
    )
    rede_visoes: list[int] = Field(
        default_factory=list,
        title="Rede de vínculos",
        description="Visões salvas da página Rede que entram no anexo “Rede de vínculos” (figura, comunidades e "
        "ligações mais fortes com a prova). Vazio: sem o anexo.",
    )
    marcadores: list[str] = Field(
        default_factory=list,
        title="Itens marcados",
        description="Marcadores da página Análise cujos itens entram no relatório: seção própria, um por marcador, "
        "e detalhe no Anexo I junto dos citados. Valem também com “só o que foi revisado”.",
    )
    so_marcadores: bool = Field(
        default=False,
        title="Só os marcadores (sem a síntese da IA)",
        description="Deixa de fora dossiês, fatos, linha do tempo, fios e temas: só os itens marcados.",
    )
    pasta_destino: str | None = Field(
        default=None,
        title="Pasta de destino",
        description="Pasta (no servidor) onde gravar só este relatório. Vazio: a pasta de saída do caso (ou exports/). "
        "Relatório gravado fora dela não entra na lista de relatórios gerados.",
        json_schema_extra={"formato": "diretorio"},
    )

    @field_validator("pasta_destino")
    @classmethod
    def _pasta_destino(cls, v: str | None) -> str | None:
        return normalizar_pasta_saida(v)

    @model_validator(mode="after")
    def _so_com_marcador(self) -> ParamsRelatorio:
        if self.so_marcadores and not self.marcadores:
            raise ValueError("Escolha ao menos um marcador para o relatório só com os itens marcados.")
        return self


@registrar
class GerarRelatorio(Operacao):
    nome = "relatorio"
    titulo = "Relatório do caso"
    descricao = (
        "Gera o relatório em DOCX (editável) e XLSX a partir da síntese, com os itens citados (e, no UFDR, "
        "a referência de origem de cada um), a metodologia, a cadeia de custódia e o SHA-256 de cada "
        "arquivo (SHA256SUMS e manifesto.json)."
    )
    Params = ParamsRelatorio
    Previa = resp.PreviaRelatorio
    Resultado = resp.ResultadoRelatorio
    tem_previa = True
    exclusiva = False  # só lê o caso (e grava a auditoria)

    def rotulo(self, p: ParamsRelatorio) -> str:
        alvo = f"{len(p.conversas)} conversa(s)" if p.conversas else "todo o caso"
        marc = f" · {len(p.marcadores)} marcador(es)" if p.marcadores else ""
        return (
            f"Relatório · {alvo}"
            + (" · só marcadores" if p.so_marcadores else (" · só revisado" if p.so_revisado else ""))
            + marc
        )

    def validar(self, p: ParamsRelatorio, conn: sqlite3.Connection) -> None:
        from kinsight import marcadores as mk

        conferir_pasta_saida(p.pasta_destino)
        existentes = {m["nome"] for m in mk.listar(conn)}
        if faltam := [n for n in p.marcadores if n not in existentes]:
            raise ValueError(f"Marcador não encontrado: {', '.join(faltam)}")

    def prever(self, p: ParamsRelatorio, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.export.relatorio.coleta import coletar

        d = coletar(
            conn,
            config,
            config.nome,
            conversas=p.conversas,
            so_revisado=p.so_revisado,
            marcadores=p.marcadores,
            so_marcadores=p.so_marcadores,
            previa=True,
        )
        if d.mensagens:
            arquivos = [x for a in d.audios.values() for x in a["anexos"] if x["tipo"] != "link"]
            sem_arquivo = sum(1 for x in arquivos if not (x["arquivo_local"] or x["zip_caminho"]))
        else:
            arquivos, sem_arquivo = (
                [],
                sum(1 for a in d.audios.values() if not (a["arquivo_local"] or a["zip_caminho"])),
            )
        return {
            "dossies": len(d.dossies),
            "fatos": len(d.fatos),
            "eventos": len(d.linha_do_tempo),
            "fios": len(d.fios),
            "temas": len(d.temas),
            "pessoas": len(d.pessoas),
            "audios_citados": len(d.audios),
            "mensagens": d.mensagens,
            "por_tipo": dict(Counter(a["tipo"] for a in d.audios.values()).most_common()) if d.mensagens else {},
            "apagados": sum(1 for a in d.audios.values() if a["apagado"]),
            "arquivos": len(arquivos) if d.mensagens else len(d.audios),
            "sem_arquivo": sem_arquivo,
            "capa": {"orgao": config.orgao, "procedimento": config.procedimento, "responsavel": config.responsavel},
            "marcadores": [{"nome": m["nome"], "cor": m["cor"], "itens": len(m["itens"])} for m in d.marcadores],
            "itens_marcados": len({i for m in d.marcadores for i in m["itens"]}),
        }

    def executar(self, ctx: Contexto, p: ParamsRelatorio) -> dict:
        from kinsight.export.relatorio import gerar

        r = gerar(
            ctx.conn,
            ctx.config,
            ctx.config.nome,
            pasta_saida(ctx.caso, ctx.config, p.pasta_destino),
            usuario=ctx.usuario,
            conversas=p.conversas,
            so_revisado=p.so_revisado,
            copiar=p.copiar_audios,
            marcar_ajustes=p.marcar_ajustes,
            anexo_ajustes=p.anexo_ajustes,
            rede_visoes=p.rede_visoes,
            marcadores=p.marcadores,
            so_marcadores=p.so_marcadores,
            logo=ctx.cfg.dir_dados / "logo-relatorio.png",
            etapa=lambda nome, total=None: ctx.etapa(nome, total),
            progresso=lambda f, t: ctx.progresso(f, t),
        )
        o_que = "itens" if r["mensagens"] else "áudios"
        marc = f" · {r['itens_marcados']} {o_que} marcados" if p.marcadores else ""
        ctx.log(
            f"{r['dossies']} dossiês · {r['fatos']} fatos · {r['audios_citados']} {o_que} no Anexo I{marc}"
            f" → {r['pasta']}"
        )
        if r["copias_divergentes"]:
            ctx.log(
                f"{r['copias_divergentes']} {o_que[:-1]}(s) com cópia de arquivo de hash DIFERENTE do registrado "
                "na extração (veja o manifesto).",
                "aviso",
            )
        if r["audios_nao_localizados"]:
            ctx.log(
                f"{r['audios_nao_localizados']} {o_que[:-1]}(s) citado(s) com arquivo não localizado: não copiado(s).",
                "aviso",
            )
        ctx.log(f"SHA-256 do manifesto: {r['manifesto_sha256']}")
        return r


class ParamsConclusao(BaseModel):
    conversas: list[int] = Field(default_factory=list, title="Conversas", json_schema_extra={"formato": "conversas"})
    marcadores: list[str] = Field(
        default_factory=list, title="Itens marcados", description="Os mesmos marcadores escolhidos para o relatório."
    )
    so_marcadores: bool = Field(default=False, title="Só os marcadores (sem a síntese da IA)")
    perfil: str | None = Field(
        default=None,
        title="Perfil de LLM",
        description="Vazio: o perfil padrão do caso.",
        json_schema_extra={"formato": "perfil_llm"},
    )


@registrar
class RascunharConclusao(Operacao):
    nome = "rascunhar_conclusao"
    titulo = "Rascunho da conclusão do relatório"
    descricao = (
        "A IA redige um rascunho da conclusão a partir do que vai para o relatório e já foi revisado (linhas e contas, "
        "marcadores, dossiês revisados e fatos confirmados). Nada vai para o Word antes de o analista salvar o texto."
    )
    Params = ParamsConclusao
    Resultado = resp.ResultadoConclusao
    exclusiva = False

    def _material(self, p: ParamsConclusao, conn: sqlite3.Connection, config: ConfigCaso, perfil=None):
        from kinsight.export.relatorio.conclusao import material

        return material(
            conn,
            config,
            conversas=p.conversas,
            marcadores=p.marcadores,
            so_marcadores=p.so_marcadores and bool(p.marcadores),
            perfil=perfil,
        )

    def validar(self, p: ParamsConclusao, conn: sqlite3.Connection) -> None:
        config = ler_config(conn)
        if not self._material(p, conn, config).achados:
            raise ValueError(
                "Não há achado revisado para a conclusão: escolha um marcador, revise um dossiê ou confirme fatos."
            )
        analise_base.provedor_da_analise(analise_base.ParamsAnalise(perfil=p.perfil), config).fechar()

    def executar(self, ctx: Contexto, p: ParamsConclusao) -> dict:
        from kinsight.entidades.resolucao import ConsultaIA
        from kinsight.export.relatorio.conclusao import redigir

        ctx.etapa("Reunindo o que vai para o relatório")
        prov = analise_base.provedor_da_analise(analise_base.ParamsAnalise(perfil=p.perfil), ctx.config)
        try:
            analise_base._log_janela(ctx, prov)
            mat = self._material(p, ctx.conn, ctx.config, prov.perfil)
            if mat.omitidos:
                ctx.log(f"{mat.omitidos} linha(s) não couberam na janela do modelo e ficaram de fora.", "aviso")
            ctx.etapa("Redigindo o rascunho")
            texto, invalidas = redigir(ConsultaIA(ctx.conn, prov, "sintese_ia", reusar=False), mat)
            if not texto:
                raise ValueError("O modelo não devolveu texto. Tente de novo ou troque o perfil.")
            audit(
                ctx.conn,
                ctx.usuario,
                "relatorio_conclusao_ia",
                prov.perfil.modelo,
                json.dumps({"parametros": p.model_dump(), "remoto": prov.remoto}, ensure_ascii=False),
            )
            ctx.conn.commit()
            return {
                "texto": texto,
                "perfil": prov.nome,
                "modelo": prov.perfil.modelo,
                "achados": mat.achados,
                "omitidos": mat.omitidos,
                "refs_invalidas": invalidas,
            }
        finally:
            prov.fechar()


# ─── Pacote do leitor de conversas ───────────────────────────────────────────
