#!/usr/bin/env bash
# Instala o kinsight em contêiner num Ubuntu do WSL2, perguntando antes de cada etapa.
# Uso: docker/instalar-wsl.sh [--sim] [--ca arquivo|pasta|nenhum] [--drives d,g|nenhum] [--admin login]
# --sim aceita sozinho o que já viria como "sim"; o resto continua sendo perguntado.
# Sem --ca, os certificados da instituição são procurados no Windows (docker/certificados-wsl.sh).
# Pode rodar de novo à vontade: o que já está pronto é pulado e as respostas anteriores viram o padrão.
# KINSIGHT_SECO=1 só mostra o que seria feito.
set -euo pipefail

RAIZ=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
cd "$RAIZ"

SECO=${KINSIGHT_SECO:-}
OPC_CA="" OPC_DRIVES="" OPC_ADMIN="" OPC_SIM=""
CERTS_NOVOS="" # certificado novo obriga a reiniciar o Docker e a montar a imagem de novo
FEITOS=() PULADOS=()
COPIA_CONFIG="" # o config.yaml que já existia ganha uma cópia antes da primeira mudança

# ─── conversa ────────────────────────────────────────────────────────────────
titulo() { printf '\n\033[1m── %s\033[0m\n' "$*"; }
info() { printf '   %s\n' "$*"; }
aviso() { printf '   \033[33mAtenção:\033[0m %s\n' "$*"; }
morrer() {
  printf '\n\033[31mParei:\033[0m %s\n' "$*" >&2
  exit 1
}
feito() { FEITOS+=("$1"); }
pulado() { PULADOS+=("$1"); }

# Sem resposta (fim da entrada) não se assume nada: nada é instalado sem alguém dizer sim.
ler() {
  local __var=$1 __r
  printf '   %s ' "$2"
  IFS= read -r __r || morrer "sem resposta (rode num terminal interativo)."
  printf -v "$__var" '%s' "${__r:-${3:-}}"
}
# confirmar "pergunta" [s|n = o que o Enter vale]
confirmar() {
  local r padrao=${2:-s} dica="[S/n]"
  [ "$padrao" = n ] && dica="[s/N]"
  if [ -n "$OPC_SIM" ] && [ "$padrao" = s ]; then
    info "$1 sim"
    return 0
  fi
  while true; do
    ler r "$1 $dica" "$padrao"
    case $r in
      [sS]*) return 0 ;;
      [nN]*) return 1 ;;
    esac
  done
}
# Para o que o --sim não pode aceitar sozinho: interromper o que está rodando ou baixar modelo de IA.
confirmar_sempre() {
  local OPC_SIM=""
  confirmar "$@"
}
rodar() {
  if [ -n "$SECO" ]; then
    printf '   [seco] %s\n' "$*"
  else
    "$@"
  fi
}
# Logo depois do usermod este terminal ainda não está no grupo docker. O sudo para o próprio usuário relê os
# grupos sem sair e entrar de novo (o sg não existe no Ubuntu 26).
com_docker() {
  if [ -n "$SECO" ] || docker info >/dev/null 2>&1; then
    rodar "$@"
  else
    sudo -u "$(id -un)" -- "$@"
  fi
}

# ─── arquivos de configuração ────────────────────────────────────────────────
env_ler() { [ -f .env ] && sed -n "s/^$1=//p" .env | tail -n 1 || true; }
# Grava CHAVE=valor no .env sem passar o valor (pode ser a chave da Azure) como argumento de outro programa.
env_gravar() {
  if [ -n "$SECO" ]; then
    info "[seco] .env: $1"
    return
  fi
  local tmp linha achou=""
  tmp=$(umask 077 && mktemp .env.XXXXXX)
  {
    if [ -f .env ]; then
      while IFS= read -r linha || [ -n "$linha" ]; do
        if [[ $linha != "$1="* ]]; then
          printf '%s\n' "$linha"
        elif [ -z "$achou" ]; then # troca no lugar: rodar de novo não reordena o arquivo
          printf '%s=%s\n' "$1" "$2"
          achou=1
        fi
      done <.env
    fi
    [ -n "$achou" ] || printf '%s=%s\n' "$1" "$2"
  } >"$tmp"
  mv "$tmp" .env
}

