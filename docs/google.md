# Retorno do Google como fonte do caso

Nota de desenho: como o kinsight lê a resposta do Google a uma quebra de dados telemáticos. O código está em `src/kinsight/ingest/google/`; os testes usam só `tests/google_sintetico.py`.

## O que chega

- **Duas camadas de zip, ambas deflate.** Os zips externos (`<protocolo>-<AAAAMMDD>-<N>.zip`) só fatiam a entrega: um produto pode cair em qualquer um. Dentro deles, um zip interno por conta e produto: `<email>.<id>.<Produto>.<Recurso>_<NNN>[.<NNN>].zip`. O `<id>` é o Google Account ID ou, nos produtos de aparelho, o Android ID.
- **Partes `_001` e `_001.001`** do mesmo produto não são o mesmo arquivo: as duas são lidas e a repetição é tratada por item.
- **Custódia:** o PDF "Valores de Hash" traz o SHA-512 de cada zip interno. `hashes_pdf.py` lê o texto do `pdftotext`, descarta os cabeçalhos de página e junta nomes e hashes que vêm quebrados em linhas.
- Cada interno tem um `ExportSummary.txt` (ID resolvido, serviço, período da quebra) e, quando vazio, `NoRecords.txt`.
- Produtos: cadastro da conta (SubscriberInfo, com IPs de acesso), aparelhos Android (IMEI, serial, modelo), Gmail (mbox + MessageInformation), Google Fotos (mídia + JSON com data, fuso, GPS, EXIF e IP de envio), Drive (arquivo + `-info.json` com dono, compartilhamento e atividade), backups de celular (`wa_<telefone>` com mídias do WhatsApp em claro e MD5; `ab_` de apps, cifrado; `g1_` do Google One), Minha Atividade (HTML por produto + marcas de exclusão), Agenda (`.ics`), Linha do tempo (só configurações), Waze.

## Ler no lugar, com índice de acesso

Os zips não são extraídos. Abrir uma mídia sem índice obrigaria a descomprimir o zip interno desde o começo; por isso `acesso.py` monta, numa passada única, um **índice de pontos de retomada** sobre o fluxo deflate do interno dentro do externo (a técnica de `examples/zran.c` do zlib, por ctypes, porque o módulo `zlib` do Python não expõe `inflatePrime`). A mesma passada calcula o SHA-256 e o SHA-512 do interno, conferido com o PDF.

- `indexar(...)` lê o deslocamento dos dados pelo **cabeçalho local** (nunca suposto) e guarda, a cada fronteira de bloco depois de `passo` bytes, a posição de saída, a de entrada, os bits pendentes e a janela de 32 KB.
- `Leitor(io.RawIOBase)` dá `seek`/`read` sobre o interno descomprimido; por cima dele, `zipfile.ZipFile` funciona normalmente e confere o CRC-32 de cada membro.
- O índice fica em `<caso>/indices_google/<sha512[:16]>.idx` (formato próprio: cabeçalho com versão, tamanho, SHA-512 e passo; pontos; janelas), fora do `caso.db` para não inchá-lo. Índice ausente ou corrompido é refeito com uma passada, e o SHA-512 é conferido de novo.
- **Segundo nível (mbox do Gmail):** um `Leitor` sobre outro `Leitor`, com índice próprio. O e-mail é um intervalo dentro do mbox e o anexo é a parte MIME desse intervalo.
- **Membro do interno (Drive, Fotos, backup):** abre-se o interno pelo índice e o membro pelo `zipfile` (`anexos.contentor_membro`, `audios.contentor_membro`), com um cache pequeno de `ZipFile` abertos.

`fonte_arquivos` registra o externo (SHA-256), o interno (`contentor_pai_id`, SHA-256, `sha512`, `sha512_google`) e o mbox. SHA-512 diferente do PDF = **divergente**: aviso, auditoria e nada lido.

## O que cada produto vira

