"""Retorno do Google: parâmetros da importação e o que ela e a leitura dos dados têm em comum."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from kinsight.db import now_iso
from kinsight.ingest.google import ContaGoogle, Entrega, Externo, Interno, Inventario, acesso, entregas
from kinsight.ingest.google.cruzar import imeis_ufdr
from kinsight.ingest.google.nomes import CADASTRO, GRUPOS, PRODUTO_APARELHO
from kinsight.ingest.google.retornos import indicios
from kinsight.tarefas.base import Contexto
from kinsight.tarefas.operacoes.comum import Diretorio, _caminho
from kinsight.versao import VERSAO_COMPLETA

_BLOCO = 1024 * 1024
# ordem de grandeza: cerca de um minuto por mbox de 2 GB (o parser domina), que vem num zip interno de ~1 GB
_VAZAO_GMAIL = 17_000_000
_VAZAO_MAXIMA = 75_000_000  # a passada descomprime e calcula três hashes: não passa disto num disco rápido


class ParamsGoogle(BaseModel):
    pasta: Diretorio = Field(
        title="Pasta do retorno do Google",
        description="Pasta com os zips (<protocolo>-<data>-<N>.zip) e o PDF 'Valores de Hash' (ou a carta), ou a pasta "
        "com uma subpasta por ofício. Precisa estar visível para o servidor (no Docker, montada no contêiner).",
    )
    contas: list[str] = Field(
        default_factory=list,
        title="Contas",
        description="E-mails ou IDs de conta a importar. Vazio: todas as que houver na pasta.",
    )
    rotulo: str | None = Field(
        default=None, max_length=120, title="Rótulo", description='Prefixo do rótulo de cada fonte (ex.: "Quebra 1").'
    )
    fotos: Literal["agora", "depois"] = Field(
        default="agora",
        title="Fotos",
        description="Google Fotos. Depois: os arquivos ficam só cadastrados; rode a importação de novo para completar.",
    )
    backup: Literal["agora", "depois"] = Field(
        default="agora",
        title="Backup",
        description="Backups de celular no Drive (inclui as mídias do WhatsApp).",
    )
    demais: Literal["agora", "depois"] = Field(
        default="agora",
        title="Demais dados",
        description="E-mail, Drive, Minha Atividade, agenda, dados da conta e aparelhos.",
    )
    reconferir: bool = Field(
        default=False,
        title="Reconferir os hashes",
        description="Relê os zips já conferidos e compara. Divergência não sobrescreve nada.",
    )
    calcular_hashes: bool = Field(
        default=True,
        title="Calcular hashes que faltam",
        description="Calcula também o MD5 na mesma passada da leitura dos zips (o SHA-256 já é sempre calculado).",
    )

    def agora(self) -> set[str]:
        return {g for g in GRUPOS if getattr(self, g) == "agora"}

    def lidos(self) -> set[str]:
        """O que esta importação lê: o escolhido mais os dados cadastrais, que entram sempre."""
        return self.agora() | {CADASTRO}

    @model_validator(mode="after")
    def _algum(self) -> ParamsGoogle:
        if not self.agora():
            raise ValueError("Marque ao menos um: Fotos, Backup ou Demais dados.")
        return self

    @field_validator("pasta")
    @classmethod
    def _pasta(cls, v: str) -> str:
        try:
            return _caminho(v, diretorio=True)
        except ValueError as e:
            raise ValueError(f"{e}. Se o servidor roda em contêiner, a pasta precisa estar montada nele.") from e

    @field_validator("contas")
    @classmethod
    def _contas(cls, v: list[str]) -> list[str]:
        return sorted({c.strip().lower() for c in v if c and c.strip()})


def _escolhidos(inv: Inventario, e: Externo, agora: set[str]) -> dict[str, str]:
    """Zips internos do externo que a escolha manda ler: nome → chave da conta."""
    return {
        i.nome: c.chave for c in inv.contas.values() for i in c.internos if i.externo == e.nome and i.grupo in agora
    }


def _do_retorno(inv: Inventario, e: Externo, agora: set[str]) -> set[str]:
    """Zips internos do externo que entram no registro do ofício (``retorno_arquivos``), com conta ou sem (IMEI)."""
    g = inv.entrega_de(e.nome)
    return {i.nome for i in e.internos if i.grupo in agora} if g and g.registrar else set()


def _retorno(conn: sqlite3.Connection, g: Entrega) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM retornos_google WHERE ref_interna = ?", (g.ref,)).fetchone()


def _feito_retorno(conn: sqlite3.Connection, inv: Inventario, e: Externo, nomes: set[str]) -> bool:
    if not nomes:
        return True
    g = inv.entrega_de(e.nome)
    r = _retorno(conn, g) if g else None
    if not r:
        return False
    linhas = {x["nome"]: x for x in conn.execute("SELECT * FROM retorno_arquivos WHERE retorno_id = ?", (r["id"],))}
    ext = linhas.get(e.nome)
    if not ext or not ext["sha256"] or ext["tamanho"] != e.tamanho:
        return False
    return all(linhas.get(n) and linhas[n]["sha512"] for n in nomes)


def _feito(conn: sqlite3.Connection, caso_pasta: Path | None, inv: Inventario, e: Externo, agora: set[str]) -> bool:
    """O que foi escolhido deste externo já foi lido, para todas as contas e para o ofício (retomada)."""
    if not _feito_retorno(conn, inv, e, _do_retorno(inv, e, agora)):
        return False
    por_conta: dict[str, list[str]] = {}
    for nome, chave in _escolhidos(inv, e, agora).items():
        por_conta.setdefault(chave, []).append(nome)
    for chave, nomes in por_conta.items():
        f = entregas.fonte_de(conn, inv, chave, e.nome)
        if not f:
            return False
        linhas = {r["zip_nome"]: r for r in conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ?", (f["id"],))}
        ext = linhas.get(e.nome)
        if not ext or not ext["sha256"] or ext["tamanho"] != e.tamanho:
            return False
        for n in nomes:
            r = linhas.get(n)
            if not r or not r["sha512"]:
                return False
            bate = not r["sha512_google"] or r["sha512"] == r["sha512_google"]
            com_indice = caso_pasta and bate and n.lower().endswith(".zip")
            if com_indice and not acesso.caminho_indice(caso_pasta, r["sha512"]).is_file():
                return False
    return True


def _a_ler(conn: sqlite3.Connection, caso_pasta: Path | None, inv: Inventario, p: ParamsGoogle) -> list[Externo]:
    agora = p.lidos()
    return [
        e
        for e in inv.externos
        if (_escolhidos(inv, e, agora) or _do_retorno(inv, e, agora))
        and (p.reconferir or not _feito(conn, caso_pasta, inv, e, agora))
    ]


def _upsert(conn: sqlite3.Connection, fonte_id: int, nome: str, caminho: str, **campos) -> sqlite3.Row:
    """Linha de ``fonte_arquivos``: cadastra uma vez. Hash já gravado não é tocado; o caminho só muda se o antigo
    deixou de existir."""
    r = conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (fonte_id, nome)).fetchone()
    if not r:
        cols = {"fonte_id": fonte_id, "zip_nome": nome, "zip_caminho": caminho} | campos
        conn.execute(
            f"INSERT INTO fonte_arquivos({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values())
        )
    else:
        if r["zip_caminho"] != caminho and not os.path.isfile(r["zip_caminho"]):
            conn.execute("UPDATE fonte_arquivos SET zip_caminho = ? WHERE id = ?", (caminho, r["id"]))
        if campos.get("sha512_google") and not r["sha512_google"]:
            conn.execute("UPDATE fonte_arquivos SET sha512_google = ? WHERE id = ?", (campos["sha512_google"], r["id"]))
    return conn.execute("SELECT * FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?", (fonte_id, nome)).fetchone()


@dataclass
class Cadastro:
    """O que o cadastro decidiu: as fontes tocadas, o que cada uma recebe nesta importação e onde fica cada zip."""

    fontes: list[dict] = field(default_factory=list)
    internos: dict[int, list[Interno]] = field(default_factory=dict)  # fonte → zips internos desta pasta
    ids: dict[tuple[str, str], int] = field(default_factory=dict)  # (zip externo, chave da conta) → fonte

    def da_conta(self, chave: str) -> int | None:
        return min((v for (_e, c), v in self.ids.items() if c == chave), default=None)


def _cadastrar(
    ctx: Contexto, p: ParamsGoogle, inv: Inventario, conta: ContaGoogle, cad: Cadastro, divergentes: list[str]
) -> None:
    for particao in entregas.particoes(inv, conta):
        _cadastrar_entrega(ctx, p, inv, conta, particao, cad, divergentes)


def _cadastrar_entrega(
    ctx: Contexto,
    p: ParamsGoogle,
    inv: Inventario,
    conta: ContaGoogle,
    particao: entregas.Particao,
    cad: Cadastro,
    divergentes: list[str],
) -> None:
    conn = ctx.conn
    f, regra = entregas.resolver(conn, particao)
    externos = {e.nome: e for e in inv.externos}
    antes = json.loads(f["parametros"] or "{}") if f else {}
    entrega = antes.get("entrega")
    if not f and (outras := entregas.fontes_da_conta(conn, conta.chave)):
        d = particao.data
        entrega = {
            "n": max(entregas.numero(o["parametros"]) for o in outras) + 1,
            "data": f"{d[:4]}-{d[4:6]}-{d[6:8]}" if d else None,
        }
    # o que esta importação já pôs na mesma fonte (duas pastas com partes da mesma entrega) entra junto
    internos = (cad.internos.get(f["id"], []) if f else []) + particao.internos
    protocolos = sorted({externos[i.externo].protocolo for i in internos})
    pdf = None
    # com uma subpasta por ofício, o PDF que vale é o do ofício em que a conta veio
    g = inv.entrega_de(particao.externos[0])
    if g and g.pdf and g.hashes:
        pdf = {"nome": os.path.basename(g.pdf), "sha256": _sha256_arquivo(g.pdf), "hashes": g.hashes.total}
    # só cadastro e aparelhos: fonte de dados cadastrais, sem itens; a quebra telemática que chegar depois cai na mesma
    # fonte (mesma chave) e ela passa a telemática, sem voltar
    so_cadastro = all(i.dados.produto in ("GoogleAccount", PRODUTO_APARELHO) for i in internos)
    modalidade = "telematica" if antes.get("modalidade") == "telematica" or not so_cadastro else "cadastral"
    parametros = antes | {
        "modalidade": modalidade,
        "chave": conta.chave,
        "email": conta.email,
        "gaia": conta.gaia,
        "android_ids": conta.android_ids,
        "protocolo": ", ".join(protocolos),
        "pdf_hashes": pdf or antes.get("pdf_hashes"),
        "timezone": ctx.config.timezone,
        "versao": VERSAO_COMPLETA,
    }
    if entrega:
        parametros["entrega"] = entrega
    rotulo = (f"{p.rotulo.strip()} — " if p.rotulo and p.rotulo.strip() else "") + f"Google — {conta.email}"
    if len({c.chave for c in inv.contas.values() if c.email == conta.email}) > 1:
        rotulo += f" (ID {conta.gaia})"
    rotulo += entregas.sufixo_rotulo(entrega)
    texto = json.dumps(parametros, ensure_ascii=False)
    if f:
        fonte_id = f["id"]
        conn.execute(
            "UPDATE fontes SET parametros = ?, rotulo = coalesce(?, rotulo), atualizado_em = ? WHERE id = ?",
            (texto, rotulo if p.rotulo else None, now_iso(), fonte_id),
        )
    else:
        fonte_id = conn.execute(
            "INSERT INTO fontes(tipo, rotulo, caminho, tamanho, parametros, importado_em, importado_por) "
            "VALUES ('google_telematico',?,?,?,?,?,?)",
            (rotulo, inv.pasta, 0, texto, now_iso(), ctx.usuario),
        ).lastrowid
        if entrega:
            ctx.log(f"{conta.email}: outra entrega desta conta; entra como a fonte #{fonte_id} ({entrega['n']}ª)")
    if regra == "identica":
        ctx.log(f"{conta.email}: estes zips repetem o que a fonte #{fonte_id} já tem; não viram outra fonte")
    for nome in particao.externos:
        e = externos[nome]
        cad.ids[(nome, conta.chave)] = fonte_id
        r = _upsert(
            conn, fonte_id, nome, e.caminho,
            tamanho=e.tamanho, categoria=e.categoria, alvo=e.protocolo, parte=e.numero,
        )  # fmt: skip
        if r["tamanho"] != e.tamanho:
            divergentes.append(f"{nome}: tamanho {e.tamanho} ≠ cadastrado {r['tamanho']}")
            continue
        for i in (i for i in particao.internos if i.externo == nome):
            x = _upsert(
                conn, fonte_id, i.nome, e.caminho,
                tamanho=i.tamanho, categoria=i.dados.produto, alvo=i.dados.codigo, parte=i.dados.parte,
                contentor_pai_id=r["id"], sha512_google=i.sha512_google,
            )  # fmt: skip
            outro_conteudo = x["tamanho"] != i.tamanho or (
                i.sha512_google and x["sha512_google"] and i.sha512_google != x["sha512_google"]
            )
            # o mesmo nome em dois externos da mesma entrega, com conteúdos diferentes: só o primeiro é lido
            if x["contentor_pai_id"] != r["id"] and outro_conteudo:
                divergentes.append(
                    f"{i.nome} (em {nome}): outro arquivo do mesmo nome já cadastrado nesta entrega; este NÃO foi lido"
                )
    cad.internos[fonte_id] = internos
    if not any(x["fonte_id"] == fonte_id for x in cad.fontes):
        cad.fontes.append(
            {"fonte_id": fonte_id, "chave": conta.chave, "email": conta.email, "gaia": conta.gaia, "criada": f is None}
        )


def _sha256_arquivo(caminho: str) -> str:
    with open(caminho, "rb") as arq:
        return hashlib.file_digest(arq, "sha256").hexdigest()


def retornos_indicios(inv: Inventario, conn: sqlite3.Connection) -> list[str]:
    """Os indícios dos IMEIs pedidos, com a conta pelo e-mail (a chave é o ID quando o e-mail se repete). Entram
    também os que a carta diz não ter localizado, como na página Retornos do Google: o mesmo IMEI pedido em dois
    ofícios é indício mesmo quando o Google não achou nada. O IMEI de aparelho extraído vem dos UFDR já no caso."""
    return indicios(
        (
            (c.entrega, c.tipo, c.valor, c.android_id, inv.contas[c.conta].email if c.conta else None)
            for c in inv.consultas
        ),
        imeis_ufdr(conn),
    )


def _tipo_contagem(consultas: list) -> dict:
    return {
        "imeis": sum(c.interno is not None and c.tipo == "imei" for c in consultas),
        "contas": sum(c.interno is not None and c.tipo != "imei" for c in consultas),
        "com_registros": sum(c.resultado == "com_registros" for c in consultas),
        "sem_registros": sum(c.resultado == "sem_registros" for c in consultas),
        "nao_localizados": sum(c.resultado == "nao_localizado" for c in consultas),
        "ligadas": sum(c.conta is not None for c in consultas),
    }


def _fonte_do_aparelho(conn: sqlite3.Connection, android_id: str) -> int | None:
    """Fonte do Google já no caso que tem o aparelho (de outra importação)."""
    r = conn.execute(
        "SELECT f.id FROM fontes f, json_each(f.parametros, '$.android_ids') a "
        "WHERE f.tipo = 'google_telematico' AND a.value = ? ORDER BY f.id",
        (android_id,),
    ).fetchone()
    return r[0] if r else None


def _registrar_retorno(ctx: Contexto, inv: Inventario, g: Entrega, cad: Cadastro) -> int:
    """Linha do ofício, cadastro dos arquivos (hash da carta; o calculado vem na passada) e as consultas, refeitas a
    cada importação (derivam só da pasta). Hash já calculado não é tocado."""
    conn = ctx.conn
    consultas = [c for c in inv.consultas if c.entrega == g.rotulo]
    inicios = sorted(c.inicio for c in consultas if c.inicio)
    fins = sorted(c.fim for c in consultas if c.fim)
    carta = g.carta
    campos = {
        "rotulo": g.rotulo,
        "autos": carta.autos if carta else None,
        "data_carta": carta.data if carta else None,
        "inicio": inicios[0] if inicios else None,
        "fim": fins[-1] if fins else None,
        "pasta": g.pasta,
        "carta_nome": os.path.basename(g.pdf) if g.pdf else None,
        "carta_sha256": _sha256_arquivo(g.pdf) if g.pdf else None,
        "anexo_nome": os.path.basename(g.anexo) if g.anexo else None,
        "anexo_sha256": _sha256_arquivo(g.anexo) if g.anexo else None,
        "hashes_carta": len(g.hashes.hashes) if g.hashes else None,
        "nao_localizados": json.dumps(carta.nao_localizados if carta else [], ensure_ascii=False),
        "atualizado_em": now_iso(),
    }
    r = _retorno(conn, g)
    if r:
        retorno_id = r["id"]
        # o rótulo é editável: o da pasta só entra se ninguém mudou
        campos["rotulo"] = r["rotulo"] or g.rotulo
        conn.execute(
            f"UPDATE retornos_google SET {', '.join(f'{k} = ?' for k in campos)} WHERE id = ?",
            (*campos.values(), retorno_id),
        )
    else:
        campos |= {"ref_interna": g.ref, "importado_em": now_iso(), "importado_por": ctx.usuario}
        retorno_id = conn.execute(
            f"INSERT INTO retornos_google({', '.join(campos)}) VALUES ({', '.join('?' * len(campos))})",
            list(campos.values()),
        ).lastrowid
    dono = {(i.externo, i.nome): c.chave for c in inv.contas.values() for i in c.internos}
    arquivo_id: dict[str, int] = {}
    for e in g.externos:
        pai = _arquivo_retorno(conn, retorno_id, e.nome, e.caminho, tamanho=e.tamanho)
        arquivo_id[e.nome] = pai
        for i in e.internos:
            chave = dono.get((e.nome, i.nome))
            fa = None
            if chave and (e.nome, chave) in cad.ids:
                x = conn.execute(
                    "SELECT id FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?",
                    (cad.ids[(e.nome, chave)], i.nome),
                ).fetchone()
                fa = x[0] if x else None
            arquivo_id[i.nome] = _arquivo_retorno(
                conn, retorno_id, i.nome, e.caminho,
                tamanho=i.tamanho, contentor_pai_id=pai, sha512_google=i.sha512_google, fonte_arquivo_id=fa,
            )  # fmt: skip
    conn.execute("DELETE FROM consultas_google WHERE retorno_id = ?", (retorno_id,))
    for c in consultas:
        fonte_id = None
        if c.conta:
            fonte_id = cad.ids.get((c.interno.externo, c.conta)) if c.interno else None
            fonte_id = fonte_id or cad.da_conta(c.conta)
        if fonte_id is None and c.android_id:
            fonte_id = _fonte_do_aparelho(conn, c.android_id)
        conn.execute(
            "INSERT INTO consultas_google(retorno_id, arquivo_id, tipo, valor, android_id, gaia, caminho, resultado, "
            "preservado, fonte_id, inicio, fim) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                retorno_id,
                arquivo_id.get(c.interno.nome) if c.interno else None,
                c.tipo,
                c.valor,
                c.android_id,
                c.gaia,
                json.dumps([list(x) for x in c.caminho], ensure_ascii=False) if c.caminho else None,
                c.resultado,
                c.preservado,
                fonte_id,
                c.inicio,
                c.fim,
            ),
        )
    return retorno_id


def _arquivo_retorno(conn: sqlite3.Connection, retorno_id: int, nome: str, caminho: str, **campos) -> int:
    r = conn.execute("SELECT * FROM retorno_arquivos WHERE retorno_id = ? AND nome = ?", (retorno_id, nome)).fetchone()
    if not r:
        cols = {"retorno_id": retorno_id, "nome": nome, "caminho": caminho} | campos
        return conn.execute(
            f"INSERT INTO retorno_arquivos({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            list(cols.values()),
        ).lastrowid
    if r["caminho"] != caminho and not os.path.isfile(r["caminho"]):
        conn.execute("UPDATE retorno_arquivos SET caminho = ? WHERE id = ?", (caminho, r["id"]))
    for k in ("sha512_google", "fonte_arquivo_id"):
        if campos.get(k) and not r[k]:
            conn.execute(f"UPDATE retorno_arquivos SET {k} = ? WHERE id = ?", (campos[k], r["id"]))
    return r["id"]
