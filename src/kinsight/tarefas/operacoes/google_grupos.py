"""Completar um grupo do retorno do Google (Fotos, backup ou demais dados) que ficou para depois."""

from __future__ import annotations

import json
import os
import sqlite3

from pydantic import BaseModel, Field, field_validator

from kinsight.api.respostas.operacoes import grupos as resp
from kinsight.casos import ConfigCaso
from kinsight.db import audit
from kinsight.ingest.google import entregas, varrer
from kinsight.ingest.google import grupos as grupos_google
from kinsight.ingest.google.nomes import GRUPOS
from kinsight.tarefas.base import Contexto, Operacao
from kinsight.tarefas.base import registrar as registrar_operacao
from kinsight.tarefas.operacoes.apple import _medir_vazao
from kinsight.tarefas.operacoes.comum import Diretorio, _caminho, _fonte
from kinsight.tarefas.operacoes.google import _VAZAO_MAXIMA, ImportarGoogle, ParamsGoogle, _a_ler
from kinsight.tarefas.operacoes.google.leitura import _recusados
from kinsight.tarefas.operacoes.grupos import Grupo


class ParamsImportarGrupoGoogle(BaseModel):
    fonte_id: int = Field(title="Fonte", description="Fonte do retorno do Google.")
    grupo: Grupo = Field(title="Grupo", description="Fotos, backup ou demais dados.")
    pasta: Diretorio | None = Field(
        default=None, title="Pasta do retorno", description="Vazio: a pasta usada na importação."
    )

    @field_validator("pasta")
    @classmethod
    def _pasta(cls, v: str | None) -> str | None:
        try:
            return _caminho(v, diretorio=True)
        except ValueError as e:
            raise ValueError(f"{e}. Se o servidor roda em contêiner, a pasta precisa estar montada nele.") from e


def _pedido_google(conn: sqlite3.Connection, p: ParamsImportarGrupoGoogle) -> tuple[ParamsGoogle, list[int]]:
    """A importação equivalente: só o grupo pedido, para as contas já importadas da mesma pasta (os zips externos são
    os mesmos: lê-los uma vez serve a todas). Não cria fonte de conta que não tinha sido escolhida."""
    f = _fonte(conn, p.fonte_id)
    if f["tipo"] != "google_telematico":
        raise ValueError("Esta operação é só para fontes do retorno do Google.")
    pasta = p.pasta or f["caminho"]
    if not os.path.isdir(pasta):
        raise ValueError(f"Pasta não encontrada: {pasta}. Escolha onde estão os zips.")
    chaves = {
        json.loads(r["parametros"] or "{}").get("chave")
        for r in conn.execute(
            "SELECT parametros FROM fontes WHERE tipo = 'google_telematico' AND (caminho = ? OR id = ?)",
            (f["caminho"], p.fonte_id),
        )
    }
    pedida = json.loads(f["parametros"] or "{}").get("chave")
    inv = varrer(pasta)
    contas, fontes = [], set()
    for chave in sorted(c for c in chaves if c in inv.contas):
        partes = [
            (entregas.resolver(conn, x)[0], x)
            for x in entregas.particoes(inv, inv.contas[chave])
            if any(i.grupo == p.grupo for i in x.internos)
        ]
        if not partes:
            continue
        # uma entrega que não é de nenhuma fonte viraria fonte nova: isso é com a importação, não com o complemento
        if any(fonte is None for fonte, _x in partes):
            if chave == pedida:
                raise ValueError(f"A pasta {pasta} traz outra entrega desta conta. Use “Importar retorno do Google”.")
            continue
        contas.append(chave)
        fontes |= {fonte["id"] for fonte, _x in partes}
    if not contas:
        raise ValueError(f"{GRUPOS[p.grupo]}: nenhum zip das contas desta entrega em {pasta}.")
    if pedida in contas and p.fonte_id not in fontes:
        raise ValueError(f"A pasta {pasta} traz outra entrega desta conta, não a desta fonte.")
    escolha = {g: "agora" if g == p.grupo else "depois" for g in GRUPOS}
    return ParamsGoogle(pasta=pasta, contas=contas, **escolha), sorted(fontes)


