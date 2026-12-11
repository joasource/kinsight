# Acervos fora de Conversas

Nota de desenho: o que o caso guarda mas **não é diálogo** (pastas do Drive, fotos da nuvem, Minha Atividade, Notas, Calendário) deixa de ser mostrado como "conversa". Mesmo princípio do e-mail (`docs/emails.md`): o item não muda.

## Princípio

Todo acervo continua sendo item do caso (tabela `audios`, mesmo `conversa_id`): triagem, busca, Análise, Explorador, Painel, Rede, identificadores e relatório seguem iguais. Muda só a **forma de ver**: Conversas, o Leitor ao vivo e o leitor exportado mostram diálogos; o resto tem página própria (nas etapas abaixo) e, até lá, a Análise filtrada por `conteudo=`.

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

No código: `query.sql_dialogo('c')` (condição SQL), `query.conteudo_do_acervo(app)` e `recorte.conversas_de_acervo` (leitor exportado e portátil). `GET /api/conversas/{id}` devolve `acervo` (o valor de `conteudo`, ou nulo): a página Conversas, ao abrir uma conversa de acervo por link antigo, redireciona para `/arquivos?conversa=…[&item=…]` (arquivos) ou `/analise?conteudo=…&conversas=…[&audio=…]` (os demais).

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

**Pendência:** o Caso portátil não tem módulo Arquivos; esses itens seguem pelo Explorador (como nesta nota, "Entregas"). Versões do Drive e "compartilhado com" por arquivo aparecem no painel do item, não como colunas.

## Etapas

1. **(esta)** Fora de Conversas e das entregas, com redirecionamento e atalhos.
2. **Arquivos (feita)**, página no estilo do Drive: pastas, arquivos, compartilhamento; Drive do Google, iCloud Drive, Documents do backup, Google One e arquivos do aparelho.
3. **Notas e Calendário**, páginas próprias.
4. **Atividade e Fotos**, páginas próprias (linha do tempo da Minha Atividade; galeria das fotos da nuvem com lugar e Live Photo).

## Testes

Só sintéticos (`tests/test_acervos.py`): conversas de cada app de acervo saem da lista, da busca, do Leitor ao vivo e do leitor exportado; `backup_google:*` com `app='whatsapp'` e `tipo='arquivos'` continua em todos; campo `acervo`; coerência do mapa com `SQL_CONTEUDO`; vitest do redirecionamento e do atalho "Abrir na conversa".
