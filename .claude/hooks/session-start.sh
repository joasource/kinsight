#!/bin/bash
# Sessão do Claude Code na nuvem: deixa testes e lint prontos desde o início (mesmas dependências do CI).
# O contêiner vem sem o tesseract (o test_cli falha sem ele) e sem as dependências do projeto.
# Idempotente: o que já está instalado é pulado. Só roda na nuvem; na máquina local, nada muda.
set -euo pipefail

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}"
registro=/tmp/kinsight-session-start.log
: >"$registro"

como_root() {
  if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi
}

# Programas do sistema (README, passo 1): ffmpeg, OCR em português e pdftotext.
pacotes=(ffmpeg tesseract-ocr tesseract-ocr-por poppler-utils)
faltam=()
for p in "${pacotes[@]}"; do
  dpkg -s "$p" >/dev/null 2>&1 || faltam+=("$p")
done
if [ ${#faltam[@]} -gt 0 ]; then
  echo "session-start: instalando ${faltam[*]}"
  como_root apt-get update >>"$registro" 2>&1
  como_root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${faltam[@]}" >>"$registro" 2>&1
fi

# Python: o pacote em modo editável com pytest e ruff (pyproject.toml, extra dev).
echo "session-start: pip install -e .[dev]"
python3 -m pip install --quiet --disable-pip-version-check -e ".[dev]" >>"$registro" 2>&1

# Web: npm ci só quando o package-lock.json mudou desde a última instalação.
if [ ! -f web/node_modules/.package-lock.json ] || [ web/package-lock.json -nt web/node_modules/.package-lock.json ]; then
  echo "session-start: npm ci em web/"
  (cd web && npm ci --no-audit --no-fund >>"$registro" 2>&1)
fi

echo "session-start: pronto (registro em $registro)"