@registrar_operacao
class ImportarGrupoGoogle(Operacao):
    nome = "importar_grupo_google"
    titulo = "Importar o que ficou para depois (Google)"
    descricao = (
        "Confere, indexa e lê o que ficou para depois (Fotos, backup ou demais dados) das contas já importadas da "
        "mesma entrega. Os zips são lidos onde estão: nada é copiado."
    )
    Params = ParamsImportarGrupoGoogle
    Previa = resp.PreviaGrupo
    Resultado = resp.ResultadoGrupo
    tem_previa = True
    formatos_depois = "novos"

    def rotulo(self, p: ParamsImportarGrupoGoogle) -> str:
        return f"Importar {GRUPOS[p.grupo].lower()} do Google (fonte #{p.fonte_id})"

    def validar(self, p: ParamsImportarGrupoGoogle, conn: sqlite3.Connection) -> None:
        _pedido_google(conn, p)

    def prever(self, p: ParamsImportarGrupoGoogle, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        pedido, _fontes = _pedido_google(conn, p)
        inv = varrer(pedido.pasta, pedido.contas)
        # só o grupo pedido: os dados cadastrais já vieram na primeira importação
        ler = _a_ler(conn, None, inv, pedido)
        a_ler = sum(e.tamanho for e in ler)
        maior = max(ler, key=lambda e: e.tamanho, default=None)
        vazao = _medir_vazao(maior.caminho) if maior else None
        vazao = min(vazao, _VAZAO_MAXIMA) if vazao else None
        return {
            "fonte_id": p.fonte_id,
            "grupo": p.grupo,
            "pasta": pedido.pasta,
            "valido": True,
            "zips": [{"nome": e.nome, "tamanho": e.tamanho, "situacao": "cadastrado"} for e in ler],
            "tamanho": a_ler,
            "vazao_bps": vazao,
            "segundos": round(a_ler / vazao) if vazao else None,
            "espaco_extra_bytes": 0,
            "avisos": inv.avisos,
        }

    def parcial(self, resultado: dict) -> str | None:
        n = len(resultado["divergentes"])
        return f"{n} arquivos divergentes ou não lidos: veja o registro da tarefa." if n else None

    def executar(self, ctx: Contexto, p: ParamsImportarGrupoGoogle) -> dict:
        conn = ctx.conn
        pedido, fontes = _pedido_google(conn, p)
        sql = "SELECT sha256 FROM fontes WHERE id = ?"
        antes = {i: conn.execute(sql, (i,)).fetchone()[0] for i in fontes}
        r = ImportarGoogle().executar(ctx, pedido)
        depois = {i: conn.execute(sql, (i,)).fetchone()[0] for i in fontes}
        mudaram = {i: [antes[i], depois[i]] for i in fontes if antes[i] != depois[i]}
        for i, (a, b) in mudaram.items():
            ctx.log(
                f"Fonte #{i}: o manifesto SHA-256 passou de {(a or '—')[:12]}… para {(b or '—')[:12]}…: entraram os "
                "hashes dos zips que ainda não tinham sido conferidos."
            )
        audit(
            conn,
            ctx.usuario,
            "importar_grupo_google",
            str(p.fonte_id),
            json.dumps(
                {"grupo": p.grupo, "pasta": pedido.pasta, "fontes": fontes, "manifestos": mudaram}, ensure_ascii=False
            ),
        )
        conn.commit()
        return {
            "fonte_id": p.fonte_id,
            "grupo": p.grupo,
            "pasta": pedido.pasta,
            "estado": grupos_google.estado(conn, p.fonte_id, p.grupo),
            "zips": r["externos_lidos"],
            "divergentes": r["divergentes"] + r["ilegiveis"] + _recusados(r["fontes"]),
            "itens": None,
            "avisos": r["avisos"],
        }
