#!/usr/bin/env bash
# Monta a imagem kinsight:latest com o commit atual gravado (o contêiner não tem git).
# Uso: docker/construir.sh   e depois: docker compose up -d   (recria o contêiner com a imagem nova)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# Caminhos desta máquina para o docker-compose.yml, no .env (fora do git; o mesmo arquivo dos segredos do
# kinsight). Só acrescenta o que falta: valores já escritos, à mão ou numa execução anterior, ficam.
[ -f .env ] || { touch .env; chmod 600 .env; }
definir() { grep -q "^$1=" .env || { echo "$1=$2" >> .env; echo "  .env: $1=$2"; }; }
if ! grep -q "^KINSIGHT_MIDIA=" .env; then
  midia="/media/$(id -un)"   # onde o Ubuntu monta HDs externos (casos e extrações)
  # No WSL os discos são os do Windows, em /mnt, que não aceitam a propagação rslave do compose
  if [[ -n ${WSL_DISTRO_NAME:-} || $(uname -r) == *[Mm]icrosoft* ]]; then
    midia=/mnt
    definir KINSIGHT_MIDIA_PROPAGACAO rprivate
  fi
  if [ ! -d "$midia" ]; then
    echo "Pasta $midia não existe. Defina no .env onde ficam casos e extrações: KINSIGHT_MIDIA=/caminho" >&2
    exit 1
  fi
fi
definir KINSIGHT_DIR "$(pwd)"
definir KINSIGHT_MIDIA "${midia:-}"
definir KINSIGHT_UID "$(id -u)"
definir KINSIGHT_GID "$(id -g)"

# Rede com inspeção HTTPS (ex.: firewall institucional): as CAs da instituição instaladas no host entram na imagem,
# senão a montagem (uv, npm) e as chamadas à Azure falham com "UnknownIssuer". Fora do git (docker/ca/*.crt).
rm -f docker/ca/organizacao.crt
if compgen -G "/usr/local/share/ca-certificates/*.crt" >/dev/null; then
  cat /usr/local/share/ca-certificates/*.crt > docker/ca/organizacao.crt
  echo "  CAs da instituição na imagem: $(grep -c 'BEGIN CERTIFICATE' docker/ca/organizacao.crt)"
fi

sha=$(git rev-parse --short=7 HEAD)
# Pacote do instalador (sem histórico): o commit que vale é o de onde ele saiu, gravado em ORIGEM.
if [ -f ORIGEM ]; then sha=$(cut -c1-7 ORIGEM); fi
# mesmo critério do versao.py: mudança não commitada em src/ ou pyproject.toml
if [ -n "$(git status --porcelain -- src pyproject.toml)" ]; then sha="$sha+modificado"; fi
echo "Montando kinsight:latest ($sha)…"
# --network host: no WSL atrás da rede da instituição, a rede bridge do Docker baixava a 0,2 MB/s (o host, a 14 MB/s)
docker build --network host --build-arg KINSIGHT_COMMIT="$sha" -t kinsight:latest -t "kinsight:$(git rev-parse --short=7 HEAD)" .
