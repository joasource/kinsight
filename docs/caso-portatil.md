# Caso portátil (exportação standalone do caso inteiro)

Nota de desenho: o que o pacote é, como foi pensado e o que se decidiu. As seções 1–11 são o projeto; a 12 resume como ficou.

Status: **decisões D1–D5 tomadas (seção 11); F0 concluída (seção 12); F1 em andamento.** Branch: `projeto-exportacao-standalone`.

## 1. Objetivo

Gerar, a partir de um caso, um pacote que **abre em qualquer navegador, sem servidor, sem internet e sem o kinsight**, e dá
acesso a "tudo ou quase tudo" que o analista vê no sistema: conversas, mídias, painel, pessoas, rede, linha do tempo,
síntese, identificadores, etc. O analista escolhe **quais módulos** e **qual enriquecimento** (IA, triagem, comentários…)
entram. O que fica de fora **não existe no pacote** (mesmo princípio do recorte do leitor: não basta esconder na página).

Para quem: colega/promotor/juízo/defesa que recebe o caso sem instalar nada; o próprio analista para trabalhar fora da
máquina; arquivamento de longo prazo (o pacote é legível daqui a anos).

Não é objetivo: rodar IA, importar, reprocessar, administrar, editar o caso. O pacote é **somente leitura** (com anotações
locais opcionais, ver 9).

## 2. O que já existe e será reaproveitado

| Peça | Onde | Como entra |
|---|---|---|
| Pacote do leitor (index.html com dados embutidos, mídias copiadas com SHA-256 reconferido, `SHA256SUMS`, `manifesto.json`, CSP por hash) | `export/leitor/` | vira o módulo **Conversas**; a casca nova só o hospeda |
| Recorte (período, relevância, tipos, remetentes, contexto, marcadores, itens, camadas, limite de vídeo) | `export/leitor/recorte.py` | passa a ser o **recorte global** do pacote, aplicado a todos os módulos |
| Camadas (transcrição, IA, triagem, comentários, marcadores, fatos, dossiê, memória, perguntas, membros, origem, hashes) | `CAMADAS` em `recorte.py` | continuam; ganham camadas novas (seção 5) |
| Cópia de mídia, HEIC→JPEG, vídeo H.264 | `pacote.py`, `midia/legivel.py`, `midia/exibicao.py` | reuso direto |
| Pacote do caso (zip com o banco, para outra instalação) | `export/pacote_caso.py` | **não muda**: continua sendo o "backup/migração". O Caso portátil é outra coisa (para **ler**, não para **continuar a análise**) |
| Contratos tipados de cada rota (`contrato(Modelo)`, OpenAPI) | `api/respostas/`, `web/openapi.json` | formato dos dados de cada módulo = o mesmo da rota (ver 4.2) |
| Funções que montam painel, rede, pessoas, síntese | `stats/painel/`, `rede/`, `entidades/`, `sintese/` | o exportador as chama, não duplica regra |

Limite atual do leitor que este projeto precisa resolver: **todos os dados vão num único `index.html`**. Num caso com
centenas de milhares de itens isso estoura memória do navegador. Daí a fragmentação (seção 4.3).

## 3. Catálogo de módulos e viabilidade

Viabilidade: **A** = dados estáticos, direto; **B** = precisa de motor no navegador (filtro/busca/cálculo); **C** = só
parte funciona; **X** = não faz sentido num pacote.

