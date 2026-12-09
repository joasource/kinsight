"""Confere, num caso importado, a prévia e o resultado das operações com os modelos declarados em cada uma.

Uso:
    python scripts/conferir_operacoes.py <pasta-ou-caso.db> [--instancia data/instancia.db] [--sem-previas]
                                         [--ufdr outro.ufdr ...] [--transcricoes transcriptions.db ...]

Resultados: os já gravados no caso (tabela ``execucoes``) e, com ``--instancia``, nas tarefas do caso
(``tarefas.resultado``), de toda operação que declara ``Resultado``. São os resultados de verdade, de todas as
versões que rodaram no caso: um campo que só versões antigas gravavam aparece aqui.

Prévias (das operações que declaram ``Previa``): as que só leem o caso (análise, busca, pessoas, síntese,
relatório, leitor, pacote, transcrição, vozes, mídia, rostos) e, com os arquivos do próprio caso, o UFDR de
cada fonte (importar de novo, fotos de perfil, arquivos do aparelho) e os UFDRs e bases de transcrição do IPED
indicados.

Comparação igual à do ``conferir_contrato.py``: o JSON cru × o mesmo JSON validado pelo modelo em modo estrito e
serializado de volta (``exclude_unset``). Só leitura: os bancos abrem com ``mode=ro`` e as prévias não gravam nada.
A saída mostra só a operação e o campo divergente, nunca o conteúdo do caso.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

os.environ["KINSIGHT_CONTRATO_ESTRITO"] = "1"
os.environ["KINSIGHT_LOG"] = "WARNING"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conferir_contrato import _diferencas, _generico


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("caso", type=Path)
    ap.add_argument("--instancia", type=Path, help="instancia.db de verdade (tarefas do caso), só leitura")
    ap.add_argument("--sem-previas", action="store_true", help="só os resultados gravados")
    ap.add_argument("--ufdr", type=Path, action="append", default=[], help="outro UFDR para a prévia (fonte nova)")
    ap.add_argument("--transcricoes", type=Path, action="append", default=[], help="transcriptions.db do IPED")
    ap.add_argument("--mostrar", type=int, default=5, help="exemplos de divergência por operação (padrão 5)")
    a = ap.parse_args()
    db = a.caso / "caso.db" if a.caso.is_dir() else a.caso

    tmp = tempfile.TemporaryDirectory()
    os.environ["KINSIGHT_CONFIG"] = str(Path(tmp.name) / "config.yaml")

    from pydantic import TypeAdapter, ValidationError

    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao, operacoes_disponiveis

    def abrir(arquivo: Path) -> sqlite3.Connection:
        c = sqlite3.connect(f"file:{arquivo}?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        return c

    conn = abrir(db)
    ops = {op.nome: op for op in operacoes_disponiveis()}
    contagem: Counter[str] = Counter()
    problemas: dict[str, list[str]] = defaultdict(list)

    def conferir(rotulo: str, modelo, cru) -> None:
        contagem[rotulo] += 1
        cru = json.loads(json.dumps(cru, ensure_ascii=False, default=str))
        try:
            ta = TypeAdapter(modelo)
            de_volta = ta.dump_python(ta.validate_python(cru), mode="json", exclude_unset=True)
        except ValidationError as e:
            problemas[rotulo] += [f"{'.'.join(map(str, x['loc']))}: {x['type']}" for x in e.errors()]
            return
        problemas[rotulo] += [_generico(d) for d in _diferencas(cru, de_volta)]

    # ─── resultados gravados ───
    gravados = [
        (r["tipo"], r["resultado"], "execucoes")
        for r in conn.execute(
            "SELECT tipo, resultado FROM execucoes WHERE estado = 'concluida' AND resultado IS NOT NULL"
        )
    ]
    if a.instancia:
        inst = abrir(a.instancia)
        pasta = str(db.parent.resolve())
        gravados += [
            (r["operacao"], r["resultado"], "tarefas")
            for r in inst.execute(
                "SELECT t.operacao, t.resultado FROM tarefas t JOIN casos c ON c.id = t.caso_id "
                "WHERE c.pasta = ? AND t.estado = 'concluida' AND t.resultado IS NOT NULL",
                (pasta,),
            )
        ]
    sem_modelo: Counter[str] = Counter()
    recusadas: Counter[str] = Counter()
    for nome, resultado, onde in gravados:
        op = ops.get(nome)
        if op is None or op.Resultado is None:
            sem_modelo[nome] += 1
            continue
        conferir(f"resultado {nome} ({onde})", op.Resultado, json.loads(resultado))

    # ─── prévias com os arquivos do caso ───
    if not a.sem_previas:
        config = ler_config(conn, db.parent.name)
        pedidos = []
        for f in conn.execute("SELECT id, tipo, caminho FROM fontes ORDER BY id"):
            if f["tipo"] != "ufdr" or not Path(f["caminho"]).is_file():
                continue
            pedidos += [
                ("importar_ufdr", {"ufdr": f["caminho"]}),
                ("importar_fotos", {"fonte_id": f["id"]}),
                ("importar_arquivos_aparelho", {"fonte_id": f["id"]}),
            ]
        pedidos += [
            ("analise_llm", {}),
            ("indexar_busca", {}),
            ("identificar_pessoas", {"usar_ia": False}),
            ("sintese", {}),
            ("relatorio", {}),
            ("leitor", {}),
            ("empacotar_caso", {"motivo": "conferência do contrato"}),
            ("transcrever", {"escopo": "todos"}),
            ("adotar_transcricao", {"versao": "iped"}),
            ("agrupar_vozes", {}),
            ("extrair_midia", {"visao": True}),
            ("detectar_rostos", {}),
            ("agrupar_rostos", {}),
        ]
        pedidos += [("importar_ufdr", {"ufdr": str(u)}) for u in a.ufdr]
        pedidos += [("importar_transcricoes", {"base": str(t)}) for t in a.transcricoes]
        for nome, parametros in pedidos:
            op = operacao(nome)
            if op.Previa is None:
                sem_modelo[f"prévia {nome}"] += 1
                continue
            print(f"prévia {nome} {parametros}…", file=sys.stderr, flush=True)
            try:
                previa = op.prever(op.Params.model_validate(parametros), conn, config)
            except ValueError as e:  # ex.: perfil de IA do caso que não existe na configuração descartável
                recusadas[f"prévia {nome}"] += 1
                print(f"    recusada: {e}", file=sys.stderr)
                continue
            conferir(f"prévia {nome}", op.Previa, previa)

    for rotulo, n in sorted(contagem.items()):
        p = problemas.get(rotulo, [])
        print(f"{'OK ' if not p else 'ERR'} {rotulo}: {n} conferido(s)" + (f", {len(p)} divergência(s)" if p else ""))
        for d, k in Counter(p).most_common(a.mostrar):
            print(f"      {d}  (×{k})")
    if recusadas:
        print("recusadas (não conferidas): " + ", ".join(f"{k} ×{v}" for k, v in sorted(recusadas.items())))
    if sem_modelo:
        print("sem modelo ainda: " + ", ".join(f"{k} ×{v}" for k, v in sorted(sem_modelo.items())))
    return 1 if any(problemas.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
