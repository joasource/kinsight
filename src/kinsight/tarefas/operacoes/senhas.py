"""Senha para arquivo protegido (PDF, Office, zip): informar manualmente (um item, ou em massa), tentar por
dicionário, ou por força bruta de datas/números (sem hashcat/GPU por ora: ver midia/dicionario.py)."""

from __future__ import annotations

import itertools
import os
import sqlite3
from collections.abc import Callable, Iterable

from pydantic import BaseModel, Field

from kinsight.api.respostas.operacoes.midia import PreviaDicionario, PreviaSenhas, ResultadoDicionario, ResultadoSenhas
from kinsight.casos import ConfigCaso
from kinsight.config import get_config
from kinsight.midia import protecao
from kinsight.midia.arquivos import chave_do_arquivo
from kinsight.tarefas.base import Contexto, Operacao, registrar


def _atacar_alvos(
    ctx: Contexto,
    alvos: list[dict],
    candidatos_por_arquivo: Callable[[], Iterable[str]],
    prazo_s: float,
    processos: int,
    origem_senha: str,
    rotulo_etapa: str,
) -> dict:
    """Comum a achar_senha e forcar_senha: tenta cada alvo pendente (ainda sem senha conhecida) com os candidatos
    que ``candidatos_por_arquivo()`` gera — uma chamada nova por arquivo, porque um gerador python só serve uma
    vez. A senha achada entra no catálogo do caso; no fim, o extrair_textos (já testado na senha manual) lê o
    texto e fecha o estado de cada um, sem duplicar essa lógica aqui."""
    from kinsight.midia import dicionario
    from kinsight.midia.textos import extrair_textos

    conn = ctx.conn
    if not alvos:
        return {"testados": 0, "abertos": 0, "sem_sucesso": 0, "expirados": 0, "tentativas": 0}

    chaves = {chave_do_arquivo(a["sha256"], a["id"]): a for a in alvos}
    abertas_antes = {c for c in chaves if (r := protecao.consultar(conn, c)) and r["estado"] == "aberto"}
    pendentes = {c: a for c, a in chaves.items() if c not in abertas_antes}

    sem_sucesso = expirados = tentativas_total = 0
    ctx.etapa(rotulo_etapa, len(pendentes))
    for i, (chave, a) in enumerate(pendentes.items(), 1):
        ctx.verificar_cancelamento()
        ctx.progresso(i - 1, len(pendentes), f"item #{a['audio_id']} ({i} de {len(pendentes)})")
        registro = protecao.consultar(conn, chave)
        formato = registro["formato"] if registro else "pdf"
        origem = a["origem"]
        if not origem or not origem.disponivel():
            continue
        with origem.caminho_real(legivel=True) as caminho:
            senha, tentativas, esgotou = dicionario.atacar(
                str(caminho), formato, candidatos_por_arquivo(), prazo_s, processos, ctx.verificar_cancelamento
            )
        tentativas_total += tentativas
        if senha:
            protecao.registrar_senha(conn, senha, origem_senha, ctx.usuario)
            conn.commit()
        elif esgotou:
            expirados += 1
        else:
            sem_sucesso += 1
    ctx.progresso(len(pendentes), len(pendentes))

    ctx.etapa("Lendo o texto do que abriu", len(alvos))
    extrair_textos(
        conn,
        alvos,
        refazer=True,
        usuario=ctx.usuario,
        cancelado=ctx.verificar_cancelamento,
        progresso=lambda f, t: ctx.progresso(f, t, f"{f} de {t}"),
    )

    abertas_depois = {c for c in chaves if (r := protecao.consultar(conn, c)) and r["estado"] == "aberto"}
    abertos = len(abertas_depois - abertas_antes)
    ctx.log(f"{abertos} de {len(pendentes)} arquivo(s) protegido(s) aberto(s).")
    return {
        "testados": len(pendentes),  # só os de fato tentados nesta rodada (os já abertos antes não entram)
        "abertos": abertos,
        "sem_sucesso": sem_sucesso,
        "expirados": expirados,
        "tentativas": tentativas_total,
    }


class ParamsAplicarSenha(BaseModel):
    anexo_id: int | None = Field(
        default=None,
        title="Só este item",
        description="Vazio: tenta em todos os arquivos protegidos do caso que ainda não têm senha conhecida.",
    )
    senhas: list[str] = Field(
        min_length=1,
        max_length=1000,
        title="Senha(s)",
        description="Uma ou várias (em massa); a primeira que abrir cada arquivo entra no catálogo do caso.",
    )


