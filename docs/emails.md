# Leitor de e-mails

Nota de desenho: a página **E-mails** (caixas, lista de fios e fio aberto, no estilo do Gmail) e o que está por trás dela. Código em `src/kinsight/emails/`, `api/routes/emails.py` e `web/src/pages/Emails*`.

## Princípio

Todo e-mail já é item do caso (tabela `audios`, `tipo='texto'`, `app='email'`): marcadores, busca, Análise, relatório, identificadores e triagem funcionam sobre ele. A página é uma **forma de ver e navegar**, não um acervo paralelo. Etiqueta da origem (pasta, rótulo do Gmail) é prova e aparece em cinza com contorno; marcador é análise e aparece em cor cheia; nunca se misturam.

## De onde vêm

- **Google (Gmail):** conversa `mail:<correspondente>`, fio pelo `X-GM-THRID`, rótulos, categoria e histórico com IP em `detalhes.gmail`; original no mbox lido pelo índice (ver `docs/google.md`).
- **Apple (iCloud Mail):** mesmo formato, pasta em `detalhes.pasta`, original no `.eml` do zip; o "só cabeçalho" (`MAILHEADER`) não tem corpo, anexo nem original e leva selo.
- **UFDR:** o modelo `Email` da Cellebrite não traz Message-ID, In-Reply-To, References nem Cco; muitos vêm só com o trecho. Conta própria `email:<caixa>` (UFDR × provedor são provas à parte, não duplicatas); o HTML fica em `emails_corpo` (zlib + SHA-256). Complemento "Ler e-mails do UFDR" para fontes já importadas.

## Banco

Tabela de índice `emails` (derivada do item; o item não muda): `item_id`, conta, `fio`, `in_reply_to`, `refs`, `assunto_norm`, `de`, `para`, `cc`, `cco`, pasta, categoria, rótulos, lido, `tem_anexo`, `so_cabecalho`, `cabecalhos_lidos` e o ponteiro do original com os mesmos nomes de `anexos_io` (`contentor_*`); `emails` está em `anexos_io.TABELAS`, então `referencia(conn, id, 'emails')` abre o e-mail como abre um anexo. O Message-ID não se repete: é o `audios.msg_uid`.

- `emails/indice.py` grava na importação e na migração; `emails/fios.py` monta os fios por conta; `emails/originais.py` (operação **Montar fios dos e-mails**) lê o original, confere o SHA-256 do item e completa Cco e encadeamento. `emails/anexos_faltantes.py` (operação **Buscar anexos que faltam**) acrescenta só os anexos ausentes, pelo mesmo caminho.
- **Fio:** Google pelo THRID; Apple e UFDR por Message-ID + In-Reply-To + References; sem eles, pelo assunto normalizado e os mesmos participantes, com o selo "fio montado pelo assunto".
- **Mesmo e-mail em duas contas:** cada conta mantém o seu item; em "Todas as contas" a página agrupa pelo Message-ID (fora os `gmail:<id>` e sem juntar as versões alteradas da mesma conta), com um selo por conta, e o marcador vai para todos os itens do grupo. Só itens `principal()` das fontes ativas.

## API

`GET /api/emails/caixas`, `GET /api/emails` (fios paginados), `GET /api/emails/fio/{fio}`, `GET /api/emails/{id}/original` (HTML higienizado, auditado) e `GET /api/emails/{id}/eml` (.eml com SHA-256 conferido, auditado). Marcar usa `POST /api/marcadores/aplicar`.

## A tela

- Caixas vindas da origem (Entrada, Enviados, Rascunhos, Spam, Lixeira, Apagados definitivamente, categorias, rótulos, pasta do UFDR), mais os marcadores com contagem; filtro de conta e de fonte.
- Lista virtual com paginação no servidor; selos de apagado, Spam, não aberto, relevância e marcadores; seleção como no Explorador.
- Fio aberto com as mensagens antigas recolhidas, De/Para/Cc/Cco, anexos no visualizador de sempre, bloco da origem, "item #N" e "Abrir na Análise".
- Marcadores e teclas 0–9 iguais aos do caso; com o fio fechado marca a mensagem mais recente; "Marcar o fio todo" no menu.
- **Busca no estilo do Gmail** (`de: para: cc: assunto: tem:anexo antes: depois: rotulo: marcador: conta:`) numa camada antes da gramática única (`busca.casos.json` não muda).
- **Original seguro:** texto por padrão; HTML sob pedido em iframe isolado, sem script e com **imagem remota sempre bloqueada**; imagens `cid:` embutidas como `data:` pelo servidor (o iframe isolado não levaria o cookie do Cloudflare Access).
- No celular: lista e depois fio, gaveta das caixas, marcar pelo toque longo.

## Fora de Conversas e das entregas

Os e-mails (e, na mesma regra, os acervos: `docs/acervos.md`) saem de Conversas, do Leitor ao vivo e do leitor exportado (parâmetro `so_dialogos` em `export/leitor/consulta`); continuam na Análise, Explorador, Painel, Rede, Identificadores e relatório (citados com De/Para/Assunto). E-mail para fora vai pelo **Caso portátil**: módulo E-mails (`export/portatil/emails.py` grava a lista de fios e as mensagens em blocos; `web/src/portatil/emails.ts` responde `/api/emails*` no navegador com a mesma gramática), com a opção "Só e-mails". Pacote com senha não leva mídia: anexos só com nome, tamanho e SHA-256.

## Testes

Só sintéticos: fios (THRID, cabeçalhos, queda para o assunto), pastas e rótulos, mesmo e-mail em duas contas, apagados, só cabeçalho, Gmail alterado, Gmail sem Message-ID, migração, contrato estrito das rotas; HTML com `<script>`, `onerror`, imagem e CSS remotos não executa nem pede nada para fora; e2e de `/emails` no PC e no celular; pacote "só e-mails".
