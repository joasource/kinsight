"""Confere o contrato da API num caso importado: a resposta crua de cada rota GET bate com o modelo de resposta.

Uso:
    python scripts/conferir_contrato.py <pasta-ou-caso.db> [dominio ...] [--max N] [--mostrar K]

``dominio`` é o nome do módulo de rotas (``sintese``, ``conversas``…); sem nenhum, confere todas as rotas
GET que já declaram contrato. Cada rota é chamada com os ids que existem no caso (até ``--max`` por
parâmetro) e com cada valor fechado dos parâmetros de consulta (enum e sim/não), um de cada vez.

Comparação: o JSON que a rota devolve em produção (cru) × o mesmo JSON validado pelo modelo em modo
estrito (campo fora do contrato é erro) e serializado de volta (``exclude_unset``). Qualquer diferença —
campo a mais, tipo que o modelo converte (int→float), valor fora de um Literal — sai listada.

Só leitura: o banco do caso é aberto com ``mode=ro`` (uma rota que tente gravar falha e aparece na lista), o
``admin.db`` do controle do admin é anexado também só para leitura (sem criar tabelas nem expurgar instantâneos
vencidos, como o servidor faria), e nada é migrado. A instância é de mentira, a não ser que ``--instancia`` aponte
a de verdade (``data/instancia.db``), aberta igualmente só para leitura. Os dados do caso não saem da máquina; a saída
mostra só caminho, rota e o campo divergente (``--mostrar`` controla quantos exemplos por rota).
"""

from __future__ import annotations

import argparse
import importlib
import os
import pkgutil
import sqlite3
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Literal, get_args, get_origin

# Modelos em modo estrito (campo extra é erro); as rotas, em modo produção (devolvem o dict cru).
os.environ["KINSIGHT_CONTRATO_ESTRITO"] = "1"
os.environ["KINSIGHT_LOG"] = "WARNING"

# Parâmetro → consulta que dá os ids a usar (os mais interessantes primeiro).
IDS = {
    "conversa_id": "SELECT id FROM conversas ORDER BY id IN (SELECT conversa_id FROM dossies) DESC, id",
    "audio_id": "SELECT id FROM audios ORDER BY id",
    "anexo_id": "SELECT id FROM anexos ORDER BY id",
    "foto_id": "SELECT id FROM fotos_perfil ORDER BY id",
    "entidade_id": "SELECT id FROM entidades ORDER BY id",
    "voz_id": "SELECT id FROM vozes ORDER BY id",
    "rosto_id": "SELECT id FROM rostos ORDER BY id",
    "grupo_id": "SELECT id FROM rosto_grupos ORDER BY id",
    "busca_id": "SELECT id FROM rosto_buscas ORDER BY id",
    "bloco_id": "SELECT id FROM analise_blocos ORDER BY id",
    "tema_id": "SELECT id FROM temas ORDER BY id",
    "fato_id": "SELECT id FROM fatos ORDER BY id",
    "fio_id": "SELECT id FROM fios ORDER BY id",
    "amostra_id": "SELECT id FROM ref_amostras ORDER BY id",
    "experimento_id": "SELECT id FROM ref_experimentos ORDER BY id",
    "termo_id": "SELECT id FROM glossario ORDER BY id",
    "nome": "SELECT DISTINCT nome FROM avaliacoes_transcricao ORDER BY nome",
    "numero": "SELECT DISTINCT numero FROM pix_chaves WHERE numero IS NOT NULL UNION ALL SELECT numero FROM contas",
    # Filtros da barra (uma variante por valor, só os primeiros).
    "conversas": "SELECT id FROM conversas ORDER BY id IN (SELECT conversa_id FROM dossies) DESC, id",
    "conversa": "SELECT id FROM conversas ORDER BY id IN (SELECT conversa_id FROM dossies) DESC, id",
    "fontes": "SELECT id FROM fontes ORDER BY id",
    "entidade": "SELECT id FROM entidades WHERE alvo = 1 UNION ALL SELECT id FROM entidades",
    "ordem": "SELECT ordem FROM ref_itens ORDER BY relevancia IS NULL, ordem",
    "chave": "SELECT 'todos-' || t FROM (SELECT 'video' AS t UNION ALL SELECT 'imagem' UNION ALL SELECT 'documento')",
    # Controle do admin (registro de operações no admin.db, anexado só para leitura) e navegador de dados.
    "op_id": "SELECT id FROM adm.operacoes ORDER BY id DESC",
    "tabela": "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name",
    "id_": "SELECT id FROM conversas ORDER BY id",
    # Instância (só com --instancia): usuários e casos.
    "uid": "SELECT id FROM usuarios ORDER BY id",
    "slug": "SELECT slug FROM casos ORDER BY id",
    "tid": "SELECT id FROM tarefas WHERE operacao IN ('empacotar_caso', 'importar_pacote_caso') ORDER BY id DESC",
    "login": "SELECT login FROM usuarios ORDER BY id",
}
DA_INSTANCIA = {"uid", "slug", "tid", "login"}


