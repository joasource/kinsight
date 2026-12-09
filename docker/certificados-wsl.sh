#!/usr/bin/env bash
# Descobre no Windows os certificados da instituição que faltam neste WSL (rede com inspeção HTTPS).
# Uso: docker/certificados-wsl.sh <pasta de saída>
# Não instala nada e não pede sudo: grava um .crt por certificado na pasta, para o instalar-wsl.sh instalar.
# Sai com 0 se, com eles, todos os sites conferidos passam; com 3 se algum ainda é recusado; com 4 se não
# conseguiu perguntar ao Windows.
#
# Só se confia no que o Windows desta máquina já confia, e de duas formas:
#   1. as CAs que o domínio publica no Active Directory (a PKI da própria instituição). As listas Root/CA do
#      Windows inteiras NÃO servem: trazem autoridades públicas antigas que o Linux já deixou de aceitar;
#   2. para um site que ainda falhe, a cadeia que o próprio Windows monta e aprova para o certificado dele.
# A inspeção é seletiva (numa rede institucional, o ollama.com era trocado e o github.com não), então o passo 1 vale mesmo
# quando todos os sites passam: no dia seguinte o bloqueio pode cair num deles.
set -euo pipefail

SAIDA=${1:?informe a pasta de saída}
SITES=${KINSIGHT_SITES:-"github.com download.docker.com registry-1.docker.io ghcr.io nvidia.github.io \
pypi.org files.pythonhosted.org registry.npmjs.org huggingface.co ollama.com"}
SISTEMA=${KINSIGHT_PACOTE_CA:-/etc/ssl/certs/ca-certificates.crt}

mkdir -p "$SAIDA"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

PS=$(command -v powershell.exe || true)
[ -n "$PS" ] || PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe

# windows <script do PowerShell>: a entrada vai para ele; devolve a saída sem o \r.
windows() {
  local codigo
  codigo=$(printf '%s' "\$ProgressPreference='SilentlyContinue'; $1" | iconv -f utf-8 -t utf-16le | base64 -w0)
  # o powershell.exe reclama quando a pasta atual é do Linux
  (cd /mnt/c 2>/dev/null || true; timeout 60 "$PS" -NoProfile -NonInteractive -EncodedCommand "$codigo" 2>/dev/null) |
    tr -d '\r'
}

# shellcheck disable=SC2016  # os $ abaixo são do PowerShell
PS_DOMINIO='
$ids = foreach ($l in "Root","CA") {
  Get-ChildItem "HKLM:\SOFTWARE\Microsoft\EnterpriseCertificates\$l\Certificates" -ErrorAction SilentlyContinue |
    ForEach-Object { $_.PSChildName }
}
Get-ChildItem Cert:\LocalMachine\Root, Cert:\LocalMachine\CA |
  Where-Object { $ids -contains $_.Thumbprint } | Sort-Object Thumbprint -Unique |
  ForEach-Object { [Convert]::ToBase64String($_.RawData) }
"FIM"'

# Entrada: a cadeia que o site apresentou, um certificado (DER em base64) por linha, o do site primeiro.
# shellcheck disable=SC2016
PS_CADEIA='
$certs = @([Console]::In.ReadToEnd() -split "\s+" | Where-Object { $_ } | ForEach-Object {
  New-Object Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList @(,[Convert]::FromBase64String($_)) })
$cadeia = New-Object Security.Cryptography.X509Certificates.X509Chain
$cadeia.ChainPolicy.RevocationMode = "NoCheck"
$certs | Select-Object -Skip 1 | ForEach-Object { [void]$cadeia.ChainPolicy.ExtraStore.Add($_) }
if ($cadeia.Build($certs[0])) {
  $cadeia.ChainElements | Select-Object -Skip 1 | ForEach-Object { [Convert]::ToBase64String($_.Certificate.RawData) }
}'

digital() { openssl x509 -noout -fingerprint -sha256 -in "$1" | sed 's/.*=//; s/://g'; }

# Digitais do que o Linux já aceita: não instalar de novo o que veio por outro nome (--ca, instalação anterior).
: >"$TMP/conhecidas"
if [ -f "$SISTEMA" ]; then
  awk -v dir="$TMP" '/BEGIN CERTIFICATE/ { n++; f = dir "/sis" n ".pem" } f { print > f }
    /END CERTIFICATE/ { close(f); f = "" }' "$SISTEMA"
  for a in "$TMP"/sis*.pem; do
    [ -f "$a" ] && digital "$a" >>"$TMP/conhecidas"
  done
fi

# guardar: lê certificados (DER em base64) e grava na saída os que são de autoridade, valem hoje e são novos.
guardar() {
  local linha d
  while IFS= read -r linha; do
    [[ $linha =~ ^[A-Za-z0-9+/=]{100,}$ ]] || continue
    base64 -d <<<"$linha" | openssl x509 -inform der -out "$TMP/um.pem" 2>/dev/null || continue
    openssl x509 -noout -checkend 0 -in "$TMP/um.pem" >/dev/null || continue
    grep -q 'CA:TRUE' <<<"$(openssl x509 -noout -ext basicConstraints -in "$TMP/um.pem" 2>/dev/null)" || continue
    d=$(digital "$TMP/um.pem")
    grep -qx "$d" "$TMP/conhecidas" && continue
    echo "$d" >>"$TMP/conhecidas"
    cp "$TMP/um.pem" "$SAIDA/kinsight-win-${d:0:16}.crt"
  done
}

# apresentado <site>: deixa a cadeia do site em $TMP/site. 0 = aceito, 1 = recusado, 2 = sem conexão.
apresentado() {
  cat "$SISTEMA" "$SAIDA"/*.crt >"$TMP/pacote.pem" 2>/dev/null || true
  timeout 15 openssl s_client -connect "$1:443" -servername "$1" -verify_hostname "$1" -showcerts \
    -no-CApath -no-CAstore -CAfile "$TMP/pacote.pem" </dev/null >"$TMP/site" 2>/dev/null || true
  grep -q 'BEGIN CERTIFICATE' "$TMP/site" || return 2
  grep -q 'Verify return code: 0 ' "$TMP/site"
}

falhou_windows=""
if [ -x "$PS" ] && windows "$PS_DOMINIO" </dev/null >"$TMP/dominio" && grep -qx FIM "$TMP/dominio"; then
  guardar <"$TMP/dominio"
else
  falhou_windows=1
  echo "   Não consegui perguntar ao Windows (powershell.exe)."
fi

recusados=() mudos=()
for site in $SITES; do
  r=0
  apresentado "$site" || r=$?
  if [ "$r" = 1 ] && [ -z "$falhou_windows" ]; then
    awk '/BEGIN CERTIFICATE/ { c = 1; next } /END CERTIFICATE/ { c = 0; print ""; next } c { printf "%s", $0 }' \
      "$TMP/site" | windows "$PS_CADEIA" >"$TMP/cadeia" || true
    guardar <"$TMP/cadeia"
    r=0
    apresentado "$site" || r=$?
  fi
  case $r in
    1) recusados+=("$site") ;;
    2) mudos+=("$site") ;;
  esac
done

[ ${#mudos[@]} -eq 0 ] || echo "   Sem resposta (rede ou bloqueio, não é certificado): ${mudos[*]}"
if [ ${#recusados[@]} -gt 0 ]; then
  echo "   Certificado ainda recusado em: ${recusados[*]}"
  [ -z "$falhou_windows" ] || exit 4
  exit 3
fi
[ -z "$falhou_windows" ] || exit 4