| Módulo | Equivale a | Viab. | Observação |
|---|---|---|---|
| Conversas e itens | Conversas / leitor | A (existe) | passa a ser fragmentado por conversa |
| Mídias | anexos, fotos de perfil | A (existe) | limite de MB, miniaturas, HEIC/H.264 |
| Painel (8 abas) | `stats/painel/` | A | gráficos pré-calculados, ECharts embutido |
| Explorador / Análise (tabela, galeria, filtros com contagem, marcadores, linha do tempo) | Explorador, Análise | B | filtros em memória sobre tabela colunar; viável até ~300 mil itens (a medir) |
| Busca por texto | FTS5 | B | índice invertido próprio, gerado no export (não SQLite no navegador, ver 4.4) |
| Busca semântica | `emb_trechos` | C | só "itens parecidos" pré-calculados; consulta livre exigiria embutir o modelo (não vale) |
| Pessoas, participantes, resoluções | `entidades/` | A | |
| Identificadores citados | `identificadores/` | A/B | lista fixa + filtro por tipo/valor em memória |
| Financeiro / PIX | `pix.py`, painel | A | |
| Síntese (dossiês, fatos, temas, fios, comparação) | `sintese/` | A | rotulado "IA" |
| Rede de vínculos | `rede/` | B | visões salvas pré-calculadas (layout, comunidades, papéis); caminho entre dois nós calculado no navegador; GraphML/CSV/i2 já saem do export atual |
| Cruzamento entre fontes / no mesmo momento | `cruzamento.py`, `momento.py` | A | pré-computado |
| Vozes e rostos | `vozes/`, `rostos/` | A/C | galeria de grupos e recortes de rosto; sem reconhecimento ao vivo |
| Contatos, ligações, apagados, arquivos do aparelho | itens por `tipo` | A | |
| Pergunte à IA | `perguntas/` | C | só as perguntas/respostas **já salvas**, com `[ref N]` clicável; perguntar de novo é X |
| Integridade e custódia | `painel/integridade.py`, `copias.py` | A | SHA-256 por arquivo, fonte, hash do UFDR, versão do kinsight, auditoria do export |
| Relatório DOCX/XLSX | `export/relatorio/` | A | pode ir junto como anexo do pacote |
| Triagem, calibração, processamento, tarefas, fontes (importar), admin, usuários | — | **X** | operações; ficam no sistema |

## 4. Arquitetura proposta

### 4.1 Estrutura do pacote

```
caso-portatil-AAAAMMDD-HHMMSS/
  index.html           casca: menu de módulos, CSP, carrega app/ e dados/
  LEIA-ME.html         como abrir, o que contém, como conferir
  app/                 JS/CSS do visualizador + bibliotecas fixas (sem CDN)
  dados/
    manifesto-modulos.js    módulos presentes, contagens, versão do formato
    conversas/c<id>.js      uma conversa por arquivo (carregada sob demanda)
    painel.js, pessoas.js, rede-<visao>.js, indice-busca-*.js, ...
  midia/  fotos/            como hoje
  leitor/                   (opcional) o leitor completo atual, para quem já usa
  SHA256SUMS   manifesto.json   verificar.py (confere sem o kinsight)
```

Pasta e `.zip` (como hoje). Para casos pequenos, **modo arquivo único** (tudo embutido num `.html`, o que o leitor já faz).

### 4.2 Dados = a resposta da rota

Cada módulo grava o **mesmo JSON que a rota da API devolveria** (mesmo modelo pydantic, validado com `conferir()` no
exportador). Ganhos: o formato já está documentado e tipado; os testes de contrato valem; o visualizador pode compartilhar
código com a interface web.

### 4.3 Dados em arquivos `.js` (não `.json`)

`fetch` não funciona em `file://` e módulos ES também não. Os dados saem como `window.K.dado("chave", {...})` em arquivos
`.js` carregados por `<script src>`, que abrem do disco em qualquer navegador. Fragmentação por conversa/módulo, carga
sob demanda, e índice de busca em fatias.
Consequência para a CSP: o pacote do leitor usa hash por script embutido; aqui os arquivos de dados externos exigem
`script-src 'self' file:`. Mitigação: dados são literais JSON escapados pelo exportador (sem HTML, `<` como `<`),
o código do visualizador continua por hash, `connect-src`/`default-src` continuam fechados (nada sai da máquina) e o
`SHA256SUMS` + `verificar.py` provam que nada foi alterado depois.

### 4.4 Busca

