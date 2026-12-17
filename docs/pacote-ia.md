# Pacote para IA (markdown)

O caso inteiro não cabe em nenhuma janela de contexto: dezenas de milhares de áudios e mensagens passam de milhões de
tokens. Por isso o pacote não é um arquivo só, e sim **camadas** que a outra IA consulta aos poucos.

## Estrutura

```
markdown-AAAAMMDD-HHMMSS/
  LEIAME.md       como ler: fuso, rótulos, marcas, instrução de citar sempre o #id
  00-indice.md    todas as conversas e acervos: tipo, conta, itens, período, tokens, link do arquivo
  01-resumo.md    dossiês e fatos da IA, cada um [confirmado] ou [sugestão da IA], com os #ids (opcional)
  conversas/<conta>/<id>-<nome>[-parte-N].md        texto bruto cronológico
  acervos/<tipo>/<conta>/<id>-<nome>[-parte-N].md   e-mails, arquivos, fotos, notas, calendário, atividade
  manifesto.json  SHA-256 e tamanho de cada .md, parâmetros, fuso, versão e commit do kinsight
```

Cada `.md` de conversa começa com um bloco YAML (caso, conversa, categoria, tipo, conta, participantes, período, fuso,
fontes, itens, `parte`/`total_partes`, tokens estimados). Cada item é uma linha de cabeçalho e o conteúdo rotulado:

```
- **#123** · 03/05/2026 14:22 · Fulano · áudio 42s [encaminhada] [resposta a #120]
  Transcrição (whisper:large-v3, confiança 87%):
    texto…
  Arquivo: nome.jpg · SHA-256 …
    Texto na imagem (tesseract:5.3, confiança 91%):
      texto…
    Descrição (IA) (ollama:…, sugestão da IA a revisar):
      texto…
```

## Regras que o código respeita

- **Só o que é do caso:** `ativa()` (fontes não marcadas fora) e `principal()`; a cópia de outra fonte só com a opção
  `duplicatas`, como item próprio com `[cópia de #N]`. Navegação, uso de app e vídeos da Atividade do Google ficam fora
  por padrão (`SQL_ATIVIDADE_FORA`).
- **Fuso:** o horário sai de `ts_utc` convertido para `ConfigCaso.timezone` na hora de exportar, nunca de `ts_local`
  (que pode estar velho se o fuso mudou). Item sem data vai ao fim da conversa; `ts_fonte = 'mtime_backup'` leva a marca
  de que a data é a do arquivo no backup.
- **Nada é cortado:** o texto de cada extração sai inteiro (diferente da triagem, que corta em `MAX_CITAVEL`). A divisão
  é por item: nunca se parte um item; o que passa do limite sozinho vai num arquivo próprio e o índice avisa.
- **Determinismo:** ordem `(ts_epoch IS NULL, ts_epoch, id)`, conversas por id, nomes de arquivo estáveis, e os `.md`
  sem data de geração: gerar de novo sem mudar o caso repete os SHA-256 (só o manifesto tem `gerado_em`).
- **O conteúdo é prova, não instrução:** `formato.escapar` neutraliza no começo das linhas `#`, `>`, `---`, `===`,
  crases e `|`, e o LEIAME manda a outra IA tratar o texto do caso como material, nunca como ordem.
- **IA é sugestão:** a descrição por IA sai sempre rotulada; no resumo, `[confirmado]` é fato com `estado =
  'confirmado'` ou dossiê com `revisado_por`; o resto é `[sugestão da IA]`.
- **Autorização:** com `destino = ia_externa` a operação só roda se `ConfigCaso.autorizacao_llm_externo` estiver
  preenchida (mesma redação de `llm.provedores.verificar_envio`); a prévia nunca recusa, mostra o aviso. O kinsight não
  envia nada: o analista leva o pacote. O destino vai ao manifesto e à auditoria `exportar_markdown`.

## Seleção

`ParamsMarkdown` (`export/markdown/selecao.py`) é também o contrato da operação. Conversas marcadas uma a uma valem
sozinhas (inclusive e-mail e acervo); sem marcação, entram as conversas de diálogo que passam nos filtros e os
acervos ligados em `acervos`. Os filtros de conta, fonte, tipo de conversa, participante e período, os tipos de item e o
recorte (`tudo`, `marcados`, `relevancia`, `fatos_confirmados`) valem nos dois casos. A relevância é a do leitor
(`recorte.REL_SQL`: a do analista vence a da IA; descartado vale 0).

## Modelos salvos

Ficam na tabela `meta` do caso, chave `markdown_modelos` (JSON `{nome: parâmetros}`): não sobe o esquema, vão junto no
backup, no pacote do caso e em `mover_caso`, e valem para todos os analistas. Limites: 50 modelos, nome de até 80
caracteres, 64 KB. O destino e a pasta de destino não entram no modelo, para um modelo salvo nunca liberar envio externo
sozinho. Chave que o modelo tem e os parâmetros já não têm é ignorada ao abrir.

## Onde está

| O quê | Onde |
|---|---|
| Formato do item, escape, fuso | `export/markdown/formato.py` |
| Parâmetros e consultas da seleção | `export/markdown/selecao.py` |
| Montagem, divisão, índice, manifesto, listar/zipar, prévia | `export/markdown/pacote.py` |
| Resumo da IA (`01-resumo.md`) | `export/markdown/resumo.py` |
| Modelos salvos | `export/markdown/modelos.py` |
| Operação `exportar_markdown` | `tarefas/operacoes/entregas/markdown.py` |
| API `/api/markdown` | `api/routes/markdown.py`, `api/respostas/markdown.py` |
| CLI `kinsight markdown` | `cli/markdown.py` |
| Página `/pacote-ia` | `web/src/pages/PacoteIa.tsx` e `web/src/pages/pacote-ia/` |
