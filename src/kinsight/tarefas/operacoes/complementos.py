"""O que se acrescenta a uma fonte já importada: transcrições do IPED, fotos de perfil, membros dos grupos e
arquivos do aparelho sem conversa."""

from __future__ import annotations

import json
import sqlite3
from functools import partial
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from kinsight.api.respostas.operacoes import importacao as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit, now_iso, transaction
from kinsight.ingest import sha256_arquivo
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.comum import _caminho, _fonte
from kinsight.tarefas.operacoes.importacao import _log_membros, _registrar_arquivos

# ─── Transcrições do IPED (transcriptions.db) ─────────────────────────────────


ArquivoTranscricoes = Annotated[str, Field(json_schema_extra={"formato": "arquivo", "extensoes": [".db"]})]


class ParamsTranscricoes(BaseModel):
    fonte_id: int | None = Field(default=None, title="Fonte", ge=1, description="Vazio: todas as fontes do caso.")
    base: ArquivoTranscricoes = Field(
        title="Transcrições do IPED", description="Base transcriptions.db do IPED (os áudios casam pelo MD5)."
    )
    sobrescrever: bool = Field(
        default=False,
        title="Sobrescrever",
        description="Troca também as transcrições do IPED já gravadas que forem diferentes. "
        "Versões escolhidas pelo analista (Whisper, manual) nunca são trocadas.",
    )

    @field_validator("base")
    @classmethod
    def _base(cls, v: str) -> str:
        return _caminho(v, diretorio=False)