Um índice invertido simples (termos normalizados sem acento → ids de itens, em fatias por prefixo) gerado no export, mais
filtros em memória. Descartei embutir SQLite/WASM (sql.js): funcionaria com FTS5, mas exige `fetch`/WASM, que falha em
`file://`, e o arquivo `caso.db` completo levaria tudo, ignorando o recorte.

### 4.5 Visualizador: duas opções (decisão D1)

- **Opção 1 — JS puro, módulo a módulo** (como o leitor). Prós: já funciona em `file://`, mesmas ferramentas
  (lint/prettier da pasta), leve. Contras: reescrever Painel, Rede, Pessoas, Análise fora do React; manutenção em dois lugares.
- **Opção 2 — segunda entrada do Vite ("portátil") reaproveitando as páginas React**, com `api/client.ts` trocado em
  tempo de build por um adaptador que responde às chamadas com os dados do pacote (ver 4.2), e as ações de escrita
  escondidas. Prós: paridade visual com o que o analista conhece (Painel, Rede com cytoscape, Pessoas, dockview) quase de
  graça. Contras: o build precisa ser **IIFE de arquivo clássico** (módulos ES não abrem em `file://`), páginas que variam
  parâmetros (Análise, Explorador) precisam de um motor local no lugar do servidor, e o tamanho do bundle cresce.

**Recomendação:** Opção 2 para as páginas de "ver" (Painel, Pessoas, Rede, Síntese, Identificadores) e motor local próprio
para Explorador/Análise; o leitor atual permanece como módulo Conversas. Antes de se comprometer, **Fase 0** é um spike de
uma tarde: Painel rodando via adaptador, em IIFE, aberto por `file://` no Chrome/Firefox/Edge. Se falhar, cai na Opção 1.

## 5. O que o analista escolhe (tela "Caso portátil")

1. **Módulos** (seção 3): caixas de seleção, com dependências (Rede exige Pessoas; Painel exige nada).
2. **Recorte global**: o do leitor (período, relevância, tipos, remetentes, contexto, marcadores, itens) + **fontes e
   contas** (por celular). Vale para todos os módulos: o painel e a rede são **recalculados sobre o recorte**, não copiados
   do caso inteiro.
3. **Enriquecimento (camadas)**: as 12 atuais + novas: `rede`, `identificadores`, `pix`, `rostos`, `vozes`,
   `cruzamento`, `painel`, `relatorio`.
4. **Política da IA** (reforça "IA é sugestão"): `somente confirmado pelo analista` | `tudo, rotulado como IA`.
   Todo conteúdo de IA no visualizador leva o selo "gerado por IA — não confirmado" quando não confirmado.
5. **Mídia**: nenhuma / miniaturas / originais; limite de MB por vídeo; cópia H.264 e JPEG de HEIC.
6. **Privacidade**: ocultar telefones (mascarar), tirar hashes, tirar origem; opcional **senha** (decisão D2).
7. **Predefinições**: *Integral*; *Equipe (com IA)*; *Defesa/Juízo (só confirmado, sem IA)*; *Só prova (marcados)*;
   *Leve (sem mídia)*. Cada uma é um conjunto de valores, como os `MODELOS` do recorte.
8. **Prévia** (operação `tem_previa`): por módulo, nº de itens, arquivos, tamanho estimado e avisos (itens citados pela
   rede mas fora do recorte, mídia não localizada, etc.).

## 6. Consistência e prova

- **Integridade referencial**: todo id citado (prova da rede, `[ref N]`, item de um fato) é verificado contra o recorte;
  se o item ficou de fora, o visualizador mostra "item #N — não incluído neste pacote" (nunca link quebrado).
- **SHA-256**: toda mídia reconferida na cópia (como hoje); `SHA256SUMS` de todos os arquivos; `verificar.py`
  (stdlib) confere sem o kinsight; botão "Conferir" no visualizador quando aberto por HTTP.
