# Retorno de dados cadastrais do Google (plano)

**Situação: plano aprovado em 09/12/2026 (as 8 recomendações do item 3). Etapas 1 (leitura) e 2 (telas) feitas; etapa 3 (certidão e relatório, item 5.1) feita em 10/12/2026; etapa 4 (cruzamentos e Rede) aprovada em 10/12/2026 (item 4.6): 4a (A, B, C, E, F) feita em 10/12/2026; 4b (Rede, item D) feita em 10/12/2026.** Complementa `docs/google.md`, que trata da quebra telemática. Exemplos e números deste texto são sintéticos.

Protótipo das telas e da certidão: artifact "kinsight — Dados cadastrais do Google (como vai ficar)".

## 1. O que chega

Pedido de dados cadastrais (requisição com base no art. 10, § 3º, do Marco Civil, no art. 13-A do CPP etc.), respondido pelo LERS. Diferente da telemática, vem **um ofício por pasta**, e o analista costuma juntar vários numa pasta-mãe:

```
PIC 000-2026/
  OF-001-2026 - Google 100000001/
    100000001-20261209-1.zip        ← externo (só fatia a entrega)
    Carta 100000001.pdf             ← carta do Google + "Valores de Hash dos Arquivos Produzidos"
    Anexo 100000001.pdf             ← texto padrão do Google (igual em todos os ofícios)
    Dados extraidos/                ← cópia que o analista desempacotou: não é prova
  OF-002-2026 - Google 100000002/
    ...
```

Dentro do externo, um zip interno por identificador e produto, só com `ExportSummary.txt` e o conteúdo (ou `NoRecords.txt`):

| Pedido por | Nome do zip interno | Conteúdo |
|---|---|---|
| e-mail | `fulano@exemplo.com.100000000001.GoogleAccount.SubscriberInfo_001.zip` | HTML do cadastro |
| e-mail (aparelho da conta) | `fulano@exemplo.com.4000000000000000017.AndroidDeviceConfigurationService.DeviceAndUserProfile_001.zip` | ficha ou `NoRecords.txt` |
| IMEI | `351111110000017.3000000000000000011.AndroidDeviceConfigurationService.DeviceAndUserProfile_001.zip` | ficha ou `NoRecords.txt` |
| preservado | `….4000000000000000017.Preserved_001.AndroidDeviceConfigurationService…_001.zip` | idem, da preservação |

- **ExportSummary**: identificador pedido, identificador resolvido, **caminho de resolução** (`IMEI → Android ID`, `e-mail → ID da conta → Android ID`), serviço, período em UTC. Vale mesmo quando não há registros: é ele que diz a que aparelho o IMEI chegou.
- **SubscriberInfo cadastral**: nome, ID da conta, criação, prestador (LLC ou Ireland), serviços, exclusão, atualização, **últimos logins** (só datas, sem IP), recuperação (e-mail de contato, de recuperação, SMS). Sem a tabela de IPs da telemática. Conta antiga ou apagada vem reduzida (ID, e-mail, criação, logins).
- **Carta**: data no formato `MM/DD/AAAA`, "Autos n.", "Ref. Interna", a frase "Não pudemos localizar nenhum registro ou atividade para as conta(s) Google …" com a lista dos identificadores pedidos sem retorno, e no fim os **SHA-512 de cada zip interno**, em linhas quebradas (`nome.zip:` + 128 hexadecimais, sem a marca `SHA512-` do PDF da telemática).

## 2. O que hoje falha

| Onde | Problema |
|---|---|
| `nomes._INTERNO` | exige e-mail no começo: nome que começa pelo IMEI não é reconhecido → ofício só de IMEI dá "Nenhum zip do retorno do Google" |
| `nomes._INTERNO` | não aceita `.Preserved_NNN.` antes do produto → o arquivo preservado é ignorado |
| `hashes_pdf.achar_pdf` / `interpretar` | só acha PDF com "hash" no nome e só lê a marca `SHA512-` → a carta não é lida e nada é conferido |
| `inventario.varrer` | lê uma pasta só; com uma subpasta por ofício, nada aparece |
| `inventario._contas` | agrupa por e-mail; consulta por IMEI não tem dono |
| leitura | caminho de resolução, lista de "não localizados" e últimos logins (como datas) se perdem |

