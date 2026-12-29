# Servidor MCP do kinsight

O kinsight oferece, na rota `/mcp`, um servidor no padrão MCP: o Claude consulta os casos **só para leitura**.

## O que o Claude consegue fazer

| Ferramenta | Para quê |
|---|---|
| `listar_casos` | Casos que o token alcança e que têm autorização para LLM externo |
| `painel_caso` | Período, itens por tipo, fontes, aparelhos, alvos |
| `listar_conversas` | Conversas (id, nome, tipo, itens, período) |
| `buscar_itens` | Busca exata, por significado ou híbrida; filtros por conversa, fonte, tipo e data. `compacto` devolve só o essencial de cada item (varredura barata); `agrupar_por_conversa` (só exata, aceita `limite` 0) devolve as ocorrências por conversa da consulta inteira. Áudio com voz agrupada traz `falante_voz` e imagem ou vídeo com rosto agrupado traz `rostos`; `voz=N` e `rosto=N` trazem só os itens do grupo (juntos, os que têm os dois). `identificador="tipo:valor"` (CPF, telefone, PIX, placa…) acha onde o valor é citado, com o trecho centrado na citação e o aviso de itens ainda não lidos. `marcadores` e `relevancia_min` (a relevância do analista, não a da IA) acham o que o analista marcou, mesmo sem consulta, e o modo completo traz os marcadores de cada item. `com_midia` e `na_imagem` filtram fotos/vídeos/documentos pelo texto extraído ou pelas categorias detectadas pela IA de visão, e quando não há legenda/transcrição o `trecho` usa esse texto. Com `incluir_sugestoes=true`, traz `triagem_ia` (relevância 0 a 3 da IA, estado, categorias, resumo, `trechos_ok`, `herdado_de` e `relevancia_analista` se houver) e habilita os filtros `llm_relevancia` (níveis exatos 0..3), `llm_rel_min`, `categorias_ia`, `triagem_ia` e `analisado` |
| `ler_conversa` | Itens em ordem cronológica, em markdown, paginado (`proximo_offset`); áudio com voz agrupada traz a linha `Falante (voz)`: nome só se o analista confirmou a voz, senão `Voz N` (pista, não perícia de locutor); imagem ou vídeo com rosto agrupado traz a linha `Rostos`. Com `incluir_sugestoes=true`, acrescenta a linha `Triagem IA` (relevância 0 a 3, estado, categorias e resumo) |
| `ler_item` | Um item (`#N`) com as mensagens vizinhas (com as linhas `Falante (voz)` e `Rostos`, como em `ler_conversa`). Com `incluir_sugestoes=true`, traz `triagem_ia` detalhada (relevância 0 a 3, estado, categorias, resumo, trechos conferidos, menções com pessoas só quando confirmadas, modelo e versão do prompt) e a linha `Triagem IA` na janela |
| `resumo_analise` | O que o analista já fez: marcadores (com itens e comentário), relevância dada, contagens da triagem da IA (`triagem_ia`: por relevância 0 a 3, estado e categoria), fatos por tipo e estado, dossiês gerados e revisados, identificadores decididos, relações e papéis da rede. Só contagens e nomes de marcador (nenhum texto da IA) |
| `listar_fatos` | Fatos extraídos pela IA, com item (`#N`), trecho que confere, partes e valor. Só os confirmados; `incluir_sugestoes` traz os sugeridos, rotulados |
| `ler_dossie` | Dossiê de uma conversa (síntese, pessoas, cronologia, pontos de atenção, fios) com os itens de cada afirmação. Só se o analista revisou; `incluir_sugestoes` o traz como sugestão; os fios vêm em páginas (`limite_fios`, `offset_fios`) |
| `rede_vinculos` | Com quem uma pessoa se liga na rede (camadas observadas, sentido, datas, provas por `#N`), mais o papel, as relações e o intermediário que o analista confirmou |
| `rede_caminho` | Os caminhos mais curtos entre duas pessoas, com a prova de cada passo |
| `listar_identificadores` | Identificadores que o caso cita (telefone, CPF/CNPJ, PIX, e-mail, placa, link, IMEI), com itens, conversas, fontes, decisão do analista e a que se ligam; `uso` entra em `buscar_itens(identificador=…)` |
| `listar_pessoas` | Pessoas e organizações confirmadas |
| `cruzar_casos` | O que dois ou mais casos têm em comum, por força (`forca_min`, padrão `media`), com o papel em cada caso; `tipos`, `limite` (até 100; 0: só casos e totais), `offset`; `incluir_circulacao` traz serviço, bancos e arquivo em circulação |
| `onde_aparece` | Em quais casos está um número, CPF/CNPJ, e-mail, placa, IMEI, grupo ou SHA-256, com o papel e as provas lidas na hora (`provas` por papel, até 10) |
| `buscar_entre_casos` | A busca exata de `buscar_itens` em vários casos: total e primeiros itens de cada um (`limite_por_caso` até 20, `de`, `ate`); falha num caso não derruba os outros |
| `mensagens_em_comum` | A mesma mensagem (WhatsApp ou e-mail) em dois casos, casada pelo identificador do aplicativo e conferida pela hora: resumo por par de conversas ou, com `conversa_a`/`conversa_b`/`listar`, lado a lado; `diferenca` filtra (`apagada`, `sem_texto`, `texto`, `midia`, `transcricao`, `qualquer`); `limite` até 100, `offset` |
| `listar_vozes` | Grupos de voz, inclusive os não confirmados (sem nome, `Voz N`): itens, conversas, período, semelhança média, áudios que divergem do remetente; filtros `conversa_id`, `entidade_id`, `confirmadas`; `voz=N` detalha por conversa. `incluir_sugestoes` acrescenta `identidade_sugerida` e `rotulo_do_analista` |
| `listar_rostos` | Grupos de rosto, inclusive os não confirmados (sem nome, `Rosto N`): itens, fotos, vídeos, fotos de perfil; filtros `conversa_id`, `entidade_id`, `confirmados`; `rosto=N` detalha por conversa e dá os `foto_id`. `incluir_sugestoes` como em `listar_vozes` |
| `listar_fotos_perfil` | Lista e mapeia fotos de perfil do WhatsApp em cache no aparelho (`por_chave` e `fotos`, só fontes ativas com arquivo); filtra por `conversa_id`, `chaves` ou `busca` |
| `ler_foto_perfil` | Imagem JPEG e metadados de uma foto de perfil, por `foto_id` ou `chave` (JID/telefone) |
| `listar_quadros_video` | Lista os quadros já salvos em `midia/quadros` de um vídeo (`item_id` ou `anexo_id`), com tempo, SHA-256, nitidez, `disponivel` e OCR; `incluir_sugestoes=true` inclui a descrição da IA rotulada |
| `ler_imagem` | Imagem JPEG e metadados (com referência `#N`, SHA-256 e origem) de um anexo visual (`imagem`, `figurinha`, capa de `PDF`, miniatura de `vídeo`) ou de um quadro salvo de vídeo (`quadro=0..N-1`). Variantes: `padrao` (≤ 1280 px), `alta` (≤ 2048 px), `miniatura` (≤ 256 px) ou `capa` (1ª página de PDF, ≤ 320 px) |

