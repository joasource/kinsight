# Acervos fora de Conversas

Nota de desenho: o que o caso guarda mas **não é diálogo** (pastas do Drive, fotos da nuvem, Minha Atividade, Notas, Calendário) deixa de ser mostrado como "conversa". Mesmo princípio do e-mail (`docs/emails.md`): o item não muda.

## Princípio

Todo acervo continua sendo item do caso (tabela `audios`, mesmo `conversa_id`): triagem, busca, Análise, Explorador, Painel, Rede, identificadores e relatório seguem iguais. Muda só a **forma de ver**: Conversas, o Leitor ao vivo e o leitor exportado mostram diálogos; o resto tem página própria (nas etapas abaixo) (todas feitas, ver abaixo).

## A regra

O critério é "a conversa é diálogo?", decidido por `conversas.app`, nunca por `conversas.tipo`. O backup do WhatsApp no Google Drive (`backup_google:*`) e as mídias do WhatsApp no backup do iCloud têm `tipo='arquivos'`, mas `app='whatsapp'`: continuam conversa. Fora de Conversas: `email` e os apps de `query.APPS_ACERVO`, cada um com o valor de `CONTEUDOS` correspondente (filtro `conteudo`):

| `conversas.app` (= `audios.app`) | Quem grava | `conteudo` |
|---|---|---|
| `icloud_drive` | `ingest/apple/itens/drive.py` | arquivos |
| `google_drive` | `ingest/google/drive.py` | arquivos |
| `google_one` | `ingest/google/backup.py` (backup do aparelho no Google One) | arquivos |
| `icloud_backup` | `ingest/apple/itens/backup_icloud.py` (Documents) | arquivos |
| `aparelho` | `ingest/arquivos_aparelho.py` (pastas do usuário no UFDR) | arquivos |
| `fotos_icloud`, `google_fotos` | `apple/itens/fotos.py`, `google/fotos.py` | fotos |
| `google_atividade` (também `atividade:arquivos:*`), `knowledgec`, `biome` | `google/minha_atividade.py` (os dois últimos, reservados) | atividade |
| `notas` | `apple/itens/categorias.py` | notas |
| `calendario` | `apple/itens/categorias.py`, `google/dados.py` | calendario |

No código: `query.sql_dialogo('c')` (condição SQL), `query.conteudo_do_acervo(app)` e `recorte.conversas_de_acervo` (leitor exportado e portátil). `GET /api/conversas/{id}` devolve `acervo` (o valor de `conteudo`, ou nulo): a página Conversas, ao abrir uma conversa de acervo por link antigo, redireciona para a página do acervo (`/arquivos`, `/fotos`, `/atividade`, `/notas` ou `/calendario`, com `?conversa=…[&item=…]`; ela pergunta ao seu `…/localizar` onde cair). Nenhum acervo cai mais na Análise genérica.

## Entregas

- **Leitor ao vivo e Conversas:** lista e busca só com diálogos; bloco "Também no caso" com as contagens (`meta.conteudos`).
- **Leitor exportado:** acervos de fora; a prévia conta os itens que ficaram (`acervos_fora`), como `emails_fora`.
- **Caso portátil:** os itens de acervo vão pelos módulos Análise e Explorador (a Análise abre o item pelos arquivos da conversa, gravados como os de e-mail); não entram na lista nem na busca de Conversas. Sem o módulo Explorador não há onde vê-los e ficam de fora (`portatil/selecao.separar_acervos`).

## Arquivos (etapa 2)

Página `/arquivos` (grupo Conversas, ao lado de E-mails): `src/kinsight/arquivos.py`, `api/routes/arquivos.py` (`/api/arquivos/raizes`, `/pasta`, `/localizar`), modelos em `api/respostas/acervo_arquivos.py` (o nome `arquivos.py` já é das fotos de perfil) e `web/src/pages/Arquivos.tsx` + `pages/arquivos/`. Só os cinco apps de `conteudo = arquivos`; o critério é `conversas.app`, nunca `tipo = 'arquivos'` (o backup do WhatsApp tem esse tipo e é conversa).