@registrar
class ImportarTranscricoes(Operacao):
    nome = "importar_transcricoes"
    titulo = "Importar transcrições do IPED"
    descricao = (
        "Lê a base transcriptions.db do IPED (sem alterá-la) e grava o texto e a confiança em cada áudio "
        "do caso, de qualquer fonte, casando pelo MD5 do arquivo. O mesmo conteúdo recebe a mesma transcrição."
    )
    Params = ParamsTranscricoes
    Previa = resp.PreviaTranscricoes
    Resultado = resp.ResultadoTranscricoesIped
    tem_previa = True
    papel = "admin"

    def rotulo(self, p: ParamsTranscricoes) -> str:
        return "Transcrições do IPED" + (f" na fonte #{p.fonte_id}" if p.fonte_id else "")

    def validar(self, p: ParamsTranscricoes, conn: sqlite3.Connection) -> None:
        from kinsight.ingest.transcricoes_iped import validar_base

        if p.fonte_id is not None:
            _fonte(conn, p.fonte_id)
        validar_base(p.base)

    def prever(self, p: ParamsTranscricoes, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.ingest.transcricoes_iped import importar_transcricoes

        r = importar_transcricoes(
            conn,
            p.base,
            fonte_id=p.fonte_id,
            limiar_confianca=config.confianca_baixa,
            sobrescrever=p.sobrescrever,
            simular=True,
        )
        return r.__dict__ | {"arquivo": p.base, "valido": True}

    def executar(self, ctx: Contexto, p: ParamsTranscricoes) -> dict:
        from kinsight.ingest.transcricoes_iped import importar_transcricoes

        conn = ctx.conn
        ctx.etapa("Calculando o SHA-256 da base de transcrições")
        sha = sha256_arquivo(p.base)
        ctx.log(f"SHA-256 de {Path(p.base).name}: {sha}")

        def ao_calcular_md5(total: int):
            ctx.etapa("Calculando o MD5 dos áudios que a importação não trouxe", total)
            return ctx.contador(total)

        r = importar_transcricoes(
            conn,
            p.base,
            fonte_id=p.fonte_id,
            limiar_confianca=ctx.config.confianca_baixa,
            sobrescrever=p.sobrescrever,
            progresso=ctx.progresso,
            ao_calcular_md5=ao_calcular_md5,
            ao_aplicar=lambda total: ctx.etapa("Aplicando as transcrições do IPED aos áudios", total),
        )
        _log_transcricoes(ctx, r)
        for pf in r.por_fonte:
            # a origem do texto fica registrada em cada fonte que teve áudio na base
            if not pf["casam"]:
                continue
            registro = {
                "arquivo": p.base,
                "sha256": sha,
                "importado_em": now_iso(),
                "importado_por": ctx.usuario,
                "sobrescrever": p.sobrescrever,
                "casam": pf["casam"],
                "gravadas": pf["gravadas"],
            }
            par = json.loads(_fonte(conn, pf["fonte_id"])["parametros"] or "{}")
            par["transcricoes"] = [*par.get("transcricoes", []), registro]
            conn.execute(
                "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
                (json.dumps(par, ensure_ascii=False), now_iso(), pf["fonte_id"]),
            )
        audit(
            conn,
            ctx.usuario,
            "transcricoes_importar",
            str(p.fonte_id or "caso"),
            json.dumps(
                {"arquivo": p.base, "sha256": sha, "sobrescrever": p.sobrescrever, "resultado": r.__dict__},
                ensure_ascii=False,
            ),
        )
        return r.__dict__ | {"sha256": sha}


def _log_transcricoes(ctx: Contexto, r) -> None:
    ctx.log(
        f"{r.casam} de {r.audios} áudios têm transcrição na base ({r.na_base} linhas) · {r.gravadas} gravadas"
        + (f" · {r.iguais} já iguais" if r.iguais else "")
    )
    if r.mantidas:
        ctx.log(
            f"{r.mantidas} áudios já tinham outra transcrição do IPED e foram mantidos "
            f'(marque "sobrescrever" para trocar).',
            "aviso",
        )
    if r.guardadas:
        ctx.log(
            f"{r.guardadas} áudios usam outra versão escolhida pelo analista; o texto do IPED ficou guardado "
            f"para comparação."
        )
    if r.sem_arquivo:
        ctx.log(f"{r.sem_arquivo} áudios sem arquivo na fonte (não há o que transcrever).", "aviso")
    if r.ilegiveis:
        ctx.log(
            f"{r.ilegiveis} áudios não puderam ser abertos para calcular o MD5 (disco desligado ou arquivo "
            f"alterado). Rode de novo com o disco ligado.",
            "aviso",
        )
    if r.sem_transcricao:
        ctx.log(
            f"{r.sem_transcricao} áudios com arquivo não estão na base (podem ser transcritos pelo Whisper em "
            f"Transcrições).",
            "aviso",
        )
    if r.nao_usadas:
        ctx.log(f"{r.nao_usadas} transcrições da base não correspondem a nenhum áudio conferido.", "aviso")


# ─── Fotos de perfil de uma fonte UFDR já importada (v16) ────────────────────


class ParamsFotos(BaseModel):
    fonte_id: int = Field(title="Fonte", ge=1)


@registrar
class ImportarFotos(Operacao):
    nome = "importar_fotos"
    titulo = "Importar fotos de perfil"
    descricao = (
        "Relê o relatório UFDR da fonte (sem alterá-lo) e copia as fotos de perfil do WhatsApp guardadas no "
        "aparelho (contatos, grupos e titular), conferidas pelo SHA-256 do relatório. É a foto em cache no "
        "momento da extração. As mensagens da fonte não são alteradas."
    )
    Params = ParamsFotos
    Previa = resp.PreviaFotos
    Resultado = resp.ResultadoFotos
    tem_previa = True
    exclusiva = False

    def rotulo(self, p: ParamsFotos) -> str:
        return f"Fotos de perfil da fonte #{p.fonte_id}"

    def validar(self, p: ParamsFotos, conn: sqlite3.Connection) -> None:
        f = _fonte(conn, p.fonte_id)
        if f["tipo"] != "ufdr":
            raise ValueError("Fotos de perfil só existem em fontes UFDR.")
        if not Path(f["caminho"]).is_file():
            raise ValueError(f"Relatório UFDR não encontrado em {f['caminho']} (o disco está conectado?).")

    def prever(self, p: ParamsFotos, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        import zipfile

        from kinsight.ingest.fotos_perfil import candidatas, resumo
        from kinsight.ingest.ufdr import ler_relatorio

        f = _fonte(conn, p.fonte_id)
        with zipfile.ZipFile(f["caminho"]) as zf:
            fotos, eu = candidatas(ler_relatorio(zf))
        return {"no_relatorio": len(fotos), "titular": eu is not None, "atuais": resumo(conn, p.fonte_id)}

    def executar(self, ctx: Contexto, p: ParamsFotos) -> dict:
        from kinsight.ingest.fotos_perfil import importar_de_ufdr

        f = _fonte(ctx.conn, p.fonte_id)
        ctx.etapa("Conferindo o SHA-256 do UFDR")
        sha = sha256_arquivo(f["caminho"])
        if f["sha256"] and sha.lower() != f["sha256"].lower():
            raise ValueError(f"O arquivo em {f['caminho']} não é o UFDR importado nesta fonte (SHA-256 diferente).")
        ctx.etapa("Lendo o relatório e copiando as fotos")
        r = importar_de_ufdr(ctx.conn, f["caminho"], p.fonte_id, ctx.caso.pasta / "midia" / f"f{p.fonte_id}")
        ctx.conn.commit()
        ctx.log(
            f"{r.gravadas} fotos de perfil gravadas"
            + (" (inclui a do titular)" if r.titular else "")
            + (f" · titular pelo nome de exibição do aplicativo ({r.titular_por_nome})" if r.titular_por_nome else "")
            + (f" · {r.sem_arquivo} fora do ZIP" if r.sem_arquivo else "")
            + (f" · {r.hash_divergente} com SHA-256 divergente" if r.hash_divergente else ""),
            "aviso" if r.hash_divergente else "info",
        )
        for a in r.avisos:
            ctx.log(a, "aviso")
        out = r.__dict__ | {"ufdr_sha256": sha}
        audit(ctx.conn, ctx.usuario, "fotos_importar", str(p.fonte_id), json.dumps(out, ensure_ascii=False))
        return out


# ─── Membros dos grupos pelo banco do WhatsApp (v28) ─────────────────────────


class ParamsMembros(BaseModel):
    fonte_id: int = Field(title="Fonte", ge=1)


@registrar
class CompletarMembros(Operacao):
    nome = "completar_membros"
    titulo = "Completar membros dos grupos"
    descricao = (
        "Relê o banco do WhatsApp dentro do relatório UFDR da fonte (sem alterá-lo) e completa os membros dos "
        "grupos: quem saiu ou foi removido (com a data, no Android), quando cada um entrou (Android recente) e o "
        "dono do grupo. O relatório da extração só traz os membros atuais. Refazer substitui a leitura anterior; "
        "as mensagens da fonte não são alteradas."
    )
    Params = ParamsMembros
    Previa = resp.PreviaMembrosBanco
    Resultado = resp.ResultadoMembrosDaFonte
    tem_previa = True
    exclusiva = False

    def rotulo(self, p: ParamsMembros) -> str:
        return f"Membros dos grupos da fonte #{p.fonte_id}"

    def validar(self, p: ParamsMembros, conn: sqlite3.Connection) -> None:
        f = _fonte(conn, p.fonte_id)
        if f["tipo"] != "ufdr":
            raise ValueError("O banco do WhatsApp só é lido em fontes UFDR.")
        if not Path(f["caminho"]).is_file():
            raise ValueError(f"Relatório UFDR não encontrado em {f['caminho']} (o disco está conectado?).")

    def prever(self, p: ParamsMembros, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        import zipfile

        from kinsight.ingest import membros_whatsapp as mw
        from kinsight.ingest.ufdr import ler_relatorio

        f = _fonte(conn, p.fonte_id)
        res = mw.ResultadoMembros()
        with zipfile.ZipFile(f["caminho"]) as zf:
            grupos = mw.ler(zf, ler_relatorio(zf), res)
        n_grupos, n_ex = mw.prever(conn, p.fonte_id, grupos)
        anterior = json.loads(f["parametros"] or "{}").get("membros_banco") or {}
        return {
            "bancos": res.bancos,
            "grupos_banco": res.grupos_banco,
            "grupos": n_grupos,
            "ex_membros": n_ex,
            "lido_em": anterior.get("lido_em"),
        }

    def executar(self, ctx: Contexto, p: ParamsMembros) -> dict:
        import zipfile

        from kinsight.db import transaction
        from kinsight.ingest import membros_whatsapp as mw
        from kinsight.ingest.ufdr import ler_relatorio

        conn, f = ctx.conn, _fonte(ctx.conn, p.fonte_id)
        ctx.etapa("Conferindo o SHA-256 do UFDR")
        sha = sha256_arquivo(f["caminho"])
        if f["sha256"] and sha.lower() != f["sha256"].lower():
            raise ValueError(f"O arquivo em {f['caminho']} não é o UFDR importado nesta fonte (SHA-256 diferente).")
        ctx.verificar_cancelamento()
        ctx.etapa("Lendo o relatório e o banco do WhatsApp")
        with zipfile.ZipFile(f["caminho"]) as zf:
            rel = ler_relatorio(zf)
            ctx.verificar_cancelamento()
            with transaction(conn):
                r = mw.completar(conn, zf, rel, p.fonte_id)
        _log_membros(ctx, r.__dict__)
        out = r.__dict__ | {"ufdr_sha256": sha}
        audit(conn, ctx.usuario, "membros_completar", str(p.fonte_id), json.dumps(out, ensure_ascii=False))
        conn.commit()
        return out


# ─── Respostas (QuotedMessageData / msgstore) de uma fonte UFDR já importada ─


class ParamsRespostas(BaseModel):
    fonte_id: int = Field(title="Fonte", ge=1)


@registrar
class CompletarRespostas(Operacao):
    nome = "completar_respostas"
    titulo = "Completar respostas das mensagens"
    descricao = (
        "Relê apenas os vínculos de resposta (QuotedMessageData / ReplyMessageData) no report.xml do UFDR e, se "
        "necessário, no banco do WhatsApp (msgstore.db / ChatStorage.sqlite). Atualiza somente os campos de "
        "resposta das mensagens, sem alterar anexos nem extrações (OCR, visão, PDF, rostos)."
    )
    Params = ParamsRespostas
    Previa = resp.PreviaRespostasUfdr
    Resultado = resp.ResultadoRespostasUfdr
    tem_previa = True
    exclusiva = False

    def rotulo(self, p: ParamsRespostas) -> str:
        return f"Respostas da fonte #{p.fonte_id}"

    def validar(self, p: ParamsRespostas, conn: sqlite3.Connection) -> None:
        f = _fonte(conn, p.fonte_id)
        if f["tipo"] != "ufdr":
            raise ValueError("Os vínculos de resposta só são relidos em fontes UFDR.")
        if not Path(f["caminho"]).is_file():
            raise ValueError(f"Relatório UFDR não encontrado em {f['caminho']} (o disco está conectado?).")

    def prever(self, p: ParamsRespostas, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        import zipfile

        from kinsight.ingest import respostas_ufdr as ru
        from kinsight.ingest.ufdr import ler_relatorio

        f = _fonte(conn, p.fonte_id)
        with zipfile.ZipFile(f["caminho"]) as zf:
            return ru.prever(conn, p.fonte_id, zf, ler_relatorio(zf))

    def executar(self, ctx: Contexto, p: ParamsRespostas) -> dict:
        import zipfile

        from kinsight.ingest import respostas_ufdr as ru
        from kinsight.ingest.ufdr import ler_relatorio

        conn, f = ctx.conn, _fonte(ctx.conn, p.fonte_id)
        ctx.etapa("Conferindo o SHA-256 do UFDR")
        sha = sha256_arquivo(f["caminho"])
        if f["sha256"] and sha.lower() != f["sha256"].lower():
            raise ValueError(f"O arquivo em {f['caminho']} não é o UFDR importado nesta fonte (SHA-256 diferente).")
        ctx.verificar_cancelamento()
        ctx.etapa("Lendo os vínculos de resposta no UFDR")
        with zipfile.ZipFile(f["caminho"]) as zf:
            rel = ler_relatorio(zf)
            ctx.verificar_cancelamento()
            with transaction(conn):
                r = ru.completar(conn, zf, rel, p.fonte_id)
        ctx.log(
            f"{r.resolvidas} respostas resolvidas"
            + (f" · {r.sem_alvo} sem a mensagem citada no relatório" if r.sem_alvo else "")
            + f" · {r.atualizadas} mensagens atualizadas"
            + (f" · banco: {r.banco}" if r.banco else "")
        )
        out = r.__dict__ | {"ufdr_sha256": sha}
        audit(conn, ctx.usuario, "respostas_completar", str(p.fonte_id), json.dumps(out, ensure_ascii=False))
        conn.commit()
        return out


# ─── E-mails do aparelho (UFDR) ───────────────────────────────────────────────


class ParamsEmailsUfdr(BaseModel):
    fonte_id: int = Field(title="Fonte", ge=1)


@registrar
class ImportarEmailsUfdr(Operacao):
    nome = "importar_emails_ufdr"
    titulo = "Ler e-mails do UFDR"
    descricao = (
        "Relê o relatório UFDR da fonte (sem alterá-lo) e grava os e-mails do aparelho (Gmail, Outlook, Mail do "
        "iPhone) no leitor de e-mails: pasta, categoria, situação (lido) e anexos que o relatório traz. O relatório "
        "não tem o arquivo .eml nem o Message-ID: o corpo (HTML) fica guardado com o SHA-256 e o fio só pode sair do "
        "assunto e dos participantes. Entram numa conta própria (e-mail do celular), separada do provedor: o mesmo "
        "e-mail visto pelo aparelho e pelo Google ou pela Apple são provas diferentes. Refazer atualiza os "
        "e-mails já lidos; as demais mensagens da fonte não são alteradas."
    )
    Params = ParamsEmailsUfdr
    Previa = resp.PreviaEmailsUfdr
    Resultado = resp.ResultadoEmailsUfdr
    tem_previa = True

    def rotulo(self, p: ParamsEmailsUfdr) -> str:
        return f"E-mails do UFDR da fonte #{p.fonte_id}"

    def validar(self, p: ParamsEmailsUfdr, conn: sqlite3.Connection) -> None:
        f = _fonte(conn, p.fonte_id)
        if f["tipo"] != "ufdr":
            raise ValueError("Os e-mails do aparelho só são lidos em fontes UFDR.")
        if not Path(f["caminho"]).is_file():
            raise ValueError(f"Relatório UFDR não encontrado em {f['caminho']} (o disco está conectado?).")

    def prever(self, p: ParamsEmailsUfdr, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        import zipfile

        from kinsight.ingest.ufdr import ler_relatorio

        f = _fonte(conn, p.fonte_id)
        with zipfile.ZipFile(f["caminho"]) as zf:
            rel = ler_relatorio(zf)
        return {
            "no_relatorio": rel.modelos_por_tipo.get("Email", 0),
            "ja_importados": conn.execute(
                "SELECT count(*) FROM audios WHERE fonte_id = ? AND app = 'email' AND origem = 'ufdr'", (p.fonte_id,)
            ).fetchone()[0],
        }

    def executar(self, ctx: Contexto, p: ParamsEmailsUfdr) -> dict:
        import zipfile
        from zoneinfo import ZoneInfo

        from kinsight.db import transaction
        from kinsight.emails.fios import montar_fios
        from kinsight.ingest import atualizar_ocorrencias
        from kinsight.ingest.ufdr import ler_relatorio, modelos
        from kinsight.ingest.ufdr_ingestao import ResultadoUfdr, _fechando, _Gravador
        from kinsight.nomes import atualizar_nomes

        conn, f = ctx.conn, _fonte(ctx.conn, p.fonte_id)
        ctx.etapa("Conferindo o SHA-256 do UFDR")
        sha = sha256_arquivo(f["caminho"])
        if f["sha256"] and sha.lower() != f["sha256"].lower():
            raise ValueError(f"O arquivo em {f['caminho']} não é o UFDR importado nesta fonte (SHA-256 diferente).")
        ctx.verificar_cancelamento()
        ctx.etapa("Lendo o relatório")
        res = ResultadoUfdr()
        with zipfile.ZipFile(f["caminho"]) as zf:
            rel = ler_relatorio(zf)
            total = rel.modelos_por_tipo.get("Email", 0)
            ctx.etapa("Gravando os e-mails", total)
            pasta = ctx.caso.pasta / "midia" / f"f{p.fonte_id}"
            g = _Gravador(conn, p.fonte_id, zf, rel, pasta, ZoneInfo(ctx.config.timezone), res)
            n = 0
            # Transação única: se falhar ou for cancelada, nada fica gravado no banco.
            with transaction(conn), _fechando(g.tars):
                for m in modelos(zf, {"Email"}):
                    g.email(m)
                    n += 1
                    if n % 50 == 0:
                        ctx.progresso(n, total)
                montar_fios(conn)
                atualizar_ocorrencias(conn)
                atualizar_nomes(conn)
                conn.execute(
                    "UPDATE fontes SET itens = (SELECT count(*) FROM audios WHERE fonte_id = ?), atualizado_em = ? "
                    "WHERE id = ?",
                    (p.fonte_id, now_iso(), p.fonte_id),
                )
        ctx.log(
            f"{res.emails} e-mails gravados de {total} no relatório · {res.emails_sem_corpo} sem corpo "
            f"(só cabeçalho ou trecho) · {res.vazias} registros sem conteúdo"
        )
        out = {
            "no_relatorio": total,
            "emails": res.emails,
            "sem_corpo": res.emails_sem_corpo,
            "sem_conteudo": res.vazias,
            "anexos": res.anexos,
            "anexos_localizados": res.anexos_localizados,
            "anexos_hash_divergente": res.anexos_hash_divergente,
            "ufdr_sha256": sha,
        }
        audit(conn, ctx.usuario, "emails_ufdr", str(p.fonte_id), json.dumps(out, ensure_ascii=False))
        conn.commit()
        ctx.etapa("Cruzando as fontes do caso")
        from kinsight.tarefas.operacoes.importacao import _cruzar_fontes

        _cruzar_fontes(ctx)
        return out


# ─── Arquivos do aparelho sem conversa (UFDR) ────────────────────────────────


class ParamsArquivosAparelho(BaseModel):
    fonte_id: int = Field(title="Fonte", ge=1)


@registrar
class ImportarArquivosAparelho(Operacao):
    nome = "importar_arquivos_aparelho"
    titulo = "Importar arquivos do aparelho sem conversa"
    descricao = (
        "Relê o relatório UFDR da fonte (sem alterá-lo) e importa as fotos, vídeos, áudios e documentos das "
        "pastas do usuário (mídia do WhatsApp, câmera, capturas de tela, downloads, documentos) que não são "
        "anexo de nenhuma mensagem. Entram separados das conversas, um grupo por pasta, copiados e "
        "conferidos pelo SHA-256 do relatório. Cache e recursos de aplicativos ficam de fora e só são "
        "contados. As mensagens da fonte não são alteradas."
    )
    Params = ParamsArquivosAparelho
    Previa = resp.PreviaArquivosAparelho
    Resultado = resp.ResultadoArquivosDaFonte
    tem_previa = True
    formatos_depois = "novos"

    def rotulo(self, p: ParamsArquivosAparelho) -> str:
        return f"Arquivos do aparelho da fonte #{p.fonte_id}"

    def validar(self, p: ParamsArquivosAparelho, conn: sqlite3.Connection) -> None:
        f = _fonte(conn, p.fonte_id)
        if f["tipo"] != "ufdr":
            raise ValueError("Arquivos do aparelho só existem em fontes UFDR.")
        if not Path(f["caminho"]).is_file():
            raise ValueError(f"Relatório UFDR não encontrado em {f['caminho']} (o disco está conectado?).")

    def prever(self, p: ParamsArquivosAparelho, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        import zipfile

        from kinsight.ingest.arquivos_aparelho import prever
        from kinsight.ingest.ufdr import ler_relatorio

        f = _fonte(conn, p.fonte_id)
        with zipfile.ZipFile(f["caminho"]) as zf:
            r = prever(conn, ler_relatorio(zf), set(zf.namelist()), p.fonte_id)
        r["ja_importados"] = conn.execute(
            "SELECT count(*) FROM audios WHERE fonte_id = ? AND app = 'aparelho'", (p.fonte_id,)
        ).fetchone()[0]
        return r

    def executar(self, ctx: Contexto, p: ParamsArquivosAparelho) -> dict:
        import zipfile
        from zoneinfo import ZoneInfo

        from kinsight.db import transaction
        from kinsight.ingest import atualizar_ocorrencias, calcular_sessoes
        from kinsight.ingest.arquivos_aparelho import gravar
        from kinsight.ingest.ufdr import ler_relatorio
        from kinsight.ingest.ufdr_ingestao import conteudo_tars, copiar_do_zip
        from kinsight.nomes import atualizar_nomes

        conn, f = ctx.conn, _fonte(ctx.conn, p.fonte_id)
        ctx.etapa("Conferindo o SHA-256 do UFDR")
        sha = sha256_arquivo(f["caminho"])
        if f["sha256"] and sha.lower() != f["sha256"].lower():
            raise ValueError(f"O arquivo em {f['caminho']} não é o UFDR importado nesta fonte (SHA-256 diferente).")
        ctx.verificar_cancelamento()
        ctx.etapa("Lendo o relatório")
        with zipfile.ZipFile(f["caminho"]) as zf:
            rel = ler_relatorio(zf)
            ctx.etapa("Copiando e gravando os arquivos")
            pasta = ctx.caso.pasta / "midia" / f"f{p.fonte_id}"
            # Transação única: se falhar ou for cancelada, nada fica gravado no banco.
            with transaction(conn), conteudo_tars(zf, rel, pasta) as tars:
                r = gravar(
                    conn,
                    zf,
                    rel,
                    fonte_id=p.fonte_id,
                    pasta_midia=pasta,
                    tz=ZoneInfo(ctx.config.timezone),
                    copiar=partial(copiar_do_zip, tars=tars),
                    progresso=ctx.contador(),
                )
                atualizar_ocorrencias(conn)
                calcular_sessoes(conn, ctx.config.sessao_gap_minutos)
                atualizar_nomes(conn)
                conn.execute(
                    "UPDATE fontes SET itens = (SELECT count(*) FROM audios WHERE fonte_id = ?), "
                    "atualizado_em = ? WHERE id = ?",
                    (p.fonte_id, now_iso(), p.fonte_id),
                )
        _registrar_arquivos(ctx, p.fonte_id, r.__dict__)
        conn.commit()
        return r.__dict__ | {"ufdr_sha256": sha}


# ─── Atividade do aparelho (v47) ──────────────────────────────────────────────


class ParamsAtividadeAparelho(BaseModel):
    fonte_id: int = Field(title="Fonte", ge=1)


@registrar
class ImportarAtividadeAparelho(Operacao):
    nome = "importar_atividade_aparelho"
    titulo = "Importar atividade do aparelho"
    descricao = (
        "Relê o relatório UFDR da fonte (sem alterá-lo) e grava os registros de uso do aparelho: ligar e desligar, "
        "abrir app, notificações, Bluetooth e tráfego de rede. Aparecem na página Atividade do aparelho e não "
        "entram nas contagens de mensagens nem na triagem da IA. Rodar de novo troca o que a fonte tinha."
    )
    Params = ParamsAtividadeAparelho
    Resultado = resp.ResultadoAtividadeAparelho
    exclusiva = False

    def rotulo(self, p: ParamsAtividadeAparelho) -> str:
        return f"Atividade do aparelho da fonte #{p.fonte_id}"

    def validar(self, p: ParamsAtividadeAparelho, conn: sqlite3.Connection) -> None:
        f = _fonte(conn, p.fonte_id)
        if f["tipo"] != "ufdr":
            raise ValueError("A atividade do aparelho vem do relatório UFDR.")
        if not Path(f["caminho"]).is_file():
            raise ValueError(f"Relatório UFDR não encontrado em {f['caminho']} (o disco está conectado?).")

    def executar(self, ctx: Contexto, p: ParamsAtividadeAparelho) -> dict:
        from kinsight.ingest.ufdr_ingestao.atividade import importar_de_ufdr

        f = _fonte(ctx.conn, p.fonte_id)
        ctx.etapa("Conferindo o SHA-256 do UFDR")
        sha = sha256_arquivo(f["caminho"])
        if f["sha256"] and sha.lower() != f["sha256"].lower():
            raise ValueError(f"O arquivo em {f['caminho']} não é o UFDR importado nesta fonte (SHA-256 diferente).")
        ctx.etapa("Lendo os registros de atividade do relatório")
        with transaction(ctx.conn):
            por_tipo = importar_de_ufdr(ctx.conn, f["caminho"], p.fonte_id, progresso=ctx.progresso)
        total = sum(por_tipo.values())
        ctx.log(
            f"{total} registros de atividade gravados" if total else "O relatório não traz registros de atividade",
            "info" if total else "aviso",
        )
        out = {"por_tipo": por_tipo, "total": total, "ufdr_sha256": sha}
        audit(
            ctx.conn, ctx.usuario, "atividade_aparelho_importar", str(p.fonte_id), json.dumps(out, ensure_ascii=False)
        )
        return out
