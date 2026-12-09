# kinsight

Plataforma de análise forense de celulares apreendidos. Recebe a extração do aparelho feita pelo **Cellebrite (relatório UFDR)**, de Android ou iPhone, e organiza num só caso as mensagens, áudios, imagens, vídeos, documentos, ligações e contatos. Com isso, o analista lê, pesquisa, identifica pessoas e produz o relatório, apoiado por IA que roda na própria máquina.

**Princípios**

- **Integridade:** cada arquivo é conferido pelo SHA-256 registrado na extração.
- **Rastreabilidade:** todo resultado aponta para o item e a referência de origem no relatório UFDR.
- **IA como pista, não como conclusão:** o que a IA produz é sugestão; quem decide é o analista.
- **Sigilo:** o processamento é local e nada sai da máquina sem autorização registrada no caso.

---

## Como funciona

O trabalho num caso segue quatro etapas:

```
Importar  →  Processar  →  Analisar e revisar  →  Entregar
```

### 1. Importar

- Lê o relatório UFDR: conversas do WhatsApp, SMS, ligações, contatos, mídias e itens **apagados e recuperados**.
- No iPhone, lê também a mídia do backup do WhatsApp no iCloud que vem dentro da extração.
- Opcionalmente, traz os arquivos do aparelho que não estão em nenhuma conversa (câmera, downloads, documentos).
- **Vários aparelhos no mesmo caso:** a mesma mensagem registrada em dois celulares conta uma vez, e o cruzamento mostra o que só um lado tem, que pode indicar mensagem apagada no outro.

### 2. Processar

- **Transcrição** dos áudios e da fala dos vídeos (Whisper).
- **Leitura de texto** nas imagens (OCR) e nos PDFs.
- **Descrição de imagens e vídeos** por modelo de visão.
- **Triagem por IA:** lê cada conversa em ordem, com memória do que veio antes, e marca a relevância de cada item (0 a 3), com resumo, citações literais e as pessoas, telefones, valores, veículos e contas mencionados.
- **Vozes e rostos:** agrupa os áudios do mesmo falante e os rostos da mesma pessoa nas imagens e vídeos.

Tudo roda localmente (Ollama e GPU NVIDIA, se houver). Uma API externa compatível com OpenAI só é usada se o caso autorizar.

### 3. Analisar e revisar

- **Leitor de conversas** no visual do aplicativo, com a análise ao lado de cada mensagem.
- **Busca** por palavra ou **por significado**, que acha a mesma ideia escrita com outras palavras ou gírias.
- **Painel** com volume de mensagens no tempo, horários de atividade e picos.
- **Quem é quem:** cadastro de pessoas, empresas, veículos e contas, com sugestões de identidade a partir das conversas, das vozes, dos rostos (foto de perfil, documento, selfie) e das consultas de **chaves PIX**.
- **Busca por foto:** procura no caso os rostos parecidos com uma foto.
- **Rede de vínculos:** grafo de quem fala com quem, em conversas, grupos, repasses e Pix. Cada ligação mostra as mensagens que a comprovam; a IA pode descrever o relacionamento de duas pessoas e sugerir o papel provável de cada uma, sempre com os itens que sustentam o que diz.
- **Síntese:** dossiê de cada conversa, fatos (transações, bens, vínculos, eventos), linha do tempo e pontos em aberto, sempre citando os itens que sustentam cada afirmação.

Vozes e rostos são pista para orientar a análise, **não perícia** de comparação de locutor ou facial. Só o que o analista confirma vai para o relatório.

### 4. Entregar

- **Relatório em Word (editável) e planilha Excel:** metodologia, pessoas, dossiês, fatos e itens citados, com a referência de origem e a cadeia de custódia, mais a cópia dos arquivos citados com os hashes conferidos.
- **Pacote do leitor:** página HTML que abre em qualquer navegador, sem o kinsight. Pode levar o caso inteiro ou só um recorte (período, relevância, remetentes, mensagens escolhidas).
- **Pacote do caso:** o caso completo num `.zip`, para continuar o trabalho em outra máquina.

---

## Instalação

### Requisitos

| Item | Mínimo | Recomendado |
|---|---|---|
| Sistema | Linux (testado no Ubuntu 24.04) | — |
| Memória | 16 GB | 32 GB |
| GPU | opcional | NVIDIA com 12 GB (ex.: RTX 3060) |
| Disco | 2 × o tamanho das extrações | SSD |

### Passo a passo

