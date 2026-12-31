"""Manutenção do caso e das fontes: reprocessar com a configuração atual, exportação completa, conteúdo bruto de
contas e remoção de fonte."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from kinsight import formatos, hashes_arquivos
from kinsight.api.respostas.operacoes import contas as resp_contas
from kinsight.api.respostas.operacoes import importacao as resp
from kinsight.casos import ConfigCaso, pasta_saida
from kinsight.db import audit
from kinsight.ingest import reprocessar
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.comum import Diretorio, _caminho, _fonte
from kinsight.tarefas.operacoes.importacao import _cruzar_fontes

# ─── Reprocessar com a configuração atual ────────────────────────────────────


class ParamsVazio(BaseModel):
    pass


@registrar
class Reprocessar(Operacao):
    nome = "reprocessar"
    titulo = "Reprocessar com a configuração do caso"
    descricao = (
        "Recalcula horário local, sessões de conversa e situação das transcrições usando o fuso, "
        "o intervalo de sessão e o limiar de confiança atuais. Não relê as fontes."
    )
    Params = ParamsVazio
    Resultado = resp.ResultadoReprocessamento

    def executar(self, ctx: Contexto, p: ParamsVazio) -> dict:
        cc = ctx.config
        n = ctx.conn.execute("SELECT count(*) FROM audios").fetchone()[0]
        ctx.log(f"Fuso {cc.timezone} · sessão {cc.sessao_gap_minutos} min · confiança < {cc.confianca_baixa}")
        ctx.etapa("Recalculando horários, transcrições e sessões", n)
        r = reprocessar(
            ctx.conn,
            timezone=cc.timezone,
            limiar_confianca=cc.confianca_baixa,
            gap_sessao_min=cc.sessao_gap_minutos,
            progresso=ctx.contador(n),
        )
        ctx.log(f"{r.horarios_alterados} horários e {r.status_alterados} situações de transcrição alterados")
        return r.__dict__ | {"config": cc.model_dump()}


# ─── Ler formato dos arquivos ────────────────────────────────────────────────


@registrar
class LerFormatos(Operacao):
    nome = "ler_formatos"
    titulo = "Ler formato dos arquivos"
    descricao = (
        "Lê o começo de cada anexo e áudio ainda não lido e guarda o formato (JPEG, PDF, MP4…), para o Leitor abrir "
        "as conversas sem abrir os arquivos um a um. As importações já fazem isso; use em casos importados antes."
    )
    Params = ParamsVazio
    Previa = resp.PreviaFormatos
    Resultado = resp.ResultadoFormatos
    tem_previa = True

    def prever(self, p: ParamsVazio, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        return formatos.contar(conn)

    def parcial(self, resultado: dict) -> str | None:
        if n := resultado["ilegiveis"]:
            return f"{n} arquivo(s) não abriram (disco desligado ou zip alterado?); rode de novo quando acessíveis."
        return None

    def executar(self, ctx: Contexto, p: ParamsVazio) -> dict:
        alvo = formatos.pendentes(ctx.conn)
        n = formatos.total(alvo)
        ctx.etapa("Lendo o formato dos arquivos", n)
        r = formatos.preencher(ctx.conn, ctx.contador(n), alvo)
        ctx.log(
            f"Formato lido de {r['lidos']} arquivo(s) · não abriram {r['ilegiveis']}",
            "aviso" if r["ilegiveis"] else "info",
        )
        return r


# ─── Calcular hashes dos arquivos (SHA-256 e MD5) ────────────────────────────


class ParamsCalcularHashes(BaseModel):
    fontes: list[int] = Field(
        default_factory=list,
        title="Fontes",
        description="Fontes a examinar (vazio: todas as fontes ativas do caso).",
    )
    algoritmos: list[Literal["sha256", "md5"]] = Field(
        default_factory=lambda: ["sha256", "md5"],
        min_length=1,
        title="Algoritmos",
        description="Quais hashes calcular quando ausentes (sha256 e/ou md5).",
    )

    @field_validator("fontes")
    @classmethod
    def _fontes(cls, v: list[int]) -> list[int]:
        return sorted(set(v))

    @field_validator("algoritmos")
    @classmethod
    def _algoritmos(cls, v: list[Literal["sha256", "md5"]]) -> list[Literal["sha256", "md5"]]:
        return [a for a in ("sha256", "md5") if a in v]


@registrar
class CalcularHashes(Operacao):
    nome = "calcular_hashes"
    titulo = "Calcular hashes dos arquivos"
    descricao = (
        "Calcula os hashes individuais (SHA-256 e/ou MD5) que faltam nos arquivos das extrações e telemáticas "
        "(inclusive dentro de zips). Não altera hash_ok nem os arquivos originais."
    )
    Params = ParamsCalcularHashes
    Previa = resp.PreviaCalcularHashes
    Resultado = resp.ResultadoCalcularHashes
    tem_previa = True

    def validar(self, p: ParamsCalcularHashes, conn: sqlite3.Connection) -> None:
        for fonte_id in p.fontes:
            _fonte(conn, fonte_id)

    def prever(self, p: ParamsCalcularHashes, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        return hashes_arquivos.prever(conn, fontes=p.fontes or None, algoritmos=p.algoritmos)

    def parcial(self, resultado: dict) -> str | None:
        avisos = []
        if n := resultado["ilegiveis"]:
            avisos.append(f"{n} arquivo(s) não abriram (disco desligado ou zip alterado?); rode de novo quando der.")
        if n := resultado.get("divergentes"):
            avisos.append(f"{n} arquivo(s) com SHA-256 diferente do registrado: nada foi gravado neles.")
        return " ".join(avisos) or None

    def executar(self, ctx: Contexto, p: ParamsCalcularHashes) -> dict:
        previa = hashes_arquivos.prever(ctx.conn, fontes=p.fontes or None, algoritmos=p.algoritmos)
        ctx.etapa("Calculando hashes dos arquivos", previa["total"])
        r = hashes_arquivos.preencher(
            ctx.conn,
            fontes=p.fontes or None,
            algoritmos=p.algoritmos,
            progresso=lambda feito, total, msg: ctx.progresso(feito, total, msg),
            log=lambda msg, nivel="info": ctx.log(msg, nivel),
        )
        audit(
            ctx.conn,
            ctx.usuario,
            "hashes_calcular",
            ",".join(map(str, p.fontes)) if p.fontes else "todas",
            json.dumps(r, ensure_ascii=False),
        )
        ctx.log(
            f"SHA-256 calculados: {r['sha256_calculados']} · MD5 calculados: {r['md5_calculados']} · "
            f"propagados sem reler disco: {r['propagados']} · ilegíveis: {r['ilegiveis']}",
            "aviso" if r["ilegiveis"] else "info",
        )
        return r


# ─── Exportação completa ─────────────────────────────────────────────────────


class ParamsExportacao(BaseModel):
    destino: Diretorio | None = Field(
        default=None,
        title="Pasta de destino",
        description="Padrão: pasta exports/ do caso. Uma subpasta com data e hora é criada.",
    )

    @field_validator("destino")
    @classmethod
    def _dest(cls, v: str | None) -> str | None:
        return _caminho(v, diretorio=True)


@registrar
class Exportar(Operacao):
    nome = "exportar"
    titulo = "Exportação completa"
    descricao = (
        "CSV, Excel, JSONL, TXT/JSON por conversa, participantes, conteúdo repetido, estatísticas, "
        "grafo GraphML e manifesto.json com o SHA-256 de cada arquivo."
    )
    Params = ParamsExportacao
    Resultado = resp.ResultadoExportacao

    def executar(self, ctx: Contexto, p: ParamsExportacao) -> dict:
        from kinsight.export import exportar_tudo

        base = Path(p.destino) if p.destino else pasta_saida(ctx.caso, ctx.config)
        destino = base / datetime.now().strftime("%Y%m%d-%H%M%S")
        ctx.etapa("Gerando arquivos")
        m = exportar_tudo(ctx.conn, destino, ctx.config.timezone, caso=ctx.caso.nome)
        ctx.log(f"{len(m['arquivos'])} arquivos em {destino}")
        return {"destino": str(destino), "arquivos": len(m["arquivos"])}


# ─── Conteúdo bruto de contas (retorno do Google ou da Apple) ────────────────


class ParamsContasBrutas(BaseModel):
    fontes: list[int] = Field(
        min_length=1, title="Contas", description="Fontes do Google ou da Apple cujas contas serão separadas."
    )
    destino: Diretorio | None = Field(
        default=None,
        title="Pasta de destino",
        description="Padrão: pasta de saída do caso. É criada a subpasta contas_brutas/<data e hora>.",
    )

    @field_validator("fontes")
    @classmethod
    def _fontes(cls, v: list[int]) -> list[int]:
        return sorted(set(v))

    @field_validator("destino")
    @classmethod
    def _dest(cls, v: str | None) -> str | None:
        return _caminho(v, diretorio=True)


@registrar
class ExportarContasBrutas(Operacao):
    nome = "exportar_contas_brutas"
    titulo = "Exportar conteúdo bruto de contas"
    descricao = (
        "Separa do retorno do Google ou da Apple um zip por conta, só com os arquivos dela, copiados byte a byte, com "
        "um manifesto de hashes. Os zips originais não são tocados."
    )
    Params = ParamsContasBrutas
    Previa = resp_contas.PreviaContasBrutas
    Resultado = resp_contas.ResultadoContasBrutas
    tem_previa = True
    exclusiva = False  # só lê o caso: uma cópia de horas não pode travar o resto

    def validar(self, p: ParamsContasBrutas, conn: sqlite3.Connection) -> None:
        for fonte_id in p.fontes:
            if _fonte(conn, fonte_id)["tipo"] not in ("google_telematico", "apple_telematico"):
                raise ValueError(f"Fonte #{fonte_id} não é um retorno do Google nem da Apple.")

    def prever(self, p: ParamsContasBrutas, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.export import contas_brutas

        contas = contas_brutas.das_fontes(conn, p.fontes)
        pasta_caso = Path(conn.execute("PRAGMA database_list").fetchone()[2]).parent
        destino = Path(p.destino or config.pasta_saida or pasta_caso / "exports")
        existente = next(d for d in (destino, *destino.parents) if d.exists())
        return {
            "contas": [
                {
                    "chave": c.chave,
                    "email": c.email,
                    "arquivos": len(c.pecas),
                    "bytes": c.bytes,
                    "zips_externos": len(c.externos),
                }
                for c in contas
            ],
            "bytes": sum(c.bytes for c in contas),
            "destino": str(destino / "contas_brutas"),
            "livre": shutil.disk_usage(existente).free,
        }

    def executar(self, ctx: Contexto, p: ParamsContasBrutas) -> dict:
        from kinsight.export import contas_brutas

        ctx.etapa("Conferindo os zips")
        contas = contas_brutas.das_fontes(ctx.conn, p.fontes)
        base = Path(p.destino) if p.destino else pasta_saida(ctx.caso, ctx.config)
        destino = base / "contas_brutas" / datetime.now().strftime("%Y%m%d-%H%M%S")
        for c in contas:
            if fora := contas_brutas.fora_do_cadastro(ctx.conn, c):
                ctx.log(f"{c.email}: ficam de fora, por não estarem no cadastro do caso: {', '.join(fora)}", "aviso")
        total = contas_brutas.total_a_ler(contas)
        ctx.etapa("Copiando os arquivos das contas", total)
        feitas = contas_brutas.exportar(
            contas, destino, usuario=ctx.usuario, progresso=lambda n: ctx.progresso(n, total)
        )
        for c in feitas:
            ctx.log(f"{c['email']}: {c['arquivos']} arquivo(s) em {c['arquivo']} (SHA-256 {c['sha256']})")
            if c["nao_conferem"]:
                ctx.log(f"{c['email']}: {len(c['nao_conferem'])} arquivo(s) com hash que NÃO CONFERE", "aviso")
        audit(
            ctx.conn,
            ctx.usuario,
            "exportar_contas_brutas",
            str(destino),
            json.dumps([{k: c[k] for k in ("email", "chave", "sha256")} for c in feitas], ensure_ascii=False),
        )
        return {"destino": str(destino), "contas": feitas}

    def parcial(self, resultado: dict) -> str | None:
        n = sum(len(c["nao_conferem"]) for c in resultado["contas"])
        return f"{n} arquivo(s) com hash que não confere: veja o manifesto." if n else None


# ─── Remover fonte ───────────────────────────────────────────────────────────


class ParamsRemocao(BaseModel):
    fonte_id: int = Field(title="Fonte", ge=1)
    motivo: str = Field(default="Remoção da fonte", title="Motivo", max_length=500)


@registrar
class RemoverFonte(Operacao):
    nome = "remover_fonte"
    titulo = "Remover fonte"
    descricao = (
        "Remove a fonte e todos os seus itens do caso, inclusive revisões e etiquetas. "
        "Antes, uma cópia de segurança do banco do caso é gravada em backups/, e a remoção pode ser "
        "desfeita em Administração → Operações. Os arquivos de evidência nunca são tocados."
    )
    Params = ParamsRemocao
    Resultado = resp.ResultadoRemocao
    papel = "admin"

    def rotulo(self, p: ParamsRemocao) -> str:
        return f"Remover fonte #{p.fonte_id}"

    def validar(self, p: ParamsRemocao, conn: sqlite3.Connection) -> None:
        _fonte(conn, p.fonte_id)

    def executar(self, ctx: Contexto, p: ParamsRemocao) -> dict:
        from kinsight.controle import acervo

        f = _fonte(ctx.conn, p.fonte_id)
        ctx.etapa("Gravando cópia de segurança e removendo itens")
        r = acervo.apagar_fonte(ctx.conn, p.fonte_id, sempre_backup=True, usuario=ctx.usuario, motivo=p.motivo)
        bak = ctx.caso.dir_backups / r["backup"]
        ctx.log(f"Cópia de segurança: {bak}")
        ctx.log(
            f"Fonte #{p.fonte_id} ({f['caminho']}) removida com {r['audios']} itens (operação #{r['operacao']}, "
            "pode ser desfeita em Administração → Operações)."
        )
        _cruzar_fontes(ctx)
        return {
            "fonte_id": p.fonte_id,
            "caminho": f["caminho"],
            "sha256": f["sha256"],
            "itens_removidos": r["audios"],
            "backup": str(bak),
            "operacao": r["operacao"],
        }


# ─── Reapontar caminhos (caso levado de outro computador) ────────────────────


class ParamsReapontar(BaseModel):
    pasta_origens: Diretorio | None = Field(
        default=None,
        title="Pasta dos UFDR e zips",
        description="Onde estão, neste computador, os relatórios UFDR e os zips da Apple do caso (e subpastas): são "
        "achados por nome e tamanho. Deixe em branco para não mexer neles.",
    )
    antigo: str | None = Field(
        default=None,
        title="Prefixo antigo (opcional)",
        description="Para uma troca além da pasta do caso, que já é ajustada sozinha. Ex.: /media/analista/DiscoB/UFDR",
    )
    novo: str | None = Field(default=None, title="Prefixo novo (opcional)", description="Ex.: /mnt/d/extracoes")
    motivo: str = Field(default="Caminhos do caso reapontados", title="Motivo", max_length=500)

    @field_validator("pasta_origens")
    @classmethod
    def _origens(cls, v: str | None) -> str | None:
        return _caminho(v, diretorio=True)

    @field_validator("antigo", "novo")
    @classmethod
    def _prefixo(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    @model_validator(mode="after")
    def _par(self) -> ParamsReapontar:
        if bool(self.antigo) != bool(self.novo):
            raise ValueError("Informe o prefixo antigo e o novo, ou nenhum dos dois.")
        return self


@registrar
class ReapontarCaminhos(Operacao):
    nome = "reapontar_caminhos"
    titulo = "Reapontar caminhos do caso"
    descricao = (
        "Conserta os caminhos de mídias, áudios, fotos, UFDR e zips gravados no banco quando o caso veio de outro "
        "computador ou o disco mudou de lugar. A pasta do caso é ajustada sozinha; UFDR e zips são achados numa pasta "
        "indicada, por nome e tamanho. A prévia mostra quantos arquivos passam a abrir; antes de gravar, uma cópia de "
        "segurança do banco vai para backups/."
    )
    Params = ParamsReapontar
    Previa = resp.PreviaReapontar
    Resultado = resp.ResultadoReapontar
    papel = "admin"
    tem_previa = True
    formatos_depois = "todos"

    def prever(self, p: ParamsReapontar, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight import caminhos
        from kinsight.db import caminho_do_banco

        pl = caminhos.plano(
            conn, caminho_do_banco(conn).parent, pasta_origens=p.pasta_origens, antigo=p.antigo, novo=p.novo
        )
        d = pl["diagnostico"]
        return {
            "prefixos": pl["prefixos"],
            "exatos": pl["exatos"],
            "amostrados": pl["amostrados"],
            "abririam": pl["abririam"],
            "raizes": d["raizes"],
            "fontes_sem_arquivo": sum(not f["existe"] for f in d["fontes"]),
            "zips_sem_arquivo": sum(not z["existe"] for z in d["zips"]),
        }

    def executar(self, ctx: Contexto, p: ParamsReapontar) -> dict:
        from kinsight import caminhos
        from kinsight.db import copia_seguranca

        ctx.log(f"Motivo: {p.motivo}")
        ctx.etapa("Conferindo o que abre neste computador")
        pl = caminhos.plano(ctx.conn, ctx.caso.pasta, pasta_origens=p.pasta_origens, antigo=p.antigo, novo=p.novo)
        if not pl["prefixos"] and not pl["exatos"]:
            raise ValueError(
                "Nada a trocar: os caminhos já apontam para a pasta do caso e nenhuma troca foi informada."
            )
        ctx.etapa("Gravando cópia de segurança do banco")
        bak = copia_seguranca(
            ctx.conn, ctx.caso.dir_backups / f"caso.antes-reapontar-{datetime.now():%Y%m%d-%H%M%S}.bak"
        )
        ctx.log(f"Cópia de segurança: {bak}")
        ctx.etapa("Regravando os caminhos")
        n = caminhos.aplicar(ctx.conn, ctx.caso.pasta, pl)
        for t in pl["prefixos"]:
            ctx.log(f"{t['antigo']} → {t['novo']} ({t['motivo']})")
        ctx.log(f"{len(pl['exatos'])} arquivo(s) de fonte religado(s) por nome e tamanho · {n} valores alterados")
        audit(
            ctx.conn,
            ctx.usuario or "cli",
            "caminhos_reapontar",
            ctx.caso.slug,
            f"motivo: {p.motivo} · {n} valores · {len(pl['prefixos'])} prefixos · {len(pl['exatos'])} arquivos",
        )
        return {
            "valores_alterados": n,
            "prefixos": pl["prefixos"],
            "exatos": len(pl["exatos"]),
            "backup": str(bak),
        }
