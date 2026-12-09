#!/usr/bin/env bash
# Gera a pasta que se leva (pendrive, rede ou Release) para instalar o kinsight em outro computador com Windows.
# Uso: docker/empacotar-instalador.sh [pasta de destino]     (padrão: dist/instalador-kinsight)
# Vai SÓ o que a instalação usa, do commit atual, num commit único e SEM histórico: o histórico do git guarda
# o que já saiu do código (capturas de tela, nomes de caso nas mensagens) e não pode ir para outras máquinas.
# O arquivo ORIGEM guarda o commit de onde o pacote saiu (o construir.sh o grava na imagem e nos relatórios).
# Não vão dados de caso, config.yaml, .env, testes, planos nem anotações.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
destino=${1:-dist/instalador-kinsight}
[ -z "$(git status --porcelain)" ] || echo "Atenção: o que não está commitado fica de fora."

origem=$(git rev-parse HEAD)
data=$(git log -1 --format=%cI)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

git archive HEAD -- Dockerfile .dockerignore pyproject.toml LICENSE README.md .gitignore .env.example \
  config.example.yaml docker-compose.yml docker-compose.override.example.yml docker src web | tar -x -C "$tmp"
echo "$origem" >"$tmp/ORIGEM"

# Mesmo commit de origem, mesmo commit no pacote (o arquivo do bundle pode variar byte a byte): autor e data fixos. O -f vale para o que o .gitignore do projeto
# esconderia mas está versionado.
export GIT_AUTHOR_NAME=kinsight GIT_AUTHOR_EMAIL=kinsight@localhost GIT_AUTHOR_DATE=$data
export GIT_COMMITTER_NAME=kinsight GIT_COMMITTER_EMAIL=kinsight@localhost GIT_COMMITTER_DATE=$data
git -C "$tmp" init -q -b main
git -C "$tmp" add -A -f
git -C "$tmp" -c commit.gpgsign=false commit -q -m "kinsight ${origem:0:7} (pacote de instalação, sem histórico)"

mkdir -p "$destino"
rm -f "$destino/kinsight.bundle"
git -C "$tmp" bundle create --quiet "$(cd "$destino" && pwd)/kinsight.bundle" main HEAD
cp docker/windows/instalar.sh "$destino/instalar.sh"
sed 's/$/\r/' docker/windows/instalar-kinsight.cmd >"$destino/instalar-kinsight.cmd" # o cmd do Windows quer CRLF
echo "Pacote de ${origem:0:7} em $destino ($(du -sh "$destino" | cut -f1))."
echo "Copie a pasta para o computador (disco local) e dê dois cliques em instalar-kinsight.cmd."