- **Manifesto**: versão do formato (`versao_formato`), versão/commit do kinsight, recorte descrito em frases, contagem por
  módulo, hash do UFDR de origem, hash do manifesto na `auditoria` do caso (`portatil_pacote`).
- **Saída determinística**: mesma entrada, mesmos bytes (exceto `gerado_em`); ordenação e desempate explícitos.
- **Pergunte à IA** e demais textos de IA seguem a regra: só o que o analista confirmou conta como achado; o resto leva selo.

## 7. Implementação no código

Novo pacote `src/kinsight/export/portatil/`:

- `modulos/<dominio>.py`: cada módulo registra `chave`, `titulo`, `depende`, `camadas`, `estimar(conn, opc)` e
  `coletar(conn, ctx) -> iterável de (arquivo, dados)`. Mesmo estilo de `@registrar` das operações; um módulo novo não
  mexe nos outros.
- `recorte.py`: estende `Recorte` com fontes/contas e as camadas novas; o do leitor continua valendo para o módulo Conversas.
- `escrita.py`: fragmentação, serialização segura, hashes, manifesto, `verificar.py`, zip.
- `pagina.py`: casca e CSP (reaproveita `csp_pacote` de `leitor/pagina.py`).
- JS do visualizador em `export/portatil/js/` (Opção 1) ou `web/src/portatil/` (Opção 2).
- Operação `exportar_portatil` em `tarefas/operacoes/entregas.py` (papel `escrita`, com prévia, progresso por módulo,
  cancelamento); rotas `api/routes/portatil.py` (+ `api/respostas/portatil.py`); CLI `kinsight portatil
  gerar|previa|listar|verificar`; interface: página/janela "Caso portátil" ao lado do Leitor, com a prévia.
- Regenerar OpenAPI e tipos; entrada no CHANGELOG ("Não lançado → Novidades"); sem mudança de esquema do banco.

## 8. Testes (todos com dados sintéticos)

- Unidade por módulo: coleta sobre o caso sintético (`rico`), formato conforme o contrato.
- **Nada fora do recorte**: item/fato/pessoa de fora com texto sentinela; `grep` em **todos** os arquivos do pacote
  (inclusive índice de busca, rede e painel) não pode achá-lo.
- Referência quebrada: item fora do recorte citado por um fato vira "não incluído".
- Determinismo: duas gerações, mesmos hashes.
- E2E (Playwright): abrir o pacote por **`file://`**, PC 1366 px e celular 500 px; navegar por todos os módulos; falha com
  erro de console, de JS ou de rede (qualquer tentativa de requisição externa é erro).
- CSP: sem violação; nenhuma requisição saindo.
- `verificar.py` passa no pacote íntegro e falha ao alterar um byte.
- Escala: gerador sintético de caso grande (centenas de milhares de itens) para medir memória e tempo de abertura.

## 9. Riscos e como tratar

| Risco | Tratamento |
|---|---|
| Tamanho/memória do navegador em casos grandes | fragmentação por conversa, carga sob demanda, tabela colunar, índice em fatias; limite avisado na prévia |
| `file://` bloqueia módulos/fetch | dados em `.js` clássico, bundle IIFE, Fase 0 valida |
| CSP mais frouxa para dados externos | dados escapados, código por hash, `default-src 'none'`, hashes verificáveis |
| Dado sensível em pacote sem proteção | recorte no servidor, mascaramento, senha opcional (D2), trilha na auditoria |
| Duplicar regra de negócio (contagens, filtros) | o exportador chama as funções existentes; motor local só filtra/ordena/agrupa dados já prontos |
| Evolução do formato | `versao_formato` no manifesto; visualizador recusa/avisa versão futura; pacote antigo continua abrindo (o app vem dentro dele) |
| Conteúdo de IA tomado por fato | seção 5.4 e selos |

## 10. Fases