def _ids(conn: sqlite3.Connection, nome: str, maximo: int) -> list[str]:
    sql = IDS.get(nome)
    if sql is None:
        return []
    try:
        return [str(r[0]) for r in conn.execute(f"{sql} LIMIT ?", (maximo,))]
    except sqlite3.OperationalError:
        return []


def _consultas(dependente: Any) -> list[Any]:
    """Parâmetros de consulta da rota e das suas dependências (os filtros da barra vêm de uma)."""
    return [*dependente.query_params, *(p for d in dependente.dependencies for p in _consultas(d))]


def _diferencas(a: Any, b: Any, caminho: str = "") -> list[str]:
    if isinstance(a, dict) and isinstance(b, dict):
        out = [f"{caminho}.{k}: só no cru" for k in a.keys() - b.keys()]
        out += [f"{caminho}.{k}: só no modelo" for k in b.keys() - a.keys()]
        for k in a.keys() & b.keys():
            out += _diferencas(a[k], b[k], f"{caminho}.{k}")
        return out
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return [f"{caminho}: {len(a)} × {len(b)} elementos"]
        return [d for i, (x, y) in enumerate(zip(a, b, strict=True)) for d in _diferencas(x, y, f"{caminho}[{i}]")]
    if a != b or type(a) is not type(b):
        return [f"{caminho}: {type(a).__name__} → {type(b).__name__}"]
    return []


