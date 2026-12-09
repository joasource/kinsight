# CAs da instituição

`docker/construir.sh` junta aqui (em `organizacao.crt`, fora do git) os certificados de
`/usr/local/share/ca-certificates/*.crt` do host, para a imagem confiar na inspeção HTTPS da rede da
instituição (sem eles, a montagem e as chamadas à Azure falham com "UnknownIssuer"). Em máquina sem CA
própria, a pasta fica só com este arquivo e nada muda.

No WSL, o `docker/instalar-wsl.sh` põe no host as CAs que o Windows da máquina já confia
(`docker/certificados-wsl.sh`), sem arquivo para exportar.