- **F0 — Spike e medição**: Painel via adaptador em IIFE por `file://`; medir itens e mídia num caso sintético grande; confirmar D1.
- **F1 — Casca e Conversas**: manifesto de módulos, seletor + prévia, leitor fragmentado por conversa, busca global,
  `verificar.py`, E2E `file://`. *Já entrega "o caso navegável por conversas, com busca".*
- **F2 — Módulos estáticos**: Painel, Pessoas/Participantes, Identificadores, Financeiro/PIX, Síntese, Contatos/ligações/
  apagados, Integridade e custódia, relatório anexo.
- **F3 — Motor de lista**: Explorador/Análise (filtros com contagem, galeria, linha do tempo, marcadores).
- **F4 — Grafos e biometria**: Rede (visões salvas, caminho no navegador), Cruzamento/momento, Vozes e Rostos.
- **F5 — Acabamento**: predefinições, mascaramento, senha (se D2 = sim), anotações locais exportáveis (se D3 = sim).

Cada fase é independente e liberável; o que não está pronto aparece desligado no seletor.

## 11. Decisões (tomadas em 2026-11-11)

**Decididas:** D1 = Opção 2 (reaproveitar o React com adaptador de dados; confirmado pelo spike da F0); D2 = senha opcional, na F5; D3 = anotações locais adiadas (o pacote segue somente leitura); D4 = equipe interna e juízo/defesa (predefinições da seção 5); D5 = sem partir em volumes por enquanto, com o limite de mídia avisado na prévia. O texto original das perguntas fica abaixo, para registro.

- **D1 — Visualizador**: Opção 2 (reaproveitar React, com spike) *recomendada*; ou Opção 1 (JS puro).
- **D2 — Senha/cifra do pacote** (AES-GCM, aberta no navegador): recomendo **sim, opcional**, F5.
- **D3 — Anotações locais** do destinatário (marcadores/comentários guardados no navegador dele, exportáveis em arquivo
  que o analista pode importar de volta): recomendo **adiar**; muda o princípio "somente leitura".
- **D4 — Quem abre?** (equipe, juízo, defesa) define as predefinições e a política de IA padrão. Hoje assumi equipe
  interna e juízo/defesa.
- **D5 — Tamanho alvo**: precisa caber em pendrive/HD de qual tamanho? Define limites de mídia padrão e se vale partir
  o pacote em volumes.

## 12. Como ficou

**Visualizador.** O spike da F0 confirmou a D1: o pacote roda as páginas React compiladas numa entrada própria do Vite (`web/src/portatil/`), em IIFE, abertas por `file://`, e um adaptador de `fetch` (`portatil/adaptador.ts` + `portatil/servidor/`) responde às rotas com os dados do pacote. Os dados saem como `.js` clássicos (`window.K.dado`), em fatias carregadas sob demanda (`K.carga`).

**Painel.** `Filtros(ids=…)` limita só as consultas por item; cada aba também tem blocos do caso inteiro (fios, temas, dossiês, PIX, filas de sugestões) que não respeitam o recorte. Por isso o módulo Painel (`export/portatil/painel.py`) usa uma **lista branca de chaves por aba**: vão Visão, Tempo e Comunicação; Conteúdo só com a camada `ia`; Dinheiro com `ia` ou `fatos`; Andamento e Custódia ficam de fora (são operacionais). Link para página que o pacote não tem mostra "não incluído neste pacote"; o adaptador registra em `window.K.faltas` todo pedido sem resposta e o e2e exige zero.

**Rede.** O pacote leva a rede do recorte e uma rede por visão salva (visões com os mesmos parâmetros dividem a mesma rede), em `dados/rede/<n>.js`. Cada uma é montada sobre os itens do pacote; sem a camada `ia` saem as ligações por citação e as sugestões, sem `fatos` a ligação por fato, sem `membros` a de membro; depois de tirar arestas, nós soltos saem e intermediação, comunidades e período são refeitos. O caminho entre dois nós é calculado no navegador com o mesmo algoritmo do servidor (Yen sobre Dijkstra, custo inteiro e desempate pela lista de nós; caso de teste comum `rede_caminho.fixture.json`). A prova de cada ligação é a lista de conversas, com link para o leitor.