# Edição pontual do config.yaml: os comentários dele são a documentação de quem instala.
# yaml_ler <recuo> <chave> [perfil]
yaml_ler() {
  awk -v recuo="$1" -v chave="$2" -v perfil="${3:-}" '
    BEGIN { dentro = (perfil == "") }
    perfil != "" && $0 ~ ("^    " perfil ":[ \t]*(#.*)?$") { dentro = 1; next }
    perfil != "" && dentro && $0 !~ /^[ \t]*(#|$)/ { match($0, /^ */); if (RLENGTH <= 4) dentro = 0 }
    dentro && index($0, sprintf("%*s%s:", recuo, "", chave)) == 1 {
      v = substr($0, recuo + length(chave) + 2)
      sub(/[ \t]+#.*$/, "", v); gsub(/^[ \t]+|[ \t]+$/, "", v); gsub(/^"|"$/, "", v)
      print v; exit
    }' config.yaml
}
# yaml_gravar <recuo> <chave> <valor> [perfil]
yaml_gravar() {
  if [ -n "$SECO" ]; then
    info "[seco] config.yaml: ${4:+$4.}$2 = $3"
    return
  fi
  local tmp
  if [ -z "$COPIA_CONFIG" ]; then
    COPIA_CONFIG="config.yaml.bak-$(date +%Y%m%d-%H%M%S)"
    cp -p config.yaml "$COPIA_CONFIG"
  fi
  tmp=$(mktemp config.yaml.bak-novo.XXXXXX)
  awk -v recuo="$1" -v chave="$2" -v valor="$3" -v perfil="${4:-}" '
    BEGIN { dentro = (perfil == "") }
    perfil != "" && $0 ~ ("^    " perfil ":[ \t]*(#.*)?$") { dentro = 1; print; next }
    perfil != "" && dentro && $0 !~ /^[ \t]*(#|$)/ { match($0, /^ */); if (RLENGTH <= 4) dentro = 0 }
    dentro && !trocou && index($0, sprintf("%*s%s:", recuo, "", chave)) == 1 {
      comentario = ""
      if (match($0, /[ \t]+#.*$/)) comentario = substr($0, RSTART)
      printf "%*s%s: \"%s\"%s\n", recuo, "", chave, valor, comentario
      trocou = 1; next
    }
    { print }' config.yaml >"$tmp"
  cat "$tmp" >config.yaml # cat, não mv: mantém dono e permissão do arquivo
  rm -f "$tmp"
}
valor_simples() { [[ $1 != *[\"\\]* ]]; }

# ─── etapas ──────────────────────────────────────────────────────────────────
conferir_windows() {
  titulo "0. Conferindo o WSL"
  [[ -n ${WSL_DISTRO_NAME:-} || $(uname -r) == *[Mm]icrosoft* ]] ||
    morrer "este script é só para o WSL. No Linux, use: docker/construir.sh && docker compose up -d"
  [[ $(uname -r) != *-Microsoft ]] || morrer "esta distribuição é WSL1. No PowerShell: wsl --set-version <nome> 2"
  [ "$(id -u)" -ne 0 ] || morrer "rode com o seu usuário, não como root (os arquivos do caso ficam no seu nome)."
  nvidia-smi >/dev/null 2>&1 ||
    morrer "a GPU NVIDIA não aparece no WSL. Instale o driver NVIDIA no WINDOWS (nunca dentro do WSL) e reabra."
  info "WSL2 e GPU: ok."

  local livre mem
  if [[ $RAIZ == /mnt/* ]]; then
    aviso "o projeto está num disco do Windows ($RAIZ). Os bancos dos casos podem travar ou corromper ali."
    info "O certo é clonar dentro do WSL, por exemplo em ~/kinsight."
    confirmar "Continuar assim mesmo?" n || morrer "clone o projeto em ~/kinsight e rode de novo."
  fi
  # o disco virtual do WSL anuncia 1 TB; quem enche de verdade é o C:
  for pasta in "$RAIZ" /mnt/c; do
    [ -d "$pasta" ] || continue
    livre=$(df -Pk "$pasta" | awk 'NR == 2 { print int($4 / 1048576) }')
    [ "$livre" -ge 30 ] || {
      aviso "só $livre GB livres em $pasta (a imagem e os modelos pedem uns 30 GB)."
      confirmar "Continuar?" n || morrer "libere espaço e rode de novo."
    }
  done
  mem=$(awk '/^MemTotal/ { print int($2 / 1048576) }' /proc/meminfo)
  if [ "$mem" -lt 11 ]; then
    aviso "o WSL tem só $mem GB de memória. Para dar mais, crie %UserProfile%\\.wslconfig no Windows com:"
    info "[wsl2]"
    info "memory=12GB"
  fi
}

ligar_systemd() {
  titulo "1. systemd (o Docker precisa dele)"
  if [ -d /run/systemd/system ]; then
    info "Já está ligado."
    return
  fi
  confirmar "Ligar o systemd no /etc/wsl.conf?" || morrer "sem systemd o Docker não sobe sozinho."
  local tmp
  tmp=$(mktemp)
  { [ -f /etc/wsl.conf ] && cat /etc/wsl.conf || true; } |
    awk '
      /^\[/ { boot = ($0 ~ /^\[boot\]/) }
      boot && /^[ \t]*systemd[ \t]*=/ { next }
      { print }
      /^\[boot\]/ { print "systemd=true"; tem = 1 }
      END { if (!tem) print "[boot]\nsystemd=true" }' >"$tmp"
  rodar sudo install -m 644 "$tmp" /etc/wsl.conf
  rm -f "$tmp"
  printf '\n   Agora, no PowerShell do Windows:  wsl --shutdown\n   Depois abra o Ubuntu de novo e rode este script outra vez.\n'
  exit 0
}

# Arquivo ou pasta com certificados (PEM ou DER) para o repositório do sistema.
cas_de_caminho() {
  local origem=$1 destino=/usr/local/share/ca-certificates arquivos=() a nome tmp
  if [[ $origem =~ ^[A-Za-z]: ]]; then origem=$(wslpath -u "$origem"); fi
  if [ -d "$origem" ]; then
    while IFS= read -r -d '' a; do arquivos+=("$a"); done < <(
      find "$origem" -maxdepth 1 -type f \( -iname '*.crt' -o -iname '*.cer' -o -iname '*.pem' \) -print0 | sort -z
    )
  elif [ -f "$origem" ]; then
    arquivos=("$origem")
  fi
  [ ${#arquivos[@]} -gt 0 ] || morrer "nenhum certificado em $origem"
  for a in "${arquivos[@]}"; do
    nome=$(basename "${a%.*}" | tr -c 'A-Za-z0-9._\n-' '_')
    tmp=$(mktemp)
    # O Windows costuma exportar em DER; e o construir.sh cola os arquivos, então cada um termina em nova linha.
    if grep -q 'BEGIN CERTIFICATE' "$a"; then
      { tr -d '\r' <"$a" && echo; } | sed '/^$/d' >"$tmp"
    else
      openssl x509 -inform der -in "$a" -out "$tmp" || morrer "$a não é um certificado."
    fi
    # Direto na pasta, sem subpasta: o construir.sh só leva para a imagem o que está aqui.
    rodar sudo install -m 644 "$tmp" "$destino/$nome.crt"
    rm -f "$tmp"
  done
  rodar sudo update-ca-certificates
  CERTS_NOVOS=1
  feito "${#arquivos[@]} certificado(s) da instituição"
}

cas_do_windows() {
  local pasta resultado=0 achados a manual
  pasta=$(mktemp -d)
  info "Procurando no Windows os certificados que faltam neste WSL…"
  bash docker/certificados-wsl.sh "$pasta" || resultado=$?
  achados=("$pasta"/*.crt)
  if [ -e "${achados[0]}" ]; then
    for a in "${achados[@]}"; do
      info "• $(openssl x509 -noout -subject -nameopt RFC2253,-esc_msb,utf8 -in "$a" | sed 's/^subject=//')"
    done
    if confirmar "Instalar estes ${#achados[@]} certificado(s), em que o seu Windows já confia?"; then
      cas_de_caminho "$pasta"
    else
      pulado "certificados da instituição"
    fi
  elif [ "$resultado" = 0 ]; then
    info "Nada a instalar: este WSL já confia em tudo o que precisa."
  fi
  rm -rf "$pasta"
  [ "$resultado" != 0 ] || return 0
  aviso "não resolvi sozinho. Se os downloads falharem, peça o certificado ao suporte de TI."
  ler manual "Caminho do certificado (Enter = seguir sem):"
  [ -z "$manual" ] || cas_de_caminho "$manual"
}

# Docker e Ollama leem os certificados só quando sobem.
reiniciar_apos_certificados() {
  local s
  for s in docker ollama; do
    systemctl is-active --quiet "$s" 2>/dev/null || continue
    local perguntar=confirmar
    if [ -n "$(docker ps -q 2>/dev/null)" ]; then
      aviso "há contêiner no ar: reiniciar interrompe as tarefas em andamento."
      perguntar=confirmar_sempre
    fi
    if $perguntar "Reiniciar o $s para ele enxergar os certificados?"; then
      rodar sudo systemctl restart "$s"
    fi
  done
}

instalar_cas() {
  titulo "2. Certificados da instituição (rede com inspeção HTTPS)"
  if ! command -v openssl >/dev/null; then
    rodar sudo apt-get update # o apt do Ubuntu baixa por http: funciona antes dos certificados
    rodar sudo apt-get install -y openssl ca-certificates
  fi
  case $OPC_CA in
    nenhum) pulado "certificados da instituição" ;;
    "") cas_do_windows ;;
    *) cas_de_caminho "$OPC_CA" ;;
  esac
  [ -z "$CERTS_NOVOS" ] || reiniciar_apos_certificados
}

# Só o comando "docker" não basta: sobra do Docker Desktop responde sem erro e sem motor nenhum atrás
# (já visto: "Já instalado:" sem versão e, em seguida, "docker.service does not exist").
motor_instalado() {
  command -v dockerd >/dev/null &&
    [[ $(docker --version 2>/dev/null) == "Docker version"* ]] &&
    docker compose version >/dev/null 2>&1
}

instalar_docker() {
  titulo "3. Docker"
  local cli=""
  cli=$(command -v docker || true)
  if [[ -n $cli && $(readlink -f "$cli") == *docker-desktop* ]]; then
    morrer "o Docker Desktop está ligado a este WSL, e o kinsight precisa do Docker de dentro do WSL.
Desligue em Docker Desktop > Settings > Resources > WSL integration e rode de novo."
  fi
  if motor_instalado; then
    info "Já instalado: $(docker --version)"
  else
    confirmar "Instalar o Docker Engine do repositório oficial (uns 500 MB)?" || morrer "sem Docker não há o que instalar."
    local codinome
    # shellcheck disable=SC1091
    codinome=$(. /etc/os-release && echo "$VERSION_CODENAME")
    rodar sudo apt-get update
    rodar sudo apt-get install -y ca-certificates curl
    rodar sudo install -m 0755 -d /etc/apt/keyrings
    rodar sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    rodar sudo chmod a+r /etc/apt/keyrings/docker.asc
    rodar sudo sh -c "echo 'deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $codinome stable' > /etc/apt/sources.list.d/docker.list"
    rodar sudo apt-get update
    rodar sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    hash -r
    [ -n "$SECO" ] || motor_instalado || morrer "o Docker foi instalado, mas o comando 'docker' que responde é outro.
Veja com: type -a docker   (apague ou renomeie o que não for /usr/bin/docker) e rode de novo."
    feito "Docker Engine"
  fi
  rodar sudo systemctl enable --now docker
  if ! grep -qw docker <<<"$(id -nG "$(id -un)")"; then
    rodar sudo usermod -aG docker "$(id -un)"
    info "Seu usuário entrou no grupo docker (vale nos próximos terminais)."
  fi
}

instalar_toolkit() {
  titulo "4. NVIDIA Container Toolkit (GPU dentro do contêiner)"
  if command -v nvidia-ctk >/dev/null && grep -q '"nvidia"' /etc/docker/daemon.json 2>/dev/null; then
    info "Já configurado."
    return
  fi
  confirmar "Instalar e configurar o NVIDIA Container Toolkit?" || morrer "o contêiner exige a GPU."
  local chave=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  rodar sudo apt-get install -y curl gpg
  rodar sh -c "curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor --yes -o $chave"
  rodar sh -c "curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list |
    sed 's#deb https://#deb [signed-by=$chave] https://#g' |
    sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list >/dev/null"
  rodar sudo apt-get update
  rodar sudo apt-get install -y nvidia-container-toolkit
  rodar sudo nvidia-ctk runtime configure --runtime=docker
  rodar sudo systemctl restart docker
  info "Testando a GPU num contêiner…"
  com_docker docker run --rm --gpus all ubuntu:24.04 nvidia-smi -L || morrer "o contêiner não enxergou a GPU."
  feito "NVIDIA Container Toolkit"
}

configurar_base() {
  titulo "5. Configuração e pastas"
  if [ -f config.yaml ]; then
    info "config.yaml já existe: fica como está."
  elif [ -n "$SECO" ]; then
    info "[seco] criaria o config.yaml a partir do exemplo"
  else
    cp config.example.yaml config.yaml
    COPIA_CONFIG=nenhuma # acabou de nascer do exemplo
    yaml_gravar 2 host 127.0.0.1 # o navegador do Windows alcança o WSL por localhost
    feito "config.yaml"
  fi
  if [ -f config.yaml ] && [[ $(yaml_ler 2 dados) == /mnt/* ]]; then
    aviso "caminhos.dados aponta para um disco do Windows: os bancos dos casos podem travar ou corromper ali."
  fi
  [ -f .env ] || rodar install -m 600 /dev/null .env

  local midia atual
  atual=$(env_ler KINSIGHT_MIDIA)
  info "Onde ficam as extrações (UFDR, zips da Apple e do Google)? Os bancos dos casos ficam dentro do WSL."
  while true; do
    ler midia "Pasta [${atual:-/mnt}]:" "${atual:-/mnt}"
    [ -d "$midia" ] && [[ $midia == /* ]] && break
    aviso "informe um caminho completo que exista."
  done
  env_gravar KINSIGHT_MIDIA "$midia"
  env_gravar KINSIGHT_MIDIA_PROPAGACAO rprivate # drive do Windows não aceita o rslave do Linux
  configurar_drives
}

configurar_drives() {
  local arquivo=docker-compose.override.yml achados=() atuais="" sugestao escolha d lista=() novo
  for d in /mnt/[a-z]; do
    [ -d "$d" ] && ls "$d" >/dev/null 2>&1 && achados+=("${d#/mnt/}")
  done
  if [ -f "$arquivo" ]; then
    atuais=$(sed -n 's#^ *- /mnt/\([a-z]\):/mnt/[a-z] *$#\1#p' "$arquivo" | paste -sd, -)
  fi
  sugestao=${atuais:-$(printf '%s\n' ${achados[@]+"${achados[@]}"} | grep -v '^c$' | paste -sd, - || true)}
  sugestao=${sugestao:-nenhum}
  info "Drives do Windows encontrados: ${achados[*]:-nenhum}"
  escolha=$OPC_DRIVES
  while true; do
    [ -n "$escolha" ] || ler escolha "Quais montar no contêiner, separados por vírgula (ou nenhum) [$sugestao]:" "$sugestao"
    escolha=$(echo "$escolha" | tr '[:upper:]' '[:lower:]' | tr -d ' :')
    [ "$escolha" = nenhum ] && break
    IFS=, read -ra lista <<<"$escolha"
    novo=""
    for d in "${lista[@]}"; do
      [[ $d =~ ^[a-z]$ && -d /mnt/$d ]] || novo="$d"
    done
    [ -z "$novo" ] && break
    aviso "o drive '$novo' não existe em /mnt."
    escolha=""
  done
  if [ "$escolha" = nenhum ]; then
    pulado "drives do Windows"
    return
  fi
  novo="# Gerado por docker/instalar-wsl.sh (fora do git): drives do Windows desta máquina.
services:
  kinsight:
    volumes:"
  for d in "${lista[@]}"; do novo+=$'\n'"      - /mnt/$d:/mnt/$d"; done
  if [ -f "$arquivo" ] && [ "$(cat "$arquivo")" = "$novo" ]; then
    info "Drives já configurados."
    return
  fi
  if [ -f "$arquivo" ]; then
    confirmar "Substituir o $arquivo atual?" || {
      pulado "drives do Windows (arquivo mantido)"
      return
    }
  fi
  if [ -n "$SECO" ]; then
    info "[seco] $arquivo com os drives $escolha"
  else
    printf '%s\n' "$novo" >"$arquivo"
    feito "drives $escolha no contêiner"
  fi
}

# ─── IA ──────────────────────────────────────────────────────────────────────
OLLAMA=http://127.0.0.1:11434
ollama_responde() { curl -fsS -m 3 "$OLLAMA/api/tags" >/dev/null 2>&1; }

garantir_ollama() {
  if ollama_responde; then
    info "Ollama já responde em $OLLAMA."
    return 0
  fi
  confirmar "Instalar o Ollama dentro do WSL (uns 2 GB)?" || return 1
  # O instalador do Ollama exige o zstd, que o Ubuntu do WSL não traz (visto numa distribuição nova).
  if ! command -v zstd >/dev/null; then
    rodar sudo apt-get update
    rodar sudo apt-get install -y zstd
  fi
  # pipefail e conferência explícita: quem chama usa o resultado num "if", onde o set -e não vale.
  if ! rodar bash -o pipefail -c "curl -fsSL https://ollama.com/install.sh | sh"; then
    aviso "a instalação do Ollama falhou (o motivo está acima). Rode o instalador de novo depois."
    return 1
  fi
  local i
  for i in $(seq 30); do
    if [ -n "$SECO" ] || ollama_responde; then
      feito "Ollama"
      return 0
    fi
    sleep 1
  done
  aviso "o Ollama foi instalado, mas não responde em $OLLAMA. Veja: systemctl status ollama"
  return 1
}

baixar_modelo() { # modelo, descrição do tamanho
  local nome=$1
  [[ $nome == *:* ]] || nome="$nome:latest"
  if ollama_responde && grep -qF "\"name\":\"$nome\"" <<<"$(curl -fsS "$OLLAMA/api/tags")"; then
    info "Modelo $1 já baixado."
    return
  fi
  if ! confirmar "Baixar o modelo $1 ($2)?"; then
    pulado "modelo $1"
    return
  fi
  if command -v ollama >/dev/null; then
    rodar ollama pull "$1"
  else # Ollama do Windows: não há comando aqui dentro, só a API
    rodar curl -fsS "$OLLAMA/api/pull" -d "{\"model\":\"$1\",\"stream\":false}"
  fi
  feito "modelo $1"
}

configurar_azure() {
  if [ -f config.yaml ] && [ -z "$(yaml_ler 6 tipo azure)" ]; then
    aviso "o config.yaml não tem o perfil 'azure'. Copie-o do config.example.yaml e rode de novo."
    pulado "Azure"
    return 1
  fi
  local url="" modelo="" versao="" chave="" tem
  if [ -f config.yaml ]; then
    url=$(yaml_ler 6 base_url azure)
    modelo=$(yaml_ler 6 modelo azure)
    versao=$(yaml_ler 6 api_version azure)
  fi
  [[ $url == *RECURSO* ]] && url=""
  [[ $modelo == NOME-DO-* ]] && modelo=""
  while true; do
    ler url "Endereço do recurso (https://….azure.com/) [${url}]:" "$url"
    [[ $url == https://* ]] && valor_simples "$url" && break
    aviso "o endereço começa com https://"
  done
  while true; do
    ler modelo "Nome do deployment [${modelo}]:" "$modelo"
    [ -n "$modelo" ] && valor_simples "$modelo" && break
  done
  ler versao "Versão da API [${versao:-2024-12-01-preview}]:" "${versao:-2024-12-01-preview}"
  valor_simples "$versao" || morrer "versão da API inválida."

  tem=$(env_ler AZURE_OPENAI_API_KEY)
  printf '   Chave da API (não aparece na tela%s): ' "${tem:+; Enter mantém a atual}"
  IFS= read -rs chave || morrer "sem resposta."
  echo
  yaml_gravar 6 base_url "$url" azure
  yaml_gravar 6 modelo "$modelo" azure
  yaml_gravar 6 api_version "$versao" azure
  if [ -n "$chave" ]; then
    env_gravar AZURE_OPENAI_API_KEY "$chave"
  elif [ -z "$tem" ]; then
    aviso "sem chave. Acrescente AZURE_OPENAI_API_KEY=… no .env depois."
  fi
  info "Lembre: além disto, cada caso precisa da autorização de IA externa registrada."
  feito "perfil Azure"
}

configurar_ia() {
  titulo "6. Inteligência artificial (triagem e síntese)"
  info "1) Azure   2) Ollama local (gemma4:e4b)   3) as duas   4) nenhuma por enquanto (não muda nada)"
  local escolha
  while true; do
    ler escolha "Qual vai usar? [4]:" 4
    [[ $escolha =~ ^[1-4]$ ]] && break
  done
  local azure="" local_=""
  case $escolha in
    1) azure=1 ;;
    2) local_=1 ;;
    3) azure=1 local_=1 ;;
    4) pulado "IA de triagem e síntese" ;;
  esac
  if [ -n "$azure" ]; then configurar_azure || azure=""; fi
  if [ -n "$local_" ]; then
    if garantir_ollama; then
      baixar_modelo gemma4:e4b "vários GB"
    else
      local_=""
      pulado "Ollama"
    fi
  fi
  local ativo=""
  if [ -n "$azure" ] && [ -n "$local_" ]; then
    confirmar "Usar a Azure como padrão dos casos novos? (não = IA local)" n && ativo=azure || ativo=local-gemma
  elif [ -n "$azure" ]; then
    ativo=azure
  elif [ -n "$local_" ]; then
    ativo=local-gemma
  fi
  [ -z "$ativo" ] || yaml_gravar 2 perfil_ativo "$ativo"

  info "A busca por significado usa o modelo bge-m3 e só roda na máquina (precisa do Ollama, mesmo com a Azure)."
  if confirmar "Quer a busca por significado?" n && garantir_ollama; then
    baixar_modelo bge-m3 "cerca de 1,2 GB"
  else
    pulado "busca por significado (a busca por palavra continua)"
  fi
}

# ─── imagem e servidor ───────────────────────────────────────────────────────
montar_imagem() {
  titulo "7. Imagem do kinsight"
  local padrao=s
  # O construir.sh marca a imagem com o commit: código atualizado ou certificado novo pedem outra montagem.
  if [ -z "$SECO" ] && [ -z "$CERTS_NOVOS" ] &&
    com_docker docker image inspect "kinsight:$(git rev-parse --short=7 HEAD)" >/dev/null 2>&1; then
    info "A imagem desta versão já existe."
    padrao=n
  else
    info "A primeira montagem baixa vários GB e leva de 20 a 40 minutos; as atualizações são bem mais rápidas."
  fi
  if confirmar "Montar a imagem agora?" "$padrao"; then
    com_docker bash docker/construir.sh
    feito "imagem kinsight:latest"
  elif [ -z "$SECO" ] && ! com_docker docker image inspect kinsight:latest >/dev/null 2>&1; then
    morrer "sem a imagem não há o que subir. Rode de novo quando quiser montar."
  fi
}

primeira_subida() {
  titulo "8. Primeira subida"
  if confirmar_sempre "Baixar (ou conferir) os modelos de reconhecimento de rostos? Uso não comercial."; then
    com_docker docker compose run --rm kinsight rostos preparar
  else
    pulado "modelos de rostos"
  fi

  local admins=0 login nome
  if [ -z "$SECO" ]; then
    admins=$(com_docker docker compose run --rm -T --entrypoint python kinsight -c \
      "from kinsight.casos import abrir_instancia; from kinsight.config import load_config
print(abrir_instancia(load_config()).execute(\"SELECT count(*) FROM usuarios WHERE papel='admin' AND ativo=1\").fetchone()[0])" |
      tail -n 1)
  fi
  if [ "$admins" = 0 ]; then
    info "Criando o administrador."
    login=$OPC_ADMIN
    [ -n "$login" ] || ler login "Login [admin]:" admin
    ler nome "Seu nome completo:"
    com_docker docker compose run --rm kinsight usuario criar "$login" --papel admin ${nome:+--nome "$nome"}
    feito "usuário $login"
  else
    info "Já existe administrador."
  fi

  local perguntar=confirmar pergunta="Subir o servidor agora?"
  if [ -z "$SECO" ] && [ -n "$(com_docker docker compose ps -q kinsight)" ]; then
    aviso "o kinsight está no ar: aplicar a versão nova interrompe as tarefas em andamento."
    perguntar=confirmar_sempre pergunta="Reiniciar o servidor agora?"
  fi
  if ! $perguntar "$pergunta"; then
    pulado "servidor (suba com: docker compose up -d)"
    return
  fi
  local porta i
  porta=$([ -f config.yaml ] && yaml_ler 2 port || true)
  porta=${porta:-8765}
  # As distribuições do WSL dividem a rede: outro kinsight na mesma porta responderia no lugar deste.
  if [ -z "$SECO" ] && [ -z "$(com_docker docker compose ps -q kinsight)" ] &&
    curl -fs -m 2 -o /dev/null "http://127.0.0.1:$porta/"; then
    morrer "a porta $porta já está em uso (outro kinsight, talvez em outra distribuição do WSL).
Pare o outro ou mude servidor.port no config.yaml e rode de novo."
  fi
  com_docker docker compose up -d
  info "Esperando o servidor…"
  for i in $(seq 60); do
    { [ -n "$SECO" ] || curl -fs -m 2 -o /dev/null "http://127.0.0.1:$porta/"; } && break
    [ "$i" -lt 60 ] || morrer "o servidor não respondeu. Veja: docker compose logs"
    sleep 2
  done
  feito "servidor no ar: abra http://127.0.0.1:$porta no navegador do Windows"
}

resumo() {
  titulo "Resumo"
  local i
  for i in ${FEITOS[@]+"${FEITOS[@]}"}; do info "✔ $i"; done
  for i in ${PULADOS[@]+"${PULADOS[@]}"}; do info "– pulado: $i"; done
  info "O WSL desliga quando não há terminal aberto: deixe uma janela do Ubuntu aberta enquanto usar."
}

principal() {
  while [ $# -gt 0 ]; do
    case $1 in
      --sim)
        OPC_SIM=1
        shift
        ;;
      --ca | --drives | --admin)
        [ $# -ge 2 ] || morrer "falta o valor de $1"
        case $1 in
          --ca) OPC_CA=$2 ;;
          --drives) OPC_DRIVES=$2 ;;
          --admin) OPC_ADMIN=$2 ;;
        esac
        shift 2
        ;;
      -h | --help)
        sed -n '2,8s/^# //p' "$RAIZ/docker/instalar-wsl.sh"
        return
        ;;
      *) morrer "opção desconhecida: $1" ;;
    esac
  done
  conferir_windows
  ligar_systemd
  instalar_cas
  instalar_docker
  instalar_toolkit
  configurar_base
  configurar_ia
  montar_imagem
  primeira_subida
  resumo
}

principal "$@"