**De onde vem o caminho** (sem mudar o esquema): a árvore sai das **conversas**, que cada ingestor já grava uma por pasta; a pasta de um arquivo é o `jid` da conversa dele depois do primeiro `:`, e a contagem vem de um `GROUP BY conversa_id` (a lista usa `ix_audios_conv_ts`).

| App | jid | Pasta |
|---|---|---|
| `icloud_drive` | `drive:<pasta>` | o que vem depois de `iclouddrive/` no zip (`detalhes.pasta`) |
| `google_drive` | `drive:<pasta>` | caminho do membro sem `Drive/` (`detalhes.drive.pasta`; `detalhes.drive.caminho` guarda o inteiro); nome = título do Drive |
| `google_one` | `google_one:<aparelho>` | plano: uma raiz por aparelho, sem subpastas |
| `icloud_backup` | `backup:<pasta>` | `Documents/Pasta` (cortado em 2 níveis pelo ingestor; o caminho original inteiro está em `detalhes.backup_icloud[].caminho_original`) |
| `aparelho` | `arquivos:<chave>` | pastas do usuário do UFDR, já agrupadas em 2–3 níveis (`audios.path` guarda o caminho no aparelho) |

Raiz = conta (iCloud, Google), fonte (arquivos do aparelho: duas extrações do mesmo celular dividem a conta) ou aparelho (Google One); chave opaca `<app>:<n>`, conferida no servidor. Pastas intermediárias sem conversa própria existem na árvore (contam o que há abaixo). Só itens `principal()` de fontes `ativa()`; ordem por lista fechada, com desempate por id; a relevância e os marcadores vêm numa consulta à parte (junção multiplicaria linhas e quebraria o `LIMIT`). `/localizar?conversa=&item=` leva o link de conversa de acervo para a raiz, a pasta e o item (como `/api/emails/localizar`).

**Visualizador:** o arquivo abre no `MidiaAberta` da Análise em **modo arquivo** (`arquivo`), o mesmo de Fotos: o item é um arquivo só (o primeiro anexo; versões, imagens embutidas e miniaturas ficam de fora), ← → andam pelos arquivos da pasta e `GET /api/arquivos/itens?ids=` entrega a janela de itens (blocos de 40, como `/fotos-acervo/itens`). Imagem, vídeo e áudio abrem como na Análise; o resto vira `Midia` do tipo `documento` (`pages/analise/Documento.tsx`): o navegador não embute o PDF (a página proíbe quadros), então vai a capa da 1ª página, o texto extraído e o botão do original numa aba nova. Registro sem cópia no caso avisa. As colunas da lista seguem a largura da própria lista (container query), não a da janela.

**Pendência:** o Caso portátil não tem módulo Arquivos; esses itens seguem pelo Explorador (como nesta nota, "Entregas"). Versões do Drive e "compartilhado com" por arquivo aparecem no painel do item, não como colunas.

## Notas e Calendário (etapa 3)

Páginas `/notas` e `/calendario` (grupo Conversas, depois de Arquivos): `src/kinsight/notas.py` e `calendario.py`, rotas `api/routes/notas.py` e `calendario.py`, modelos em `api/respostas/acervo_notas.py` e `acervo_calendario.py`, interface em `web/src/pages/Notas.tsx` + `pages/notas/` e `Calendario.tsx` + `pages/calendario/`. Sem mudar o esquema. O link "Abrir em Arquivos / Notas / Calendário" é um componente só (`components/LinkAcervo.tsx`, regra em `lib/acervos.ts::paginaDoItem`) usado pela gaveta do item, pelo item da conversa e pelo painel de informações da Análise.

**Notas** (`app='notas'`, Notas do iCloud). O ingestor grava uma conversa `notas` por conta; `audios.nome` = título (primeira linha, até 80 caracteres), `texto` = corpo inteiro, `ts_fonte='data_no_zip'` (a data é a do arquivo no zip, aproximada e sem fuso: a tela avisa), anexos em `anexos` (`vinculo='pasta'`, lidos do zip). **Não há pasta de nota**: o diretório no zip é o identificador da nota, e por isso a página não tem filtro por pasta (só por conta, quando há mais de uma). `GET /api/notas` (conta, q, página; traz só o trecho), `GET /api/notas/{id}` (texto inteiro, anexos, origem), `/contas`, `/localizar`. Lista pela data mais recente, `id` desempata.

