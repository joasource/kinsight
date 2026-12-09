#!/usr/bin/env bash
# Regrava docker/requirements.txt com as versões do ambiente Python atual (rodar com o ambiente conda ativo,
# depois de atualizar dependências). Fora: o próprio kinsight e as ferramentas de desenvolvimento.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
{
  echo "# Versões exatas do ambiente conda da máquina (pip freeze, $(date +%F)), sem o kinsight e sem as ferramentas de"
  echo "# desenvolvimento. Instaladas com --no-deps: o faster-whisper pede \"onnxruntime\" (CPU), mas aqui vai o -gpu."
  echo "# Atualizar: docker/congelar.sh"
  python -m pip freeze \
    | grep -vE "^-e |^(coverage|httpx2|pytest|pytest-cov|ruff|iniconfig|pluggy)==" \
    | sed -E "s|^packaging @ .*|packaging==$(python -c 'import packaging; print(packaging.__version__)')|"
} > docker/requirements.txt
echo "docker/requirements.txt: $(grep -c '==' docker/requirements.txt) pacotes"
