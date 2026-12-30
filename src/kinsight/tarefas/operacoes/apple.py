"""Retorno telemático da Apple (iCloud): inventário dos zips como fonte do caso.

Os zips ficam onde estão (são a prova: 122 GB não se duplicam); aqui cada alvo vira uma fonte e cada zip, uma linha
de ``fonte_arquivos`` com o SHA-256 conferido. Itens (e-mail, fotos, notas…) vêm nas etapas seguintes."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import replace
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator

from kinsight.api.respostas.operacoes import apple as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit, now_iso
from kinsight.hashes import sha256_hex
from kinsight.ingest.apple import grupos, registrar, varrer
from kinsight.ingest.apple.itens import ler_itens
from kinsight.ingest.apple.itens.backup_icloud import _estado_do_drive, previa_backup
from kinsight.ingest.apple.nomes import DEMAIS, ROTULOS_GRUPO, grupo_da_categoria, grupos_do_tipo
from kinsight.midia.legivel import decodificador_disponivel
from kinsight.tarefas.base import Contexto, Operacao
from kinsight.tarefas.base import registrar as registrar_operacao
from kinsight.tarefas.operacoes.comum import Diretorio, _caminho, _fonte
from kinsight.tarefas.operacoes.importacao import _cruzar_fontes
from kinsight.versao import VERSAO_COMPLETA

_BLOCO = 1024 * 1024
_AMOSTRA = 64 * _BLOCO  # quanto do primeiro zip se lê para medir a vazão do disco


class ParamsApple(BaseModel):
    pasta: Diretorio = Field(
        title="Pasta do retorno da Apple",
        description="Pasta com os zips (<alvo>-<CATEGORIA>-<id>.zip). Precisa estar visível para o servidor "
        "(no Docker, montada no contêiner).",
    )
    alvos: list[str] = Field(
        default_factory=list,
        title="Alvos",
        description="Prefixos numéricos das contas a importar (ex.: 1234567). Vazio: todos os que houver na pasta.",
    )
    rotulo: str | None = Field(
        default=None,
        max_length=120,
        title="Rótulo",
        description='Prefixo do rótulo de cada fonte (ex.: "Apreensão 1"). Sem ele: "Apple <alvo> — <Apple ID>".',
    )
    reconferir: bool = Field(
        default=False,
        title="Reconferir o SHA-256",
        description="Relê os zips já cadastrados e compara com o hash guardado. Divergência não sobrescreve nada.",
    )

    itens: bool = Field(
        default=True,
        title="Ler os itens",
        description="Depois de conferir os zips, lê o que foi marcado para agora, no lugar. Desligue para só conferir "
        "e cadastrar os zips.",
    )

    fotos: Literal["agora", "depois"] = Field(
        default="agora",
        title="Fotos e vídeos",
        description="A fototeca do iCloud (dezenas de GB). Depois: os zips ficam só cadastrados, sem SHA-256 nem "
        "itens, e podem ser importados mais tarde, até de outra pasta.",
    )

    demais: Literal["agora", "depois"] = Field(
        default="agora",
        title="Demais dados",
        description="E-mails, notas, calendário, contatos, FaceTime, iCloud Drive, mídias do WhatsApp e os registros "
        "da Apple. Depois: os zips ficam só cadastrados, sem SHA-256 nem itens.",
    )

    drive: bool = Field(
        default=True,
        title="Ler o iCloud Drive",
        description="Os arquivos do Drive (documentos, fotos, vídeos), um item por arquivo, lidos no lugar.",
    )
    calcular_hashes: bool = Field(
        default=True,
        title="Calcular hashes que faltam",
        description="Calcula também o MD5 na mesma passada da leitura dos zips (o SHA-256 já é sempre calculado).",
    )

    whatsapp: bool = Field(
        default=True,
        title="Ler as mídias do WhatsApp",
        description="As mídias do backup do WhatsApp no Drive (áudios, imagens, vídeos, documentos), em conversas "
        "reconstruídas pelo caminho: o banco de mensagens do backup é cifrado e não é lido.",
    )

    miniaturas: bool = Field(
        default=True,
        title="Miniaturas sem mídia",
        description="Miniatura cuja mídia não está no backup vira um item (prova de que a mídia existiu).",
    )

    backup: Literal["agora", "depois"] = Field(
        default="agora",
        title="Backup do aparelho",
        description="O backup do iCloud (BACKUP): mídias do WhatsApp nas conversas reconstruídas pelo caminho e "
        "documentos do usuário. Depois: os zips ficam só cadastrados, sem SHA-256 nem itens.",
    )

    backup_documentos: bool = Field(
        default=True,
        title="Documentos do backup",
        description="PDF, Office, vídeo e áudio das pastas do aparelho (Documents/…), uma conversa 'arquivos' por "
        "pasta.",
    )

    backup_miniaturas: bool = Field(
        default=False,
        title="Miniaturas sem mídia do backup",
        description="Miniatura do backup sem a mídia em lugar nenhum vira item. Desligado: num retorno podem ser "
        "dezenas de milhares de imagens de ~1,5 KB. Não muda o que o Drive já registrou.",
    )

    telefone_whatsapp: str | None = Field(
        default=None,
        max_length=20,
        title="Telefone do WhatsApp",
        description="Telefone (só dígitos) da conta do WhatsApp dos itens do backup. Vazio: o que o Drive do mesmo "
        "alvo trouxe, se for um só.",
    )

    @field_validator("fotos", "backup", "demais", mode="before")
    @classmethod
    def _quando(cls, v):
        # o bool antigo continua aceito (CLI, tarefas guardadas)
        return ("agora" if v else "depois") if isinstance(v, bool) else v

    def adiada(self, categoria: str) -> bool:
        """A categoria é de um grupo deixado para depois?"""
        grupo = grupo_da_categoria("apple_telematico", categoria)
        return grupo is not None and getattr(self, grupo) == "depois"

    @field_validator("pasta")
    @classmethod
    def _pasta(cls, v: str) -> str:
        try:
            return _caminho(v, diretorio=True)
        except ValueError as e:
            raise ValueError(f"{e}. Se o servidor roda em contêiner, a pasta precisa estar montada nele.") from e

    @field_validator("alvos")
    @classmethod
    def _alvos(cls, v: list[str]) -> list[str]:
        v = sorted({a.strip() for a in v if a and a.strip()})
        ruins = [a for a in v if not a.isdigit()]
        if ruins:
            raise ValueError(f"Alvo é o número que abre o nome do zip (ex.: 1234567); recebi: {', '.join(ruins)}")
        return v


def _fonte_do_alvo(conn: sqlite3.Connection, pasta: str, alvo: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM fontes WHERE tipo = 'apple_telematico' AND caminho = ? "
        "AND json_extract(parametros, '$.alvo') = ?",
        (pasta, alvo),
    ).fetchone()


def _previa_backup(conn: sqlite3.Connection, a, f) -> dict | None:
    """Prévia do BACKUP pelo manifesto, em segundos; sem o Drive já lido, sem a conta de "já está no Drive"."""
    caminhos = [z.caminho for z in a.zips if z.categoria == "BACKUP" and not z.erro]
    if not caminhos:
        return None
    return previa_backup(caminhos, _estado_do_drive(conn, f["id"]) if f else None)


def _cadastro(conn: sqlite3.Connection, fonte_id: int) -> dict[str, sqlite3.Row]:
    return {r["zip_nome"]: r for r in conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ?", (fonte_id,))}


def _medir_vazao(caminho: str) -> int | None:
    """Bytes por segundo lendo o começo do zip. Só vale com amostra grande: o primeiro zip costuma ser o ACCOUNT, de
    poucos KB, e a medida dele daria um disco de 0 MB/s (por isso se mede no maior zip a ler)."""
    try:
        if os.path.getsize(caminho) < _AMOSTRA:
            return None
        t = time.monotonic()
        with open(caminho, "rb") as f:
            lido = len(f.read(_AMOSTRA))
        dt = time.monotonic() - t
        return int(lido / dt) if lido and dt > 0 else None
    except OSError:
        return None


def _rotulo(prefixo: str | None, alvo: str, apple_id: str | None) -> str:
    base = f"Apple {alvo}" + (f" — {apple_id}" if apple_id else "")
    return f"{prefixo.strip()} — {base}" if prefixo and prefixo.strip() else base


def _falta_demais(conn: sqlite3.Connection, pasta: str, alvo: str, zips) -> bool:
    f = _fonte_do_alvo(conn, pasta, alvo)
    na_pasta = any(grupo_da_categoria("apple_telematico", z.categoria) == DEMAIS for z in zips)
    return grupos.demais_pendente(conn, f["id"] if f else None, na_pasta)


def _ler_itens(ctx: Contexto, fonte_id: int, p) -> dict:
    """Lê os itens de uma fonte e conta no log; zip que não confere com o cadastro vira aviso, não erro."""
    ctx.etapa("Lendo e-mails, notas, calendário, contatos e FaceTime")
    # grupo "depois" não é lido, nem por quem pediu para ler tudo
    quer = {
        g: getattr(p, g, True) in (True, "agora") and grupos.estado(ctx.conn, fonte_id, g) != "depois"
        for g in grupos_do_tipo("apple_telematico")
    }
    r = ler_itens(
        ctx.conn,
        fonte_id,
        tz=ZoneInfo(ctx.config.timezone),
        gap_min=ctx.config.sessao_gap_minutos,
        pequenas=quer[DEMAIS],
        fotos=quer["fotos"],
        drive=quer[DEMAIS] and p.drive,
        whatsapp=quer[DEMAIS] and p.whatsapp,
        miniaturas=p.miniaturas,
        backup=quer["backup"],
        backup_documentos=p.backup_documentos,
        backup_miniaturas=p.backup_miniaturas,
        telefone_whatsapp=p.telefone_whatsapp,
        calcular_hashes=getattr(p, "calcular_hashes", True),
        progresso=ctx.progresso,
        log=ctx.log,
    )
    ctx.log(
        f"Fonte #{fonte_id}: {r.emails} e-mails ({r.emails_lixeira} na lixeira, {r.emails_anexos} anexos abríveis), "
        f"{r.notas} notas, {r.eventos} eventos, "
        f"{r.contatos} contatos, {r.ligacoes} convites do FaceTime"
        + (f"; {r.consultas_ids} consultas de capacidade do FaceTime não viraram item" if r.consultas_ids else "")
    )
    if r.fotos or r.videos:
        ctx.log(
            f"Fotos do iCloud: {r.fotos} fotos ({r.heic} HEIC) e {r.videos} vídeos; "
            f"{r.fotos_apagadas} apagadas recentemente, "
            f"{r.fotos_expurgadas} expurgadas; {r.registros_sem_arquivo} fichas sem arquivo, "
            f"{r.arquivos_sem_registro} arquivos sem ficha"
        )
    if r.drive_arquivos:
        ctx.log(f"iCloud Drive: {r.drive_arquivos} arquivos ({r.drive_ignorados} ignorados: lixo do sistema)")
    if r.whatsapp_itens or r.miniaturas_sem_midia or r.enc_cifrados:
        ctx.log(
            f"WhatsApp (backup no iCloud): {r.whatsapp_itens} mídias ({r.whatsapp_audios} áudios) em "
            f"{r.whatsapp_conversas} conversas reconstruídas pelo caminho; {r.miniaturas_sem_midia} miniaturas sem a "
            f"mídia; {r.enc_cifrados} arquivos cifrados (.enc), sem chave: o banco de mensagens não foi lido",
            "aviso" if r.enc_cifrados else "info",
        )
    if r.backup_fichas:
        ctx.log(
            f"Backup do iCloud: {r.backup_membros} arquivos, {r.backup_fichas} fichas no manifesto "
            f"({r.backup_sem_ficha} arquivos sem ficha, {r.backup_ficha_sem_membro} fichas sem arquivo); "
            f"{r.backup_itens} mídias novas do WhatsApp ({r.backup_audios} áudios), {r.backup_ja_no_drive} já estavam "
            f"no Drive, {r.backup_repetidos} repetidas no backup, {r.backup_documentos} documentos; "
            f"{r.backup_miniaturas_sem_midia} miniaturas sem mídia ({r.backup_miniaturas_itens} viraram item); "
            f"{r.backup_perfil} fotos de perfil e {r.backup_status_miniaturas} miniaturas de status só no inventário; "
            f"{r.backup_apps} aplicativos pelos plists"
        )
    for a in r.avisos:
        ctx.log(a, "aviso")
    for g, lido in quer.items():
        if lido:
            grupos.marcar_lido(ctx.conn, fonte_id, g, r.recusados)
    ctx.conn.commit()
    return r.como_dict()


@registrar_operacao
class ImportarApple(Operacao):
    nome = "importar_apple"
    titulo = "Importar retorno da Apple (iCloud)"
    descricao = (
        "Cadastra os zips do retorno telemático da Apple como fonte do caso, uma por conta (alvo): confere o "
        "SHA-256 de cada zip e mostra o que há em cada categoria. Nada é copiado nem extraído; mensagens, "
        "e-mails e fotos entram em etapas seguintes."
    )
    Params = ParamsApple
    Previa = resp.PreviaApple
    Resultado = resp.ResultadoApple
    tem_previa = True
    formatos_depois = "novos"

    def rotulo(self, p: ParamsApple) -> str:
        return f"Importar retorno da Apple ({Path(p.pasta).name})"

    def validar(self, p: ParamsApple, conn: sqlite3.Connection) -> None:
        if not os.access(p.pasta, os.R_OK | os.X_OK):
            raise ValueError(f"Sem permissão para ler a pasta {p.pasta}.")
        inv = varrer(p.pasta, p.alvos)
        if not inv.alvos:
            quais = f" dos alvos {', '.join(p.alvos)}" if p.alvos else ""
            raise ValueError(
                f"Nenhum zip do retorno da Apple{quais} em {p.pasta} (nome esperado: <alvo>-<CATEGORIA>-<id>.zip)."
            )
        if (
            p.backup == "agora"
            and p.demais == "depois"
            and any(
                any(z.categoria == "BACKUP" for z in a.zips) and _falta_demais(conn, inv.pasta, alvo, a.zips)
                for alvo, a in inv.alvos.items()
            )
        ):
            raise ValueError(grupos.BACKUP_EXIGE_DEMAIS)
        if p.telefone_whatsapp and len(inv.alvos) > 1:
            raise ValueError(
                "O telefone do WhatsApp vale para um alvo só: escolha o alvo (--alvo) ou deixe vazio para usar o do "
                "Drive."
            )

    def prever(self, p: ParamsApple, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        inv = varrer(p.pasta, p.alvos)
        alvos, a_ler, maior, maior_caminho = [], 0, 0, None
        tipo = "apple_telematico"
        for alvo, a in inv.alvos.items():
            f = _fonte_do_alvo(conn, inv.pasta, alvo)
            cad = _cadastro(conn, f["id"]) if f else {}
            for z in a.zips:
                c = cad.get(z.nome)
                if p.adiada(z.categoria):
                    continue
                if not z.erro and (p.reconferir or not (c and c["sha256"] and c["tamanho"] == z.tamanho)):
                    a_ler += z.tamanho
                    if z.tamanho > maior:
                        maior, maior_caminho = z.tamanho, z.caminho
            alvos.append(
                {
                    "alvo": alvo,
                    "grupos": [
                        {
                            "grupo": g,
                            "rotulo": ROTULOS_GRUPO[g],
                            "escolha": getattr(p, g),
                            "zips": len(do_grupo := [z for z in a.zips if grupo_da_categoria(tipo, z.categoria) == g]),
                            "tamanho": sum(z.tamanho for z in do_grupo),
                            "segundos": None,
                            "pendente": g == DEMAIS and _falta_demais(conn, inv.pasta, alvo, a.zips),
                        }
                        for g in grupos_do_tipo(tipo)
                    ],
                    "conta": a.conta.como_dict() if a.conta else None,
                    "zips": len(a.zips),
                    "membros": sum(z.membros for z in a.zips),
                    "tamanho": sum(z.tamanho for z in a.zips),
                    "categorias": [
                        c | {"extensoes": [{"extensao": e, "n": n} for e, n in c["extensoes"]]}
                        for c in a.por_categoria()
                    ],
                    "avisos": a.avisos,
                    "fonte_existente": f["id"] if f else None,
                    "backup": _previa_backup(conn, a, f),
                }
            )
        vazao = _medir_vazao(maior_caminho) if maior_caminho else None
        for a in alvos:
            for g in a["grupos"]:
                g["segundos"] = round(g["tamanho"] / vazao) if vazao and g["tamanho"] else None
        avisos = list(inv.avisos)
        if any(c["categoria"] == "CLOUDPHOTOLIBRARY" for a in alvos for c in a["categorias"]) and not (
            decodificador_disponivel()
        ):
            avisos.append(
                "Falta o decodificador de HEIC (pillow-heif): as fotos HEIC entram, mas OCR, descrição e rostos não "
                "as leem. Instale com `pip install pillow-heif`."
            )
        return {
            "pasta": inv.pasta,
            "valido": bool(alvos),
            "alvos": alvos,
            "ignorados": inv.ignorados,
            "avisos": avisos,
            "zips": sum(a["zips"] for a in alvos),
            "membros": sum(a["membros"] for a in alvos),
            "tamanho": sum(a["tamanho"] for a in alvos),
            "estimativa": {
                "bytes_a_ler": a_ler,
                "vazao_bps": vazao,
                "segundos": round(a_ler / vazao) if vazao else None,
                "espaco_extra_bytes": 0,
            },
        }

    def executar(self, ctx: Contexto, p: ParamsApple) -> dict:
        conn = ctx.conn
        ctx.etapa("Listando os zips")
        inv = varrer(p.pasta, p.alvos)
        if not inv.alvos:
            raise ValueError("Nenhum zip do retorno da Apple na pasta.")
        # O que precisa ser lido: zips novos, ou todos com ``reconferir``. Quem já tem hash e o mesmo tamanho fica.
        plano: dict[str, dict[str, str]] = {}  # alvo → zip → "novo" | "reconferir" | "manter" | "divergente"
        total = 0
        for alvo, a in inv.alvos.items():
            f = _fonte_do_alvo(conn, inv.pasta, alvo)
            cad = _cadastro(conn, f["id"]) if f else {}
            plano[alvo] = {}
            for z in a.zips:
                c = cad.get(z.nome)
                if z.erro:
                    continue
                if p.adiada(z.categoria):
                    if c and c["tamanho"] != z.tamanho:
                        acao = "divergente"
                    else:
                        acao = "manter" if c and c["sha256"] else "depois"
                elif not (c and c["sha256"]):
                    acao = "novo"
                elif c["tamanho"] != z.tamanho:
                    acao = "divergente"  # mudou de tamanho: o hash antigo é a prova, não se refaz por cima
                else:
                    acao = "reconferir" if p.reconferir else "manter"
                plano[alvo][z.nome] = acao
                total += z.tamanho if acao in ("novo", "reconferir") else 0

        divergentes, ilegiveis, ausentes, avisos = [], [], [], list(inv.avisos)
        lido = 0
        ctx.etapa("Calculando o SHA-256 dos zips", total)
        fontes = []
        for alvo, a in inv.alvos.items():
            ilegiveis += [f"{z.nome}: {z.erro}" for z in a.zips if z.erro]
            avisos += [f"[{alvo}] {x}" for x in a.avisos]
            conta = a.conta.como_dict() if a.conta else {}
            apple_id = conta.get("apple_id")
            f = _fonte_do_alvo(conn, inv.pasta, alvo)
            antes = json.loads(f["parametros"] or "{}") if f else {}
            parametros = json.dumps(
                {"alvo": alvo, "apple_id": apple_id, "conta": conta, "timezone": ctx.config.timezone,
                 "versao": VERSAO_COMPLETA}
                # o que a leitura dos itens guardou (ex.: .enc do WhatsApp) sobrevive a um recadastro sem itens
                | {k: antes[k] for k in ("whatsapp_cifrados", "backup_icloud", "grupos") if k in antes},
                ensure_ascii=False,
            )  # fmt: skip
            criada = f is None
            plan_alvo = plano[alvo]
            if criada:
                fonte_id = conn.execute(
                    "INSERT INTO fontes(tipo, rotulo, caminho, tamanho, parametros, importado_em, importado_por) "
                    "VALUES ('apple_telematico',?,?,?,?,?,?)",
                    (_rotulo(p.rotulo, alvo, apple_id), inv.pasta, 0, parametros, now_iso(), ctx.usuario),
                ).lastrowid
            else:
                fonte_id = f["id"]
                conn.execute(
                    "UPDATE fontes SET parametros=?, rotulo=coalesce(?, rotulo), atualizado_em=? WHERE id=?",
                    (parametros, _rotulo(p.rotulo, alvo, apple_id) if p.rotulo else None, now_iso(), fonte_id),
                )
            if not criada and "novo" in plan_alvo.values():
                # Zip novo entra no cadastro antes do manifesto ser refeito: se a tarefa for cancelada aqui, o
                # manifesto antigo (de outro conjunto de zips) não pode ficar valendo.
                conn.execute("UPDATE fontes SET sha256 = NULL WHERE id = ?", (fonte_id,))
            if (
                p.demais == "agora"
                and p.itens
                and any(grupo_da_categoria("apple_telematico", z.categoria) == DEMAIS for z in a.zips)
            ):
                grupos.iniciar_demais(conn, fonte_id)
            cad = _cadastro(conn, fonte_id)
            contagem = {"novo": 0, "manter": 0, "reconferir": 0}
            div_alvo: list[str] = []
            for z in a.zips:
                acao = plano[alvo].get(z.nome)
                if acao is None:
                    continue
                if acao == "divergente":
                    div_alvo.append(f"{z.nome}: tamanho {z.tamanho} ≠ cadastrado {cad[z.nome]['tamanho']}")
                    continue
                if acao == "depois":
                    registrar(conn, fonte_id, z, None)
                    continue
                if acao == "manter":
                    # zip trocado de lugar (mover) e ainda lá: a pasta de origem não o puxa de volta
                    atual = cad[z.nome]["zip_caminho"]
                    if atual != z.caminho and os.path.isfile(atual) and os.path.getsize(atual) == z.tamanho:
                        z = replace(z, caminho=atual)
                    registrar(conn, fonte_id, z, cad[z.nome]["sha256"])
                    contagem["manter"] += 1
                    continue
                sha = self.sha256(ctx, z.caminho, lido, total)
                lido += z.tamanho
                if acao == "reconferir" and sha != cad[z.nome]["sha256"]:
                    div_alvo.append(f"{z.nome}: SHA-256 {sha[:12]}… ≠ cadastrado {cad[z.nome]['sha256'][:12]}…")
                    continue
                registrar(conn, fonte_id, z, sha)
                contagem["novo" if acao == "novo" else "reconferir"] += 1
                conn.commit()  # um zip pronto não se perde se a tarefa for cancelada: rodar de novo continua daí
            rows = list(conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ?", (fonte_id,)))
            presentes = {z.nome for z in a.zips}
            ausentes += [f"{r['zip_nome']} (alvo {alvo})" for r in rows if r["zip_nome"] not in presentes]
            divergentes += div_alvo
            for g in grupos_do_tipo("apple_telematico"):
                if getattr(p, g) == "depois":
                    grupos.marcar_depois(conn, fonte_id, g, inv.pasta)
                else:
                    grupos.liberar(conn, fonte_id, g)
            manifesto = grupos.atualizar_manifesto(conn, fonte_id, completo=not div_alvo)
            audit(
                conn,
                ctx.usuario,
                "importar_apple",
                str(fonte_id),
                json.dumps(
                    {
                        "alvo": alvo,
                        "apple_id": apple_id,
                        "zips": len(rows),
                        "conferidos": contagem["novo"] + contagem["reconferir"],  # SHA-256 calculado nesta rodada
                        "manifesto": manifesto,
                        "divergentes": div_alvo,
                    },
                    ensure_ascii=False,
                ),
            )
            fontes.append(
                {
                    "fonte_id": fonte_id,
                    "alvo": alvo,
                    "rotulo": conn.execute("SELECT rotulo FROM fontes WHERE id=?", (fonte_id,)).fetchone()[0],
                    "apple_id": apple_id,
                    "zips": len(rows),
                    "tamanho": sum(r["tamanho"] or 0 for r in rows),
                    "sha256": manifesto,
                    "novos": contagem["novo"],
                    "mantidos": contagem["manter"],
                    "reconferidos": contagem["reconferir"],
                    "criada": criada,
                    "itens": None,
                }
            )
            ctx.log(
                f"Alvo {alvo} ({apple_id or 'Apple ID não identificado'}): fonte #{fonte_id}, {len(rows)} zips · "
                f"{contagem['novo']} novos, {contagem['manter']} mantidos, {contagem['reconferir']} reconferidos"
            )
        if p.itens:
            for f in fontes:
                f["itens"] = _ler_itens(ctx, f["fonte_id"], p)
            if any(f["itens"]["itens"] for f in fontes):
                _cruzar_fontes(ctx)
        for d in divergentes:
            ctx.log(f"Divergente (nada foi sobrescrito): {d}", "aviso")
        for x in ausentes:
            ctx.log(f"Cadastrado e ausente da pasta: {x}", "aviso")
        for x in ilegiveis:
            ctx.log(f"Zip ilegível, não cadastrado: {x}", "aviso")
        return {
            "fontes": fontes,
            "divergentes": divergentes,
            "ausentes": ausentes,
            "ilegiveis": ilegiveis,
            "bytes_lidos": lido,
            "avisos": avisos,
        }

    @staticmethod
    def sha256(ctx: Contexto, caminho: str, base: int, total: int) -> str:
        """SHA-256 em blocos de 1 MiB, com progresso em bytes (leitura sequencial: no HD externo, paralelizar piora)."""
        feito = 0

        def tick(n: int) -> None:
            nonlocal feito
            feito += n
            ctx.progresso(base + feito, total, Path(caminho).name)

        return sha256_hex(caminho, tick, _BLOCO)


class ParamsItensApple(BaseModel):
    fonte_id: int | None = Field(
        default=None,
        title="Fonte",
        description="Fonte do retorno da Apple a reler. Vazio: todas as fontes do retorno da Apple do caso.",
    )
    fotos: bool = Field(
        default=True,
        title="Ler as fotos",
        description="Inclui a fototeca do iCloud (a passada que confere o SHA-256 pode levar minutos por alvo).",
    )
    drive: bool = Field(
        default=True, title="Ler o iCloud Drive", description="Os arquivos do Drive, um item por arquivo."
    )
    whatsapp: bool = Field(
        default=True,
        title="Ler as mídias do WhatsApp",
        description="As mídias do backup do WhatsApp no Drive, em conversas reconstruídas pelo caminho.",
    )
    miniaturas: bool = Field(
        default=True,
        title="Miniaturas sem mídia",
        description="Miniatura cuja mídia não está no backup vira um item.",
    )
    backup: bool = Field(
        default=True,
        title="Ler o backup do aparelho",
        description="O backup do iCloud (BACKUP): mídias do WhatsApp nas conversas reconstruídas pelo caminho, com a "
        "data do arquivo no aparelho, e documentos do usuário. O manifesto (FileInfoList) dá caminho e data de cada "
        "arquivo. O que já está no Drive não vira segundo item: só ganha a origem do backup.",
    )

    backup_documentos: bool = Field(
        default=True,
        title="Documentos do backup",
        description="PDF, Office, vídeo e áudio das pastas do aparelho (Documents/…), uma conversa 'arquivos' por "
        "pasta.",
    )

    backup_miniaturas: bool = Field(
        default=False,
        title="Miniaturas sem mídia do backup",
        description="Miniatura do backup sem a mídia em lugar nenhum vira item. Desligado: num retorno podem ser "
        "dezenas de milhares de imagens de ~1,5 KB. Não muda o que o Drive já registrou.",
    )

    telefone_whatsapp: str | None = Field(
        default=None,
        max_length=20,
        title="Telefone do WhatsApp",
        description="Telefone (só dígitos) da conta do WhatsApp dos itens do backup. Vazio: o que o Drive do mesmo "
        "alvo trouxe, se for um só.",
    )


@registrar_operacao
class LerItensApple(Operacao):
    nome = "ler_itens_apple"
    titulo = "Ler os itens do retorno da Apple"
    descricao = (
        "Relê e-mails, notas, calendário, contatos e convites do FaceTime dos zips já cadastrados, sem recalcular o "
        "SHA-256 dos 34 GB do retorno (só os zips pequenos são conferidos de novo). Refazer atualiza os itens pelo "
        "arquivo de origem, sem duplicar."
    )
    Params = ParamsItensApple
    Resultado = resp.ResultadoItensApple
    formatos_depois = "novos"

    def rotulo(self, p: ParamsItensApple) -> str:
        return "Ler itens do retorno da Apple" + (f" (fonte #{p.fonte_id})" if p.fonte_id else "")

    def validar(self, p: ParamsItensApple, conn: sqlite3.Connection) -> None:
        if p.fonte_id is not None:
            if _fonte(conn, p.fonte_id)["tipo"] != "apple_telematico":
                raise ValueError("Esta operação é só para fontes do retorno da Apple.")
        elif not conn.execute("SELECT 1 FROM fontes WHERE tipo = 'apple_telematico'").fetchone():
            raise ValueError("O caso não tem fonte do retorno da Apple. Importe o retorno primeiro.")
        elif (
            p.telefone_whatsapp
            and conn.execute("SELECT count(*) FROM fontes WHERE tipo = 'apple_telematico'").fetchone()[0] > 1
        ):
            raise ValueError("O telefone do WhatsApp vale para uma fonte só: escolha a fonte.")

    def executar(self, ctx: Contexto, p: ParamsItensApple) -> dict:
        conn = ctx.conn
        ids = (
            [p.fonte_id]
            if p.fonte_id is not None
            else [r[0] for r in conn.execute("SELECT id FROM fontes WHERE tipo = 'apple_telematico' ORDER BY id")]
        )
        fontes = []
        for fid in ids:
            itens = _ler_itens(ctx, fid, p)
            audit(conn, ctx.usuario, "ler_itens_apple", str(fid), json.dumps(itens, ensure_ascii=False))
            fontes.append({"fonte_id": fid, "rotulo": _fonte(conn, fid)["rotulo"], "itens": itens})
        conn.commit()
        if any(f["itens"]["itens"] for f in fontes):
            _cruzar_fontes(ctx)
        return {"fontes": fontes}