O que já funciona: `conta.ler_subscriber` lê o cadastro sem aviso; `aparelhos.ler_ficha` lê a ficha quando há registro.

## 3. Decisões (todas aprovadas como recomendado)

1. **Pasta-mãe com vários ofícios.** Recomendo aceitar a pasta-mãe e também a pasta de um ofício só. Cada subpasta é conferida com a **própria** carta; `Dados extraidos/` e qualquer pasta sem externo são ignoradas e listadas na prévia.
2. **Conta com cadastro = fonte.** Recomendo uma fonte `google_telematico` por ID da conta, marcada `parametros.modalidade = 'cadastral'`, sem itens. Reaproveita a aba Conta, os aparelhos e o cruzamento. Se a quebra telemática chegar depois, ela cai na mesma fonte (mesma chave) e a modalidade passa a `telematica`.
3. **Consulta por IMEI não é fonte.** Recomendo tabelas próprias (item 4.3): o IMEI consultado fica no retorno, ligado à fonte da conta quando o Android ID bate. Assim o seletor de fontes, a Central e o painel não se enchem de fontes vazias.
4. **Operação.** Recomendo estender `importar_google` (detecta o formato pela pasta), sem operação nova. A prévia diz "Dados cadastrais (N ofícios)".
5. **Rede de vínculos.** Recomendo que o aparelho consultado só entre como nó quando houver vínculo (com conta ou com outro IMEI); os sem vínculo ficariam soltos e poluiriam a rede.
6. **Relatório.** Recomendo uma seção própria, "Dados cadastrais fornecidos pelo Google", gerada do mesmo texto da certidão (item 5), mais anexos de hashes e de pedidos sem registro.
7. **Certidão.** Recomendo uma certidão por importação, com os ofícios escolhíveis (padrão: todos os da pasta), copiada da tela. Detalhes no item 5.
8. **Últimos logins.** Recomendo guardar como lista de datas em `parametros.conta.ultimos_logins` e mostrar na linha do tempo da conta e no "No mesmo momento", sem ir para `acessos_conta` (não têm IP).

## 4. O que muda

### 4.1 Nomes e hashes
- `nomes.py`: padrão novo para `<IMEI>.<AndroidID>.<Produto>.<Recurso>_<NNN>[.<NNN>].zip` e o segmento opcional `Preserved_<NNN>`. `NomeInterno` ganha `imei` e `preservado`; `email` vira opcional.
- `hashes_pdf.py`: leitor da carta. Acha o PDF que começa com "Carta"; começa a ler só depois de "Valores de Hash dos Arquivos Produzidos"; junta as linhas, descarta os cabeçalhos (incluídos `1600 Amphitheatre Parkway` e `Mountain View, MM/DD/AAAA`) e separa por `.zip:` seguido de 128 hexadecimais. Da mesma carta: data (MM/DD/AAAA), autos, ref. interna e a lista de não localizados.
- Conferência **par a par**: cada nome da carta com o SHA-512 calculado do zip interno de mesmo nome; arquivo na carta e não na pasta (ou o contrário) vira aviso, como hoje.
- A carta é lida com `pdftotext -raw`: o modo padrão apaga o hífen que cai no fim da linha e o nome (`fulano-de-tal@…`) deixaria de bater com o do zip. O PDF "Valores de Hash" da telemática ainda usa o modo padrão; o `HashesPdf.de` aceita a equivalência sem hífen quando não há dúvida entre dois nomes.

### 4.2 Inventário e importação
- `varrer` aceita a pasta-mãe: uma `Entrega` por subpasta (externo + carta + anexo), cada uma com seus hashes.
- `_contas` passa a aceitar consulta sem e-mail: vai para o retorno, e para a conta se o Android ID aparece num zip da conta (mesmo em outro ofício).
- `importar_google`: fontes cadastrais (2), registro dos retornos e consultas (4.3), SHA-256 da carta, do anexo e do externo.

