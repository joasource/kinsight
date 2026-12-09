"""Gera web/openapi.json, o contrato da API de onde saem os tipos da interface.

Uso:
    python scripts/gerar_openapi.py           # grava web/openapi.json
    python scripts/gerar_openapi.py --check   # falha se o arquivo estiver desatualizado (CI e hook)

Depois de gravar, ``npm run gerar-tipos`` (em web/) transforma o JSON em web/src/api/schema.d.ts.
O app é montado numa pasta temporária, sem tocar nos dados nem no config.yaml reais.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "web" / "openapi.json"


def gerar() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["KINSIGHT_CONFIG"] = str(Path(tmp) / "config.yaml")  # inexistente: só padrões
        os.environ["KINSIGHT_LOG"] = "WARNING"
        os.environ.pop("KINSIGHT_CONTRATO_ESTRITO", None)
        from kinsight.api.app import create_app

        esquema = create_app(despachar=False).openapi()
    # A versão muda a cada lançamento e não interessa aos tipos; fixá-la evita diffs à toa.
    esquema["info"]["version"] = "-"
    return json.dumps(esquema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    novo = gerar()
    if "--check" in sys.argv:
        if not DESTINO.exists() or DESTINO.read_text(encoding="utf-8") != novo:
            print("web/openapi.json desatualizado: rode python scripts/gerar_openapi.py e npm run gerar-tipos")
            return 1
        return 0
    DESTINO.write_text(novo, encoding="utf-8")
    print(f"gravado {DESTINO.relative_to(RAIZ)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
