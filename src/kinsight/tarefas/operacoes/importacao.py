"""Importação das fontes do caso: relatório UFDR (Cellebrite). Apple e Google têm os seus módulos.

O que se acrescenta a uma fonte já importada fica em ``complementos``; reprocessar, exportar e remover fonte, em
``manutencao``."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from kinsight.api.respostas.operacoes import importacao as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit, now_iso
from kinsight.ingest import sha256_arquivo
from kinsight.tarefas.base import Contexto, Operacao, registrar
from kinsight.tarefas.operacoes.comum import _caminho, _fonte, ler_identificadores
from kinsight.versao import VERSAO_COMPLETA


def _exigir_rotulo(conn: sqlite3.Connection, rotulo: str | None, mesmo_arquivo: str) -> None:
    """Com outra fonte no caso, a nova precisa de rótulo (o mesmo arquivo de novo só atualiza a sua)."""
    if rotulo and rotulo.strip():
        return
    n = conn.execute("SELECT count(*) FROM fontes WHERE caminho != ?", (mesmo_arquivo,)).fetchone()[0]
    if n:
        raise ValueError(
            f'O caso já tem {n} fonte(s): dê um rótulo a esta (ex.: "Celular 2 — iPhone de '
            f'Fulano") para distinguir de onde vem cada item.'
        )


def _cruzar_fontes(ctx: Contexto) -> dict:
    """Liga as conversas vistas de mais de um aparelho e marca as mensagens repetidas entre as fontes."""
    from kinsight.db import transaction
    from kinsight.ingest.duplicatas import marcar_duplicatas

    ctx.etapa("Cruzando com as outras fontes do caso")
    with transaction(ctx.conn):
        r = marcar_duplicatas(ctx.conn)
    if r.conversas_ligadas or r.por_uid or r.por_sha or r.por_horario or r.por_entrega:
        ctx.log(
            f"Várias fontes: {r.conversas_ligadas} conversas ligadas (a mesma conversa vista de outro aparelho) · "
            f"{r.por_uid + r.por_sha + r.por_horario + r.por_entrega} itens repetidos marcados como duplicata, que "
            f"contam uma vez (mesmo identificador da mensagem: {r.por_uid}; mesmo arquivo em horário próximo: "
            f"{r.por_sha}; mesmo conteúdo no mesmo segundo: {r.por_horario}; "
            f"repetidos entre entregas da mesma conta do Google: {r.por_entrega})."
        )
    ler_identificadores(ctx)
    return r.__dict__


# ─── Importar relatório UFDR (Cellebrite) ────────────────────────────────────

ArquivoUfdr = Annotated[str, Field(json_schema_extra={"formato": "arquivo", "extensoes": [".ufdr", ".zip"]})]


class ParamsUfdr(BaseModel):
    ufdr: ArquivoUfdr = Field(title="Relatório UFDR", description="Relatório do Cellebrite (.ufdr).")
    rotulo: str | None = Field(
        default=None, max_length=120, title="Rótulo da fonte", description='Ex.: "Celular 1 — Moto G53".'
    )
    preencher_capa: bool = Field(
        default=True,
        title="Sugerir a capa",
        description="Preenche órgão e procedimento da capa do relatório com os dados do UFDR, só se estiverem vazios.",
    )
    arquivos_aparelho: bool = Field(
        default=False,
        title="Arquivos do aparelho sem conversa",
        description="Importa também as fotos, vídeos, áudios e documentos das pastas do usuário (mídia do WhatsApp, "
        "câmera, capturas de tela, downloads, documentos) que não são anexo de nenhuma mensagem. Entram "
        "separados das conversas, uma pasta por vez; cache e recursos de aplicativos ficam de fora e só "
        "são contados.",
    )
    calcular_hashes: bool = Field(
        default=True,
        title="Calcular hashes que faltam",
        description="Calcula SHA-256 e MD5 na mesma passada da importação para os arquivos sem hash no relatório.",
    )

    @field_validator("ufdr")
    @classmethod
    def _ufdr(cls, v: str) -> str:
        return _caminho(v, diretorio=False)


@registrar
class ImportarUfdr(Operacao):
    nome = "importar_ufdr"
    titulo = "Importar relatório UFDR"
    descricao = (
        "Lê o relatório do Cellebrite (.ufdr) sem alterá-lo: aparelho, contas, conversas, mensagens de "
        "texto, áudios, imagens, vídeos, documentos, ligações e contatos. Os arquivos das mensagens são "
        "copiados para a pasta do caso e conferidos pelo SHA-256 do relatório."
    )
    Params = ParamsUfdr
    Previa = resp.PreviaUfdr
    Resultado = resp.ResultadoUfdr
    tem_previa = True
    formatos_depois = "novos"

    def rotulo(self, p: ParamsUfdr) -> str:
        return f"Importar {Path(p.ufdr).name}"

    def validar(self, p: ParamsUfdr, conn: sqlite3.Connection) -> None:
        from kinsight.ingest.ufdr_ingestao import validar_ufdr

        validar_ufdr(p.ufdr)
        _exigir_rotulo(conn, p.rotulo, p.ufdr)

    def prever(self, p: ParamsUfdr, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.ingest.ufdr_ingestao import resumo_ufdr

        r = resumo_ufdr(p.ufdr, conn)
        pasta = Path(conn.execute("PRAGMA database_list").fetchone()[2]).parent
        livre = shutil.disk_usage(pasta).free
        r["estimativa"]["livre_bytes"] = livre
        if r["estimativa"]["copia_bytes"] > livre * 0.9:
            r["avisos"].insert(
                0,
                f"Pode faltar espaço: a cópia das mídias ocupa até "
                f"{r['estimativa']['copia_bytes'] / 1e9:.1f} GB e há {livre / 1e9:.1f} GB livres "
                f"no disco do caso.",
            )
        return r

    def executar(self, ctx: Contexto, p: ParamsUfdr) -> dict:
        from kinsight.casos import salvar_config
        from kinsight.ingest.ufdr_ingestao import ingerir_ufdr, sugestao_capa

        conn, cc = ctx.conn, ctx.config
        ctx.etapa("Calculando o SHA-256 do UFDR")
        sha = sha256_arquivo(p.ufdr)
        ctx.log(f"SHA-256 do UFDR: {sha}")
        ctx.verificar_cancelamento()
        parametros = json.dumps(
            {"timezone": cc.timezone, "sessao_gap_minutos": cc.sessao_gap_minutos, "versao": VERSAO_COMPLETA},
            ensure_ascii=False,
        )
        existente = conn.execute("SELECT id FROM fontes WHERE sha256 = ?", (sha,)).fetchone()
        if existente:
            fonte_id = existente["id"]
            ctx.log(f"Mesmo arquivo já importado (fonte #{fonte_id}); os itens serão atualizados.", "aviso")
            conn.execute(
                "UPDATE fontes SET caminho=?, parametros=?, rotulo=coalesce(?, rotulo) WHERE id=?",
                (p.ufdr, parametros, p.rotulo, fonte_id),
            )
        else:
            fonte_id = conn.execute(
                "INSERT INTO fontes(tipo, rotulo, caminho, sha256, tamanho, parametros, importado_em, importado_por) "
                "VALUES ('ufdr',?,?,?,?,?,?,?)",
                (p.rotulo, p.ufdr, sha, Path(p.ufdr).stat().st_size, parametros, now_iso(), ctx.usuario),
            ).lastrowid
        pasta = ctx.caso.pasta / "midia" / f"f{fonte_id}"
        ctx.etapa("Lendo o relatório e gravando mensagens, ligações e contatos")
        # Transação única no banco: se falhar ou for cancelada, nada (nem a fonte nova) fica gravado.
        res, rel = ingerir_ufdr(
            conn,
            p.ufdr,
            fonte_id=fonte_id,
            pasta_midia=pasta,
            timezone=cc.timezone,
            gap_sessao_min=cc.sessao_gap_minutos,
            progresso=ctx.contador(),
            arquivos_aparelho=p.arquivos_aparelho,
            calcular_hashes=p.calcular_hashes,
        )
        tipos = " · ".join(f"{v} {k}" for k, v in sorted(res.por_tipo.items(), key=lambda x: -x[1]))
        ctx.log(
            f"{res.mensagens} mensagens e {res.ligacoes} ligações em {res.conversas} conversas "
            f"({res.contas} contas) · {res.contatos} contatos" + (f" · {res.emails} e-mails" if res.emails else "")
        )
        ctx.log(f"Por tipo: {tipos}")
        ctx.log(
            f"Arquivos: {res.anexos_localizados} de {res.anexos} anexos localizados no relatório e copiados; "
            f"{res.anexos_hash_divergente} com SHA-256 divergente",
            "aviso" if res.anexos_hash_divergente else "info",
        )
        if res.fotos_perfil:
            ctx.log(
                f"{res.fotos_perfil} fotos de perfil do WhatsApp (em cache no aparelho) copiadas"
                + (f"; {res.fotos_hash_divergente} com SHA-256 divergente" if res.fotos_hash_divergente else ""),
                "aviso" if res.fotos_hash_divergente else "info",
            )
        for app, n in res.genie_ignoradas.items():
            ctx.log(f"{app}: {n} mensagens do decodificador genérico (Genie) ignoradas (cobertas pelo nativo).")
        if res.genie_repetidas:
            ctx.log(f"{res.genie_repetidas} mensagens repetidas entre agrupamentos do Genie descartadas.")
        if res.sem_horario:
            ctx.log(f"{res.sem_horario} itens sem horário no relatório.", "aviso")
        if res.arquivos_aparelho is not None:
            _registrar_arquivos(ctx, fonte_id, res.arquivos_aparelho)
        if res.membros_banco:
            _log_membros(ctx, res.membros_banco)
        out = {"fonte_id": fonte_id, "ufdr_sha256": sha, "pasta_midia": str(pasta), "ingestao": res.__dict__}
        out["cruzamento"] = _cruzar_fontes(ctx)
        if p.preencher_capa:
            sug = {k: v for k, v in sugestao_capa(rel.caso).items() if not getattr(cc, k)}
            if sug:
                salvar_config(conn, cc.model_copy(update=sug))
                audit(
                    conn,
                    ctx.usuario,
                    "caso_configurar",
                    ctx.caso.slug,
                    json.dumps(sug | {"origem": f"UFDR (fonte #{fonte_id})"}, ensure_ascii=False),
                )
                ctx.log("Capa do relatório preenchida pelo UFDR: " + "; ".join(f"{k} = {v}" for k, v in sug.items()))
                out["capa"] = sug
        return out


# ─── Usadas também pelas operações de complementos.py ────────────────────────


def _log_membros(ctx: Contexto, r: dict) -> None:
    if not r["bancos"]:
        for a in r["avisos"]:
            ctx.log(a, "aviso")
        return
    ctx.log(
        f"Membros dos grupos pelo banco do WhatsApp ({', '.join(r['bancos'])}): {r['grupos']} grupos do caso · "
        f"{r['ex_membros']} ex-membros (saíram ou foram removidos; {r['ex_no_relatorio']} deles o relatório "
        f"listava como participantes) · {r['atuais_novos']} membros atuais que o relatório não listava · "
        f"{r['com_entrada']} com data de entrada · {r['donos']} donos de grupo"
        + (f" · {r['sem_telefone']} só pelo LID, sem telefone no banco (não entram)" if r["sem_telefone"] else "")
    )


def _registrar_arquivos(ctx: Contexto, fonte_id: int, r: dict) -> None:
    """Log, registro na fonte (para a metodologia do relatório) e auditoria da importação dos arquivos soltos."""
    from kinsight.ingest.arquivos_aparelho import REGRAS

    conn = ctx.conn
    pastas = " · ".join(f"{k}: {v}" for k, v in sorted(r["por_pasta"].items(), key=lambda x: -x[1]))
    ctx.log(
        f"Arquivos do aparelho sem conversa: {r['incluidos']} incluídos ({r['copiados']} copiados"
        + (f", {r['hash_divergente']} com SHA-256 divergente" if r["hash_divergente"] else "")
        + (f", {r['apagados']} apagados" if r["apagados"] else "")
        + ")"
        + (f" — {pastas}" if pastas else ""),
        "aviso" if r["hash_divergente"] else "info",
    )
    fora = " · ".join(f"{v} {k}" for k, v in r["fora"].items())
    ctx.log(
        f"De {r['no_relatorio']} arquivos no relatório, {r['em_mensagens']} já são anexo de mensagem"
        + (f"; ficaram de fora: {fora}" if fora else "")
        + "."
    )
    registro = {"regras": REGRAS, "importado_em": now_iso(), "importado_por": ctx.usuario} | r
    f = _fonte(conn, fonte_id)
    par = json.loads(f["parametros"] or "{}")
    par["arquivos_aparelho"] = registro
    conn.execute(
        "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
        (json.dumps(par, ensure_ascii=False), now_iso(), fonte_id),
    )
    audit(conn, ctx.usuario, "arquivos_aparelho_importar", str(fonte_id), json.dumps(registro, ensure_ascii=False))