### 4.3 Banco (v46)
- `retornos_google`: um por ofício. Ref. interna, rótulo (nome da subpasta, editável), autos, data da carta, período, pasta, carta (nome, SHA-256), anexo (nome, SHA-256), não localizados (JSON), importado_em/por.
- `retorno_arquivos`: externo e internos do ofício, com `contentor_pai_id`, SHA-256, SHA-512, SHA-512 da carta e `fonte_arquivo_id` quando o arquivo é de uma conta (a linha de `fonte_arquivos` continua existindo, como hoje).
- `consultas_google`: uma por identificador consultado. Retorno, arquivo, tipo (`imei` | `email` | `android_id`), valor, Android ID, ID da conta, caminho de resolução, resultado (`sem_registros` | `com_registros` | `nao_localizado`), preservado, `fonte_id` (conta vinculada), período.
- Copiar o `schema.sql` de antes para `tests/data/esquemas/v45.sql`; tudo `IF NOT EXISTS`, sem preenchimento.

### 4.4 Telas
- **Importar › Google**: prévia com ofícios, contas, aparelhos, conferência dos hashes e indícios (mesmo Android ID com dois IMEIs, IMEI pedido em dois ofícios, IMEI que chega a aparelho de conta).
- **Fonte cadastral**: selo "Dados cadastrais"; aba Conta com cadastro, recuperação (e o que bate no caso), últimos logins, caminho de resolução e aparelhos.
- **Aparelhos consultados** (Fontes › Retornos do Google): tabela IMEI → Android ID → ofício → resultado → vínculo, com filtros; filtro `identificador=imei:…` na Análise.
- **Integridade**: carta, anexo e externo de cada ofício, com a conferência.

### 4.5 Cruzamentos
SMS e e-mail de recuperação vão para os identificadores do caso (`identificadores/`), cruzando com contatos e textos dos UFDR. IMEI e Android ID das consultas cruzam com os aparelhos do UFDR e das fontes telemáticas (o aviso "mesmo aparelho" que já existe).

### 4.6 Etapa 4: cruzamentos e Rede (plano de 10/12/2026)

**Ponto de partida.** O Cruzamento de fontes só compara os aparelhos com ficha das fontes Google (`cruzar.aparelhos_google`); as cadastrais vêm todas sem registros e guardam só `android_ids`, então ali não aparece nada delas. Retornos do Google já conta os itens que citam cada IMEI consultado, mas não compara o IMEI com os UFDR do caso. A recuperação (SMS, e-mail) aparece na aba Conta sem cruzar com nada. A Rede não tem nada do Google. Os últimos acessos são instantes em UTC (data e hora), ainda fora da linha do tempo e do "No mesmo momento" (decisão 8).

**Android ID não é ponte com o UFDR.** O kinsight não lê Android ID do UFDR, e o que a Cellebrite costuma chamar de "Android ID" é o das Configurações (16 hexadecimais); o Google informa o identificador do Google Services Framework (19 dígitos decimais). A ponte é o **IMEI** (14 primeiros dígitos, `imei14`). Na prova real confere-se se algum UFDR traz o identificador do GSF; só então ele entra, comparado em hexadecimal↔decimal.

**Regras gerais.** Tudo calculado na leitura: sem esquema novo (fica a v46). Cruzamento é aviso: nada é juntado, nada vai ao relatório sem confirmação. Certidão e seção do relatório não mudam (certificam o recebimento, não são análise). Só fontes ativas (`ativa`), fora do Caso portátil como os avisos que já existem (`not pacote`). Saídas determinísticas, com desempate explícito. Contas: todas as fontes `google_telematico` ativas, cadastrais e telemáticas (o SubscriberInfo das duas tem os mesmos campos).

Normalização dos valores da conta: `sms_recuperacao` sem o sufixo `[…]` e os `telefones` por `chave_telefone`; `email_recuperacao` e `emails_alternativos` em minúsculas, comparação exata; o e-mail da própria conta (`parametros.email`) também conta.

#### A. Identificadores (na leitura, não na tabela)
A tabela `identificadores` só guarda trechos de itens (`audio_id NOT NULL`); a recuperação entra em `identificadores.ligacoes()`, como as chaves Pix:
- telefone citado = recuperação/telefone de uma conta → ligação `google`: "telefone de recuperação da conta Google fulano@…";
- e-mail citado = e-mail da conta, de recuperação ou alternativo → "é a conta Google …" / "e-mail de recuperação da conta Google …";
- IMEI citado = IMEI consultado (`consultas_google`, `imei14` dos dois lados) → "IMEI consultado no ofício …" (com o resultado); e = IMEI de aparelho de UFDR → "aparelho extraído em <fonte>".
- Cuidados: a lista de ordem dos tipos (`[...].index(d["tipo"])`) ganha `google` e `aparelho`; o `Literal` do modelo de resposta muda → OpenAPI e tipos regenerados; `Identificadores.tsx` mostra os rótulos novos (com link para a fonte ou para Retornos do Google).