@registrar
class AplicarSenha(Operacao):
    nome = "aplicar_senha"
    titulo = "Informar senha"
    descricao = (
        "Testa a(s) senha(s) dada(s) nos arquivos protegidos por senha (um item, ou todos os do caso que ainda "
        "não têm senha conhecida). A que abrir entra no catálogo do caso — testada de graça nos próximos — e, "
        "sendo PDF, o texto já sai lido na mesma rodada; Office fica só marcado como aberto (o kinsight ainda "
        "não lê texto de Office)."
    )
    Params = ParamsAplicarSenha
    Previa = PreviaSenhas
    Resultado = ResultadoSenhas
    tem_previa = True
    exclusiva = True  # grava extracoes/protecoes junto com o processamento normal de mídia
    segredos = ("senhas",)  # nunca em instancia.tarefas, caso.execucoes, auditoria nem na resposta da API

    def rotulo(self, p: ParamsAplicarSenha) -> str:
        return f"{self.titulo} · item #{p.anexo_id}" if p.anexo_id else self.titulo

    def validar(self, p: ParamsAplicarSenha, conn: sqlite3.Connection) -> None:
        if p.anexo_id is None:
            return
        if conn.execute("SELECT 1 FROM anexos WHERE id = ?", (p.anexo_id,)).fetchone() is None:
            raise ValueError(f"Item #{p.anexo_id} não existe.")

    def prever(self, p: ParamsAplicarSenha, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        alvos = protecao.anexos_protegidos(conn, p.anexo_id)
        chaves = {chave_do_arquivo(a["sha256"], a["id"]) for a in alvos}
        return {"protegidos": protecao.contar_pendentes(conn, chaves)}

    def executar(self, ctx: Contexto, p: ParamsAplicarSenha) -> dict:
        conn = ctx.conn
        for senha in p.senhas:
            protecao.registrar_senha(conn, senha, "manual", ctx.usuario)
        conn.commit()

        alvos = protecao.anexos_protegidos(conn, p.anexo_id)
        if not alvos:
            return {"testados": 0, "abertos": 0, "sem_sucesso": 0}

        chaves = {chave_do_arquivo(a["sha256"], a["id"]) for a in alvos}
        abertas_antes = {c for c in chaves if (r := protecao.consultar(conn, c)) and r["estado"] == "aberto"}

        from kinsight.midia.textos import extrair_textos

        ctx.etapa("Testando senha(s) e lendo o texto", len(alvos))
        extrair_textos(
            conn,
            alvos,
            refazer=True,
            usuario=ctx.usuario,
            cancelado=ctx.verificar_cancelamento,
            progresso=lambda f, t: ctx.progresso(f, t, f"{f} de {t}"),
        )

        abertas_depois = {c for c in chaves if (r := protecao.consultar(conn, c)) and r["estado"] == "aberto"}
        novas = abertas_depois - abertas_antes
        ctx.log(f"{len(novas)} de {len(chaves)} arquivo(s) protegido(s) aberto(s) agora.")
        return {"testados": len(chaves), "abertos": len(novas), "sem_sucesso": len(chaves) - len(abertas_depois)}


class ParamsAcharSenha(BaseModel):
    anexo_id: int | None = Field(
        default=None,
        title="Só este item",
        description="Vazio: tenta em todos os arquivos protegidos do caso que ainda não têm senha conhecida.",
    )
    listas: list[str] | None = Field(
        default=None,
        title="Listas de palavras",
        description="Nomes de arquivo dentro da pasta configurada (config.yaml: dicionarios). Vazio usa as padrão.",
    )
    minutos: int = Field(
        default=10,
        ge=1,
        le=1440,
        title="Prazo por arquivo (minutos)",
        description="Tempo máximo tentando cada arquivo; a tarefa pode ser cancelada a qualquer momento.",
    )


@registrar
class AcharSenha(Operacao):
    nome = "achar_senha"
    titulo = "Tentar por dicionário"
    descricao = (
        "Tenta abrir os arquivos protegidos por senha (um item, ou todos os do caso que ainda não têm senha "
        "conhecida) com as palavras das listas configuradas, uma por uma, até um prazo por arquivo. Sem "
        "hashcat/GPU: cada tentativa abre o arquivo de verdade, então é mais lento, mas nunca deixa de achar "
        "uma senha que está na lista. A que abrir entra no catálogo do caso, como na senha manual."
    )
    Params = ParamsAcharSenha
    Previa = PreviaDicionario
    Resultado = ResultadoDicionario
    tem_previa = True
    exclusiva = True  # grava extracoes/protecoes junto com o processamento normal de mídia; usa todos os núcleos

    def rotulo(self, p: ParamsAcharSenha) -> str:
        return f"{self.titulo} · item #{p.anexo_id}" if p.anexo_id else self.titulo

    def validar(self, p: ParamsAcharSenha, conn: sqlite3.Connection) -> None:
        if p.anexo_id is None:
            return
        if conn.execute("SELECT 1 FROM anexos WHERE id = ?", (p.anexo_id,)).fetchone() is None:
            raise ValueError(f"Item #{p.anexo_id} não existe.")

    def _listas(self, p: ParamsAcharSenha, cfg) -> list:
        if not cfg.pasta:
            return []
        nomes = p.listas or cfg.padrao
        return [pasta for n in nomes if (pasta := cfg.pasta / n).is_file()]

    def prever(self, p: ParamsAcharSenha, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        cfg = get_config().dicionarios
        alvos = protecao.anexos_protegidos(conn, p.anexo_id)
        chaves = {chave_do_arquivo(a["sha256"], a["id"]) for a in alvos}
        return {
            "protegidos": protecao.contar_pendentes(conn, chaves),
            "listas_disponiveis": [p.name for p in self._listas(p, cfg)],
            "pasta_configurada": bool(cfg.pasta),
        }

    def executar(self, ctx: Contexto, p: ParamsAcharSenha) -> dict:
        from kinsight.midia import dicionario

        cfg = ctx.cfg.dicionarios
        if not cfg.pasta:
            raise ValueError("Pasta de dicionários não configurada (config.yaml: dicionarios.pasta).")
        listas = self._listas(p, cfg)
        if not listas:
            raise ValueError(f"Nenhuma das listas indicadas existe em {cfg.pasta}.")

        alvos = protecao.anexos_protegidos(ctx.conn, p.anexo_id)
        processos = cfg.processos or max(1, (os.cpu_count() or 2) - 1)
        return _atacar_alvos(
            ctx,
            alvos,
            lambda: dicionario.palavras(listas),
            p.minutos * 60,
            processos,
            "dicionario",
            "Tentando por dicionário",
        )


class ParamsForcarSenha(BaseModel):
    anexo_id: int | None = Field(
        default=None,
        title="Só este item",
        description="Vazio: tenta em todos os arquivos protegidos do caso que ainda não têm senha conhecida.",
    )
    datas: bool = Field(
        default=True,
        title="Datas",
        description="ddmmaaaa, ddmmaa e aaaammdd de cada dia no intervalo (aniversário, data marcante).",
    )
    ano_inicio: int = Field(default=1940, ge=1900, le=2100, title="A partir do ano")
    ano_fim: int = Field(default=2027, ge=1900, le=2100, title="Até o ano")
    numeros: bool = Field(
        default=False,
        title="Números (PIN)",
        description="Todos os números de um tamanho, força bruta pura — cresce 10x por dígito a mais.",
    )
    digitos_min: int = Field(default=4, ge=1, le=8, title="Dígitos, de")
    digitos_max: int = Field(default=6, ge=1, le=8, title="até")
    minutos: int = Field(
        default=10,
        ge=1,
        le=1440,
        title="Prazo por arquivo (minutos)",
        description="Tempo máximo tentando cada arquivo; a tarefa pode ser cancelada a qualquer momento.",
    )


@registrar
class ForcarSenha(Operacao):
    nome = "forcar_senha"
    titulo = "Força bruta (datas/números)"
    descricao = (
        "Tenta abrir os arquivos protegidos por senha (um item, ou todos os do caso que ainda não têm senha "
        "conhecida) com datas e/ou números gerados (não uma lista pronta), até um prazo por arquivo. Mais "
        "direcionado que o dicionário para senha numérica (data de nascimento, PIN) — mas números de muitos "
        "dígitos crescem rápido demais para terminar dentro do prazo."
    )
    Params = ParamsForcarSenha
    Previa = PreviaSenhas
    Resultado = ResultadoDicionario
    tem_previa = True
    exclusiva = True  # grava extracoes/protecoes junto com o processamento normal de mídia; usa todos os núcleos

    def rotulo(self, p: ParamsForcarSenha) -> str:
        return f"{self.titulo} · item #{p.anexo_id}" if p.anexo_id else self.titulo

    def validar(self, p: ParamsForcarSenha, conn: sqlite3.Connection) -> None:
        existe = p.anexo_id is None or conn.execute("SELECT 1 FROM anexos WHERE id = ?", (p.anexo_id,)).fetchone()
        if not existe:
            raise ValueError(f"Item #{p.anexo_id} não existe.")
        if not p.datas and not p.numeros:
            raise ValueError("Escolha ao menos um tipo de força bruta (datas ou números).")
        if p.ano_inicio > p.ano_fim:
            raise ValueError("Ano inicial não pode ser depois do ano final.")
        if p.digitos_min > p.digitos_max:
            raise ValueError("Dígitos mínimo não pode ser maior que o máximo.")

    def prever(self, p: ParamsForcarSenha, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        alvos = protecao.anexos_protegidos(conn, p.anexo_id)
        chaves = {chave_do_arquivo(a["sha256"], a["id"]) for a in alvos}
        return {"protegidos": protecao.contar_pendentes(conn, chaves)}

    def _candidatos(self, p: ParamsForcarSenha):
        from kinsight.midia import dicionario

        partes = []
        if p.datas:
            partes.append(dicionario.datas(p.ano_inicio, p.ano_fim))
        if p.numeros:
            partes.append(dicionario.numeros(p.digitos_min, p.digitos_max))
        return itertools.chain(*partes)

    def executar(self, ctx: Contexto, p: ParamsForcarSenha) -> dict:
        alvos = protecao.anexos_protegidos(ctx.conn, p.anexo_id)
        processos = ctx.cfg.dicionarios.processos or max(1, (os.cpu_count() or 2) - 1)
        return _atacar_alvos(
            ctx,
            alvos,
            lambda: self._candidatos(p),
            p.minutos * 60,
            processos,
            "forca_bruta",
            "Tentando por força bruta",
        )