- **Fonte e conta.** Uma fonte por Google Account ID (`fontes.tipo='google_telematico'`); o mesmo e-mail com dois IDs vira duas fontes. Conta `google:<email em minúsculas>`, uma por e-mail (como `icloud:`).
- **Cadastro** → `fontes.parametros.conta`; aparelhos → `fontes.parametros.aparelhos[]` (IMEI igual ao de um UFDR do caso gera o aviso "mesmo aparelho"); período da quebra, Waze e configurações também em `fontes.parametros`.
- **Acessos** → tabela `acessos_conta` (login, logout, falha, e as ações com IP do Gmail e do Drive ligadas ao item por `item_id`), com janela na fonte, "IPs em comum" e "No mesmo momento". A `UNIQUE` com `ocorrencia` impede que a releitura ou a parte repetida dupliquem linhas.
- **Gmail** → item `texto`, `app='email'`, conversa `mail:<correspondente>`; Lixeira e `Deleted.mbox` como apagados; rótulos, categoria, fio, IP de conexão e histórico de ações em `detalhes.gmail`; anexos por parte MIME. O mesmo e-mail repetido na parte `_001.001` não cria item; o mesmo e-mail em duas contas fica um item por conta.
- **Drive** → um item por arquivo, conversa `arquivos` por pasta; versões diferentes da atual viram anexos a mais do mesmo item; compartilhamento, dono e atividade em `detalhes.drive`; lixeira como apagado.
- **Backup do WhatsApp (`wa_`)** → mídias na conta do telefone, conversa por tipo (o backup não traz o contato); data do nome do arquivo ou `ts_fonte='mtime_backup'`; MD5 do metadado conferido (diferente = recusado). O Google achata as subpastas no nome do arquivo: a pasta Enviados dá `de_titular`. Mesmo SHA-256 de um item do UFDR = item novo marcado como duplicata. `ab_` só inventário; `g1_` vira itens avulsos.
- **Minha Atividade** → um item por atividade (`app='google_atividade'`), conversa por produto, texto curto em português e o original em `detalhes.atividade`; blocos idênticos no mesmo arquivo viram um item com `vezes`. Avisos gerados pelo Google só contados. Marcas de exclusão não são itens: ficam em `fontes.parametros.atividade.exclusoes`, com aviso de **exclusão em massa** quando um dia passa do limiar.
- **Google Fotos** → itens `imagem`/`video` na conversa "Google Fotos", com data e fuso do Google, GPS, câmera e IP de envio em `detalhes.google_fotos`; Live Photo ligada; apagados pelas marcas de exclusão. O "lugar reconhecido na imagem" é palpite do Google pelo conteúdo, nunca localização, e aparece como tal.
- **Agenda** → um item por evento (recorrente = um item com a regra), conversa por agenda, `ts_fonte='agendado'`.

## Agora ou depois, e mover

Os zips externos que só têm Fotos podem ser importados depois, de outra pasta, e movidos (peça comum com a Apple). A prévia da importação diz quais externos misturam produtos.

## Entregas

Relatório e leitor citam conta, produto, zip interno e SHA-512 do Google; a Integridade confere com o PDF; o pacote do caso leva `indices_google/` (opção `indices`) e `caso/hashes_google.tsv`, e os zips ficam fora (como na Apple). `export/contas_brutas/` exporta um zip por conta, byte a byte, com manifesto.

## Miniaturas geradas antes

Tarefa `preparar_miniaturas` na Central, por fonte, opcional e com prévia, em paralelo (8 por padrão). Falhas não são gravadas (a próxima rodada tenta de novo), exceto PDF com senha, que ganha um marcador `.senha` e não é tentado outra vez.

## Segunda entrega da mesma conta

O Google pode entregar a mesma conta outra vez (outro pedido, outro período). Cada entrega nova vira uma **fonte própria** (`fontes.parametros.entrega = {n, data}`; sem o campo, é a 1ª), porque os zips internos repetem o nome de uma entrega para a outra e gravar as duas na mesma fonte sobrescreveria itens e o que o analista marcou neles. O esquema não muda.

- **A qual fonte a entrega pertence** (`ingest/google/entregas.py`): os zips da conta são agrupados por pasta e protocolo. Entra numa fonte existente quem tem o mesmo zip externo, o mesmo protocolo, exatamente os mesmos zips internos (SHA-512 do PDF) ou é o par dados cadastrais + telemática; nunca quando há zip interno de mesmo nome e conteúdo diferente. Senão, fonte nova.
- **Contar uma vez** (`ingest/duplicatas.py`, critério `entrega_google`): identidade do produto **e** mesmo conteúdo. Entre entregas os critérios genéricos não valem, para o conteúdo editado não sumir atrás do identificador.
- **Uma origem só** (`origem_das_fontes`): acessos, IPs em comum, telefone de recuperação, arquivos em comum e momentos não tratam as duas entregas como coincidência entre contas.
- **Comparar** (`ingest/google/comparacao.py`, `GET /api/fontes/{id}/entregas`): o que mudou de estado, de conteúdo e o que só está em uma. Ausência não prova exclusão.

A conferir na primeira entrega real repetida: a suposição de que `drive.id`, `photo_id` e `server_id` do Gmail são estáveis entre entregas. Se não forem, o item conta duas vezes (não se perde).