#### B. "O que bate no caso" na aba Conta
O caminho inverso, prometido no item 4.4: para cada telefone e e-mail de recuperação da conta, onde ele aparece — conta de aparelho do UFDR, conversa individual, membro de grupo, agenda, Pix, pessoa confirmada, outra conta Google — e quantos itens o citam, com link para `/explorar?identificador=…`. Reaproveita a mesma função de A (`ligacoes` + contagem de citações). Campo novo na resposta da fonte Google; linha "No caso:" sob cada valor; sem nada que bata, nada aparece.

#### B1. O que mudou na implementação (4a)
- "No caso" é um bloco próprio da aba Conta (uma linha por telefone ou e-mail, com as ligações), lido de `GET /api/google/no-caso` (todas as contas de uma vez), e não um campo de `/api/fontes`: toda página pede `/api/fontes`, e as ligações percorrem os itens do caso.
- Também contam o e-mail de contato e os telefones da conta; o mesmo valor em dois papéis da mesma conta aparece uma vez, pelo mais específico (`cruzar.PAPEIS`).
- Os avisos do Google no Cruzamento aparecem também quando o caso tem uma fonte só.
- A linha do tempo da conta já mostrava os últimos acessos no fuso do caso (aba Conta); E ficou no "No mesmo momento" (`logins_google`, à parte dos acessos com IP).

#### C. Cruzamento de fontes e Retornos do Google
- Cruzamento ganha o quadro **"Dados do Google"** com três avisos: IMEI consultado que é de aparelho extraído por UFDR no caso (`imeis_ufdr`); duas contas com o mesmo telefone ou e-mail de recuperação; recuperação de uma conta que é o e-mail de outra conta do caso. Aparece também com uma só fonte de aparelho (como `aparelhos_google` hoje).
- Retornos do Google: em cada consulta por IMEI, a coluna "No caso" passa a dizer também "aparelho extraído em <fonte>"; indício novo "O IMEI … é do aparelho extraído em <fonte>".

#### D. Rede de vínculos: camada "Google"
- Nós novos: **conta Google** (`gc:<ID da conta>`, rótulo = e-mail, tipo `conta_google`) e **aparelho Android** (`ad:<Android ID>`, rótulo = modelo ou "Android …<final>", tipo `aparelho_android`; o aparelho com dois chips é um nó só, com os IMEIs no painel).
- Ligações (camada `google`, sem itens): conta ↔ aparelho (ExportSummary/consultas e `parametros.aparelhos`); conta ↔ pessoa pelo telefone de recuperação ou da conta, só se o telefone já está na rede (regra do Pix); conta ↔ pessoa confirmada com o e-mail (`entidade_ids`); aparelho ↔ titular do UFDR quando o IMEI bate (`titular_fonte` da fonte do UFDR, ou `a:<fonte>` se o aparelho está juntado); conta ↔ conta quando a recuperação de uma é o e-mail da outra.
- **Entra só o que se liga ao resto da rede**: conta e aparelho aparecem quando o componente Google deles toca um nó que já está na rede (pessoa, titular, aparelho de UFDR). Ilhas só de Google (conta + aparelho, dual SIM sem conta) ficam fora; estão em Retornos do Google. Isso cumpre a decisão 5 sem encher a rede de pares soltos.
- Respeita o filtro de fontes (como `_agenda`): a fonte Google fora do filtro não entra.
- Camada fora de `CAMADAS_COMUNIDADE`, `CAMADAS_CAMINHO` e `CAMADAS_IA`; desligada por padrão (fora de `CAMADAS_PADRAO`/`PADRAO`), em `SEM_ITENS`. `rede/ia/papel.py` não infere papel para os dois tipos novos.
- Onde mexe: `rede/base.py` (CAMADAS), `rede/camadas.py` (`_google` e `_nos`), `rede/saida.py` (dados da ligação: e-mail, IMEIs, ofício), `rede/saidas.py` (rótulos, cores, marcadores, fixos), `rede/i2.py` e `kinsight.cfs` (tipos de entidade), `Rede.tsx` (seletor de forma), `rede/comum.tsx`, `rede/PainelNo.tsx` (conta: e-mail, ID, link para a fonte; aparelho: Android ID, IMEIs, ofícios, link para Retornos do Google), `lib/rede.test.ts` e o fixture do recorte.