**Cruzamento e "No mesmo momento".** O cruzamento é pré-calculado sobre os itens do pacote (a cópia de uma mensagem em outra conversa é decidida pelo caso, só a contagem é do pacote). O "em volta" é parametrizado e roda no navegador (`portatil/momento.ts` espelha `kinsight.momento.em_volta`).

**Vozes e rostos.** Só as pessoas **confirmadas** pela voz e pelo rosto; nunca vetores, centros, sugestões ou quem decidiu. O recorte de rosto segue a mídia (só vai se o anexo de origem foi copiado), conferido pelo SHA-256.

**Camadas e predefinições.** Cada camada tem um teste sentinela (pacote com todos os módulos gerado sem ela; nada da camada pode aparecer em nenhum arquivo). Predefinições em `export/portatil/predefinicoes.py` (`equipe`, `integral`, `defesa`, `prova`, `leve`): só preenchem camadas, mídia e contexto; o manifesto registra o nome e se os valores foram alterados. O recorte por fonte torna o pacote parcial (dossiês, temas, agenda inteira e IA da rede saem).

**Senha (D2).** `export/portatil/cofre.py` + `cofre.js`: PBKDF2-HMAC-SHA256 com sal por pacote → AES-256-GCM por arquivo, com o caminho como dado autenticado; `dados/cofre.js` é o único em claro. Mídia não é cifrada: com senha, o pacote não leva mídia (erro claro). A senha só vive na memória do processo (`Operacao.segredos`): tarefa, auditoria e execução gravam `SEGREDO_OCULTO`. Mascarar telefones não foi feito, de propósito: o telefone está em texto livre e em imagens, e mascarar só os campos daria falsa proteção.

**Mídia.** Dois controles: o modo (`nenhuma | originais | miniaturas | originais_e_miniaturas`, padrão o último) e os tipos levados. Miniatura é JPEG de 256 px, entra no manifesto como "derivada, não é o original" e nunca substitui o SHA-256 do original. Definições em `export/leitor/midia_pacote.py`.

**Busca, filtros e marcadores.** A busca usa a mesma gramática da interface (`busca.casos.json` prende as três implementações). Os filtros têm paridade com a Análise; o mapa de paridade fica em `web/src/portatil/paridade/mapa.ts`. Marcas feitas no pacote ficam no navegador de quem abre (Minhas marcações) e podem ser exportadas para o analista trazer ao caso.

**Análise igual à ao vivo.** O pacote roda a própria `pages/Analise.tsx`, sem mudança, e o adaptador responde aos pedidos dela sobre a tabela do pacote ("servidor no navegador"): barra de filtros, combo, salvos, combinado em blocos com contagem, funil nas colunas, listas, galeria, linha do tempo e visualizador vêm de graça e continuam iguais. A persistência fica em `localStorage` por `pacote_id` (preferências, filtros salvos e combinados, histórico, último filtro), com exportar/importar em arquivo; com senha, cifrada com a chave da sessão. Ficam de fora só o que um pacote somente leitura não pode ter (busca por significado, Central, processar, administrar, gerar relatório).

## 13. Rostos, vozes e servidor local (B1 e B4)

**Grupos de rostos e de vozes (B1).** A camada `biometria_grupos` (só do portátil: fora de `TODAS`, só a predefinição *Equipe* a liga, exige `ia`) e os módulos **Grupos de rostos** e **Grupos de vozes** (`export/portatil/biometria_grupos.py`) gravam, com a chave da rota que a página pede, a resposta que o servidor daria **recortada ao pacote**: as páginas `Rostos` e `Vozes` da interface rodam sem mudança de lógica (só escondem as abas de busca com `emPacote()`). O grupo só existe se algum item dele está no pacote; contagens, conversas e parecidos são refeitos só sobre o pacote; `decidido_por`/`decidido_em`, quem marcou, buscas, validação e conferência de remetentes saem nulos ou vazios; rosto marcado, foto de perfil e quadro inteiro de vídeo nunca vão; o recorte segue a mídia copiada e é conferido pelo SHA-256 (até 60 por grupo; `/portatil/rostos-arquivos` e `/portatil/vozes-audios` mapeiam id → arquivo para `servidor/midia.ts`). Respostas pequenas ficam em `dados/biometria-grupos.js`; detalhe de grupo, rostos por anexo e falante por áudio em fatias sob demanda. Nunca vão vetor nem centro.

