"""Pacote do caso (empacotar e importar) e mover o caso."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from kinsight.api.respostas.operacoes import entregas as resp
from kinsight.api.respostas.pacote_caso import PreviaPacoteCaso
from kinsight.casos import ConfigCaso, conferir_pasta_saida, ler_config, normalizar_pasta_saida, pasta_saida
from kinsight.db import audit, connect
from kinsight.ingest import sha256_arquivo
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.comum import Diretorio, _caminho

# ─── Relatório (Etapa 3d) ────────────────────────────────────────────────────


class ParamsPacoteCaso(BaseModel):
    motivo: str = Field(min_length=5, max_length=500, title="Motivo")
    externos: bool = Field(
        default=True,
        title="Áudios de fora da pasta do caso",
        description="Inclui os áudios do IPED localizados em outras pastas (sem eles, o caso "
        "importado mostra esses áudios como não localizados).",
    )
    exports: bool = Field(default=True, title="Exportações, relatórios e pacotes do leitor")
    backups: bool = Field(default=False, title="Backups do caso", description="Podem ocupar bastante espaço.")
    indices: bool = Field(
        default=True,
        title="Índices de acesso aos zips do Google",
        description="Sem eles, o destino refaz os índices lendo os zips, na importação ou na primeira abertura "
        "(demora).",
    )
    destino: Diretorio | None = Field(
        default=None, title="Pasta de destino", description="Padrão: exports/pacotes-caso/ do caso."
    )

    @field_validator("destino")
    @classmethod
    def _dest(cls, v: str | None) -> str | None:
        return normalizar_pasta_saida(v)


@registrar
class EmpacotarCaso(Operacao):
    nome = "empacotar_caso"
    titulo = "Pacote do caso (.zip)"
    descricao = (
        "O caso inteiro num .zip para levar a outra instalação: banco, registro do administrador, mídias, "
        "áudios de fora da pasta do caso, SHA256SUMS e pacote.json. O pacote é conferido no fim."
    )
    Params = ParamsPacoteCaso
    Previa = PreviaPacoteCaso
    Resultado = resp.ResultadoPacoteCaso
    papel = "admin"
    interna = True
    tem_previa = True

    def validar(self, p: ParamsPacoteCaso, conn: sqlite3.Connection) -> None:
        conferir_pasta_saida(p.destino)

    def prever(self, p: ParamsPacoteCaso, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.db import caminho_do_banco
        from kinsight.export.pacote_caso import previa

        return previa(
            conn,
            caminho_do_banco(conn).parent,
            externos=p.externos,
            exports=p.exports,
            backups=p.backups,
            indices=p.indices,
        )

    def executar(self, ctx: Contexto, p: ParamsPacoteCaso) -> dict:
        from kinsight.export.pacote_caso import PASTA, empacotar

        destino = Path(p.destino) if p.destino else pasta_saida(ctx.caso, ctx.config) / PASTA
        ctx.log(f"Motivo: {p.motivo}")
        r = empacotar(
            ctx.conn,
            ctx.caso,
            destino,
            externos=p.externos,
            exports=p.exports,
            backups=p.backups,
            indices=p.indices,
            usuario=ctx.usuario,
            motivo=p.motivo,
            etapa=lambda nome, total=None: ctx.etapa(nome, total),
            progresso=lambda f, t: ctx.progresso(f, t),
        )
        mb = r["tamanho"] / 1e6
        ctx.log(
            f"{r['arquivos']} arquivos ({r['externos']} de fora da pasta do caso) · "
            + (f"{mb:.1f} MB" if mb >= 0.1 else f"{r['tamanho'] / 1e3:.1f} KB")
            + f" → {r['arquivo']}"
        )
        if r["indices"]:
            ctx.log(f"{r['indices']} índice(s) de acesso aos zips do Google no pacote")
        if r["ausentes"]:
            ctx.log(
                f"{r['ausentes']} arquivo(s) registrado(s) no banco não estão no disco: ficaram de fora "
                "(lista no pacote.json).",
                "aviso",
            )
        ctx.log(f"SHA-256 do pacote: {r['sha256']}")
        audit(
            ctx.conn,
            ctx.usuario or "cli",
            "caso_empacotar",
            r["nome"],
            f"motivo: {p.motivo} · sha256 {r['sha256']} · {r['arquivos']} arquivos",
        )
        return r


class ParamsImportarPacote(BaseModel):
    arquivo: Annotated[str, Field(json_schema_extra={"formato": "arquivo", "extensoes": [".zip"]})] = Field(
        title="Pacote do caso (.zip)"
    )
    motivo: str = Field(min_length=5, max_length=500, title="Motivo")
    pasta_zips: Diretorio | None = Field(
        default=None,
        title="Pasta dos zips da Apple ou do Google",
        description="Só para caso com retorno da Apple ou do Google: os zips não vão no pacote. Informe a pasta (ou a "
        "que contém as subpastas) onde estão neste computador; são achados por nome e tamanho.",
    )

    @field_validator("arquivo")
    @classmethod
    def _arq(cls, v: str) -> str:
        return _caminho(v, diretorio=False)

    @field_validator("pasta_zips")
    @classmethod
    def _zips(cls, v: str | None) -> str | None:
        return _caminho(v, diretorio=True)


@registrar
class ImportarPacoteCaso(Operacao):
    nome = "importar_pacote_caso"
    titulo = "Importar pacote do caso"
    descricao = (
        "Extrai um pacote do caso (.zip) num caso novo, conferindo o SHA-256 de cada arquivo, e ajusta "
        "os caminhos gravados no banco para a nova pasta."
    )
    Params = ParamsImportarPacote
    Resultado = resp.ResultadoImportarPacote
    papel = "admin"
    interna = True
    formatos_depois = "novos"

    def rotulo(self, p: ParamsImportarPacote) -> str:
        return f"Importar pacote {Path(p.arquivo).name}"

    def validar(self, p: ParamsImportarPacote, conn: sqlite3.Connection) -> None:
        from kinsight.export.pacote_caso import caso_vazio, ler_pacote

        ler_pacote(p.arquivo)
        if not caso_vazio(conn):
            raise ValueError("A importação de pacote só roda num caso recém-criado e vazio.")

    def executar(self, ctx: Contexto, p: ParamsImportarPacote) -> dict:
        from kinsight.export.pacote_caso import importar

        ctx.log(f"Motivo: {p.motivo}")
        ctx.etapa("Calculando o SHA-256 do pacote")
        sha = sha256_arquivo(p.arquivo).lower()
        ctx.log(f"Pacote {p.arquivo} · SHA-256 {sha}")
        r = importar(
            ctx.conn,
            ctx.caso.pasta,
            p.arquivo,
            pasta_zips=p.pasta_zips,
            etapa=lambda nome, total=None: ctx.etapa(nome, total),
            progresso=lambda f, t: ctx.progresso(f, t),
        )
        cc = ler_config(ctx.conn, ctx.caso.nome)
        ctx.inst.execute("UPDATE casos SET nome = ?, descricao = ? WHERE id = ?", (cc.nome, cc.descricao, ctx.caso.id))
        ctx.inst.commit()
        ctx.log(
            f"Caso “{cc.nome}” (gerado em {r['gerado_em']} por {r['gerado_por'] or '—'}, kinsight "
            f"{r['kinsight_origem']}) · {r['arquivos']} arquivos conferidos · {r['caminhos_ajustados']} "
            f"caminhos ajustados"
        )
        ctx.log(
            f"Arquivos registrados no banco: {r['localizados']} localizados, {r['nao_localizados']} não localizados",
            "aviso" if r["nao_localizados"] else "info",
        )
        if r["indices"]:
            ctx.log(f"{r['indices']} índice(s) de acesso aos zips do Google vieram no pacote")
        if r["zips"]:
            ctx.log(
                f"Retorno da Apple ou do Google: {r['zips_localizados']} de {r['zips']} zips acessíveis (o tamanho "
                "confere; o SHA-256 dos zips e o SHA-512 dos zips internos só são recalculados em “Importar retorno” "
                "com a reconferência)",
                "aviso" if r["zips_nao_localizados"] else "info",
            )
            if r["zips_internos"]:
                ctx.log(
                    f"Zips internos do Google acompanhando os externos: {r['zips_internos_localizados']} de "
                    f"{r['zips_internos']}",
                    "aviso" if r["zips_internos_localizados"] < r["zips_internos"] else "info",
                )
            if r["zips_faltando"]:
                ctx.log(
                    "Zips que faltam: "
                    + ", ".join(r["zips_faltando"][:10])
                    + (" …" if r["zips"] > 10 else "")
                    + ". Os itens deles ficam “sem arquivo” até a pasta ser informada.",
                    "aviso",
                )
        audit(
            ctx.conn,
            ctx.usuario or "cli",
            "caso_importar_pacote",
            Path(p.arquivo).name,
            f"motivo: {p.motivo} · sha256 {sha} · origem {r['caso'].get('slug')}",
        )
        return r | {"sha256": sha}


# ─── Mover o caso para outra pasta ───────────────────────────────────────────


class ParamsMoverCaso(BaseModel):
    pasta_mae: Diretorio = Field(
        title="Pasta de destino", description="A pasta do caso é recriada dentro dela, com o mesmo nome."
    )
    apagar_antiga: bool = Field(
        default=False,
        title="Apagar a pasta antiga no fim",
        description="Só depois de tudo copiado e conferido. Sem isso, a pasta antiga fica como cópia de segurança.",
    )
    motivo: str = Field(min_length=5, max_length=500, title="Motivo")

    @field_validator("pasta_mae")
    @classmethod
    def _mae(cls, v: str) -> str:
        return _caminho(v, diretorio=True)


@registrar
class MoverCaso(Operacao):
    nome = "mover_caso"
    titulo = "Mover o caso para outra pasta"
    descricao = (
        "Copia a pasta do caso para outro disco conferindo o SHA-256 de cada arquivo, copia os bancos, ajusta "
        "os caminhos e passa a usar a pasta nova. O caso fica indisponível durante a cópia."
    )
    Params = ParamsMoverCaso
    Resultado = resp.ResultadoMoverCaso
    papel = "admin"
    interna = True

    def rotulo(self, p: ParamsMoverCaso) -> str:
        return f"Mover o caso para {p.pasta_mae}"

    def executar(self, ctx: Contexto, p: ParamsMoverCaso) -> dict:
        import shutil

        from kinsight.casos import caso_bloqueado
        from kinsight.mover_caso import destino_de, mover

        destino = destino_de(ctx.caso, p.pasta_mae)
        ctx.log(f"Motivo: {p.motivo}")
        ctx.log(f"De {ctx.caso.pasta} para {destino}")
        with caso_bloqueado(ctx.caso.id):
            r = mover(
                ctx.inst,
                ctx.conn,
                ctx.caso,
                destino,
                etapa=lambda nome, total=None: ctx.etapa(nome, total),
                progresso=lambda f, t, msg: ctx.progresso(f, t, msg),
                cancelado=ctx.verificar_cancelamento,
            )
        ctx.log(
            f"{r['arquivos']} arquivos copiados e conferidos · {r['bytes'] / 1e9:.2f} GB · "
            f"{r['caminhos']} caminhos ajustados"
        )
        detalhes = f"motivo: {p.motivo} · de {r['origem']} para {r['destino']}"
        audit(ctx.inst, ctx.usuario or "cli", "caso_mover", ctx.caso.slug, detalhes)
        nova = connect(destino / "caso.db")
        try:
            audit(nova, ctx.usuario or "cli", "caso_mover", ctx.caso.slug, detalhes)
        finally:
            nova.close()
        apagada = False
        if p.apagar_antiga:
            ctx.etapa("Apagando a pasta antiga")
            try:
                shutil.rmtree(r["origem"])
                apagada = True
            except OSError as e:
                ctx.log(f"Não foi possível apagar a pasta antiga ({e}); apague-a à mão.", "aviso")
        else:
            ctx.log(f"A pasta antiga continua em {r['origem']} como cópia de segurança; apague-a quando quiser.")
        return r | {"antiga_apagada": apagada}