#### D1. O que mudou na implementação (4b)
- A camada mora em `rede/camadas.py` (`_google`, depois de `_agenda`), lendo tudo de `ingest/google/cruzar.py` (`fontes_google`, `valores_contas`, `imeis_consultados`, `imeis_ufdr`), para a Rede não discordar do Cruzamento. Nó da conta `gc:<Google Account ID>` (sem o ID, `gc:fonte-<n>`); o rótulo ganha "(ID …)" quando o mesmo e-mail está em duas contas.
- Âncora a mais: a conta liga ao **titular das conversas do próprio retorno** (`titular_fonte` da fonte Google, quando o retorno telemático traz conversas, como o backup do WhatsApp), com o motivo dito e sem juntar os nós.
- O IMEI liga ao titular do UFDR só quando a fonte tem um titular (um telefone, ou contas juntadas = `a:<fonte>`); com as contas separadas não há um titular só, e o aparelho fica pela conta, se ela tocar a rede.
- A consulta por IMEI é do ofício, não de fonte: com o filtro de fontes (ou as fontes Google fora do caso), o aparelho que ela alcança ainda liga ao titular do UFDR pelo IMEI; as contas saem.
- Cada ligação traz os motivos (`google`: texto, valor que bateu, ofício, fonte), com as frases dos identificadores citados; `n` = número de motivos. O nó do aparelho traz `android_id`, `imeis` e `oficios`; o da conta, `email` e `id_google` (campos opcionais, só nesses nós).
- Fora também da **intermediação**: soltos no grafo das conversas, a conta e o aparelho mudariam a escala de todos só por o caso ter retorno do Google (teste: as métricas das pessoas são as mesmas antes e depois de importar os ofícios). O caminho tira a camada mesmo quando a página a pede (`CAMADAS_SEM_CAMINHO`); `caminhosRede` do portátil, idem.
- i2: só o `ROTULO_TIPO` (o tipo do ícone). O `kinsight.cfs` não depende do tipo (todas as regras são `AllEntitiesTarget`) e não mudou. GraphML: a lista de motivos fica fora (vai no CSV e no anexo do relatório, coluna "detalhe").
- O fixture do recorte (`rede_recorte.fixture.json`) ganhou a conta, o aparelho e dois casos com a camada ligada; os casos antigos não mudaram (desligada por padrão nos dois lados).

#### E. Últimos acessos no tempo
Os `ultimos_logins` (UTC, com hora) entram na linha do tempo da conta e no "No mesmo momento" (`momento.py`) como evento "acesso à conta Google", sem IP, sem ir para `acessos_conta`. Exibidos no fuso do caso.

#### F. Pendências da etapa 3
Teste (vitest) do botão Certidão de recebimento no resultado da tarefa `importar_google` (`Tarefas.tsx`); conferência da janela no navegador na prova real.

#### Testes
- `tests/ufdr_sintetico.py` e `tests/google_sintetico.py` com um IMEI e um telefone sintéticos em comum (o aparelho do UFDR consultado num ofício; o telefone do titular como SMS de recuperação), mais duas contas com a mesma recuperação.
- Unidade: normalização, ligações novas (A), "no caso" (B), três avisos (C), camada `google` com a regra das ilhas e do filtro de fontes, determinismo (D), eventos no momento (E).
- e2e: o caso "Retorno Google cadastral" não tem UFDR; o lado UFDR fica nos testes de unidade, e o e2e confere que Rede (com a camada ligada), Cruzamento, Identificadores e aba Conta abrem sem erro.

#### Entrega em dois PRs
- **4a**: A, B, C, E e F (cruzamentos e tempo).
- **4b**: D (Rede), que mexe em muitos arquivos da web e da exportação.