**Servidor local (B4).** `servir.py` (stdlib, `export/portatil/servir_pacote.py`) vai em todo pacote: 127.0.0.1, porta sorteada, token na URL que vira cookie `SameSite=Strict`, `Host` conferido, só GET/HEAD, só a pasta do pacote, `auditoria.log` de texto. O pacote continua abrindo por `file://`. `.github/workflows/servidor-pacote.yml` compila o executável (PyInstaller, Linux e Windows) e confere que sobe.

**Busca de rosto ao vivo (B5, só rosto do próprio pacote).** Na predefinição Equipe o exportador grava `<pasta>.vetores` **ao lado** da pasta do pacote (`vetores_pacote.py`: int8 por rosto e anexo do pacote, fora do `SHA256SUMS`, do manifesto e de todo zip; o manifesto só diz sim/não) e copia o recorte de cada rosto que leva. O `servir.py` lê o arquivo e responde `GET /api/portatil/capacidades` e `POST /api/portatil/buscar-rostos` (rosto ou grupo do pacote; exige o cookie da sessão e `X-Kinsight`; numpy se houver, senão Python puro; cada busca é uma linha do `auditoria.log`; é a única escrita que ele aceita). Na página servida a CSP libera `connect-src 'self'` (o arquivo em disco segue fechado). No navegador, `portatil/aoVivo.ts` registra as buscas da sessão e emula `/rostos/filtro`, `/rostos/busca` e `/rostos/buscas`: o filtro `rostos`/`e_rostos` e a ordem por semelhança da Análise e as abas Buscar e Buscas feitas das páginas Rostos funcionam como no servidor. Aberto por `file://` nada disso liga.

**Foto nova.** O navegador decodifica a foto e manda os pixels RGB (maior lado até 1920) a `POST /api/portatil/rostos-da-foto`; o `servir.py` detecta e calcula o vetor com `rostos_nucleo.py`, o mesmo código do exame do acervo (`rostos/nucleo.py`, copiado no pacote e compilado no executável). Os modelos ficam fora do pacote e do executável, em `modelos-rostos/`, conferidos por SHA-256, e a rota só liga se o cabeçalho do `.vetores` disser que o acervo foi examinado com esses mesmos modelos. Foto e vetor ficam em memória; a busca é pedida pelo número da foto e é ela que escreve a linha no `auditoria.log`.

**Vozes na conversa.** O leitor conta as vozes nos áudios que estão na página (seção "Quem fala (pela voz)"), então no pacote nada se diz dos áudios que ficaram de fora.

**Páginas feitas com os itens do pacote.** Notas, Calendário, Arquivos, Atividade, Fotos, Participantes, Conteúdo repetido e Triagem por IA (só leitura) não são módulos do seletor: cada uma aparece quando o pacote leva o Explorador e há o que mostrar nela. `export/portatil/acervos.py` roda as mesmas funções da interface ao vivo com uma view temporária `audios` restrita aos itens do recorte (e, onde a função lê outras tabelas, `conversas`, `contas` e as da triagem também restritas), grava uma lista por página em `dados/acervos/`, e `web/src/portatil/acervos.ts` refaz filtro, ordem e paginação no navegador. Conteúdo repetido depende da camada de hashes; Triagem, da camada de IA.

**Fica para depois (não feito).** Grupos escolhidos pelo analista e salvos.