**Calendário** (`app='calendario'`, Apple e Google). Uma conversa por calendário e conta; `nome` = título, `texto` = `título\nLocal: x\ndescrição`, `ts` = início em UTC, `remetente` = organizador, `detalhes` = calendário, fim, dia_inteiro, local, participantes, repete (RRULE crua), criado/alterado e, no Google, exceção da série, ocorrências excluídas, link do Meet. `GET /api/calendario/calendarios`, `/eventos?de=&ate=&calendario=&q=&pagina=`, `/localizar`. **O dia é calculado no servidor**: evento com hora, no fuso do caso; **dia inteiro** = meia-noite do fuso da importação em UTC, então o dia vem de `(início + 12 h)` em UTC e não depende do fuso atual (não anda de dia se o fuso do caso mudar), e o fim exclusivo vira o último dia (`fim - 1 dia`). O filtro `de`/`ate` e a ordem usam esse dia, por isso são feitos em Python sobre as linhas do calendário, da busca e da fonte ativa (agendas têm centenas a poucos milhares de eventos). O navegador só faz aritmética de calendário em UTC sobre o texto `AAAA-MM-DD`, nunca com o fuso dele. Visões: **Lista** (por dia, sem data no fim) e **Mês** (grade feita à mão; no celular só a contagem por dia, o toque leva à lista do dia). A **recorrência é descrita** ("toda semana (seg, qua), até…"), **não expandida**; evento de vários dias aparece no dia em que começa.

**Pendência:** o Caso portátil não tem módulos Notas nem Calendário; esses itens seguem pelo Explorador. Não há criação nem edição de nota ou evento.

## Fotos e Atividade (etapa 4)

Páginas `/fotos` e `/atividade` (grupo Conversas, depois de Calendário). Sem mudar o esquema.

**Fotos** (`src/kinsight/fotos_acervo.py`, `api/routes/fotos_acervo.py`, `api/respostas/acervo_fotos.py`, `web/src/pages/Fotos.tsx` + `pages/fotos/`). O prefixo é `/api/fotos-acervo` (`/api/fotos` é das fotos de perfil do WhatsApp): `/filtros` (contas, álbuns, contagens), a galeria em páginas (`origem`, `conta`, `album`, `tipo` = foto|video|live, `de`/`ate` no fuso do caso, `com_gps`, `com_lugar`, `apagadas`, `q` no nome, `ordem`; o resumo por mês vem só na primeira página), `/itens?ids=` (os itens no formato da Análise que o visualizador abre, na ordem pedida) e `/localizar`.

| | Fotos do iCloud (`fotos_icloud`) | Google Fotos (`google_fotos`) |
|---|---|---|
| Item | um por arquivo da fototeca | um por mídia |
| Data | ficha do `Metadata.txt`; sem ficha, a do arquivo no zip (aproximada, avisada) | EXIF ou informada pelo aparelho (`data_fonte`) |
| GPS | **não há** | `detalhes.google_fotos.local` (EXIF) = "Com GPS" |
| Lugar reconhecido | não há | `ponto_sugerido` = **palpite** do Google, nunca localização |
| Álbum | só os nomes na tarefa, sem dizer de qual foto | `detalhes.google_fotos.albuns` (filtro) |
| Live Photo | duas metades (HEIC + MOV), cada uma um item, ligadas por `par_live` | um item, vídeo como 2º anexo (`vinculo = 'live'`) |
| Apagada | `deleted` (Apagados recentemente, Expurgado) | `deleted` (exclusão da ficha) |