#### Prova real
Caso isolado no scratchpad, só leitura. Com o material cadastral conhecido (sem UFDR junto) provam-se os cruzamentos entre contas Google e o tempo; IMEI ↔ UFDR só fica provado com caso real que tenha UFDR e retorno do Google — se houver, entra na prova; senão fica a prova sintética.

## 5. Certidão de recebimento

Botão **Certidão de recebimento** em Fontes › Retornos do Google (e no fim da importação). Abre uma janela com:

- ofícios incluídos (todos marcados);
- dados de quem certifica (nome, cargo, matrícula, lotação, cidade), guardados nas preferências do usuário;
- data e meio do recebimento (padrão: a data da carta e "plataforma LERS", editáveis);
- o texto pronto, que se pode ajustar antes de copiar;
- **Copiar texto** (simples, sem formatação) e **Copiar para o Word** (HTML com negrito e tabelas, quando o navegador permitir). Fora de HTTPS o `navigator.clipboard` não existe: seleciona o texto da caixa e usa `execCommand('copy')`.

O texto sai de um gerador só (`export/google_cadastral.py`), usado também pela seção do relatório, para os dois nunca divergirem. Datas no fuso do caso; o período vem do ExportSummary (UTC) convertido. Nada da IA entra.

### 5.1 Decisões da etapa 3 (10/12/2026)

- **Gerador**: `export/google_cadastral.py` devolve o texto em partes (título, abertura, alíneas a–f, fecho/assinatura, Anexo I, Anexo II); texto simples, HTML para o Word e DOCX saem das mesmas partes. O relatório usa o corpo e os anexos, sem fecho/assinatura.
- **Contagens**: arquivos produzidos = zips internos, números de integridade de `retornos.custodia()` (os mesmos da Integridade), com sem hash na carta e pendentes ditos na alínea (a); consultas contadas uma vez por (tipo, valor) (preservado e IMEI em dois ofícios não dobram); contas = só as ligadas aos ofícios escolhidos; sem registro = consultas `nao_localizado` (fonte única para a alínea (e) e o Anexo II).
- **Período**: o analista escolhe na janela entre **o original (UTC, como no ExportSummary)**, que é o padrão, e um fuso (o do caso ou outro). No relatório, o original em UTC. Por ofício quando diferem.
- **Texto editado**: o "Copiar para o Word" monta o HTML a partir do texto editado (mesmas regras de negrito e fonte monoespaçada nos hashes); a edição nunca se perde.
- **Modo "só marcadores"**: a seção entra (é material examinado). As fontes só cadastrais saem do quadro de conta do Google do "Material examinado" para não repetir.
- **Auditoria**: cada certidão gerada registra `certidao_google` com os ofícios.
- **API**: `POST /api/google/retornos/certidao` (não grava no caso); dados de quem certifica lembrados nas preferências pela interface e enviados no corpo (o servidor não os lê das preferências).
- Números por extenso com gênero e meses por tabela própria (o contêiner pode não ter pt_BR).
- Como ficou: o fuso escolhido vale para todos os instantes do texto (período, criação, últimos acessos, exclusão), dito em cada alínea; aparelhos contados por Android ID distinto (o dual SIM conta uma vez), com os IMEIs e contas que chegaram a cada um; alínea vazia sai e as letras seguintes sobem; no relatório a abertura diz "Em … foram recebidos" (sem "certifico") e os anexos são citados como do anexo técnico. O estilo por linha do Word (negrito, hashes monoespaçados, recuo) é a mesma regra no Python e no TypeScript, conferida pela tabela `web/src/lib/certidao.casos.json`.

### Modelo (exemplo sintético)

