#!/usr/bin/env bash
# Vai no pacote do docker/empacotar-instalador.sh e roda dentro do Ubuntu, chamado pelo instalar-kinsight.cmd:
# traz o código do kinsight.bundle ao lado (sem GitHub nem senha na máquina, e sem histórico) e chama o instalador.
# Rodar de novo com um pacote mais novo atualiza a instalação.
set -euo pipefail

PACOTE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
DESTINO=${KINSIGHT_DESTINO:-$HOME/kinsight}
morrer() {
  printf '\nParei: %s\n' "$*" >&2
  exit 1
}

# shellcheck disable=SC1091
. /etc/os-release
[ "$ID" = ubuntu ] || morrer "esta distribuição é $PRETTY_NAME. Rode: instalar-kinsight.cmd Ubuntu-24.04"
[ "$(id -u)" -ne 0 ] || morrer "abra o Ubuntu uma vez, crie o seu usuário e rode de novo."
if ! command -v git >/dev/null; then
  echo "Instalando o git…"
  sudo apt-get update
  sudo apt-get install -y git
fi

if [ ! -d "$DESTINO/.git" ]; then
  [ ! -e "$DESTINO" ] || morrer "$DESTINO já existe e não é uma instalação do kinsight."
  git clone "$PACOTE/kinsight.bundle" "$DESTINO"
  git -C "$DESTINO" remote remove origin # o pacote não tem o histórico do GitHub
else
  echo "Já instalado em $DESTINO: atualizando o código…"
  git -C "$DESTINO" fetch -q "$PACOTE/kinsight.bundle" main
  # reset --keep (e não merge): o pacote é um commit sem ancestral, e config.yaml, .env e data/ ficam como estão
  git -C "$DESTINO" reset -q --keep FETCH_HEAD ||
    morrer "o código em $DESTINO foi alterado e não dá para atualizar sozinho."
fi
exec "$DESTINO/docker/instalar-wsl.sh" --sim "$@"