A galeria **reaproveita o visualizador da Análise** (`pages/analise/Midia.tsx`, `MidiaAberta`, com zoom/setas/painel Informações): a página só lhe entrega uma janela de itens em volta da foto aberta (pedida em blocos de 40 a `/itens`), e o componente ganhou o espaço `acoes` no cabeçalho (marcador e "Abrir na Análise"). A miniatura é a de `/api/anexos/{id}/miniatura`, como na galeria da Análise (o HEIC do iCloud é convertido na hora por `midia/legivel.py`; o visualizador abre o HEIC pela cópia JPEG de `/api/anexos/{id}/imagem`, com o original no botão "Original"); `LinkAcervo` não aparece dentro do Caso portátil; foto sem arquivo no caso abre a gaveta do item. Não há mapa: GPS e lugar são só selos e texto.

**Atividade** (`atividade.py`, `api/routes/atividade.py`, `api/respostas/acervo_atividade.py`, `Atividade.tsx` + `pages/atividade/`). `GET /api/atividade` (`produto`, `grupo`, `de`/`ate`, `q` pelo índice de texto, `so_lugares`, `todos`; o resumo por produto, os grupos e o número de escondidos só na primeira página) e `/localizar`. Cada registro é um item `texto` (`google_atividade`; `knowledgec` e `biome` seguem reservados, sem ingestor) com `detalhes.atividade` (produto, grupo, ação original, URL, domínio, canal, vezes e `local`, o lugar **consultado** no Maps). Por padrão fica de fora o mesmo que a triagem deixa (`query.SQL_ATIVIDADE_FORA`: navegação, uso de apps e vídeos); `todos` tira o corte e a resposta diz quantos ficaram escondidos. O `localizar` de um item ou conversa escondidos pelo corte devolve `todos` para a página abrir já com tudo. O endereço e o lugar são texto copiável, sem link: abrir o site ou o mapa de fora denunciaria a investigação. O texto inteiro do registro vem de `/api/audios/{id}`.

## Etapas

1. Fora de Conversas e das entregas, com redirecionamento e atalhos (feita).
2. **Arquivos (feita)**, página no estilo do Drive: pastas, arquivos, compartilhamento; Drive do Google, iCloud Drive, Documents do backup, Google One e arquivos do aparelho.
3. **Notas e Calendário (feita)**, páginas próprias: lista e nota inteira; agenda por dia e mês.
4. **Fotos e Atividade (feita)**, páginas próprias: galeria por mês das fotos da nuvem e linha do tempo da Minha Atividade.

## Testes

Só sintéticos (`tests/test_acervos.py`): conversas de cada app de acervo saem da lista, da busca, do Leitor ao vivo e do leitor exportado; `backup_google:*` com `app='whatsapp'` e `tipo='arquivos'` continua em todos; campo `acervo`; coerência do mapa com `SQL_CONTEUDO`; vitest do redirecionamento e do atalho "Abrir na conversa". Etapa 4: `tests/test_fotos_atividade.py` (listas, filtros, GPS × lugar reconhecido, corte padrão da atividade, fonte fora, localizar, API e os importadores de verdade do Google e da Apple), vitest `Fotos.test.tsx` e `Atividade.test.tsx`, e2e `fotos-atividade.e2e.ts`.

## Estado

As quatro etapas estão feitas: fora de Conversas (1), Arquivos (2), Notas e Calendário (3), Fotos e Atividade (4). Todo acervo do mapa tem página própria; `lib/acervos.ts` (`PAGINAS_DE_ACERVO`, `paginaDoItem`, `useRedirecionarAcervo`) e o componente `LinkAcervo` cobrem os cinco, e a Análise só recebe "Abrir na Análise" de quem pede.

Pendências:

- **Caso portátil:** não tem módulos Arquivos, Fotos, Atividade, Notas nem Calendário; os itens de acervo seguem pelo Explorador (ver "Entregas").
- **Conferência em caso real** (volume de fotos de dezenas de milhares, Live Photo do iCloud, HEIC no visualizador) e **no celular real** (grade compacta, toque longo): só testado com dados sintéticos e na largura de 500 px do navegador.
- **Fotos:** sem filtro por marcador nem por relevância (a Análise tem); sem GPS/câmera por foto da Apple porque o retorno não os traz.
- **Atividade:** sem expandir a resposta do Gemini em bloco próprio (aparece no texto inteiro do registro).