```
CERTIDÃO DE RECEBIMENTO DE DADOS CADASTRAIS — GOOGLE LLC

Procedimento: [PIC nº 000/2026]
Referência citada pelo Google: Autos n. 000/2026

Certifico, para os devidos fins, que em 09/12/2026 foram recebidos, por meio da
plataforma LERS (Law Enforcement Request System) da Google LLC, os dados cadastrais
produzidos em resposta aos seguintes ofícios:

  1. Ofício OF-001/2026 — Ref. Interna Google 100000001 — consulta por IMEI — carta de 09/12/2026;
  2. Ofício OF-002/2026 — Ref. Interna Google 100000002 — consulta por e-mail — carta de 09/12/2026.

Certifico, ainda, que:

a) INTEGRIDADE: os 6 (seis) arquivos produzidos tiveram o valor de hash SHA-512
   calculado e comparado com os valores informados pela Google LLC na seção "Valores
   de Hash dos Arquivos Produzidos" de cada carta, sendo todos coincidentes
   (relação no Anexo I);

b) PERÍODO: os dados abrangem o período de 01/01/2020 a 31/12/2025 (horário de
   Brasília), conforme o resumo de exportação de cada arquivo;

c) CONTAS: foram fornecidos dados cadastrais de 2 (duas) contas Google:
   - fulano@exemplo.com (ID 100000000001), criada em 14/09/2005; e-mail de
     recuperação beltrano@exemplo.net; SMS de recuperação +55 27 90000-0001;
     últimos acessos em 07/08/2025, 06/08/2025 e 04/08/2025;
   - ciclano@exemplo.com (ID 100000000002), criada em 03/02/2012; conta excluída
     em 14/10/2025;

d) APARELHOS: foram consultados 4 (quatro) aparelhos Android (3 por IMEI e 1
   vinculado a conta), todos com a indicação do Google de inexistência de
   registros no período ("There are no responsive records");

e) SEM REGISTRO: a Google LLC informou não ter localizado registros, no período
   pedido, para 3 (três) identificadores (2 IMEIs e 1 conta), relacionados no
   Anexo II;

f) PRESERVAÇÃO: os arquivos originais foram mantidos sem alteração e registrados
   no caso [NOME DO CASO] da ferramenta kinsight (versão 0.0.0, commit 0000000)
   em 09/12/2026, por [ANALISTA].

[Cidade], 09 de dezembro de 2026.

[NOME]
[CARGO] — Matrícula [Nº]
[LOTAÇÃO]

ANEXO I — Valores de hash (SHA-512) dos arquivos produzidos
  Ofício OF-001/2026 (Ref. 100000001)
    351111110000017.3000000000000000011.AndroidDeviceConfigurationService.DeviceAndUserProfile_001.zip
      3f5a…(128 caracteres)…9c1e  ✔ confere
    …
  Arquivos de custódia (SHA-256): Carta 100000001.pdf …; Anexo 100000001.pdf …;
  100000001-20261209-1.zip …

ANEXO II — Identificadores pedidos sem registro (conforme a carta do Google)
  Ofício OF-001/2026: IMEI 355555550000059; IMEI 356666660000067
  Ofício OF-002/2026: conta inexistente@exemplo.com
```

Modelo aprovado como ponto de partida; o texto final pode ser ajustado ao modelo de certidão em uso no órgão (ex.: número do SEI, anexos à parte).

Regras do texto: números por extenso entre parênteses; plural e singular certos ("1 (uma) conta"); campos sem valor não aparecem (conta sem recuperação não ganha "recuperação: —"); hash que **não** confere muda a alínea (a) para "com divergência em N arquivo(s)" e lista quais, sem esconder; marcadores `[ ]` só onde o kinsight não sabe o valor.

## 6. Etapas (um PR cada, merge só com ok)

1. **Leitura** (feita): nomes, leitor da carta, pasta-mãe, inventário, consultas; v46; importação cria fontes cadastrais, retornos e consultas. Testes com `tests/google_sintetico.py` ampliado (ofício só de IMEI, preservado, carta com hashes quebrados, conta reduzida, não localizados).
2. **Telas**: prévia, aba Conta cadastral, Aparelhos consultados, Integridade, filtro `imei`. OpenAPI e tipos regenerados; página nova em `paginas.e2e.ts`.
3. **Certidão e relatório** (feita): gerador único, janela da certidão com os dois "Copiar", seção e anexos no DOCX/XLSX. Testes do texto (singular/plural, divergência, campos ausentes).
4. **Cruzamentos e Rede** (plano no item 4.6), em dois PRs: **4a** recuperação e IMEI nos identificadores, "o que bate no caso" na aba Conta, avisos no Cruzamento, últimos acessos no tempo, teste do botão da certidão; **4b** camada Google na Rede (conta e aparelho Android, só ligados ao resto da rede).

Prova real ao fim de cada etapa num caso isolado, só leitura dos arquivos, conferindo hashes par a par e contagens com o que a carta diz.