Todo item traz `#id`, SHA-256, origem no relatório de extração e anexos com SHA-256. O conteúdo vem com o aviso de que é prova, não instrução (mensagens apreendidas podem tentar instruir o modelo).

## Segurança

1. **Três liberações**: `mcp.habilitado` e `mcp.allow_remote` no `config.yaml` e a autorização para LLM externo registrada no caso. Falta uma, nada é devolvido.
2. **Token pessoal** (`Authorization: Bearer kst_…`), nunca cookie. Só o hash fica no banco. O token nunca vale mais que o usuário: o acesso ao caso é recalculado a cada chamada; usuário desativado, token pausado, suspenso, revogado ou vencido perde o acesso na hora. Detalhes em [Tokens](#tokens).
3. **Auditoria** no caso: `mcp_<ferramenta>` com token, parâmetros, números dos itens devolvidos e tamanho; `mcp_recusado` com o motivo.
4. **Túnel**: com `aceitar_via_tunel: true` (padrão), o `/mcp` atende pelo Cloudflare, sempre exigindo o token. Se o túnel usa Cloudflare Access, é preciso uma regra de bypass (ou service token) só para o caminho `/mcp`, senão o login interativo barra o Claude.
5. Limites: 60 mil caracteres por resposta (`mcp.max_caracteres`), 50 resultados por busca, 500 itens por página de conversa, imagens sempre reencodadas em JPEG dentro de `mcp.max_bytes_imagem` (padrão 1,5 MB) e `mcp.max_lado_imagem` (padrão 2048 px). Na auditoria, ferramentas de imagem registram também `bytes_imagem`.
6. **Fila**: rodam no máximo `mcp.max_simultaneas` ferramentas ao mesmo tempo (padrão 2); as demais esperam. Quem passa de `mcp.espera_maxima_s` (padrão 30 s) na fila recebe "Servidor ocupado" e nada é executado. Essa recusa acontece antes de abrir qualquer banco: fica só no log do servidor, não na auditoria nem em `tokens_uso`. Mudar os valores exige reiniciar o servidor.

## Entre casos

`cruzar_casos`, `onde_aparece`, `buscar_entre_casos` e `mensagens_em_comum` (`mcp/entre_casos.py`) escolhem os casos nesta ordem: escopo do token → acesso do usuário → autorização para LLM externo do caso (**vale também para o token admin**) → autorização para o cruzamento entre casos (o token admin é dispensado; o limitado não). Caso arquivado, fora do escopo ou sem acesso não aparece, nem em contagem, e pedido pelo nome responde como caso inexistente.

O que está no escopo e ficou de fora vem em `fora`: os sem autorização para LLM externo e os indisponíveis só contados (como em `listar_casos`); os sem autorização de cruzamento, sem índice (`kinsight entre-casos indexar`) ou, na busca, com banco de versão antiga, pelo nome. Nenhum caso é migrado por essas ferramentas.

Cada papel vem rotulado: observado no material, achado por regra (citado), confirmado pelo analista ou sugestão não confirmada. **Coincidência não prova relação.** Em `mensagens_em_comum` só entram identificadores globais (key_id do WhatsApp, Message-ID); os de outros aplicativos são locais do aparelho. Uma diferença entre os lados pode vir da extração. A planilha do cruzamento não tem ferramenta no MCP. O número do item se repete entre casos: cite caso + `#N`.

Na auditoria (`mcp_cruzar_casos`, `mcp_onde_aparece`, `mcp_buscar_entre_casos`, `mcp_mensagens_em_comum`), cada caso guarda só o que saiu dele; o texto pesquisado só vai para o caso em que algo foi achado; a lista dos casos consultados fica na auditoria da instância. `tokens_uso` ganha uma linha por caso consultado e uma de recusa por caso do token que ficou de fora.

## Tokens

Geridos em **Administração › Tokens** (só administradores) ou por `kinsight usuario token`.

| Tipo | Alcança |
|---|---|
| **admin** | Tudo, em todos os casos, inclusive casos e ferramentas criados depois. Só de usuário administrador; se o dono deixar de ser, vale o acesso que ele tem, sem os privilégios de token admin |
| **limitado** | Os casos marcados e as permissões marcadas. De usuário comum pode ser "todos os que o dono enxerga"; de administrador exige a lista. Lista vazia é nenhum caso |

| Permissão | Ferramentas |
|---|---|
| `ler` | `painel_caso`, `listar_conversas`, `buscar_itens`, `ler_conversa`, `ler_item`, `listar_pessoas` |
| `imagens` | `listar_fotos_perfil`, `ler_foto_perfil`, `listar_quadros_video`, `ler_imagem` |
| `rede` | `rede_vinculos`, `rede_caminho`, `listar_identificadores`, `resumo_analise`, `listar_fatos`, `ler_dossie` |
| `biometria` | `listar_vozes`, `listar_rostos`, os filtros `voz=`/`rosto=` e as linhas de voz e de rosto nos itens (sem ela, os itens saem sem essas linhas) |
| `sugestoes` | `incluir_sugestoes=true` em qualquer ferramenta |
| `cruzar` | `cruzar_casos`, `onde_aparece`, `buscar_entre_casos` e `mensagens_em_comum`; as três últimas trazem trechos e pedem também `ler` |

`listar_casos` não pede permissão. O mapa está em `mcp/nucleo.py` (`PERMISSAO_DA_FERRAMENTA`): ferramenta fora dele é recusada ao token limitado, e um teste cobra que toda ferramenta registrada esteja nele. Token criado antes da instância v5 é limitado com todas as permissões menos `cruzar`.

O token admin **continua sujeito às três liberações** acima. Mudar casos, permissões, tipo ou validade não troca a chave. Criar, promover, editar ou trocar a chave de um token admin pela tela pede a senha. Cada chamada e cada recusa ficam em `tokens_uso` (quando, caso, ferramenta, número de itens e motivo; nunca o conteúdo nem os parâmetros), além da auditoria do caso.

## Como ligar

```bash
# 1. config.yaml
#    mcp:
#      habilitado: true
#      allow_remote: true
# 2. registrar a autorização no caso (Configurar caso › Autorização para LLM externo)
# 3. reiniciar o servidor (contêiner: docker compose restart)
# 4. criar o token (no contêiner, para não abrir o banco pelo host)
docker compose exec kinsight kinsight usuario token criar SEU_LOGIN --nome claude-code --casos slug-do-caso
```

A tela já dá os comandos prontos, com o endereço e a chave: **Administração › Tokens › Como ligar no Claude e no agy** (e na janela da chave recém-criada).

**Claude Code** (na máquina onde ele roda; o `remove` só é preciso para trocar uma ligação antiga):

```bash
claude mcp remove -s user kinsight
claude mcp add -s user --transport http kinsight http://127.0.0.1:8765/mcp --header "Authorization: Bearer kst_..."
claude mcp list
```

**agy**:

```bash
agy mcp remove kinsight
agy mcp add --header "Authorization: Bearer kst_..." kinsight http://127.0.0.1:8765/mcp
agy mcp list
```

**Claude Desktop** (só fala stdio): use a ponte, que apenas repassa ao servidor HTTP:

```json
{ "mcpServers": { "kinsight": { "command": "kinsight", "args": ["mcp"], "env": { "KINSIGHT_MCP_TOKEN": "kst_..." } } } }
```

Se o servidor não estiver em `http://127.0.0.1:8765`, a ponte precisa do endereço: `"args": ["mcp", "--url", "https://seu-endereco/mcp/"]`.

Para um token que alcança tudo, troque `--casos …` por `--admin`. Gerenciar: Administração › Tokens, ou `kinsight usuario token listar | editar | pausar | retomar | trocar-chave | revogar ID`.

**Apagar de vez** (na tela, só com o modo administrador; na linha de comando, `kinsight usuario token apagar ID | --inativos` e `apagar-uso --token ID | --recusados | --tudo`, com `--motivo`): o token sai com o registro de uso dele, sem desfazer. Fica uma linha na auditoria da instância (nunca a chave nem o hash), salvo com "sem rastro"; a auditoria dos casos não é tocada. Como ela cita o número do token, número apagado não é reaproveitado (o maior já usado fica em `meta`, chave `tokens_maior_id`).

## Desenho

`mcp/servidor.py` (FastMCP sem estado, middleware ASGI que confere o Bearer) → `mcp/ferramentas.py` (funções puras, testáveis) → `mcp/nucleo.py` (`SessaoCaso`: escopo, acesso, barreira, auditoria). A busca reaproveita a listagem da API (`api/routes/audios.py`) e a leitura reaproveita o formato do Pacote para IA (`export/markdown/`). **Rede** (`mcp/rede.py`): a rede é montada uma vez por chamada (`rede.ia.comum.montar_rede`, com as contas juntadas como a tela faz) e lida direto; o cache da rede vale entre chamadas só enquanto o banco não muda, e a auditoria de cada chamada grava no caso, então a chamada seguinte remonta (de décimos de segundo a alguns segundos, conforme o tamanho do caso). O que se observa sai por padrão; relação, papel, citação e fato (IA) só confirmados pelo analista, ou com `incluir_sugestoes=true` e rotulados. O nome de pessoa só sugerida (`sugestao` do nó) nunca sai. **Análise** (`mcp/analise.py`): o resultado da síntese é da IA até o analista confirmar. Fato e dossiê só saem confirmados/revisados; com `incluir_sugestoes=true` vêm rotulados; fato descartado nunca sai. O nome de pessoa em fatos e dossiês só aparece se o analista confirmou a associação nome → pessoa e a pessoa está ativa (a síntese guarda também a associação sugerida, que não passa). Itens de fonte tirada do caso saem do texto e da auditoria. Escrita fica para uma v2, sempre como sugestão (IA é sugestão).

**Biometria** (`mcp/biometria.py`): voz e rosto são pista por semelhança, não perícia. Grupo não confirmado sai, sem nome; o nome só sai com o grupo confirmado e a pessoa ativa. O rótulo que o analista digitou num grupo é texto livre (pode ser um nome) e, como as sugestões de identidade, só sai com `incluir_sugestoes=true`; sugestão rejeitada nunca sai. Nunca saem vetor, centro, pontos, recorte, quadro ou caminho. Rosto marcado "não é rosto" ou "irrelevante" não conta; a marca "menor" só acompanha o rosto como informação (`menor`, `tem_menor`) e não esconde nada. Grupo que o analista juntou em outro leva ao destino, com aviso. As contagens são feitas na hora, só com fontes ativas e sem duplicatas, e batem com o `total` de `buscar_itens(voz=N | rosto=N)`. Fotos de perfil não são itens: aparecem só em `listar_rostos`, sem telefone nem nome. O número do grupo pode mudar num novo agrupamento: cite os itens.