def _generico(caminho: str) -> str:
    """Tira os índices de lista e as chaves numéricas, para agrupar a mesma divergência em vários itens."""
    import re

    return re.sub(r"\[\d+\]|\.\d+(?=\.|$|:)", "[]", caminho)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("caso", type=Path, help="pasta do caso ou o caso.db")
    ap.add_argument("dominios", nargs="*", help="módulos de rotas (sintese, conversas…); vazio = todos")
    ap.add_argument("--max", type=int, default=300, help="ids por parâmetro de caminho (padrão 300)")
    ap.add_argument("--mostrar", type=int, default=5, help="exemplos de divergência por rota (padrão 5)")
    ap.add_argument("--instancia", type=Path, help="instancia.db de verdade (usuários, acessos), só leitura")
    args = ap.parse_args()

    db = args.caso / "caso.db" if args.caso.is_dir() else args.caso
    if not db.is_file():
        print(f"Banco não encontrado: {db}")
        return 2

    tmp = tempfile.TemporaryDirectory()
    os.environ["KINSIGHT_CONFIG"] = str(Path(tmp.name) / "config.yaml")  # inexistente: instância descartável

    from fastapi.testclient import TestClient
    from pydantic import TypeAdapter

    import kinsight.api.respostas as respostas

    respostas.contrato = lambda modelo: {"responses": {200: {"model": modelo}}}  # rotas como em produção

    from kinsight.api import deps, routes
    from kinsight.api.app import create_app
    from kinsight.casos import Caso

    def abrir(arquivo: Path = db) -> sqlite3.Connection:
        c = sqlite3.connect(f"file:{arquivo}?mode=ro", uri=True, check_same_thread=False)
        c.row_factory = sqlite3.Row
        return c

    import kinsight.controle as controle

    def anexar_so_leitura(c: sqlite3.Connection) -> None:
        if any(r[1] == "adm" for r in c.execute("PRAGMA database_list")):
            return
        adm = controle.caminho_do_banco(c).with_name(controle.ARQUIVO)
        if adm.is_file():
            c.execute("ATTACH DATABASE ? AS adm", (f"file:{adm}?mode=ro",))
        else:  # caso sem controle do admin: tabelas vazias, em memória
            c.execute("ATTACH DATABASE ':memory:' AS adm")
            c.executescript(controle._SCHEMA.replace("PRAGMA adm.journal_mode=WAL;", ""))

    for nome in (
        "controle",
        "controle.acervo",
        "controle.backups",
        "controle.dados",
        "controle.produtos",
        "controle.registros",
    ):
        importlib.import_module(f"kinsight.{nome}").anexar = anexar_so_leitura

    caso = Caso(0, db.parent.name, db.parent.name, None, db.parent, False, "", None)

    def conn_ro():
        c = abrir()
        try:
            yield c
        finally:
            c.close()

    app = create_app(despachar=False)
    app.dependency_overrides[deps.current_user] = lambda: {"id": 0, "login": "conferencia", "papel": "admin"}
    app.dependency_overrides[deps.get_caso] = lambda: caso
    app.dependency_overrides[deps.get_conn] = conn_ro
    app.dependency_overrides[deps.acesso_caso] = lambda: "leitura"
    app.dependency_overrides[deps.Auditor] = lambda: lambda *a, **k: None  # a trilha gravaria no banco
    if args.instancia:

        def inst_ro():
            c = abrir(args.instancia)
            try:
                yield c
            finally:
                c.close()

        app.dependency_overrides[deps.get_inst] = inst_ro
        # Pacotes do caso abrem o banco de cada caso da instância: só leitura, sem migrar.
        importlib.import_module("kinsight.api.routes.pacote_caso")._abrir = lambda c: abrir(c.db_path)

    conn = abrir()
    anexar_so_leitura(conn)
    insto = abrir(args.instancia) if args.instancia else None
    if insto is not None:
        anexar_so_leitura(insto)
    rotas = []
    for dominio in args.dominios or sorted(m.name for m in pkgutil.iter_modules(routes.__path__)):
        for r in importlib.import_module(f"kinsight.api.routes.{dominio}").router.routes:
            modelo = (getattr(r, "responses", None) or {}).get(200, {}).get("model")
            if "GET" in getattr(r, "methods", ()) and modelo is not None:
                rotas.append((r, modelo))
    if not rotas:
        print("Nenhuma rota GET com contrato nesses domínios.")
        return 2

    total = falhas = 0
    with TestClient(app) as cliente:
        for rota, modelo in rotas:
            adaptador = TypeAdapter(modelo)
            urls = [(rota.path, {})]
            for p in rota.dependant.path_params:
                anot = p.field_info.annotation
                fechado = [str(v) for v in get_args(anot)] if get_origin(anot) is Literal else []
                origem = conn
                if insto is not None and (p.name in DA_INSTANCIA or "/instancia/" in rota.path):
                    origem = insto
                vals = fechado or _ids(origem, p.name, args.max) or ["999999"]
                urls = [(u.replace("{" + p.name + "}", v), q) for u, q in urls for v in vals]
            variantes: list[dict] = [{}]
            for p in _consultas(rota.dependant):  # inclui os filtros (Filt)
                anot = p.field_info.annotation
                fechados = getattr(anot, "__args__", None)
                if anot is bool or (fechados and bool in fechados):
                    variantes += [{p.alias: v} for v in ("true", "false")]
                elif fechados:
                    for a in (anot, *fechados):
                        if get_origin(a) is Literal:
                            variantes += [{p.alias: v} for v in get_args(a) if isinstance(v, str)]
                if p.name in IDS:
                    origem = insto if insto is not None and p.name in DA_INSTANCIA else conn
                    variantes = [v for v in variantes if v] if p.field_info.is_required() else variantes
                    variantes += [{p.alias: v} for v in _ids(origem, p.name, 5)]
            exemplos: dict[str, list[str]] = defaultdict(list)
            n = erros = nao_achados = 0
            for url, _ in urls:
                for q in variantes:
                    n += 1
                    resp = cliente.get(url, params=q)
                    if resp.status_code == 404:
                        nao_achados += 1
                        continue
                    alvo = f"{url}?{'&'.join(f'{k}={v}' for k, v in q.items())}" if q else url
                    if resp.status_code != 200:
                        erros += 1
                        exemplos[f"HTTP {resp.status_code}"].append(alvo)
                        continue
                    cru = resp.json()
                    try:
                        validado = adaptador.dump_python(
                            adaptador.validate_python(cru), mode="json", by_alias=True, exclude_unset=True
                        )
                    except Exception as e:
                        erros += 1
                        for linha in str(e).splitlines()[1:]:
                            if linha and not linha.startswith(" "):
                                exemplos[_generico(linha)].append(alvo)
                        continue
                    difs = _diferencas(cru, validado)
                    if difs:
                        erros += 1
                        for d in difs:
                            exemplos[_generico(d)].append(alvo)
            total += n
            falhas += erros
            situacao = "ok" if not erros else f"{erros} com diferença"
            if nao_achados:
                situacao += f" ({nao_achados} sem dado: 404)"
            print(f"{rota.path}  [{getattr(modelo, '__name__', modelo)}]  {n} chamadas: {situacao}")
            for chave, alvos in list(exemplos.items())[: args.mostrar]:
                print(f"    {chave}  ({len(alvos)}×, ex.: {alvos[0]})")
    conn.close()
    tmp.cleanup()
    print(f"\n{total} chamadas, {falhas} com diferença.")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
