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

No código: `query.sql_dialogo('c')` (condição SQL), `query.conteudo_do_acervo(app)` e `recorte.conversas_de_acervo` (leitor exportado e portátil). `GET /api/conversas/{id}` devolve `acervo` (o valor de `conteudo`, ou nulo): a página Conversas, ao abrir uma conversa de acervo por link antigo, redireciona para `/analise?conteudo=…&conversas=…[&audio=…]`.

## Entregas

- **Leitor ao vivo e Conversas:** lista e busca só com diálogos; bloco "Também no caso" com as contagens (`meta.conteudos`).
- **Leitor exportado:** acervos de fora; a prévia conta os itens que ficaram (`acervos_fora`), como `emails_fora`.
- **Caso portátil:** os itens de acervo vão pelos módulos Análise e Explorador (a Análise abre o item pelos arquivos da conversa, gravados como os de e-mail); não entram na lista nem na busca de Conversas. Sem o módulo Explorador não há onde vê-los e ficam de fora (`portatil/selecao.separar_acervos`).

## Etapas

1. **(esta)** Fora de Conversas e das entregas, com redirecionamento e atalhos.
2. **Arquivos**, página no estilo do Drive: pastas, arquivos, versões, compartilhamento; Drive do Google, iCloud Drive, Documents do backup e arquivos do aparelho.
3. **Notas e Calendário**, páginas próprias.
4. **Atividade e Fotos**, páginas próprias (linha do tempo da Minha Atividade; galeria das fotos da nuvem com lugar e Live Photo).

## Testes

Só sintéticos (`tests/test_acervos.py`): conversas de cada app de acervo saem da lista, da busca, do Leitor ao vivo e do leitor exportado; `backup_google:*` com `app='whatsapp'` e `tipo='arquivos'` continua em todos; campo `acervo`; coerência do mapa com `SQL_CONTEUDO`; vitest do redirecionamento e do atalho "Abrir na conversa".
