"""Grupos do retorno (Apple e Google): importar depois, de outra pasta (fotos, backup, demais dados), e trocar de lugar
os zips dos grandes (fotos e, na Apple, backup)."""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator

from kinsight import mover_caso
from kinsight.api.respostas.operacoes import grupos as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit
from kinsight.hashes import sha256_hex
from kinsight.ingest.apple import grupos, registrar, varrer
from kinsight.ingest.apple.itens import ler_itens
from kinsight.ingest.apple.nomes import DEMAIS, GRANDES, ROTULOS_GRUPO, grupo_da_categoria, grupos_do_tipo
from kinsight.ingest.google import grupos as grupos_google
from kinsight.ingest.google.nomes import GRUPOS as GRUPOS_GOOGLE
from kinsight.tarefas.base import Contexto, Operacao
from kinsight.tarefas.base import registrar as registrar_operacao
from kinsight.tarefas.operacoes.apple import ImportarApple, _medir_vazao
from kinsight.tarefas.operacoes.comum import Diretorio, _caminho, _fonte
from kinsight.tarefas.operacoes.importacao import _cruzar_fontes

Grupo = Literal["fotos", "backup", "demais"]
GrupoGrande = Literal["fotos", "backup"]  # só estes podem ser movidos


def _fonte_com_grupo(conn: sqlite3.Connection, fonte_id: int, grupo: str, tipos=tuple(GRANDES)) -> sqlite3.Row:
    f = _fonte(conn, fonte_id)
    if f["tipo"] not in tipos or grupo not in grupos_do_tipo(f["tipo"]):
        raise ValueError("Esta fonte não tem esse grupo de arquivos.")
    return f


def _pasta_do_grupo(f: sqlite3.Row, grupo: str) -> str:
    par = json.loads(f["parametros"] or "{}")
    return (par.get("grupos") or {}).get(grupo, {}).get("pasta") or f["caminho"]


class ParamsImportarGrupo(BaseModel):
    fonte_id: int = Field(title="Fonte", description="Fonte do retorno da Apple.")
    grupo: Grupo = Field(title="Grupo", description="Fotos e vídeos, backup do aparelho ou demais dados.")
    pasta: Diretorio | None = Field(
        default=None,
        title="Pasta dos zips",
        description="Onde estão os zips do grupo. Vazio: a última pasta usada (ou a da importação).",
    )
    backup_documentos: bool = Field(default=True, title="Documentos do backup")
    backup_miniaturas: bool = Field(default=False, title="Miniaturas sem mídia do backup")
    telefone_whatsapp: str | None = Field(default=None, max_length=20, title="Telefone do WhatsApp")

    @field_validator("pasta")
    @classmethod
    def _pasta(cls, v: str | None) -> str | None:
        try:
            return _caminho(v, diretorio=True)
        except ValueError as e:
            raise ValueError(f"{e}. Se o servidor roda em contêiner, a pasta precisa estar montada nele.") from e


def _achar(conn: sqlite3.Connection, p: ParamsImportarGrupo) -> tuple[str, list[dict], list[str]]:
    """(pasta, zips do grupo daquele alvo, avisos). Situação de cada um: "novo" (não cadastrado), "cadastrado",
    "divergente" (mesmo nome, outro tamanho: não é o mesmo arquivo) ou "ausente" (cadastrado e fora da pasta)."""
    f = _fonte_com_grupo(conn, p.fonte_id, p.grupo, ("apple_telematico",))
    if p.grupo == "backup" and grupos.demais_pendente(conn, p.fonte_id, False):
        raise ValueError(grupos.BACKUP_EXIGE_DEMAIS)
    pasta = p.pasta or _pasta_do_grupo(f, p.grupo)
    if not os.path.isdir(pasta):
        raise ValueError(f"Pasta não encontrada: {pasta}. Escolha onde estão os zips.")
    alvo = str(json.loads(f["parametros"] or "{}").get("alvo") or "")
    if not alvo:
        raise ValueError("A fonte não registra o alvo: importe o retorno de novo.")
    inv = varrer(pasta, [alvo])
    achados = {
        z.nome: z
        for z in (inv.alvos[alvo].zips if alvo in inv.alvos else [])
        if grupo_da_categoria(f["tipo"], z.categoria) == p.grupo
    }
    cad = {r["zip_nome"]: r for r in grupos.linhas(conn, p.fonte_id, p.grupo)}
    saida, avisos = [], []
    for nome in sorted(set(achados) | set(cad)):
        z, c = achados.get(nome), cad.get(nome)
        if z is None:
            situacao = "ausente"
        elif z.erro:
            situacao = "ilegivel"
            avisos.append(f"Zip ilegível: {z.erro}")
        elif c is None:
            situacao = "novo"
        elif c["tamanho"] != z.tamanho:
            situacao = "divergente"
            avisos.append(f"{nome}: tamanho {z.tamanho} ≠ cadastrado {c['tamanho']} (recusado)")
        else:
            situacao = "cadastrado"
        saida.append({"nome": nome, "tamanho": z.tamanho if z else c["tamanho"] or 0, "situacao": situacao, "zip": z})
    if not achados:
        avisos.append(f"{ROTULOS_GRUPO[p.grupo]}: nenhum zip do alvo {alvo} nesta pasta.")
    return pasta, saida, avisos