```bash
# 1. Programas do sistema
sudo apt update
sudo apt install -y git ffmpeg tesseract-ocr tesseract-ocr-por poppler-utils

# 2. Código e ambiente (requer conda/Miniforge)
git clone git@github.com:joasource/kinsight.git
cd kinsight
conda env create -f environment.yml
conda activate kinsight

# 3. Interface web e configuração
kinsight build-web
cp config.example.yaml config.yaml      # revise caminhos, fuso, servidor e perfis de IA

# 4. IA local
curl -fsSL https://ollama.com/install.sh | sh
ollama pull gemma4:e4b                  # triagem e síntese
ollama pull bge-m3                      # busca por significado

# 5. Detecção de rostos na GPU (com o servidor parado)
kinsight rostos preparar --gpu

# 6. Primeiro usuário e servidor
kinsight usuario criar admin --papel admin --nome "Seu Nome"
kinsight servir                         # http://127.0.0.1:8765
```

**Servidor em segundo plano:** `kinsight servir -d` solta o terminal (o servidor continua mesmo fechando-o; a saída vai para `data/logs/servir.out`). `kinsight servir --situacao` diz se está no ar e `kinsight servir --parar` o encerra.

**Bibliotecas Python:** vêm todas no passo 2 (`environment.yml` instala o `pyproject.toml`), inclusive o **matplotlib**, que desenha a figura da rede de vínculos no relatório. Quem já tem o ambiente recebe as novas com o `pip install` de **Atualizar** abaixo.

**Rostos na GPU:** `kinsight rostos preparar --gpu` baixa e confere os modelos e instala a versão de GPU do onnxruntime (cerca de 0,02 s por imagem, contra 0,5 s na CPU). **Rode de novo depois de todo `pip install`**, porque o faster-whisper volta a instalar a versão de CPU. Sem GPU NVIDIA, use `kinsight rostos preparar` e troque `transcricao.device`, `vozes.device` e `rostos.device` para `cpu` no `config.yaml`.

**Atualizar:**

```bash
git pull
pip install -e ".[dev,whisper,vozes,rostos]"
kinsight rostos preparar --gpu
kinsight build-web
kinsight servir
```

Os bancos dos casos são migrados sozinhos na primeira execução, com cópia de segurança antes.

### Em contêiner Docker (opcional)

O mesmo programa numa imagem com tudo pronto: Python, ffmpeg, tesseract, poppler, bibliotecas da GPU e interface web. Fora da imagem continuam a pasta do projeto (`config.yaml`, `.env`, `data/` com os modelos), os casos e as extrações, nos mesmos caminhos de sempre, e o **Ollama da máquina**.

Requer Docker e o [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).

**Instalação do zero** (máquina sem o kinsight nativo):

```bash
# 1. Código e configuração
git clone https://github.com/joasource/kinsight.git   # repositório privado: gh auth login antes
cd kinsight
cp config.example.yaml config.yaml      # revise fuso, servidor e perfis de IA

# 2. IA local (fica na máquina, fora do contêiner)
curl -fsSL https://ollama.com/install.sh | sh
ollama pull gemma4:e4b                  # triagem e síntese
ollama pull bge-m3                      # busca por significado

# 3. Imagem (grava os caminhos desta máquina no .env e o commit na imagem)
docker/construir.sh

# 4. Modelos de rostos e primeiro usuário (o servidor não sobe sem usuário)
docker compose run --rm kinsight rostos preparar
docker compose run --rm kinsight usuario criar admin --papel admin --nome "Seu Nome"

# 5. Servidor
docker compose up -d                    # http://127.0.0.1:8765, volta sozinho ao ligar a máquina
```

Os modelos do Whisper e de vozes são baixados sozinhos para `data/modelos/` no primeiro uso. A imagem já traz o onnxruntime da GPU, então o `rostos preparar` dispensa o `--gpu`.

#### No Windows (WSL)

Há dois caminhos para o mesmo instalador: o **`instalar-kinsight.cmd`** (dois cliques, sem conta do GitHub no instalador) e o **`instalar-wsl.sh`** (pelo terminal do Ubuntu, baixando o código do GitHub).

##### Preparar o Windows (nos dois caminhos, uma vez só)

1. Instale o driver NVIDIA **no Windows** (nunca dentro do WSL).
2. No PowerShell como administrador: `wsl --install -d Ubuntu-24.04`. Reinicie se pedir.
3. Abra o **Ubuntu** pelo menu Iniciar e crie o usuário e a senha (o instalador pede essa senha).

