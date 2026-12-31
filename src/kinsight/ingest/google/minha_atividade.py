"""Minha Atividade do Google (``MyActivity`` do retorno), lida no lugar e gravada no caso.

* Cada atividade vira um item de texto, numa conversa por produto (os usos de app numa conversa própria). O bloco
  idêntico repetido no arquivo, ou na parte repetida da exportação, é **um** item com o número de vezes. O rodapé
  "Why is this here?" não conta: o mesmo registro com e sem ele é um só, e "vezes" é o da forma que mais se repete.
* Avisos gerados pelo Google (notificações, cartões, anúncio exibido) são só contados.
* Gravações do Voice Match viram itens de áudio; as imagens do Gemini sem atividade, itens de imagem sem data.
* Marcas de exclusão e configurações não viram itens: ficam em ``fontes.parametros.atividade``.

A leitura é da fonte inteira, numa transação: se algum zip é novo, todos são relidos (as exclusões são agregadas sobre
o conjunto) e os itens se atualizam sem duplicar."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

from kinsight.db import now_iso, transaction
from kinsight.ingest.apple.itens import fechar_itens
from kinsight.ingest.duplicatas import origem_das_fontes
from kinsight.ingest.google import acesso, atividade, exclusoes, leitura
from kinsight.ingest.google.gravador import GravadorGoogle

APP = "google_atividade"
PREFIXO = "Minha Atividade — "
_RAIZ = "My Activity"
# sobe quando a leitura passa a guardar algo novo: o já lido (mesmo SHA-512) é relido, sem item repetido
# 2: linhas do arquivo do Google por dia e lote de exclusão
VERSAO = 2


@dataclass
class ResultadoAtividade:
    internos: int = 0  # lidos agora
    pulados: int = 0
    atividades: int = 0  # itens de atividade da fonte, entre os lidos agora
    novas: int = 0
    avisos_google: int = 0  # avisos gerados pelo Google, só contados
    gravacoes: int = 0
    imagens: int = 0
    exclusoes: int = 0  # ações de apagar (PRIMARY)
    apagadas: int = 0  # atividades apagadas (SECONDARY, distintas)
    itens: int = 0
    recusados: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class _Onde:
    linha: sqlite3.Row
    membro: str

    def origem(self) -> dict:
        return {"arquivo": f"{self.linha['zip_nome']} › {self.membro}", "tabela": None, "offset": None}


@dataclass
class _Arquivo:
    onde: _Onde
    sha256: str
    tamanho: int
    md5: str | None = None


@dataclass
class _Lido:
    # identificador → (atividade, onde apareceu primeiro, cópias no arquivo)
    com_e_sem: set[tuple[str, str]] = field(default_factory=set)  # vieram com e sem o "Why is this here?"
    atividades: dict[tuple[str, str], tuple[atividade.Atividade, _Onde, int]] = field(default_factory=dict)
    arquivos: dict[str, _Arquivo] = field(default_factory=dict)  # caminho no zip → gravação ou imagem
    acoes: dict[tuple, dict] = field(default_factory=dict)
    apagadas: Counter = field(default_factory=Counter)  # linha → cópias no arquivo
    configuracoes: dict[tuple, dict] = field(default_factory=dict)


def _sha(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest().upper()


def _ler_interno(
    lido: _Lido,
    linha: sqlite3.Row,
    z: zipfile.ZipFile,
    tick: Callable[[int], None],
    *,
    calcular_hashes: bool = False,
) -> None:
    infos = sorted((i for i in z.infolist() if not i.is_dir()), key=lambda i: i.header_offset)
    for info in infos:
        partes = info.filename.split("/")
        if len(partes) < 3 or partes[0] != _RAIZ:
            continue
        pasta, base = partes[1], partes[-1]
        onde = _Onde(linha, info.filename)
        sufixo = PurePosixPath(base).suffix.lower()
        if base == "MyActivity.html":
            formas: Counter = Counter()  # (identificador, com o "Why is this here?") → cópias
            vistas: dict[str, atividade.Atividade] = {}
            for a in atividade.blocos(pasta, z.read(info)):
                formas[(a.ident, a.porque)] += 1
                vistas.setdefault(a.ident, a)
            for ident, a in vistas.items():
                chave = (pasta, ident)
                vezes = max(formas[(ident, False)], formas[(ident, True)])
                if formas[(ident, False)] and formas[(ident, True)]:
                    lido.com_e_sem.add(chave)
                antes = lido.atividades.get(chave)
                if antes:  # a parte repetida da exportação não soma cópias
                    lido.atividades[chave] = (antes[0], antes[1], max(antes[2], vezes))
                else:
                    lido.atividades[chave] = (a, onde, vezes)
        elif pasta == "Deletion Markers" and base == "PRIMARY.csv":
            for x in exclusoes.acoes(z.read(info)):
                lido.acoes.setdefault((x["data"], x["registro"], tuple(x["produtos"])), x)
        elif pasta == "Deletion Markers" and base == "SECONDARY.csv":
            linhas = exclusoes.apagadas(z.read(info))
            lido.apagadas |= Counter(linhas)  # a parte repetida da exportação não soma cópias
        elif pasta == "Settings" and sufixo == ".csv":
            for x in exclusoes.configuracoes(z.read(info)):
                lido.configuracoes.setdefault((x["chave"], x["data"], x["estado"]), x)
        elif sufixo in (".mp3", ".gtraw"):
            dados = z.read(info)
            md5 = hashlib.md5(dados, usedforsecurity=False).hexdigest().upper() if calcular_hashes else None
            lido.arquivos.setdefault(info.filename, _Arquivo(onde, _sha(dados), len(dados), md5))
        tick(info.compress_size)


def _nome_produto(produto: str) -> str:
    return atividade.PRODUTOS.get(produto, produto)


def _conversa(g: GravadorGoogle, jid: str, nome: str) -> int:
    return g.conversa(f"atividade:{jid}", PREFIXO + nome, app=APP)


def _gravar(
    g: GravadorGoogle, lido: _Lido, res: ResultadoAtividade, progresso: Callable[[int, int], None] | None
) -> dict:
    """Itens; devolve os números por produto e grupo."""
    produtos: dict[str, Counter] = {}
    grupos: Counter = Counter()
    avisos: dict[str, Counter] = {}
    usados: set[str] = set()
    total = len(lido.atividades)
    for n, ((produto, ident), (a, onde, vezes)) in enumerate(lido.atividades.items()):
        if progresso and not n % 500:
            progresso(n, total)
        nome_produto = _nome_produto(produto)
        if a.grupo == atividade.AVISO:
            mes = a.ts.strftime("%Y-%m") if a.ts else "sem data"
            avisos.setdefault(nome_produto, Counter())[mes] += 1
            res.avisos_google += 1
            continue
        pasta = str(PurePosixPath(onde.membro).parent)
        gravacao = next((m for x in a.arquivos if (m := f"{pasta}/{x}") in lido.arquivos), None)
        arq = lido.arquivos.get(gravacao) if gravacao else None
        audio = bool(arq) and gravacao.lower().endswith(".mp3")
        if a.grupo == atividade.APP:
            conversa = _conversa(g, "apps", "Apps usados")
        else:
            conversa = _conversa(g, produto, nome_produto)
        meta = {
            "produto": nome_produto,
            "produto_original": produto,
            "grupo": a.grupo,
            "acao": a.original,
            "url": a.url,
            "dominio": a.dominio,
            "canal": a.canal,
            "detalhes": a.detalhes,
            "vezes": vezes if vezes > 1 else None,
            "com_e_sem_porque": True if (produto, ident) in lido.com_e_sem else None,
            "local": a.local,
        }
        item = g.item(
            origem_id=f"atividade:{produto}:{ident}",
            zip_nome=(arq.onde if audio else onde).linha["zip_nome"],
            membro=gravacao if audio else onde.membro,
            ext="mp3" if audio else "html",
            tipo="audio" if audio else "texto",
            app=APP,
            conversa_id=conversa,
            nome=PurePosixPath(gravacao).name if audio else a.texto.split("\n", 1)[0][:200],
            texto=a.texto,
            ts=a.ts,
            ts_fonte="registro",
            de_titular=1,  # ação registrada na conta
            sha256=arq.sha256 if audio else None,
            md5=arq.md5 if audio else None,
            tamanho=arq.tamanho if audio else None,
            detalhes={
                "atividade": {k: v for k, v in meta.items() if v not in (None, "", [])},
                "origem": [onde.origem()],
            },
            contentor=(arq.onde.linha["id"], 0, arq.tamanho) if audio else None,
            contentor_membro=gravacao if audio else None,
        )
        if audio:
            usados.add(gravacao)
            res.gravacoes += 1
            g.anexo_no_membro(
                item,
                1,
                nome=PurePosixPath(gravacao).name,
                tipo="audio",
                mime="audio/mpeg",
                tamanho=arq.tamanho,
                sha256=arq.sha256,
                md5=arq.md5,
                membro=gravacao,
                contentor_id=arq.onde.linha["id"],
                vinculo="atividade",
                origem_id=f"atividade:{produto}:{ident}",
            )
        res.atividades += 1
        grupos[a.grupo] += 1
        produtos.setdefault(nome_produto, Counter()).update({"itens": 1, "registros": vezes})
    _gravar_soltos(g, lido, usados, res)
    return {
        "produtos": {p: dict(sorted(c.items())) for p, c in sorted(produtos.items())},
        "grupos": dict(sorted(grupos.items())),
        "avisos": {p: dict(sorted(c.items())) for p, c in sorted(avisos.items())},
    }


def _gravar_soltos(g: GravadorGoogle, lido: _Lido, usados: set[str], res: ResultadoAtividade) -> None:
    """Imagens do Gemini e gravações que nenhum bloco cita: sem data (a do zip é a da exportação). O mesmo conteúdo
    com dois nomes é um item."""
    vistos: set[str] = set()
    for membro, arq in sorted(lido.arquivos.items()):
        if membro in usados or arq.sha256 in vistos:
            continue
        vistos.add(arq.sha256)
        pasta = PurePosixPath(membro).parent.name
        nome = PurePosixPath(membro).name
        audio = membro.lower().endswith(".mp3")
        rotulo = f"{_nome_produto(pasta)} ({'gravações' if audio else 'imagens'})"
        origem_id = f"atividade:arquivo:{arq.sha256}"
        item = g.item(
            origem_id=origem_id,
            zip_nome=arq.onde.linha["zip_nome"],
            membro=membro,
            ext="mp3" if audio else "png",
            tipo="audio" if audio else "imagem",
            app=APP,
            conversa_id=_conversa(g, f"arquivos:{pasta}", rotulo),
            nome=nome,
            texto=None,
            ts=None,
            ts_fonte="desconhecida",
            de_titular=None,
            sha256=arq.sha256,
            md5=arq.md5,
            tamanho=arq.tamanho,
            detalhes={
                "atividade": {"produto": _nome_produto(pasta), "produto_original": pasta, "grupo": atividade.OUTRA},
                "origem": [arq.onde.origem()],
            },
            contentor=(arq.onde.linha["id"], 0, arq.tamanho) if audio else None,
            contentor_membro=membro if audio else None,
        )
        g.anexo_no_membro(
            item,
            1,
            nome=nome,
            tipo="audio" if audio else "imagem",
            mime="audio/mpeg" if audio else "image/png",
            tamanho=arq.tamanho,
            sha256=arq.sha256,
            md5=arq.md5,
            membro=membro,
            contentor_id=arq.onde.linha["id"],
            vinculo="atividade",
            origem_id=origem_id,
        )
        if audio:
            res.gravacoes += 1
        else:
            res.imagens += 1


def _fatos(lido: _Lido, res: ResultadoAtividade) -> dict:
    lotes, massa = exclusoes.agregar(lido.apagadas)
    acoes = exclusoes.classificar(list(lido.acoes.values()))
    res.exclusoes, res.apagadas = len(acoes), len(lido.apagadas)
    return {
        "exclusoes": {
            "acoes": acoes,
            "lotes": lotes,
            "massa": massa,
            "linhas_brutas": sum(lido.apagadas.values()),
            "linhas_distintas": len(lido.apagadas),
        },
        "configuracoes": [lido.configuracoes[k] for k in sorted(lido.configuracoes, key=str)],
    }


def resumo(conn: sqlite3.Connection, fonte_id: int) -> dict | None:
    """Os números da Minha Atividade de uma fonte (cartão e relatório); ``None`` se não houve leitura."""
    par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0] or "{}")
    estado = par.get("atividade")
    if not estado or not estado.get("lidos"):
        return None
    exc = estado.get("exclusoes") or {}
    acoes = exc.get("acoes") or []
    automaticas = [a for a in acoes if a["tipo"] == "automatica"]
    periodos = [a for a in acoes if a["tipo"] == "periodo"]
    return {
        "itens": sum(estado.get("grupos", {}).values()),
        "grupos": estado.get("grupos") or {},
        "produtos": [{"produto": p, "itens": c["itens"]} for p, c in (estado.get("produtos") or {}).items()],
        "avisos": sum(n for meses in (estado.get("avisos") or {}).values() for n in meses.values()),
        "gravacoes": estado.get("gravacoes", 0),
        "imagens": estado.get("imagens", 0),
        "automatica": {
            "meses": automaticas[-1]["meses"],
            "vezes": len(automaticas),
            "ultima": automaticas[-1]["data"],
        }
        if automaticas
        else None,
        "periodos": {"vezes": len(periodos), "primeira": periodos[0]["data"], "ultima": periodos[-1]["data"]}
        if periodos
        else None,
        "registros": sum(a["tipo"] == "registros" for a in acoes),
        "apagadas": exc.get("linhas_distintas", 0),
        "massa": exc.get("massa") or [],
        "configuracoes": estado.get("configuracoes") or [],
    }


def exclusoes_em_massa(conn: sqlite3.Connection, fontes: list[int] | None = None) -> list[dict]:
    """Os dias de exclusão em massa das fontes ativas, para a linha do tempo."""
    saida = []
    origem, vistos = origem_das_fontes(conn), set()
    for r in conn.execute(
        "SELECT id, rotulo, parametros FROM fontes WHERE tipo = 'google_telematico' AND fora_em IS NULL ORDER BY id"
    ):
        if fontes and r["id"] not in fontes:
            continue
        estado = json.loads(r["parametros"] or "{}").get("atividade") or {}
        for m in (estado.get("exclusoes") or {}).get("massa") or []:
            chave = (origem.get(r["id"], r["id"]), m["dia"])
            if r["id"] in origem and chave in vistos:
                continue
            vistos.add(chave)
            saida.append({"fonte_id": r["id"], "rotulo": r["rotulo"]} | m)
    return sorted(saida, key=lambda m: (m["dia"], m["fonte_id"]))


def ler_atividade(
    conn: sqlite3.Connection,
    fonte_id: int,
    *,
    pasta_caso: Path,
    tz: ZoneInfo,
    gap_min: int,
    calcular_hashes: bool = False,
    progresso: Callable[[int, int, str], None] | None = None,
    log: Callable[[str, str], None] | None = None,
) -> ResultadoAtividade:
    """``progresso(feito, total, nome)``: bytes na leitura, atividades na gravação."""
    fonte = conn.execute("SELECT * FROM fontes WHERE id = ? AND tipo = 'google_telematico'", (fonte_id,)).fetchone()
    if fonte is None:
        raise ValueError(f"A fonte #{fonte_id} não é um retorno do Google.")
    par = json.loads(fonte["parametros"] or "{}")
    res = ResultadoAtividade()
    estado = par.get("atividade") or {}
    antes = (estado.get("lidos") or {}) if estado.get("versao") == VERSAO else {}
    internos = leitura.internos_conferidos(conn, fonte_id, "MyActivity", res.recusados)
    if all(antes.get(r["zip_nome"]) == r["sha512"] for r in internos):
        res.pulados = len(internos)
        internos = []
    lido = _Lido()
    lidos = {}
    total = sum(r["tamanho"] or 0 for r in internos)
    feito = 0
    for r in internos:
        nome = r["zip_nome"]

        def tick(n: int, nome=nome) -> None:
            nonlocal feito
            feito += n
            if progresso:
                progresso(min(feito, total), total, nome)

        try:
            with (
                acesso.zip_do_interno(r, pasta_caso) as z,
            ):
                _ler_interno(lido, r, z, tick, calcular_hashes=calcular_hashes)
        except leitura.ERROS_NO_ZIP as e:
            res.recusados.append(f"{nome}: {e}")
            continue
        lidos[nome] = r["sha512"]
    res.internos = len(lidos)

    # O estado (exclusões, grupos) é regravado só com o que foi lido agora: sem um zip já lido, as exclusões que só ele
    # mostrava sumiriam. Fica como estava até todos abrirem.
    if lidos and (faltam := sorted(set(estado.get("lidos") or {}) - set(lidos))):
        res.recusados.append(
            f"{', '.join(faltam)}: já lido antes e agora indisponível; a Minha Atividade ficou como estava "
            "(os zips novos entram quando todos puderem ser lidos)"
        )
        lidos = {}

    if lidos:
        g = GravadorGoogle(conn, fonte_id, str(par.get("gaia") or ""), {"apple_id": par.get("email")}, tz)
        g.conta_info = {"ds_id": par.get("gaia"), "nome": (par.get("conta") or {}).get("nome")}
        conta_antes = "SELECT count(*) FROM audios WHERE fonte_id = ? AND app = ?"
        ja = conn.execute(conta_antes, (fonte_id, APP)).fetchone()[0]
        with transaction(conn):
            numeros = _gravar(g, lido, res, progresso and (lambda n, t: progresso(n, t, "gravando")))
            res.novas = conn.execute(conta_antes, (fonte_id, APP)).fetchone()[0] - ja
            par = json.loads(conn.execute("SELECT parametros FROM fontes WHERE id = ?", (fonte_id,)).fetchone()[0])
            par["atividade"] = (
                {"em": now_iso(), "versao": VERSAO, "lidos": dict(sorted(lidos.items())), "recusados": res.recusados}
                | numeros
                | {"gravacoes": res.gravacoes, "imagens": res.imagens}
                | _fatos(lido, res)
            )
            conn.execute(
                "UPDATE fontes SET parametros = ?, atualizado_em = ? WHERE id = ?",
                (json.dumps(par, ensure_ascii=False), now_iso(), fonte_id),
            )
            fechar_itens(conn, fonte_id, res, gap_min)
    res.recusados = list(dict.fromkeys(res.recusados))
    if log:
        for x in res.recusados:
            log(f"Não lido: {x}", "aviso")
    return res