@registrar_operacao
class ImportarGrupoApple(Operacao):
    nome = "importar_grupo_apple"
    titulo = "Importar o que ficou para depois (Apple)"
    descricao = (
        "Importa o que ficou para depois (fotos e vídeos, backup do aparelho ou demais dados), da mesma pasta ou de "
        "outra. Os zips são lidos onde estão: nada é copiado."
    )
    Params = ParamsImportarGrupo
    Previa = resp.PreviaGrupo
    Resultado = resp.ResultadoGrupo
    tem_previa = True
    formatos_depois = "novos"

    def rotulo(self, p: ParamsImportarGrupo) -> str:
        return f"Importar {ROTULOS_GRUPO[p.grupo].lower()} (fonte #{p.fonte_id})"

    def validar(self, p: ParamsImportarGrupo, conn: sqlite3.Connection) -> None:
        _achar(conn, p)

    def prever(self, p: ParamsImportarGrupo, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        pasta, zips, avisos = _achar(conn, p)
        lidos = [z for z in zips if z["situacao"] in ("novo", "cadastrado")]
        a_ler = sum(z["tamanho"] for z in lidos)
        maior = max(lidos, key=lambda z: z["tamanho"], default=None)
        vazao = _medir_vazao(maior["zip"].caminho) if maior else None
        return {
            "fonte_id": p.fonte_id,
            "grupo": p.grupo,
            "pasta": pasta,
            "valido": bool(lidos),
            "zips": [{k: v for k, v in z.items() if k != "zip"} for z in zips],
            "tamanho": a_ler,
            "vazao_bps": vazao,
            "segundos": round(a_ler / vazao) if vazao else None,
            "espaco_extra_bytes": 0,
            "avisos": avisos,
        }

    def executar(self, ctx: Contexto, p: ParamsImportarGrupo) -> dict:
        conn = ctx.conn
        pasta, zips, avisos = _achar(conn, p)
        lidos = [z for z in zips if z["situacao"] in ("novo", "cadastrado")]
        for a in avisos:
            ctx.log(a, "aviso")
        divergentes = [z["nome"] for z in zips if z["situacao"] == "divergente"]
        resultado = {
            "fonte_id": p.fonte_id,
            "grupo": p.grupo,
            "pasta": pasta,
            "estado": grupos.estado(conn, p.fonte_id, p.grupo),
            "zips": 0,
            "divergentes": divergentes,
            "itens": None,
            "avisos": avisos,
        }
        if not lidos:
            return resultado
        cad = {r["zip_nome"]: r for r in grupos.linhas(conn, p.fonte_id, p.grupo)}
        if p.grupo == DEMAIS:
            grupos.iniciar_demais(conn, p.fonte_id)
            conn.commit()
        # As fotos têm o SHA-256 calculado na própria leitura; os outros precisam dele antes. Zip já conferido que veio
        # de outro lugar é conferido de novo antes de o cadastro passar a apontar para ele.
        hashear = [
            z for z in lidos
            if ((c := cad.get(z["nome"])) is not None and c["sha256"] and c["zip_caminho"] != z["zip"].caminho)
            or (p.grupo != "fotos" and not (cad.get(z["nome"]) and cad[z["nome"]]["sha256"]))
        ]  # fmt: skip
        total = sum(z["tamanho"] for z in hashear)
        feito, shas = 0, {}
        if hashear:
            ctx.etapa("Calculando o SHA-256 dos zips", total)
        for z in hashear:
            shas[z["nome"]] = ImportarApple.sha256(ctx, z["zip"].caminho, feito, total)
            feito += z["tamanho"]
        for z in lidos:
            nome, zi, c = z["nome"], z["zip"], cad.get(z["nome"])
            sha = c["sha256"] if c else None
            if sha and nome in shas and shas[nome] != sha:
                divergentes.append(nome)
                ctx.log(f"Divergente (nada foi sobrescrito): {nome}: SHA-256 diferente do cadastrado", "aviso")
                continue
            registrar(conn, p.fonte_id, zi, sha or shas.get(nome))
            resultado["zips"] += 1
        conn.commit()
        if p.grupo != DEMAIS:  # os demais ficam "parcial" até o fim da leitura (cancelar não os dá por importados)
            grupos.liberar(conn, p.fonte_id, p.grupo)
        conn.commit()
        ctx.etapa(f"Lendo {ROTULOS_GRUPO[p.grupo].lower()}")
        r = ler_itens(
            conn,
            p.fonte_id,
            tz=ZoneInfo(ctx.config.timezone),
            gap_min=ctx.config.sessao_gap_minutos,
            pequenas=p.grupo == DEMAIS,
            fotos=p.grupo == "fotos",
            drive=p.grupo == DEMAIS,
            whatsapp=p.grupo == DEMAIS,
            backup=p.grupo == "backup",
            backup_documentos=p.backup_documentos,
            backup_miniaturas=p.backup_miniaturas,
            telefone_whatsapp=p.telefone_whatsapp,
            registrar_sha=True,
            calcular_hashes=getattr(p, "calcular_hashes", True),
            progresso=ctx.progresso,
            log=ctx.log,
        )
        # fotos: zip sem mídia legível não passou pela leitura única; o SHA-256 dele ainda falta
        for z in grupos.linhas(conn, p.fonte_id, p.grupo):
            lido = any(x["nome"] == z["zip_nome"] for x in lidos) and z["zip_nome"] not in divergentes
            recusado = any(x.startswith(f"{z['zip_nome']}:") for x in r.recusados)
            if not z["sha256"] and lido and not recusado:
                sha = ImportarApple.sha256(ctx, z["zip_caminho"], 0, z["tamanho"])
                conn.execute("UPDATE fonte_arquivos SET sha256 = ? WHERE id = ?", (sha, z["id"]))
        for x in [*r.recusados, *r.avisos]:
            ctx.log(x, "aviso")
        faltam = r.recusados + [f"{n}: divergente" for n in divergentes]
        grupos.marcar_lido(conn, p.fonte_id, p.grupo, faltam, pasta)
        grupos.atualizar_manifesto(conn, p.fonte_id, completo=not divergentes)
        resultado["estado"] = grupos.estado(conn, p.fonte_id, p.grupo)
        resultado["itens"] = r.como_dict()
        audit(
            conn,
            ctx.usuario,
            "importar_grupo_apple",
            str(p.fonte_id),
            json.dumps(
                {"grupo": p.grupo, "pasta": pasta, "zips": resultado["zips"], "estado": resultado["estado"],
                 "divergentes": divergentes},
                ensure_ascii=False,
            ),
        )  # fmt: skip
        conn.commit()
        if r.fotos or r.videos or r.backup_itens or r.backup_documentos or (p.grupo == DEMAIS and r.itens):
            _cruzar_fontes(ctx)
        return resultado


class ParamsMoverGrupo(BaseModel):
    fonte_id: int = Field(title="Fonte")
    grupo: GrupoGrande = Field(title="Grupo", description="Fotos e vídeos ou backup do aparelho.")
    destino: Diretorio = Field(
        title="Pasta de destino",
        description="Para onde os zips vão. Precisa existir e ser gravável pelo servidor (no Docker, montada).",
    )
    apagar_origem: bool = Field(
        default=False,
        title="Apagar os zips da origem",
        description="Só depois de todos copiados e conferidos por SHA-256. São os arquivos da entrega.",
    )

    @field_validator("destino")
    @classmethod
    def _destino(cls, v: str) -> str:
        try:
            c = _caminho(v, diretorio=True)
        except ValueError as e:
            raise ValueError(f"{e}. Se o servidor roda em contêiner, a pasta precisa estar montada nele.") from e
        if not c:
            raise ValueError("Escolha a pasta de destino.")
        return c


def _zips_a_mover(conn: sqlite3.Connection, p: ParamsMoverGrupo) -> tuple[bool, list[sqlite3.Row]]:
    """``(é do Google, zips)``. No Google só mudam de lugar os externos que só têm Fotos."""
    if _fonte(conn, p.fonte_id)["tipo"] == "google_telematico":
        if p.grupo != "fotos":
            raise ValueError("No retorno do Google só os zips que têm apenas Fotos podem ser movidos.")
        return True, grupos_google.externos_so_de_fotos(conn, p.fonte_id)
    _fonte_com_grupo(conn, p.fonte_id, p.grupo)
    return False, grupos.linhas(conn, p.fonte_id, p.grupo)


def _rotulo_grupo(grupo: str) -> str:
    return ROTULOS_GRUPO.get(grupo) or GRUPOS_GOOGLE[grupo]


def _plano_mover(conn: sqlite3.Connection, p: ParamsMoverGrupo) -> dict:
    google, zips = _zips_a_mover(conn, p)
    destino = Path(p.destino)
    mover, problemas, prontos = [], [], set()
    if not zips:
        problemas.append("A fonte não tem zips desse grupo.")
    if not os.access(destino, os.W_OK | os.X_OK):
        problemas.append(f"O servidor não consegue gravar em {destino}.")
    for z in zips:
        de, para = Path(z["zip_caminho"]), destino / z["zip_nome"]
        if de.resolve() == para.resolve():
            continue
        if not de.is_file() or (z["tamanho"] is not None and de.stat().st_size != z["tamanho"]):
            problemas.append(f"{z['zip_nome']}: não está na origem com o tamanho cadastrado ({de}).")
        elif para.exists() and (not para.is_file() or para.stat().st_size != de.stat().st_size or para.samefile(de)):
            problemas.append(f"{z['zip_nome']}: já existe no destino outro arquivo com esse nome.")
        else:
            if para.exists():  # mesmo nome e tamanho (ex.: voltar à origem): não copia, confere o SHA-256
                prontos.add(z["zip_nome"])
            mover.append((z, de, para))
    total = sum(z["tamanho"] or 0 for z, _, _ in mover)
    copiar = sum(z["tamanho"] or 0 for z, _, _ in mover if z["zip_nome"] not in prontos)
    livre = shutil.disk_usage(destino).free
    if copiar and livre < copiar + mover_caso.FOLGA:
        problemas.append(
            f"Espaço insuficiente no destino: {copiar / 1e9:.1f} GB a copiar, {livre / 1e9:.1f} GB livres."
        )
    if not problemas and not mover:
        problemas.append("Os zips já estão nesta pasta.")
    return {
        "google": google,
        "mover": mover,
        "prontos": prontos,
        "bytes": total,
        "livre": livre,
        "problemas": problemas,
    }


@registrar_operacao
class MoverGrupo(Operacao):
    nome = "mover_grupo"
    titulo = "Mover os zips de fotos ou backup"
    descricao = "Copia os zips do grupo para outra pasta, confere cada um por SHA-256 e passa o caso a lê-los de lá."
    Params = ParamsMoverGrupo
    Previa = resp.PreviaMover
    Resultado = resp.ResultadoMover
    tem_previa = True

    def rotulo(self, p: ParamsMoverGrupo) -> str:
        return f"Mover {_rotulo_grupo(p.grupo).lower()} para {Path(p.destino).name}"

    def validar(self, p: ParamsMoverGrupo, conn: sqlite3.Connection) -> None:
        plano = _plano_mover(conn, p)
        if plano["problemas"]:
            raise ValueError(" ".join(plano["problemas"]))

    def prever(self, p: ParamsMoverGrupo, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        plano = _plano_mover(conn, p)
        return {
            "fonte_id": p.fonte_id,
            "grupo": p.grupo,
            "destino": p.destino,
            "valido": not plano["problemas"],
            "zips": [
                {
                    "nome": z["zip_nome"],
                    "tamanho": z["tamanho"] or 0,
                    "origem": str(de.parent),
                    "ja_no_destino": z["zip_nome"] in plano["prontos"],
                }
                for z, de, _ in plano["mover"]
            ],
            "tamanho": plano["bytes"],
            "livre": plano["livre"],
            "problemas": plano["problemas"],
        }

    def executar(self, ctx: Contexto, p: ParamsMoverGrupo) -> dict:
        conn = ctx.conn
        plano = _plano_mover(conn, p)
        if plano["problemas"]:
            raise ValueError(" ".join(plano["problemas"]))
        total, feito = plano["bytes"], 0
        ctx.etapa("Copiando e conferindo os zips", total)
        criados: list[Path] = []
        shas: dict[str, str] = {}
        try:
            for z, de, para in plano["mover"]:

                def tick(n: int, _nome=z["zip_nome"]) -> None:
                    nonlocal feito
                    feito += n
                    ctx.progresso(feito, total, _nome)

                if z["zip_nome"] in plano["prontos"]:
                    # arquivo que já estava lá: nunca entra em ``criados`` (não é nosso para apagar)
                    sha = sha256_hex(para, tick, mover_caso.BLOCO)
                    esperado = z["sha256"] or sha256_hex(de, lambda n: ctx.verificar_cancelamento(), mover_caso.BLOCO)
                    if sha != esperado:
                        raise ValueError(
                            f"{z['zip_nome']}: o arquivo que já está no destino tem outro conteúdo (SHA-256). "
                            "Nada mudou."
                        )
                    shas[z["zip_nome"]] = sha
                    continue
                criados.append(para)
                shas[z["zip_nome"]] = mover_caso._copiar_conferindo(de, para, tick)
                if z["sha256"] and shas[z["zip_nome"]] != z["sha256"]:
                    raise ValueError(f"{z['zip_nome']}: SHA-256 diferente do cadastrado (zip alterado). Nada mudou.")
            ctx.verificar_cancelamento()
            from kinsight.db import transaction

            with transaction(conn):
                for z, de, para in plano["mover"]:
                    if plano["google"]:  # o externo e os zips de dentro dele, em todas as contas que o leem
                        conn.execute(
                            "UPDATE fonte_arquivos SET zip_caminho = ? WHERE zip_caminho = ?", (str(para), str(de))
                        )
                    else:
                        conn.execute("UPDATE fonte_arquivos SET zip_caminho = ? WHERE id = ?", (str(para), z["id"]))
                if not plano["google"]:
                    grupos.mudar_pasta(conn, p.fonte_id, p.grupo, p.destino)
        except BaseException:
            for para in criados:
                with contextlib.suppress(OSError):
                    para.unlink()
            raise
        apagados, mantidos = 0, []
        if p.apagar_origem:
            for z, de, _ in plano["mover"]:
                if conn.execute("SELECT 1 FROM fonte_arquivos WHERE zip_caminho = ?", (str(de),)).fetchone():
                    mantidos.append(f"{z['zip_nome']}: outra fonte do caso ainda lê o arquivo da origem.")
                    continue
                try:
                    de.unlink()
                    apagados += 1
                except OSError as e:
                    mantidos.append(f"{z['zip_nome']}: não foi possível apagar da origem ({e.strerror}).")
        for m in mantidos:
            ctx.log(m, "aviso")
        audit(
            conn,
            ctx.usuario,
            "mover_grupo",
            str(p.fonte_id),
            json.dumps(
                {
                    "grupo": p.grupo,
                    "destino": p.destino,
                    "origens": sorted({str(de.parent) for _, de, _ in plano["mover"]}),
                    "sha256": dict(sorted(shas.items())),
                    "apagados_da_origem": apagados,
                },
                ensure_ascii=False,
            ),
        )
        conn.commit()
        return {
            "fonte_id": p.fonte_id,
            "grupo": p.grupo,
            "destino": p.destino,
            "zips": len(plano["mover"]),
            "tamanho": total,
            "apagados": apagados,
            "avisos": mantidos,
        }