Reserve uns 30 GB livres.

##### Caminho 1: `instalar-kinsight.cmd` (dois cliques)

1. Baixe o `instalador-kinsight.zip` na página [Releases › instalador](https://github.com/joasource/kinsight/releases/tag/instalador) (repositório privado: entre no GitHub pelo navegador). Pode baixar uma vez e levar por pendrive aos outros computadores.
2. Botão direito no zip, **Extrair tudo**, para o disco local (não rode de dentro do zip nem de compartilhamento de rede).
3. Dois cliques em **`instalar-kinsight.cmd`**. Se o Windows avisar que o arquivo veio da internet: **Mais informações** › **Executar assim mesmo**.

O código fica em `~/kinsight`, dentro do Ubuntu. Para usar outra distribuição que não a padrão, rode no prompt: `instalar-kinsight.cmd Ubuntu-26.04`.

**Atualizar:** baixe o zip novo e repita os passos.

**Gerar um pacote** (numa máquina com o código), numa pasta para pendrive ou na Release, que **não se atualiza sozinha**:

```bash
docker/empacotar-instalador.sh /mnt/d/instalador-kinsight      # pasta para levar

# publicar a versão atual na Release
docker/empacotar-instalador.sh dist/instalador-kinsight
(cd dist && python3 -m zipfile -c instalador-kinsight.zip instalador-kinsight)
gh release upload instalador dist/instalador-kinsight.zip --clobber
```

##### Caminho 2: `instalar-wsl.sh` (pelo GitHub)

Dentro do Ubuntu:

```bash
sudo apt update && sudo apt install -y git gh
gh auth login                                  # GitHub.com › HTTPS › Yes › navegador
gh repo clone joasource/kinsight ~/kinsight    # dentro do WSL, não em /mnt
~/kinsight/docker/instalar-wsl.sh --sim
```

**Atualizar:** `cd ~/kinsight && git pull && docker/instalar-wsl.sh --sim`. A conta do GitHub fica conectada na máquina; em computador compartilhado, rode `gh auth logout` depois. Não use o "Download ZIP" do GitHub: sem o repositório git a montagem falha.

##### O que o instalador pergunta

| Pergunta | Resposta usual |
|---|---|
| Senha (`sudo`) | a do usuário do Ubuntu |
| `Pasta [/mnt]:` | Enter |
| Quais drives montar | Enter (todos menos o C:); com extrações no C:, digite as letras, ex.: `c,d` |
| Qual IA vai usar | `1` Azure, `2` Ollama local, `3` as duas, `4` nenhuma por enquanto |
| Busca por significado | Enter = não; `s` baixa o modelo (cerca de 1,2 GB) |
| Modelos de rostos | Enter = sim |
| Login, nome e senha do administrador | é com eles que se entra no kinsight |

A primeira montagem da imagem leva de 20 a 40 minutos. No fim, deixe uma janela do Ubuntu aberta e abra **http://127.0.0.1:8765** no navegador do Windows. Se aparecer `Parei:`, a mensagem diz o motivo; corrija e rode de novo.

**Certificados da instituição (rede com inspeção HTTPS):** não precisa pedir nem exportar arquivo. O instalador lê do Windows as autoridades que o domínio publica e, se algum site ainda for recusado, a cadeia que o próprio Windows aprova para ele; mostra a lista e instala. Só se confia no que o Windows já confia. Se não conseguir, pede o caminho do arquivo.

As outras etapas são Docker, GPU no contêiner, pasta das extrações, drives do Windows, IA (Azure, Ollama local, as duas ou nenhuma), montagem da imagem e usuário administrador. Nenhum modelo de IA é baixado sem perguntar, e numa atualização com o sistema no ar ele pergunta antes de reiniciar (tarefa em andamento é interrompida). Se o systemd estiver desligado, ele liga e pede `wsl --shutdown`; rode de novo depois. Pode rodar quantas vezes quiser: o que está pronto é pulado.

Deixe os bancos dos casos dentro do WSL (`~/kinsight/data`): em disco do Windows (`/mnt/…`) o SQLite pode travar ou corromper. De lá, leia só as extrações. O WSL desliga quando não há terminal aberto, então mantenha uma janela do Ubuntu aberta enquanto usar o sistema.

Opções do `instalar-wsl.sh`: `--sim` (não pergunta o que já viria como "sim"; o pacote usa), `--ca <arquivo, pasta ou nenhum>`, `--drives d,g` (ou `nenhum`) e `--admin <login>`.

**Vindo da instalação nativa:** pare o servidor nativo antes (`kinsight servir --parar`), porque os dois nunca podem rodar ao mesmo tempo na mesma `data/`. Depois rode só os passos 3 e 5: config, modelos, usuários e casos continuam os mesmos.

**No dia a dia:**

```bash
docker compose logs -f                  # saída do servidor
docker compose exec kinsight kinsight caso listar   # qualquer comando da CLI
docker compose restart                  # reiniciar o servidor
docker compose down                     # parar (até o próximo "up -d")
```

**Atualizar:** `git pull`, `docker/construir.sh` e `docker compose up -d`, que troca o contêiner pela imagem nova. Só a primeira montagem baixa as bibliotecas (vários GB); depois só o código é refeito.

**Caminhos:** o `docker-compose.yml` não tem caminho fixo. Na primeira vez, o `docker/construir.sh` grava no `.env` (fora do git) a pasta do projeto (`KINSIGHT_DIR`), a pasta dos HDs externos com casos e extrações (`KINSIGHT_MIDIA`, padrão `/media/<usuário>`) e o usuário e grupo donos dos arquivos (`KINSIGHT_UID`, `KINSIGHT_GID`). As duas pastas entram no contêiner no mesmo caminho, porque os bancos guardam caminhos completos. Para mudar, edite o `.env` (modelo comentado em `.env.example`). O seletor de pasta da interface só enxerga essas duas pastas.

**Dependências:** a imagem usa as versões exatas de `docker/requirements.txt`. Depois de atualizar o ambiente conda, rode `docker/congelar.sh` com o ambiente ativo.

---

## Primeiro caso

1. **Casos → Novo**: cria o caso.
2. **Fontes → Importar**: escolhe o arquivo `.ufdr`, confere a prévia e confirma.
3. **Configurações do caso**: escreve o briefing (alvos, contexto, o que se procura).
4. **Central de processamento**: roda transcrição, leitura das mídias, rostos, vozes e triagem por IA.
5. **Triagem, Leitor, Pessoas, Rostos e Rede**: revisa e confirma.
6. **Síntese → Relatório / Leitor**: gera as entregas.

Tudo também funciona pela linha de comando (`kinsight --help`).

---

## Segurança

- O `config.example.yaml` vem com `servidor.host: 0.0.0.0`, que libera o acesso pela rede. Para usar só nesta máquina, troque por `127.0.0.1`. Na rede, sirva com HTTPS (`--ssl-certfile`/`--ssl-keyfile` ou proxy reverso) e ative `servidor.cookie_secure: true`. Não exponha a porta em túneis públicos.
- Cada usuário entra com senha e só vê os casos liberados para ele, com permissão de leitura ou de escrita.
- Chaves de API externas ficam só no `.env` (permissão 600).
- O repositório contém apenas código: nenhum dado de caso é versionado, e os testes usam dados sintéticos.

---

## Desenvolvimento

```bash
pytest                                   # testes
ruff check src tests scripts && ruff format src tests scripts
cd web && npm test && npm run lint && npm run typecheck
cd web && npm run build && npm run e2e   # testes de navegador (Playwright) num caso sintético, PC e celular
```

Os testes de navegador sobem sozinhos um servidor com dados sintéticos (`scripts/servidor_e2e.py`, porta 8799, pasta temporária) e precisam do Chromium do Playwright: `npx playwright install chromium`, uma vez. `npm run e2e:ver` abre a interface do Playwright para acompanhar e depurar.

Ao mudar a API, gere de novo o contrato (`python scripts/gerar_openapi.py` e `npm run gerar-tipos`). O hook de pre-commit é ativado com `git config core.hooksPath .githooks`. Histórico de versões no [CHANGELOG](CHANGELOG.md).

---

## Licença

Software proprietário. © 2026 Joaquim Ferreira Silva Neto. Todos os direitos reservados, nos termos da Lei nº 9.609/1998 (Lei do Software) e da Lei nº 9.610/1998 (Lei de Direitos Autorais). Usar, copiar, modificar ou distribuir este programa depende de autorização prévia e por escrito do autor. Termos completos em [LICENSE](LICENSE).

Bibliotecas e modelos de terceiros seguem as próprias licenças. Os modelos de rosto do InsightFace, em especial, são distribuídos para uso não comercial ou de pesquisa, e o órgão público que for usá-los deve conferir se o seu uso se enquadra.
