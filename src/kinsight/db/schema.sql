-- kinsight — esquema do banco de um CASO (SQLite): data/casos/<slug>/caso.db.
-- Usuários, sessões e o registro de casos ficam no banco da instância (instancia.sql).
-- Versão controlada por PRAGMA user_version; migrações em db/migracoes.py.
-- Chave estrangeira para tabela grande (audios, anexos, conversas, contas, analise_blocos, rostos) tem índice na
-- coluna da filha: a cada linha apagada no pai o SQLite procura as dependentes, e sem índice varre a filha
-- inteira (remover uma fonte virava O(itens²)). tests/test_esquema.py confere.

CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT
);

-- Fonte de dados importada (ex.: um CSV do IPED + a pasta dos áudios).
-- Um caso pode ter várias fontes (outra apreensão, reextração, etc.).
CREATE TABLE IF NOT EXISTS fontes (
    id            INTEGER PRIMARY KEY,
    tipo          TEXT NOT NULL,          -- iped_csv | ufdr | apple_telematico
    rotulo        TEXT,
    caminho       TEXT NOT NULL,          -- arquivo de origem (absoluto)
    sha256        TEXT,                   -- hash do arquivo de origem no momento da importação
    tamanho       INTEGER,
    pasta_audios  TEXT,                   -- pasta onde os arquivos de áudio foram localizados
    parametros    TEXT,                   -- JSON com os parâmetros usados
    itens         INTEGER DEFAULT 0,
    importado_em  TEXT NOT NULL,
    importado_por TEXT,
    atualizado_em TEXT,
    -- v21: fonte deixada fora do caso pelo analista (NULL = ativa). Nada é apagado: os itens ficam no banco, mas
    -- telas, contagens, duplicatas, cruzamento e relatórios passam a considerar só as fontes ativas.
    fora_em       TEXT,
    fora_por      TEXT,
    fora_motivo   TEXT
);

-- Contêiner de evidência de origem (ex.: cada .zip de iCloud entregue pela Apple).
CREATE TABLE IF NOT EXISTS evidencias (
    id            INTEGER PRIMARY KEY,
    container     TEXT NOT NULL UNIQUE,   -- primeiro segmento do PATH do IPED
    codigo        TEXT,                   -- ex.: 2318448
    email         TEXT,                   -- conta iCloud do backup
    evidence_uuid TEXT
);

-- Dono de um backup de WhatsApp (Accounts/<número>).
CREATE TABLE IF NOT EXISTS contas (
    id      INTEGER PRIMARY KEY,
    numero  TEXT NOT NULL UNIQUE,
    email   TEXT,
    codigo  TEXT,
    rotulo  TEXT,
    notas   TEXT,
    app     TEXT,          -- whatsapp | messenger | telefone… (NULL = whatsapp, fontes IPED)
    nome    TEXT           -- nome de perfil informado pela fonte (não é o rótulo do analista)
);

-- Conversa (JID) dentro de uma conta.
-- tipo: individual | grupo | lid | proprio | export | avulso
CREATE TABLE IF NOT EXISTS conversas (
    id        INTEGER PRIMARY KEY,
    conta_id  INTEGER REFERENCES contas(id),
    jid       TEXT NOT NULL,
    tipo      TEXT NOT NULL,
    numero    TEXT,          -- telefone quando o JID é de telefone
    uf        TEXT,          -- UF inferida pelo DDD
    rotulo    TEXT,
    notas     TEXT,
    app       TEXT,          -- ver contas.app
    nome      TEXT,          -- nome da conversa/grupo informado pela fonte
    -- v20: a mesma conversa vista de outro aparelho (menor id do conjunto); NULL = sem outro lado no caso
    dialogo_id INTEGER,
    UNIQUE (conta_id, jid)
);

-- Uma linha por item: no IPED, cada áudio (ocorrência); no UFDR, cada mensagem (texto, áudio, imagem,
-- ligação…), com o arquivo principal nas colunas de arquivo e todos os arquivos em "anexos".
-- O mesmo conteúdo (sha256) pode aparecer em várias ocorrências: espelho entre contas ou encaminhamento.
-- O nome "audios" ficou por compatibilidade; "tipo" diz o que o item é.
CREATE TABLE IF NOT EXISTS audios (
    id                  INTEGER PRIMARY KEY,
    fonte_id            INTEGER NOT NULL REFERENCES fontes(id),
    iped_id             INTEGER,          -- ID do item no IPED (único dentro da fonte)
    nome                TEXT NOT NULL,
    ext                 TEXT,
    sha256              TEXT,
    md5                 TEXT,
    tamanho             INTEGER,
    duracao             REAL,
    path                TEXT,
    evidencia_id        INTEGER REFERENCES evidencias(id),
    conta_id            INTEGER REFERENCES contas(id),
    conversa_id         INTEGER REFERENCES conversas(id),
    origem              TEXT,    -- midia | export_zip | avulso
    container           TEXT,    -- para export_zip: o .zip de origem
    ts_utc              TEXT,
    ts_epoch            INTEGER,
    ts_local            TEXT,
    ts_fonte            TEXT,    -- mtime_backup | nome_arquivo | metadado | desconhecida
    transcricao         TEXT,
    confianca           REAL,
    status_transcricao  TEXT,    -- ok | baixa_confianca | vazia | sem_confianca
    deleted             INTEGER DEFAULT 0,
    carved              INTEGER DEFAULT 0,
    regex_json          TEXT,    -- achados REGEX:* do IPED (apenas pistas)
    sessao              INTEGER, -- sequência da sessão dentro da conversa
    n_ocorrencias       INTEGER DEFAULT 1,
    arquivo_local       TEXT,
    hash_ok             INTEGER, -- 1 confere, 0 diverge, NULL não verificado
    transcricao_versao  TEXT,    -- versão em uso (tabela transcricoes); NULL = a do IPED
    -- v12: mensagens (UFDR)
    tipo                TEXT NOT NULL DEFAULT 'audio',  -- audio | texto | imagem | video | documento | figurinha
                                                        -- | ligacao | sistema | outro
    app                 TEXT,    -- whatsapp | messenger | sms | telefone…
    origem_id           TEXT,    -- id do modelo na fonte (UFDR: atributo id do <model>)
    msg_uid             TEXT,    -- identificador da mensagem no aplicativo (WhatsApp: key_id)
    remetente           TEXT,    -- identificador de quem enviou (JID, id do usuário, telefone)
    remetente_nome      TEXT,    -- nome informado pela fonte
    de_titular          INTEGER, -- 1 enviada pelo titular da conta, 0 recebida, NULL desconhecido
    texto               TEXT,    -- corpo da mensagem / legenda
    status_msg          TEXT,    -- situação informada pela fonte (Delivered, Read…)
    resposta_uid        TEXT,    -- msg_uid da mensagem citada (resposta)
    resposta_id         INTEGER, -- item citado, quando está no caso
    encaminhada         INTEGER, -- 1 marcada como encaminhada pelo aplicativo
    decodificador       TEXT,    -- UFDR: nativo | genie
    estado_origem       TEXT,    -- UFDR: deleted_state original (Intact, Deleted, Trash, Unknown)
    detalhes            TEXT,    -- JSON: destinatários, rótulos, dados da ligação, origem (banco/tabela/offset)
    -- v14: texto extraído dos anexos em uso (OCR, PDF, fala do vídeo, descrição), só para a busca
    midia               TEXT,
    -- v20: a mesma mensagem registrada por outra fonte (ver ingest/duplicatas.py). As contagens usam só a
    -- principal (duplicata_de IS NULL); a duplicata continua no caso com a sua origem.
    duplicata_de        INTEGER REFERENCES audios(id) ON DELETE SET NULL,
    duplicata_criterio  TEXT,    -- msg_uid | sha256_backup | sha256_horario | conteudo_horario | conteudo_ordem | analista | analista_distinto
    -- v36: o áudio fica dentro de um zip (retorno da Apple; Media.tar guardado sem compressão) e é lido por
    -- deslocamento, como em anexos (arquivo_local fica NULL). Offset = início do dado dentro do zip.
    contentor_id        INTEGER REFERENCES fonte_arquivos(id) ON DELETE SET NULL,
    contentor_offset    INTEGER,
    contentor_tamanho   INTEGER,
    -- v42: o arquivo é um membro (comprimido) do zip interno do Google: contentor_id é o zip interno, offset 0 e
    -- contentor_tamanho o descomprimido
    contentor_membro    TEXT,
    -- v38: formato pelo conteúdo (formatos.py). NULL = ainda não lido; '' = desconhecido
    fmt                 TEXT,
    UNIQUE (fonte_id, iped_id)
);

CREATE INDEX IF NOT EXISTS ix_audios_conv_ts ON audios(conversa_id, ts_epoch);
CREATE INDEX IF NOT EXISTS ix_audios_ts ON audios(ts_epoch);
CREATE INDEX IF NOT EXISTS ix_audios_sha ON audios(sha256);
CREATE INDEX IF NOT EXISTS ix_audios_md5 ON audios(md5) WHERE md5 IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_audios_contentor ON audios(contentor_id);
CREATE INDEX IF NOT EXISTS ix_audios_conta ON audios(conta_id);
CREATE INDEX IF NOT EXISTS ix_audios_fonte ON audios(fonte_id);
CREATE INDEX IF NOT EXISTS ix_audios_tipo ON audios(tipo);
CREATE INDEX IF NOT EXISTS ix_audios_uid ON audios(msg_uid);
CREATE INDEX IF NOT EXISTS ix_audios_duplicata ON audios(duplicata_de) WHERE duplicata_de IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS ux_audios_origem ON audios(fonte_id, origem_id) WHERE origem_id IS NOT NULL;
-- v50: os contadores que abrem toda página (/api/meta) respondem só pelos índices, sem ler as linhas (que carregam o
-- texto e a transcrição): num caso com centenas de milhares de itens, a primeira abertura levava dezenas de segundos.
CREATE INDEX IF NOT EXISTS ix_audios_contagens ON audios(conta_id, fonte_id, duplicata_de, conversa_id, app, tipo,
    status_transcricao, ts_local, deleted, carved, estado_origem, origem, transcricao_versao, arquivo_local,
    contentor_id);
CREATE INDEX IF NOT EXISTS ix_audios_com_midia ON audios(fonte_id, duplicata_de) WHERE midia IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_audios_compartilhado ON audios(fonte_id, duplicata_de)
    WHERE coalesce(json_extract(detalhes, '$.drive.compartilhado'), 0);

CREATE VIRTUAL TABLE IF NOT EXISTS audios_fts USING fts5(
    transcricao,
    texto,
    midia,
    content='audios',
    content_rowid='id',
    tokenize = "unicode61 remove_diacritics 2"
);

CREATE TRIGGER IF NOT EXISTS audios_ai AFTER INSERT ON audios BEGIN
    INSERT INTO audios_fts(rowid, transcricao, texto, midia) VALUES (new.id, new.transcricao, new.texto, new.midia);
END;
CREATE TRIGGER IF NOT EXISTS audios_ad AFTER DELETE ON audios BEGIN
    INSERT INTO audios_fts(audios_fts, rowid, transcricao, texto, midia)
    VALUES ('delete', old.id, old.transcricao, old.texto, old.midia);
END;
CREATE TRIGGER IF NOT EXISTS audios_au AFTER UPDATE OF transcricao, texto, midia ON audios BEGIN
    INSERT INTO audios_fts(audios_fts, rowid, transcricao, texto, midia)
    VALUES ('delete', old.id, old.transcricao, old.texto, old.midia);
    INSERT INTO audios_fts(rowid, transcricao, texto, midia) VALUES (new.id, new.transcricao, new.texto, new.midia);
END;

-- v38: conteúdo que pode ter mudado é lido de novo (fmt volta a NULL). Só trocar o caminho (caso movido ou
-- reapontado) não conta: o arquivo é o mesmo.
CREATE TRIGGER IF NOT EXISTS audios_fmt_au
AFTER UPDATE OF arquivo_local, contentor_offset, contentor_tamanho, sha256 ON audios
WHEN (old.arquivo_local IS NULL) != (new.arquivo_local IS NULL) OR old.sha256 IS NOT new.sha256
    OR old.contentor_offset IS NOT new.contentor_offset OR old.contentor_tamanho IS NOT new.contentor_tamanho
BEGIN
    UPDATE audios SET fmt = NULL WHERE id = new.id;
END;

-- Revisão humana (sempre prevalece sobre o que o sistema inferiu).
CREATE TABLE IF NOT EXISTS revisoes (
    audio_id      INTEGER PRIMARY KEY REFERENCES audios(id) ON DELETE CASCADE,
    relevancia    INTEGER,          -- 0..3 atribuída pelo analista
    verificado    INTEGER DEFAULT 0,
    nota          TEXT,
    usuario       TEXT,
    atualizado_em TEXT
);

CREATE TABLE IF NOT EXISTS audio_tags (
    audio_id INTEGER REFERENCES audios(id) ON DELETE CASCADE,
    tag      TEXT NOT NULL,
    PRIMARY KEY (audio_id, tag)
);

-- Marcadores (v26): cor, comentário e tecla de cada etiqueta (audio_tags.tag = nome). Etiqueta sem linha aqui
-- ganha cor automática (kinsight.marcadores); a migração cria a linha das que já existiam.
CREATE TABLE IF NOT EXISTS marcadores (
    nome       TEXT PRIMARY KEY,
    cor        TEXT NOT NULL,           -- #RRGGBB
    comentario TEXT,
    tecla      TEXT UNIQUE,             -- 0..9: põe o marcador nos itens da página Análise (Alt/Shift + tecla tira)
    criado_por TEXT,
    criado_em  TEXT
);

-- Trilha de auditoria do caso: quem ouviu, revisou, exportou, importou…
CREATE TABLE IF NOT EXISTS auditoria (
    id       INTEGER PRIMARY KEY,
    ts       TEXT NOT NULL,
    usuario  TEXT,
    acao     TEXT NOT NULL,
    alvo     TEXT,
    detalhes TEXT,
    ip       TEXT
);
CREATE INDEX IF NOT EXISTS ix_auditoria_ts ON auditoria(ts);

-- Registro permanente de cada operação executada no caso (reprodutibilidade).
-- O andamento ao vivo fica na tabela "tarefas" do banco da instância.
CREATE TABLE IF NOT EXISTS execucoes (
    id            INTEGER PRIMARY KEY,
    tipo          TEXT NOT NULL,          -- nome da operação
    iniciado_em   TEXT NOT NULL,
    finalizado_em TEXT,
    parametros    TEXT,
    resultado     TEXT,
    estado        TEXT,                   -- concluida | falhou | cancelada
    usuario       TEXT,
    origem        TEXT,                   -- cli | web
    versao        TEXT,                   -- versão do kinsight
    tarefa_uid    TEXT
);

-- ─── Análise por LLM (Etapa 2) ───────────────────────────────────────────────
-- Cada execução da análise. O conteúdo exato de cada pedido e resposta fica em analise_blocos,
-- o que permite reproduzir e auditar qualquer resultado.
CREATE TABLE IF NOT EXISTS analises (
    id             INTEGER PRIMARY KEY,
    iniciado_em    TEXT NOT NULL,
    finalizado_em  TEXT,
    estado         TEXT NOT NULL,          -- executando | concluida | falhou | cancelada
    perfil         TEXT NOT NULL,
    provedor       TEXT NOT NULL,          -- ollama | openai_compat
    modelo         TEXT NOT NULL,
    base_url       TEXT,
    remoto         INTEGER DEFAULT 0,      -- 1: conteúdo enviado a provedor externo
    autorizacao    TEXT,                   -- autorização registrada no caso quando remoto
    prompt_versao  TEXT NOT NULL,
    contexto_hash  TEXT,                   -- hash do briefing + categorias usados
    escopo         TEXT,                   -- JSON: filtros/conversas/limite
    conversas      INTEGER DEFAULT 0,
    blocos         INTEGER DEFAULT 0,
    blocos_cache   INTEGER DEFAULT 0,      -- reaproveitados sem nova chamada
    blocos_falha   INTEGER DEFAULT 0,
    itens          INTEGER DEFAULT 0,
    itens_faltando INTEGER DEFAULT 0,      -- o modelo não devolveu mesmo após pedir de novo
    tokens_entrada INTEGER DEFAULT 0,
    tokens_saida   INTEGER DEFAULT 0,
    custo_usd      REAL,
    usuario        TEXT,
    tarefa_uid     TEXT
);

-- Um bloco = trecho de uma conversa enviado numa chamada. entrada_hash identifica o pedido
-- exato (modelo, parâmetros, mensagens): o mesmo pedido já respondido é reaproveitado.
CREATE TABLE IF NOT EXISTS analise_blocos (
    id             INTEGER PRIMARY KEY,
    analise_id     INTEGER NOT NULL REFERENCES analises(id) ON DELETE CASCADE,
    conversa_id    INTEGER REFERENCES conversas(id),
    seq            INTEGER NOT NULL,       -- ordem do bloco dentro da conversa
    audio_ids      TEXT NOT NULL,          -- JSON
    entrada_hash   TEXT NOT NULL,
    pedido         TEXT,                   -- JSON: mensagens enviadas
    resposta       TEXT,                   -- JSON devolvido pelo modelo (após re-pedidos)
    memoria        TEXT,                   -- JSON: memória da conversa após o bloco
    estado         TEXT NOT NULL,          -- ok | parcial | falha | cache
    reuso_de       INTEGER REFERENCES analise_blocos(id),
    chamadas       INTEGER DEFAULT 0,
    tokens_entrada INTEGER DEFAULT 0,
    tokens_saida   INTEGER DEFAULT 0,
    duracao_s      REAL,
    erro           TEXT,
    criado_em      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_blocos_hash ON analise_blocos(entrada_hash);
CREATE INDEX IF NOT EXISTS ix_blocos_analise ON analise_blocos(analise_id, conversa_id, seq);
CREATE INDEX IF NOT EXISTS ix_blocos_conversa ON analise_blocos(conversa_id);
CREATE INDEX IF NOT EXISTS ix_blocos_reuso ON analise_blocos(reuso_de) WHERE reuso_de IS NOT NULL;

-- Resultado atual da análise por item. Itens com o mesmo conteúdo (sha256) herdam o
-- resultado da ocorrência analisada (herdado_de). A revisão humana fica em "revisoes".
CREATE TABLE IF NOT EXISTS llm_itens (
    audio_id      INTEGER PRIMARY KEY REFERENCES audios(id) ON DELETE CASCADE,
    bloco_id      INTEGER REFERENCES analise_blocos(id) ON DELETE SET NULL,
    analise_id    INTEGER REFERENCES analises(id) ON DELETE SET NULL,
    relevancia    INTEGER NOT NULL,         -- 0..3
    categorias    TEXT,                     -- JSON (lista de chaves)
    resumo        TEXT,
    trechos       TEXT,                     -- JSON: [{"texto": …, "confere": 0/1}]
    trechos_ok    INTEGER,                  -- 1 todos conferem com a transcrição, 0 algum não, NULL sem trechos
    herdado_de    INTEGER REFERENCES audios(id) ON DELETE SET NULL,
    texto_hash    TEXT,                     -- v17: impressão do texto classificado; mudou → desatualizado
    triagem       TEXT,                     -- NULL pendente | confirmado | ajustado | descartado
    triagem_por   TEXT,
    triagem_em    TEXT,
    atualizado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_llm_rel ON llm_itens(relevancia);
CREATE INDEX IF NOT EXISTS ix_llm_bloco ON llm_itens(bloco_id) WHERE bloco_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_llm_herdado ON llm_itens(herdado_de) WHERE herdado_de IS NOT NULL;

CREATE TABLE IF NOT EXISTS llm_item_categorias (
    audio_id  INTEGER NOT NULL REFERENCES llm_itens(audio_id) ON DELETE CASCADE,
    categoria TEXT NOT NULL,
    PRIMARY KEY (audio_id, categoria)
);
CREATE INDEX IF NOT EXISTS ix_llm_cat ON llm_item_categorias(categoria);

-- v37: ajustes do analista sobre o resultado da análise por IA (categoria, menção, resumo). O resultado ajustado é
-- gravado em llm_itens/llm_item_categorias/mencoes (todo filtro, contagem, rede e entrega o lê sem mudar); esta tabela
-- é a fonte da verdade: a reanálise apaga e regrava o resultado da IA e kinsight.llm_ajustes o reaplica por cima.
-- "original" guarda o que a IA tinha dito, para desfazer.
CREATE TABLE IF NOT EXISTS llm_ajustes (
    id         INTEGER PRIMARY KEY,
    audio_id   INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    campo      TEXT NOT NULL,              -- categoria | mencao | resumo
    acao       TEXT NOT NULL,              -- remover | adicionar | substituir (resumo; valor vazio = ocultar)
    tipo       TEXT NOT NULL DEFAULT '',   -- tipo da menção ('' nas demais)
    valor      TEXT NOT NULL DEFAULT '',
    valor_norm TEXT NOT NULL DEFAULT '',
    original   TEXT,                       -- JSON do que a IA tinha (para desfazer)
    origem     TEXT NOT NULL DEFAULT 'analista',  -- analista | descarte (descartar o item esconde categorias e menções)
    por        TEXT,
    em         TEXT NOT NULL,
    UNIQUE (audio_id, campo, tipo, valor_norm)
);
CREATE INDEX IF NOT EXISTS ix_llm_ajustes_audio ON llm_ajustes(audio_id);

-- Entidades citadas nos itens relevantes (pessoas, apelidos, telefones, valores, locais…).
CREATE TABLE IF NOT EXISTS mencoes (
    id         INTEGER PRIMARY KEY,
    audio_id   INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    bloco_id   INTEGER REFERENCES analise_blocos(id) ON DELETE SET NULL,
    tipo       TEXT NOT NULL,
    valor      TEXT NOT NULL,
    valor_norm TEXT NOT NULL,
    confere    INTEGER                     -- 1 o valor aparece literalmente na transcrição
);
CREATE INDEX IF NOT EXISTS ix_mencoes_audio ON mencoes(audio_id);
CREATE INDEX IF NOT EXISTS ix_mencoes_valor ON mencoes(tipo, valor_norm);
CREATE INDEX IF NOT EXISTS ix_mencoes_bloco ON mencoes(bloco_id) WHERE bloco_id IS NOT NULL;

-- Memória investigativa atual de cada conversa (resumo, pessoas e fios abertos).
CREATE TABLE IF NOT EXISTS memorias_conversa (
    conversa_id   INTEGER PRIMARY KEY REFERENCES conversas(id) ON DELETE CASCADE,
    bloco_id      INTEGER REFERENCES analise_blocos(id) ON DELETE SET NULL,
    memoria       TEXT NOT NULL,            -- JSON
    atualizado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_memorias_bloco ON memorias_conversa(bloco_id) WHERE bloco_id IS NOT NULL;

-- ─── Etapa 3a: busca semântica ───────────────────────────────────────────────
-- Trechos das transcrições com o vetor (embedding) de cada um. Um áudio curto tem um trecho;
-- os longos são divididos em janelas de palavras com sobreposição.
CREATE TABLE IF NOT EXISTS emb_trechos (
    id         INTEGER PRIMARY KEY,
    audio_id   INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    modelo     TEXT NOT NULL,
    seq        INTEGER NOT NULL,
    inicio     INTEGER NOT NULL,           -- posição (caracteres) do trecho na transcrição
    fim        INTEGER NOT NULL,
    texto_hash TEXT NOT NULL,              -- SHA-256 da transcrição inteira quando foi indexada
    vetor      BLOB NOT NULL,              -- float32, norma 1
    UNIQUE (audio_id, modelo, seq)
);
CREATE INDEX IF NOT EXISTS ix_emb_modelo ON emb_trechos(modelo, audio_id);

-- ─── Etapa 3b: pessoas e entidades ───────────────────────────────────────────
-- Entidades do caso. O que a IA ou as regras propõem nasce "sugerida" e só vale depois que um
-- analista confirma; toda decisão fica na auditoria.
CREATE TABLE IF NOT EXISTS entidades (
    id            INTEGER PRIMARY KEY,
    tipo          TEXT NOT NULL,              -- pessoa | empresa | veiculo | conta_financeira | local
    nome          TEXT NOT NULL,              -- nome canônico
    descricao     TEXT,
    alvo          INTEGER NOT NULL DEFAULT 0, -- 1 = investigado (briefing)
    origem        TEXT NOT NULL,              -- analista | conta | briefing | regra | llm | pix
    estado        TEXT NOT NULL DEFAULT 'ativa',  -- ativa | sugerida | mesclada | descartada
    mesclada_em   INTEGER REFERENCES entidades(id) ON DELETE SET NULL,
    justificativa TEXT,                       -- por que foi sugerida (IA/regra)
    criado_em     TEXT NOT NULL,
    criado_por    TEXT,
    atualizado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_entidades_estado ON entidades(estado, tipo);

-- Identificadores: nome, apelido, telefone, e-mail, documento, placa, conta…
CREATE TABLE IF NOT EXISTS entidade_ids (
    id           INTEGER PRIMARY KEY,
    entidade_id  INTEGER NOT NULL REFERENCES entidades(id) ON DELETE CASCADE,
    tipo         TEXT NOT NULL,
    valor        TEXT NOT NULL,
    valor_norm   TEXT NOT NULL,               -- nomes: normalizar(); telefones: só dígitos, com DDI
    origem       TEXT NOT NULL,
    estado       TEXT NOT NULL DEFAULT 'confirmado',   -- sugerido | confirmado | rejeitado
    decidido_por TEXT,
    decidido_em  TEXT,
    UNIQUE (entidade_id, tipo, valor_norm)
);
CREATE INDEX IF NOT EXISTS ix_entidade_ids_valor ON entidade_ids(tipo, valor_norm);

-- "Este nome/apelido citado pela IA, nesta conversa (0 = em todo o caso), é esta entidade."
-- Liga-se ao texto da menção (e não à linha de ``mencoes``) para sobreviver a reanálises.
CREATE TABLE IF NOT EXISTS resolucoes (
    id            INTEGER PRIMARY KEY,
    entidade_id   INTEGER NOT NULL REFERENCES entidades(id) ON DELETE CASCADE,
    mencao_tipo   TEXT NOT NULL,
    mencao_norm   TEXT NOT NULL,
    conversa_id   INTEGER NOT NULL DEFAULT 0,
    origem        TEXT NOT NULL,              -- analista | regra | llm
    confianca     TEXT,                       -- alta | media | baixa
    justificativa TEXT,
    evidencias    TEXT,                       -- JSON: ids dos áudios que sustentam
    estado        TEXT NOT NULL DEFAULT 'sugerido',
    decidido_por  TEXT,
    decidido_em   TEXT,
    criado_em     TEXT NOT NULL,
    UNIQUE (entidade_id, mencao_tipo, mencao_norm, conversa_id)
);
CREATE INDEX IF NOT EXISTS ix_resolucoes_mencao ON resolucoes(mencao_tipo, mencao_norm, conversa_id);
CREATE INDEX IF NOT EXISTS ix_resolucoes_estado ON resolucoes(estado);

-- Pedidos à IA sobre identificação (auditoria e reaproveitamento: pedido igual não é refeito).
CREATE TABLE IF NOT EXISTS resolucoes_ia (
    id           INTEGER PRIMARY KEY,
    chave        TEXT NOT NULL,               -- ex.: "pessoa|juninho|12" ou "briefing"
    entrada_hash TEXT NOT NULL,               -- SHA-256 do pedido exato (modelo + mensagens)
    modelo       TEXT NOT NULL,
    pedido       TEXT NOT NULL,               -- JSON das mensagens
    resposta     TEXT,                        -- JSON devolvido
    tokens_entrada INTEGER,
    tokens_saida INTEGER,
    duracao_s    REAL,
    criado_em    TEXT NOT NULL,
    UNIQUE (entrada_hash)
);

-- ─── Etapa 3c: síntese (fatos, dossiês, temas, fios abertos) ─────────────────
-- Tudo aqui é produzido pela IA sobre o resultado da triagem e fica como sugestão até revisão.
-- Cada afirmação aponta para os áudios que a sustentam; referências que não existem no material
-- enviado ao modelo são descartadas na gravação.

-- Pedidos à IA da síntese (auditoria e reaproveitamento: pedido igual não é refeito).
CREATE TABLE IF NOT EXISTS sintese_ia (
    id             INTEGER PRIMARY KEY,
    chave          TEXT NOT NULL,             -- ex.: "fatos|12|0", "dossie|12", "tema|<hash>"
    entrada_hash   TEXT NOT NULL,
    modelo         TEXT NOT NULL,
    pedido         TEXT NOT NULL,
    resposta       TEXT,
    tokens_entrada INTEGER,
    tokens_saida   INTEGER,
    duracao_s      REAL,
    criado_em      TEXT NOT NULL,
    UNIQUE (entrada_hash)
);

-- Fatos estruturados extraídos dos áudios relevantes (um áudio-fonte com citação conferida).
CREATE TABLE IF NOT EXISTS fatos (
    id             INTEGER PRIMARY KEY,
    chave          TEXT NOT NULL UNIQUE,      -- estável entre reextrações: preserva a decisão do analista
    tipo           TEXT NOT NULL,             -- transacao | bem | evento | vinculo
    descricao      TEXT NOT NULL,
    quando         TEXT,                      -- referência de tempo como dita ("sexta", "mês que vem")
    valor          TEXT,                      -- como dito ("15 mil", "R$ 2.500")
    valor_num      REAL,                      -- em reais, quando dá para interpretar
    partes         TEXT,                      -- JSON: nomes como citados
    conversa_id    INTEGER REFERENCES conversas(id) ON DELETE CASCADE,
    audio_id       INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    trecho         TEXT,
    trecho_confere INTEGER,
    trecho_llm     TEXT,                      -- redação do modelo quando a citação foi ajustada
    sintese_ia_id  INTEGER REFERENCES sintese_ia(id) ON DELETE SET NULL,
    estado         TEXT NOT NULL DEFAULT 'sugerido',   -- sugerido | confirmado | descartado
    nota           TEXT,
    decidido_por   TEXT,
    decidido_em    TEXT,
    criado_em      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_fatos_conversa ON fatos(conversa_id, estado);
CREATE INDEX IF NOT EXISTS ix_fatos_audio ON fatos(audio_id);

-- Dossiê de cada conversa: síntese, pessoas, cronologia e pontos de atenção, cada item com os áudios.
CREATE TABLE IF NOT EXISTS dossies (
    conversa_id    INTEGER PRIMARY KEY REFERENCES conversas(id) ON DELETE CASCADE,
    conteudo       TEXT NOT NULL,             -- JSON
    entrada_hash   TEXT NOT NULL,             -- material usado: muda → o dossiê está desatualizado
    modelo         TEXT,
    itens          INTEGER,                   -- áudios relevantes considerados
    refs_invalidas INTEGER DEFAULT 0,         -- referências do modelo descartadas
    gerado_em      TEXT NOT NULL,
    revisado_por   TEXT,
    revisado_em    TEXT,
    nota           TEXT
);

-- Temas: agrupamentos dos áudios relevantes pelo significado (embeddings), nomeados pela IA.
CREATE TABLE IF NOT EXISTS temas (
    id           INTEGER PRIMARY KEY,
    nome         TEXT NOT NULL,
    descricao    TEXT,
    nome_origem  TEXT NOT NULL DEFAULT 'llm', -- llm | analista | sistema
    n_audios     INTEGER NOT NULL DEFAULT 0,
    coesao       REAL,                        -- similaridade média ao centro do grupo
    criado_em    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tema_audios (
    tema_id      INTEGER NOT NULL REFERENCES temas(id) ON DELETE CASCADE,
    audio_id     INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    similaridade REAL,
    PRIMARY KEY (tema_id, audio_id)
);
CREATE INDEX IF NOT EXISTS ix_tema_audios_audio ON tema_audios(audio_id);

-- Fios abertos: assuntos pendentes que a memória da análise acompanhou em cada conversa.
CREATE TABLE IF NOT EXISTS fios (
    id           INTEGER PRIMARY KEY,
    conversa_id  INTEGER NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
    texto        TEXT NOT NULL,               -- última redação na memória
    texto_norm   TEXT NOT NULL,               -- redação da primeira aparição (chave)
    situacao     TEXT NOT NULL,               -- aberto (na memória final) | encerrado (a IA o retirou)
    audio_inicio INTEGER REFERENCES audios(id) ON DELETE SET NULL,  -- primeiro áudio do bloco em que surgiu
    audio_fim    INTEGER REFERENCES audios(id) ON DELETE SET NULL,  -- último áudio do último bloco em que constava
    audios       TEXT,                        -- JSON: áudios do bloco em que surgiu
    estado       TEXT NOT NULL DEFAULT 'pendente',  -- pendente | acompanhar | resolvido | descartado
    nota         TEXT,
    decidido_por TEXT,
    decidido_em  TEXT,
    atualizado_em TEXT NOT NULL,
    UNIQUE (conversa_id, texto_norm)
);
CREATE INDEX IF NOT EXISTS ix_fios_inicio ON fios(audio_inicio) WHERE audio_inicio IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_fios_fim ON fios(audio_fim) WHERE audio_fim IS NOT NULL;

-- ─── Etapa 4b: novas transcrições (Whisper) ──────────────────────────────────
-- Versões da transcrição de cada áudio. A do IPED é guardada aqui ("iped") quando outra versão é
-- adotada; audios.transcricao é sempre o texto em uso e audios.transcricao_versao diz qual é
-- (NULL = a do IPED).
CREATE TABLE IF NOT EXISTS transcricoes (
    id            INTEGER PRIMARY KEY,
    audio_id      INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    versao        TEXT NOT NULL,              -- iped | whisper:large-v3 | …
    texto         TEXT,
    segmentos     TEXT,                       -- JSON: [{inicio, fim, texto, sem_fala, logprob}]
    idioma        TEXT,
    prob_idioma   REAL,
    confianca     REAL,                       -- média de exp(logprob) ponderada pela duração
    suspeita      TEXT,                       -- motivo de suspeita de texto inventado (alucinação) ou NULL
    parametros    TEXT,                       -- JSON (modelo, parâmetros; para "iped": situação original)
    duracao_proc  REAL,
    herdado_de    INTEGER REFERENCES audios(id) ON DELETE SET NULL,  -- mesmo conteúdo (sha256) já transcrito
    criado_em     TEXT NOT NULL,
    UNIQUE (audio_id, versao)
);
CREATE INDEX IF NOT EXISTS ix_transcricoes_versao ON transcricoes(versao);
CREATE INDEX IF NOT EXISTS ix_transcricoes_herdado ON transcricoes(herdado_de) WHERE herdado_de IS NOT NULL;

-- Avaliação às cegas: o analista ouve o áudio e escolhe a melhor de duas transcrições sem saber
-- qual é qual ("lado" guarda qual versão foi mostrada como 1).
CREATE TABLE IF NOT EXISTS avaliacoes_transcricao (
    id          INTEGER PRIMARY KEY,
    nome        TEXT NOT NULL,
    audio_id    INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    estrato     TEXT NOT NULL,                -- relevante | aleatorio
    versao_1    TEXT NOT NULL,
    versao_2    TEXT NOT NULL,
    ordem       INTEGER NOT NULL,
    escolha     TEXT,                         -- 1 | 2 | empate | ambas_ruins
    usuario     TEXT,
    decidido_em TEXT,
    criado_em   TEXT NOT NULL,
    UNIQUE (nome, audio_id)
);
CREATE INDEX IF NOT EXISTS ix_avaliacoes_audio ON avaliacoes_transcricao(audio_id);

-- ─── Etapa 4a: vozes ─────────────────────────────────────────────────────────
-- Agrupamento dos áudios pela voz (impressão de voz ECAPA-TDNN). É PISTA para orientar a análise,
-- não perícia de comparação de locutor. Associações voz → pessoa nascem sugeridas.
CREATE TABLE IF NOT EXISTS voz_vetores (
    audio_id   INTEGER PRIMARY KEY REFERENCES audios(id) ON DELETE CASCADE,
    modelo     TEXT NOT NULL,
    vetor      BLOB,                          -- float32, norma 1; NULL sem fala suficiente ou ilegível
    fala_s     REAL,                          -- segundos de fala detectada
    situacao   TEXT NOT NULL,                 -- ok | pouca_fala | ilegivel
    criado_em  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vozes (
    id           INTEGER PRIMARY KEY,
    rotulo       TEXT NOT NULL,               -- "Voz 12"
    centro       BLOB,                        -- float32, norma 1 (mantém a identidade entre reagrupamentos)
    n_audios     INTEGER NOT NULL DEFAULT 0,
    n_conversas  INTEGER NOT NULL DEFAULT 0,
    coesao       REAL,
    entidade_id  INTEGER REFERENCES entidades(id) ON DELETE SET NULL,
    estado       TEXT NOT NULL DEFAULT 'sem_identidade',  -- sem_identidade | confirmada | fundida
    fundida_em   INTEGER,                     -- estado "fundida": voz em que o analista a juntou
    decidido_por TEXT,
    decidido_em  TEXT,
    criado_em    TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voz_audios (
    audio_id     INTEGER PRIMARY KEY REFERENCES audios(id) ON DELETE CASCADE,
    voz_id       INTEGER NOT NULL REFERENCES vozes(id) ON DELETE CASCADE,
    similaridade REAL,
    fixo         INTEGER NOT NULL DEFAULT 0,  -- 1 = posto nesta voz pelo analista
    -- v15: a voz confere com o remetente declarado? 1 é a voz do remetente, 0 outra voz, NULL sem autoria
    -- declarada (encaminhado, cópia, fonte sem remetente) ou remetente sem voz definida
    confere_remetente INTEGER
);
CREATE INDEX IF NOT EXISTS ix_voz_audios_voz ON voz_audios(voz_id);

-- O analista tirou o áudio desta voz: um novo agrupamento não o põe de volta nela.
CREATE TABLE IF NOT EXISTS voz_exclusoes (
    audio_id  INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    voz_id    INTEGER NOT NULL REFERENCES vozes(id) ON DELETE CASCADE,
    usuario   TEXT,
    criado_em TEXT NOT NULL,
    PRIMARY KEY (audio_id, voz_id)
);

-- O analista separou duas vozes: a fusão automática não volta a juntá-las (a < b).
CREATE TABLE IF NOT EXISTS voz_separacoes (
    a         INTEGER NOT NULL,
    b         INTEGER NOT NULL,
    usuario   TEXT,
    criado_em TEXT NOT NULL,
    PRIMARY KEY (a, b)
);

-- Sugestões de identidade: titular (voz presente na maioria das conversas de uma conta), contato
-- (voz que não é a do titular numa conversa individual com um número) e, quando a fonte tem remetente,
-- remetente (voz da maioria dos áudios originais enviados por um número; substitui titular/contato).
CREATE TABLE IF NOT EXISTS voz_sugestoes (
    id           INTEGER PRIMARY KEY,
    voz_id       INTEGER NOT NULL REFERENCES vozes(id) ON DELETE CASCADE,
    tipo         TEXT NOT NULL,               -- titular | contato | remetente
    telefone     TEXT,
    entidade_id  INTEGER REFERENCES entidades(id) ON DELETE SET NULL,
    conta_id     INTEGER REFERENCES contas(id),
    conversa_id  INTEGER REFERENCES conversas(id),
    apoio        INTEGER,                     -- conversas (titular) ou áudios (contato, remetente) que sustentam
    total        INTEGER,
    justificativa TEXT NOT NULL,
    estado       TEXT NOT NULL DEFAULT 'sugerida',   -- sugerida | aceita | rejeitada
    criado_em    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_voz_sugestoes_voz ON voz_sugestoes(voz_id);
CREATE INDEX IF NOT EXISTS ix_voz_sugestoes_conta ON voz_sugestoes(conta_id) WHERE conta_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_voz_sugestoes_conversa ON voz_sugestoes(conversa_id) WHERE conversa_id IS NOT NULL;

-- ─── PIX: consultas de chaves (CSV do sistema de busca), importáveis quantas vezes for preciso ─────────
-- Cada importação guarda a foto de cada chave naquele momento; nada é sobrescrito. A tela usa a foto
-- mais recente de cada chave.
CREATE TABLE IF NOT EXISTS pix_importacoes (
    id            INTEGER PRIMARY KEY,
    arquivo       TEXT NOT NULL,
    sha256        TEXT NOT NULL,
    tamanho       INTEGER,
    registros     INTEGER NOT NULL,
    novas         INTEGER NOT NULL DEFAULT 0,
    atualizadas   INTEGER NOT NULL DEFAULT 0,
    sem_mudanca   INTEGER NOT NULL DEFAULT 0,
    fora_do_caso  INTEGER NOT NULL DEFAULT 0,
    sugestoes     INTEGER NOT NULL DEFAULT 0,
    importado_em  TEXT NOT NULL,
    importado_por TEXT
);

CREATE TABLE IF NOT EXISTS pix_chaves (
    id                 INTEGER PRIMARY KEY,
    importacao_id      INTEGER NOT NULL REFERENCES pix_importacoes(id) ON DELETE CASCADE,
    chave              TEXT NOT NULL,
    tipo_chave         TEXT,
    numero             TEXT,               -- chave de telefone: número do caso correspondente (só dígitos)
    cpf_cnpj           TEXT,
    nome               TEXT,
    nome_fantasia      TEXT,
    status             TEXT,
    instituicao        TEXT,               -- CNPJ da instituição financeira, como veio
    agencia            TEXT,
    conta              TEXT,
    tipo_conta         TEXT,
    abertura_conta     TEXT,               -- datas em "AAAA-MM-DD hh:mm:ss" (horário da consulta)
    criacao_chave      TEXT,
    dono_desde         TEXT,
    ultima_modificacao TEXT,
    reivindicacao      TEXT,
    eventos            TEXT NOT NULL,      -- JSON, em ordem cronológica
    bruto              TEXT NOT NULL,      -- JSON: a linha do CSV como veio
    UNIQUE (importacao_id, chave)
);
CREATE INDEX IF NOT EXISTS ix_pix_chaves_chave ON pix_chaves(chave, importacao_id);
CREATE INDEX IF NOT EXISTS ix_pix_chaves_numero ON pix_chaves(numero);

-- Titulares já propostos como identidade (não repropor depois de uma rejeição).
CREATE TABLE IF NOT EXISTS pix_sugestoes (
    chave       TEXT NOT NULL,
    cpf_cnpj    TEXT NOT NULL,
    entidade_id INTEGER REFERENCES entidades(id) ON DELETE SET NULL,
    criado_em   TEXT NOT NULL,
    PRIMARY KEY (chave, cpf_cnpj)
);

-- Titular do número escolhido pelo analista entre os titulares da chave PIX (vale sobre o titular atual).
-- ``alteracoes`` guarda o que a escolha mudou em Pessoas, para desfazer exatamente.
CREATE TABLE IF NOT EXISTS pix_titular_escolhido (
    numero       TEXT PRIMARY KEY,
    cpf_cnpj     TEXT NOT NULL,
    nome         TEXT,
    observacao   TEXT,
    entidade_id  INTEGER REFERENCES entidades(id) ON DELETE SET NULL,
    alteracoes   TEXT NOT NULL DEFAULT '{}',
    escolhido_por TEXT,
    escolhido_em TEXT NOT NULL
);

-- ─── v12: relatórios UFDR (mensagens, anexos, contatos, aparelhos) ──────────────────────────────
-- Um aparelho por fonte UFDR. Vários aparelhos no mesmo caso cruzam-se pelas contas (número),
-- pelos identificadores normalizados (contato_ids, conversa_membros.telefone), pelo msg_uid das
-- mensagens (o key_id do WhatsApp é o mesmo no aparelho de quem envia e no de quem recebe) e pelo
-- SHA-256 dos arquivos.
CREATE TABLE IF NOT EXISTS aparelhos (
    id                INTEGER PRIMARY KEY,
    fonte_id          INTEGER NOT NULL UNIQUE REFERENCES fontes(id) ON DELETE CASCADE,
    nome              TEXT,
    fabricante        TEXT,
    modelo            TEXT,
    imei              TEXT,
    extracao_tipo     TEXT,
    extracao_inicio   TEXT,
    extracao_fim      TEXT,
    ferramenta        TEXT,
    ferramenta_versao TEXT,
    relatorio_versao  TEXT,
    examinador        TEXT,
    caso_info         TEXT,              -- JSON: dados do caso registrados no relatório
    detalhes          TEXT               -- JSON: metadados do aparelho, contas de usuário, contagens
);

-- v33: cada arquivo (zip) que compõe uma fonte lida in-place, com o SHA-256 conferido na importação.
-- Hoje: o retorno telemático da Apple (um zip por categoria/parte de cada alvo).
CREATE TABLE IF NOT EXISTS fonte_arquivos (
    id        INTEGER PRIMARY KEY,
    fonte_id  INTEGER NOT NULL REFERENCES fontes(id) ON DELETE CASCADE,
    zip_nome  TEXT NOT NULL,
    zip_caminho TEXT NOT NULL,           -- absoluto, no servidor (somente leitura)
    sha256    TEXT,
    tamanho   INTEGER,
    categoria TEXT,                      -- ACCOUNT | CONTACTS | MAIL | CLOUDPHOTOLIBRARY | BACKUP…
    alvo      TEXT,                      -- prefixo numérico da conta (ex.: 1234567)
    parte     INTEGER,
    -- v39 (Google): zip dentro de zip. A linha do zip interno aponta o externo; zip_caminho é o do externo e
    -- zip_nome o do membro. sha512 é o calculado; sha512_google, o do PDF "Valores de Hash" (diferentes = divergente).
    contentor_pai_id INTEGER REFERENCES fonte_arquivos(id) ON DELETE CASCADE,
    sha512           TEXT,
    sha512_google    TEXT,
    UNIQUE (fonte_id, zip_nome)
);
CREATE INDEX IF NOT EXISTS ix_fonte_arquivos_fonte ON fonte_arquivos(fonte_id);
CREATE INDEX IF NOT EXISTS ix_fonte_arquivos_pai ON fonte_arquivos(contentor_pai_id);

-- Arquivos de cada mensagem (o principal também fica nas colunas de arquivo do item).
CREATE TABLE IF NOT EXISTS anexos (
    id             INTEGER PRIMARY KEY,
    audio_id       INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    seq            INTEGER NOT NULL,
    tipo           TEXT NOT NULL,        -- audio | imagem | video | documento | figurinha | outro
    nome           TEXT,
    mime           TEXT,
    tamanho        INTEGER,
    sha256         TEXT,
    md5            TEXT,
    caminho_origem TEXT,                 -- caminho no aparelho
    membro         TEXT,                 -- caminho dentro do contêiner de origem (UFDR)
    arquivo_local  TEXT,                 -- cópia extraída na pasta do caso (NULL: não extraído, ou lido de dentro do zip)
    hash_ok        INTEGER,              -- 1 a cópia confere com o hash do relatório, 0 diverge, NULL sem hash
    -- v33: o dado fica dentro de um zip "stored" (retorno da Apple) e é lido por deslocamento, sem extrair.
    contentor_id      INTEGER REFERENCES fonte_arquivos(id) ON DELETE SET NULL,
    contentor_offset  INTEGER,           -- início do dado dentro do zip (já depois do cabeçalho local)
    contentor_tamanho INTEGER,           -- bytes do dado
    -- v35: anexo de e-mail (Apple): offset/tamanho acima são os do .eml; esta é a parte MIME (índice) a decodificar
    contentor_parte   TEXT,
    -- v42: membro do zip interno do Google (contentor_id = o zip interno; offset 0, tamanho descomprimido)
    contentor_membro  TEXT,
    vinculo        TEXT,                 -- como o arquivo foi ligado à mensagem: file_id | msgstore | nome
                                         -- (NULL: o arquivo não está no relatório)
    url            TEXT,
    origem_id      TEXT,
    -- v38: formato pelo conteúdo (formatos.py). NULL = ainda não lido; '' = desconhecido
    fmt            TEXT,
    UNIQUE (audio_id, seq)
);
CREATE INDEX IF NOT EXISTS ix_anexos_sha ON anexos(sha256);
CREATE INDEX IF NOT EXISTS ix_anexos_md5 ON anexos(md5) WHERE md5 IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_anexos_contentor ON anexos(contentor_id);
-- v50: "o item tem arquivo?" (mídia ausente) sem ler a linha do anexo
CREATE INDEX IF NOT EXISTS ix_anexos_presenca ON anexos(audio_id, tipo, arquivo_local, contentor_id);
-- v38: conteúdo que pode ter mudado é lido de novo (fmt volta a NULL). Só trocar o caminho (caso movido ou
-- reapontado) não conta: o arquivo é o mesmo.
CREATE TRIGGER IF NOT EXISTS anexos_fmt_au
AFTER UPDATE OF arquivo_local, contentor_offset, contentor_tamanho, sha256 ON anexos
WHEN (old.arquivo_local IS NULL) != (new.arquivo_local IS NULL) OR old.sha256 IS NOT new.sha256
    OR old.contentor_offset IS NOT new.contentor_offset OR old.contentor_tamanho IS NOT new.contentor_tamanho
BEGIN
    UPDATE anexos SET fmt = NULL WHERE id = new.id;
END;

-- Texto extraído dos anexos (v14): OCR de imagem, texto de PDF, fala de vídeo, descrição por IA.
-- Cada motor grava a sua versão; a do analista ("analista") prevalece e nunca é sobrescrita.
CREATE TABLE IF NOT EXISTS extracoes (
    id             INTEGER PRIMARY KEY,
    anexo_id       INTEGER NOT NULL REFERENCES anexos(id) ON DELETE CASCADE,
    tipo           TEXT NOT NULL,        -- ocr | pdf | fala | descricao
    versao         TEXT NOT NULL,        -- motor e versão (tesseract:5.3.4, pdftotext:24.02.0, whisper:large-v3,
                                         -- ollama:gemma4:12b) ou "analista"
    status         TEXT NOT NULL,        -- ok|vazia|miniatura|sem_arquivo|nao_suportado|ilegivel|protegido|erro
    texto          TEXT,
    confianca      REAL,                 -- 0..1 (OCR: média por palavra; fala: como na transcrição)
    dados          TEXT,                 -- JSON: dimensões, páginas, segmentos, itens de interesse, erro
    parametros     TEXT,                 -- JSON: idiomas, modelo, roteiro…
    arquivo_sha256 TEXT,                 -- SHA-256 do arquivo lido
    duracao_proc   REAL,
    herdado_de     INTEGER REFERENCES anexos(id) ON DELETE SET NULL,  -- mesmo conteúdo já processado
    em_uso         INTEGER NOT NULL DEFAULT 1,
    criado_em      TEXT NOT NULL,
    criado_por     TEXT,
    UNIQUE (anexo_id, tipo, versao)
);
CREATE INDEX IF NOT EXISTS ix_extracoes_anexo ON extracoes(anexo_id, tipo, em_uso);
CREATE INDEX IF NOT EXISTS ix_extracoes_herdado ON extracoes(herdado_de) WHERE herdado_de IS NOT NULL;

-- v24: o que a IA de visão diz ver em cada mídia (só a descrição em uso, sem os itens que ela mesma nega, como
-- "arma: não visível"). Derivada de extracoes.dados; refeita por midia.atualizar_busca. Serve ao filtro "Na imagem".
CREATE TABLE IF NOT EXISTS midia_itens (
    audio_id   INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    anexo_id   INTEGER NOT NULL REFERENCES anexos(id) ON DELETE CASCADE,
    categoria  TEXT NOT NULL,               -- arma | droga | dinheiro | … (midia.CATEGORIAS)
    detalhe    TEXT,
    instantes  TEXT                         -- JSON: segundos em que aparece (vídeo)
);
CREATE INDEX IF NOT EXISTS ix_midia_itens_cat ON midia_itens(categoria, audio_id);
CREATE INDEX IF NOT EXISTS ix_midia_itens_audio ON midia_itens(audio_id);
CREATE INDEX IF NOT EXISTS ix_midia_itens_anexo ON midia_itens(anexo_id);

-- Participantes das conversas (grupos) informados pela fonte.
CREATE TABLE IF NOT EXISTS conversa_membros (
    conversa_id   INTEGER NOT NULL REFERENCES conversas(id) ON DELETE CASCADE,
    identificador TEXT NOT NULL,
    telefone      TEXT,                  -- só dígitos, com DDI, quando o identificador é telefone
    nome          TEXT,
    admin         INTEGER,
    titular       INTEGER,
    fonte_id      INTEGER REFERENCES fontes(id) ON DELETE CASCADE,
    -- v28: o banco do WhatsApp no UFDR (ingest.membros_whatsapp) completa o relatório
    origem        TEXT,                  -- NULL: relatório da extração; banco: só no banco do WhatsApp
    entrou_em     TEXT,                  -- ISO UTC (Android novo)
    saiu_em       TEXT,                  -- ISO UTC (Android)
    como_saiu     TEXT,                  -- preenchido: ex-membro; saiu | removido | ex (iPhone: o banco não diz como)
    dono          INTEGER,               -- criador do grupo (superadministrador)
    PRIMARY KEY (conversa_id, identificador)
);
CREATE INDEX IF NOT EXISTS ix_membros_tel ON conversa_membros(telefone);

-- Agenda do aparelho e contatos dos aplicativos.
CREATE TABLE IF NOT EXISTS contatos (
    id            INTEGER PRIMARY KEY,
    fonte_id      INTEGER NOT NULL REFERENCES fontes(id) ON DELETE CASCADE,
    origem_id     TEXT,
    app           TEXT,                  -- telefone (agenda) | whatsapp | messenger…
    decodificador TEXT,
    nome          TEXT,
    grupo         TEXT,
    estado_origem TEXT,
    detalhes      TEXT,                  -- JSON
    UNIQUE (fonte_id, origem_id)
);
CREATE TABLE IF NOT EXISTS contato_ids (
    contato_id INTEGER NOT NULL REFERENCES contatos(id) ON DELETE CASCADE,
    tipo       TEXT NOT NULL,            -- telefone | usuario | email | site
    valor      TEXT NOT NULL,
    valor_norm TEXT NOT NULL,            -- telefone: só dígitos, com DDI (como em entidade_ids)
    categoria  TEXT,
    PRIMARY KEY (contato_id, tipo, valor_norm)
);
CREATE INDEX IF NOT EXISTS ix_contato_ids_valor ON contato_ids(tipo, valor_norm);

-- ─── v13: nomes informados pelas fontes ────────────────────────────────────────────────────────
-- Nome de cada número/identificador segundo as fontes (agenda do aparelho, contatos e perfis dos
-- aplicativos). Recalculado a cada importação (kinsight.nomes); o rótulo do analista prevalece.
CREATE TABLE IF NOT EXISTS nomes_fonte (
    chave        TEXT PRIMARY KEY,       -- telefone (dígitos com DDI), id de usuário ou remetente bruto
    nome_fonte   TEXT NOT NULL,
    origem_nome  TEXT NOT NULL,          -- agenda | contato_app | perfil
    alternativas TEXT                    -- JSON: [{nome, origem, vezes}]
);

-- ─── v16: fotos de perfil ──────────────────────────────────────────────────────────────────────
-- Miniaturas que o WhatsApp guarda no aparelho (/apps/com.whatsapp/f/Avatars/<jid>.j e f/me.jpg do
-- titular), copiadas do UFDR e conferidas pelo SHA-256 do relatório. É a foto em cache no momento da
-- extração (data de modificação do arquivo), não necessariamente a atual.
CREATE TABLE IF NOT EXISTS fotos_perfil (
    id             INTEGER PRIMARY KEY,
    fonte_id       INTEGER NOT NULL REFERENCES fontes(id) ON DELETE CASCADE,
    app            TEXT NOT NULL,
    chave          TEXT NOT NULL,         -- identificador no app: 55…@s.whatsapp.net, …@g.us
    titular        INTEGER NOT NULL DEFAULT 0,
    caminho_origem TEXT,                  -- caminho no aparelho
    membro         TEXT,                  -- membro no ZIP do UFDR
    origem_id      TEXT,                  -- id do arquivo no relatório
    sha256         TEXT,                  -- SHA-256 segundo o relatório
    tamanho        INTEGER,
    modificado_em  TEXT,                  -- UTC, segundo o relatório
    estado_origem  TEXT,                  -- Intact | Deleted
    arquivo_local  TEXT,
    hash_ok        INTEGER,
    UNIQUE (fonte_id, app, chave)
);
CREATE INDEX IF NOT EXISTS ix_fotos_chave ON fotos_perfil(chave);

-- ─── Calibração da IA (v18): amostra de referência rotulada às cegas, experimentos e glossário ─────────
-- Amostra sorteada por faixa da nota da IA; o analista rotula sem ver a nota. A nota da IA no sorteio
-- (rel_ia) é a linha de base; ``populacao`` (JSON em parametros) guarda o tamanho de cada faixa no caso.
CREATE TABLE IF NOT EXISTS ref_amostras (
    id          INTEGER PRIMARY KEY,
    criada_em   TEXT NOT NULL,
    criada_por  TEXT,
    semente     INTEGER NOT NULL,
    parametros  TEXT NOT NULL,            -- JSON: n, max_por_conversa, fração de teste, população por faixa
    estado      TEXT NOT NULL DEFAULT 'aberta'   -- aberta | arquivada
);

CREATE TABLE IF NOT EXISTS ref_itens (
    amostra_id       INTEGER NOT NULL REFERENCES ref_amostras(id) ON DELETE CASCADE,
    audio_id         INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    ordem            INTEGER NOT NULL,     -- ordem de apresentação (embaralhada)
    parte            TEXT NOT NULL,        -- ajuste (pode orientar mudanças) | teste (só mede)
    rel_ia           INTEGER NOT NULL,     -- nota da IA no sorteio (faixa)
    bloco_id         INTEGER REFERENCES analise_blocos(id) ON DELETE SET NULL,   -- pedido que deu a nota
    relevancia       INTEGER,              -- rótulo do analista (NULL: pendente ou "não sei")
    incerto          INTEGER NOT NULL DEFAULT 0,
    nota             TEXT,
    usuario          TEXT,
    rotulado_em      TEXT,
    revisao_propria  INTEGER NOT NULL DEFAULT 0,   -- 1: a revisão do item foi gravada por este rótulo
    PRIMARY KEY (amostra_id, audio_id)
);
CREATE INDEX IF NOT EXISTS ix_ref_itens_ordem ON ref_itens(amostra_id, ordem);
CREATE INDEX IF NOT EXISTS ix_ref_itens_audio ON ref_itens(audio_id);
CREATE INDEX IF NOT EXISTS ix_ref_itens_bloco ON ref_itens(bloco_id) WHERE bloco_id IS NOT NULL;

-- Experimento: os mesmos pedidos dos itens da amostra, refeitos com outra variante do prompt, sem
-- gravar nada no resultado do caso.
CREATE TABLE IF NOT EXISTS ref_experimentos (
    id          INTEGER PRIMARY KEY,
    amostra_id  INTEGER NOT NULL REFERENCES ref_amostras(id) ON DELETE CASCADE,
    criado_em   TEXT NOT NULL,
    finalizado_em TEXT,
    usuario     TEXT,
    tarefa_uid  TEXT,
    variante    TEXT NOT NULL,            -- atual | glossario
    parte       TEXT NOT NULL,            -- todas | teste
    perfil      TEXT,
    modelo      TEXT,
    glossario_hash TEXT,                  -- termos confirmados no momento do experimento
    estado      TEXT NOT NULL,            -- executando | concluido | falhou | cancelado
    resultado   TEXT                      -- JSON: métricas
);

CREATE TABLE IF NOT EXISTS ref_exp_itens (
    experimento_id INTEGER NOT NULL REFERENCES ref_experimentos(id) ON DELETE CASCADE,
    audio_id       INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    relevancia     INTEGER,               -- NULL: o modelo não respondeu este item
    resumo         TEXT,
    PRIMARY KEY (experimento_id, audio_id)
);
CREATE INDEX IF NOT EXISTS ix_ref_exp_itens_audio ON ref_exp_itens(audio_id);

-- Glossário do caso: apelidos, termos em código, gírias e grafias erradas da transcrição. Só os termos
-- confirmados entram no pedido à IA (apenas nos trechos em que aparecem).
CREATE TABLE IF NOT EXISTS glossario (
    id            INTEGER PRIMARY KEY,
    termo         TEXT NOT NULL,
    termo_norm    TEXT NOT NULL UNIQUE,
    variantes     TEXT,                   -- JSON: outras grafias (inclusive erros de transcrição)
    tipo          TEXT NOT NULL,          -- pessoa | empresa | lugar | codigo | giria | outro
    significado   TEXT,
    entidade_id   INTEGER REFERENCES entidades(id) ON DELETE SET NULL,
    estado        TEXT NOT NULL DEFAULT 'sugerido',   -- sugerido | confirmado | ignorado
    origem        TEXT NOT NULL,          -- mencoes | ia | analista
    ocorrencias   INTEGER,                -- itens em que aparece (no levantamento)
    exemplos      TEXT,                   -- JSON: ids de itens onde aparece
    justificativa TEXT,                   -- por que foi sugerido
    criado_em     TEXT NOT NULL,
    atualizado_em TEXT NOT NULL,
    usuario       TEXT
);
CREATE INDEX IF NOT EXISTS ix_glossario_estado ON glossario(estado);

-- ─── v19: rostos ─────────────────────────────────────────────────────────────────────────────────
-- Rostos nas imagens e vídeos (detector SCRFD e vetor ArcFace, locais). É PISTA para orientar a análise,
-- não perícia de comparação facial. Associações rosto → pessoa nascem sugeridas. Sem idade, gênero ou etnia.
-- Cada conteúdo (SHA-256) é examinado uma vez por motor; os anexos e fotos de perfil com o mesmo conteúdo
-- ligam-se ao mesmo exame (rosto_origens).
CREATE TABLE IF NOT EXISTS rosto_arquivos (
    id           INTEGER PRIMARY KEY,
    sha256       TEXT NOT NULL,               -- conteúdo examinado (minúsculas)
    motor        TEXT NOT NULL,               -- insightface:det_10g@<sha8>+w600k_r50@<sha8>
    tipo         TEXT NOT NULL,               -- imagem | video
    status       TEXT NOT NULL,               -- ok | sem_rosto | ilegivel | erro
    n_rostos     INTEGER NOT NULL DEFAULT 0,
    largura      INTEGER,                     -- dimensões do arquivo
    altura       INTEGER,
    duracao      REAL,                        -- vídeo
    quadros      INTEGER,                     -- vídeo: quadros examinados
    parametros   TEXT,                        -- JSON: limiares, quadros por segundo, lado lido…
    erro         TEXT,
    duracao_proc REAL,
    criado_em    TEXT NOT NULL,
    criado_por   TEXT,
    UNIQUE (sha256, motor)
);

CREATE TABLE IF NOT EXISTS rosto_origens (
    id         INTEGER PRIMARY KEY,
    arquivo_id INTEGER NOT NULL REFERENCES rosto_arquivos(id) ON DELETE CASCADE,
    anexo_id   INTEGER REFERENCES anexos(id) ON DELETE CASCADE,
    foto_id    INTEGER REFERENCES fotos_perfil(id) ON DELETE CASCADE,
    UNIQUE (arquivo_id, anexo_id),
    UNIQUE (arquivo_id, foto_id)
);
CREATE INDEX IF NOT EXISTS ix_rosto_origens_anexo ON rosto_origens(anexo_id);
CREATE INDEX IF NOT EXISTS ix_rosto_origens_foto ON rosto_origens(foto_id);

CREATE TABLE IF NOT EXISTS rostos (
    id             INTEGER PRIMARY KEY,
    arquivo_id     INTEGER NOT NULL REFERENCES rosto_arquivos(id) ON DELETE CASCADE,
    seq            INTEGER NOT NULL,
    tempo          REAL,                      -- vídeo: instante do melhor quadro (s)
    inicio         REAL,                      -- vídeo: o rosto aparece de … até … (quadros seguidos)
    fim            REAL,
    n_quadros      INTEGER,
    caixa          TEXT NOT NULL,             -- JSON [x1, y1, x2, y2] em fração da imagem
    pontos         TEXT,                      -- JSON 5×[x, y] em fração (olhos, nariz, cantos da boca)
    deteccao       REAL,
    lado_px        REAL,                      -- lado da caixa na imagem lida
    nitidez        REAL,
    yaw            REAL,
    pitch          REAL,
    qualidade      TEXT NOT NULL,             -- boa | media | ruim (ruim não entra no agrupamento)
    motivos        TEXT,                      -- JSON: pequeno, borrado, de lado…
    vetor          BLOB NOT NULL,             -- float32, norma 1
    recorte        TEXT,                      -- relativo à pasta do caso (midia/rostos/…)
    recorte_sha256 TEXT,
    quadro         TEXT,                      -- vídeo: o quadro inteiro (relativo à pasta do caso)
    quadro_sha256  TEXT,
    marca          TEXT,                      -- analista: nao_e_rosto | irrelevante | menor
    marcado_por    TEXT,
    marcado_em     TEXT,
    UNIQUE (arquivo_id, seq)
);
CREATE INDEX IF NOT EXISTS ix_rostos_qualidade ON rostos(qualidade);

-- Grupos de rostos parecidos ("Rosto 12"), como as vozes: identidade mantida entre reagrupamentos.
CREATE TABLE IF NOT EXISTS rosto_grupos (
    id            INTEGER PRIMARY KEY,
    rotulo        TEXT NOT NULL,
    centro        BLOB,                       -- float32, norma 1
    n_rostos      INTEGER NOT NULL DEFAULT 0,
    n_arquivos    INTEGER NOT NULL DEFAULT 0,
    n_conversas   INTEGER NOT NULL DEFAULT 0,
    coesao        REAL,
    capa_id       INTEGER REFERENCES rostos(id) ON DELETE SET NULL,
    entidade_id   INTEGER REFERENCES entidades(id) ON DELETE SET NULL,
    estado        TEXT NOT NULL DEFAULT 'sem_identidade',   -- sem_identidade | confirmada | fundida
    fundido_em    INTEGER,
    decidido_por  TEXT,
    decidido_em   TEXT,
    criado_em     TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rosto_grupos_capa ON rosto_grupos(capa_id) WHERE capa_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS rosto_membros (
    rosto_id     INTEGER PRIMARY KEY REFERENCES rostos(id) ON DELETE CASCADE,
    grupo_id     INTEGER NOT NULL REFERENCES rosto_grupos(id) ON DELETE CASCADE,
    similaridade REAL,
    fixo         INTEGER NOT NULL DEFAULT 0  -- 1 = posto neste grupo pelo analista
);
CREATE INDEX IF NOT EXISTS ix_rosto_membros_grupo ON rosto_membros(grupo_id);

-- O analista tirou o rosto deste grupo: um novo agrupamento não o põe de volta nele.
CREATE TABLE IF NOT EXISTS rosto_exclusoes (
    rosto_id  INTEGER NOT NULL REFERENCES rostos(id) ON DELETE CASCADE,
    grupo_id  INTEGER NOT NULL REFERENCES rosto_grupos(id) ON DELETE CASCADE,
    usuario   TEXT,
    criado_em TEXT NOT NULL,
    PRIMARY KEY (rosto_id, grupo_id)
);

-- O analista separou dois grupos: a fusão automática não volta a juntá-los (a < b).
CREATE TABLE IF NOT EXISTS rosto_separacoes (
    a         INTEGER NOT NULL,
    b         INTEGER NOT NULL,
    usuario   TEXT,
    criado_em TEXT NOT NULL,
    PRIMARY KEY (a, b)
);

-- Sugestões de identidade: perfil (o rosto da foto de perfil de um número), documento (rosto numa imagem de
-- documento de identidade), selfie (rosto único e grande, enviado várias vezes pelo mesmo número), voz (vídeo com um
-- só rosto e uma voz confirmada).
CREATE TABLE IF NOT EXISTS rosto_sugestoes (
    id            INTEGER PRIMARY KEY,
    grupo_id      INTEGER NOT NULL REFERENCES rosto_grupos(id) ON DELETE CASCADE,
    tipo          TEXT NOT NULL,              -- perfil | documento | selfie | voz
    telefone      TEXT,
    nome          TEXT,
    entidade_id   INTEGER REFERENCES entidades(id) ON DELETE SET NULL,
    rosto_id      INTEGER REFERENCES rostos(id) ON DELETE SET NULL,   -- o rosto que sustenta a sugestão
    apoio         INTEGER,
    total         INTEGER,
    justificativa TEXT NOT NULL,
    estado        TEXT NOT NULL DEFAULT 'sugerida',   -- sugerida | aceita | rejeitada
    criado_em     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rosto_sugestoes_grupo ON rosto_sugestoes(grupo_id);
CREATE INDEX IF NOT EXISTS ix_rosto_sugestoes_rosto ON rosto_sugestoes(rosto_id) WHERE rosto_id IS NOT NULL;

-- Buscas por rosto (registro para a cadeia de custódia): a foto usada (externa, com SHA-256, ou um rosto/grupo
-- do caso), quem buscou, os parâmetros e o resultado daquele momento.
CREATE TABLE IF NOT EXISTS rosto_buscas (
    id           INTEGER PRIMARY KEY,
    origem       TEXT NOT NULL,               -- foto | rosto | grupo
    rosto_id     INTEGER REFERENCES rostos(id) ON DELETE SET NULL,
    grupo_id     INTEGER REFERENCES rosto_grupos(id) ON DELETE SET NULL,
    arquivo      TEXT,                        -- foto externa guardada no caso (relativo à pasta do caso)
    nome_arquivo TEXT,
    sha256       TEXT,
    motor        TEXT NOT NULL,
    vetor        BLOB,
    parametros   TEXT,                        -- JSON: filtros, limiares
    resultados   TEXT,                        -- JSON: [{rosto_id, similaridade, faixa}]
    n_resultados INTEGER,
    motivo       TEXT,
    usuario      TEXT,
    criado_em    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_rosto_buscas_rosto ON rosto_buscas(rosto_id) WHERE rosto_id IS NOT NULL;

-- Visões salvas da rede de vínculos: o recorte (filtros, camadas, mínimo, foco, cor) e a posição dos nós, para
-- reabrir a mesma figura e montar o anexo do relatório.
CREATE TABLE IF NOT EXISTS rede_visoes (
    id            INTEGER PRIMARY KEY,
    nome          TEXT NOT NULL,
    descricao     TEXT,
    estado        TEXT NOT NULL,          -- JSON: filtros, camadas, minimo, foco, cor, comunidade
    posicoes      TEXT,                   -- JSON: {nó: [x, y]}
    autor         TEXT,
    criada_em     TEXT NOT NULL,
    alterada_em   TEXT NOT NULL
);

-- IA na rede de vínculos (sugestão para o analista): o relacionamento de um par de pessoas e o papel provável de
-- uma pessoa, com as referências aos itens. O material lido entra em entrada_hash: mudou → desatualizado.
CREATE TABLE IF NOT EXISTS rede_relacoes (
    id             INTEGER PRIMARY KEY,
    a              TEXT NOT NULL,             -- nós da rede (a < b)
    b              TEXT NOT NULL,
    conteudo       TEXT NOT NULL,             -- JSON: síntese, natureza, marcos, assuntos, pontos de atenção
    entrada_hash   TEXT NOT NULL,
    modelo         TEXT,
    prompt_versao  TEXT,
    itens          INTEGER,                   -- itens lidos (com a amostra, se houve)
    refs_invalidas INTEGER DEFAULT 0,
    estado         TEXT NOT NULL DEFAULT 'sugestao',  -- sugestao | confirmado | descartado
    revisado_por   TEXT,
    revisado_em    TEXT,
    nota           TEXT,
    gerado_em      TEXT NOT NULL,
    UNIQUE (a, b)
);

CREATE TABLE IF NOT EXISTS rede_papeis (
    id             INTEGER PRIMARY KEY,
    no             TEXT NOT NULL UNIQUE,      -- nó da rede
    conteudo       TEXT NOT NULL,             -- JSON: candidatos, evidências citadas, métricas
    entrada_hash   TEXT NOT NULL,
    modelo         TEXT,
    prompt_versao  TEXT,
    itens          INTEGER,                   -- evidências lidas
    refs_invalidas INTEGER DEFAULT 0,
    estado         TEXT NOT NULL DEFAULT 'sugestao',
    revisado_por   TEXT,
    revisado_em    TEXT,
    nota           TEXT,
    gerado_em      TEXT NOT NULL
);

-- Intermediários da rede: o que o programa aponta por regra (ponte, liga aparelhos, intermediação alta…) é sugestão e
-- não fica guardado; aqui só a decisão do analista. Só o confirmado vai ao relatório e à exportação.
CREATE TABLE IF NOT EXISTS rede_intermediarios (
    id           INTEGER PRIMARY KEY,
    no           TEXT NOT NULL UNIQUE,      -- nó da rede
    rotulo       TEXT,                      -- como a pessoa aparecia ao decidir
    estado       TEXT NOT NULL CHECK (estado IN ('confirmado', 'descartado')),
    sinais       TEXT,                      -- JSON: os sinais vistos ao decidir
    nota         TEXT,
    revisado_por TEXT,
    revisado_em  TEXT NOT NULL
);

-- Pergunte à IA (leitor): pergunta do analista sobre uma conversa ou coleção e a resposta da IA, com os itens que
-- sustentam cada parágrafo. Só o admin apaga (com motivo, na auditoria).
CREATE TABLE IF NOT EXISTS perguntas_ia (
    id             INTEGER PRIMARY KEY,
    alvo           TEXT NOT NULL,             -- id da conversa ou chave da coleção (todos-video…)
    pergunta       TEXT NOT NULL,
    anterior_id    INTEGER REFERENCES perguntas_ia(id) ON DELETE SET NULL,  -- pergunta de seguimento
    modo           TEXT NOT NULL,             -- inteira | trechos | varredura
    estado         TEXT NOT NULL,             -- pensando | pronta | falhou | cancelada
    resposta       TEXT,                      -- JSON: paragrafos [{texto, itens, sem_fonte}], nao_encontrado
    itens_lidos    INTEGER,                   -- itens que foram ao modelo
    itens_total    INTEGER,                   -- itens com conteúdo no alvo
    refs_invalidas INTEGER DEFAULT 0,
    chamadas       INTEGER DEFAULT 0,
    tokens_entrada INTEGER,                   -- v30: soma das chamadas ao modelo (sintese_ia)
    tokens_saida   INTEGER,
    segundos       REAL,                      -- v30: do começo ao fim da resposta
    busca          TEXT,                      -- v30, modo trechos: ambas | palavras | significado_falhou
    feito          INTEGER DEFAULT 0,         -- progresso (lotes da varredura)
    total          INTEGER DEFAULT 0,
    cancelar       INTEGER DEFAULT 0,
    pid            INTEGER,                   -- processo que responde (pergunta órfã: servidor reiniciado)
    erro           TEXT,
    modelo         TEXT,
    perfil         TEXT,
    prompt_versao  TEXT,
    autor          TEXT,
    criada_em      TEXT NOT NULL,
    respondida_em  TEXT
);
CREATE INDEX IF NOT EXISTS idx_perguntas_ia_alvo ON perguntas_ia(alvo, id);

-- v31: consumo de IA. Uma linha por chamada ao modelo (cada tentativa, também as que falham ou voltam cortadas),
-- gravada pelo próprio provedor (llm/uso.py), seja qual for a origem. Só contagens: nada do pedido nem da resposta.
-- historico = 1: reconstituída na migração a partir das tabelas de cada parte (sem perfil fora da triagem, sem
-- falhas e sem os pedidos refeitos que apagaram o anterior).
CREATE TABLE IF NOT EXISTS uso_ia (
    id             INTEGER PRIMARY KEY,
    ts             TEXT NOT NULL,             -- UTC, fim da chamada
    perfil         TEXT,                      -- nome do perfil (config.yaml ou ollama/<modelo>)
    tipo           TEXT,                      -- ollama | openai_compat | azure (NULL: histórico sem o perfil)
    modelo         TEXT,
    remoto         INTEGER,                   -- 1: conteúdo foi a provedor fora da instituição
    finalidade     TEXT NOT NULL,             -- o que foi pedido: triagem, fatos, dossie, descricao_imagem, pergunta…
    origem         TEXT NOT NULL,             -- quem pediu: operação (analise_llm, sintese…), pergunta, medir_perguntas
    tarefa_id      INTEGER,                   -- instancia.tarefas.id
    ref            TEXT,                      -- ex.: "pergunta|12"
    usuario        TEXT,
    estado         TEXT NOT NULL,             -- ok | cortada | filtro | falha
    tokens_entrada INTEGER NOT NULL DEFAULT 0,
    tokens_saida   INTEGER NOT NULL DEFAULT 0,
    segundos       REAL,
    custo_usd      REAL,                      -- pelo preço do perfil na hora (NULL: perfil sem preço, ex.: Ollama)
    historico      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_uso_ia_ts ON uso_ia(ts);
CREATE INDEX IF NOT EXISTS ix_uso_ia_tarefa ON uso_ia(tarefa_id) WHERE tarefa_id IS NOT NULL;

-- v32: identificadores citados no texto (telefone, CPF/CNPJ, chave PIX aleatória, e-mail, placa, código de
-- rastreio, link, IMEI), lidos por regra (kinsight/identificadores) do texto, da transcrição e do texto das mídias.
-- Uma linha por ocorrência, com a posição no campo para o destaque; valor_norm é o que cruza entre conversas e
-- aparelhos (telefone: chave_telefone, 55 + DDD + 8 últimos dígitos).
CREATE TABLE IF NOT EXISTS identificadores (
    id         INTEGER PRIMARY KEY,
    audio_id   INTEGER NOT NULL REFERENCES audios(id) ON DELETE CASCADE,
    tipo       TEXT NOT NULL,
    valor      TEXT NOT NULL,             -- como aparece no texto
    valor_norm TEXT NOT NULL,
    campo      TEXT NOT NULL,             -- texto | transcricao | midia
    inicio     INTEGER NOT NULL,
    fim        INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_identificadores_valor ON identificadores(tipo, valor_norm);
CREATE INDEX IF NOT EXISTS ix_identificadores_audio ON identificadores(audio_id);

-- Itens já lidos, com a versão das regras. O gatilho tira o item daqui quando o texto, a transcrição ou o texto das
-- mídias muda (transcrição nova, OCR refeito, correção do analista): ele volta a ser lido na próxima vez.
CREATE TABLE IF NOT EXISTS identificadores_lidos (
    audio_id INTEGER PRIMARY KEY REFERENCES audios(id) ON DELETE CASCADE,
    versao   TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audios_identificadores_au AFTER UPDATE OF texto, transcricao, midia ON audios
WHEN old.texto IS NOT new.texto OR old.transcricao IS NOT new.transcricao OR old.midia IS NOT new.midia
BEGIN
    DELETE FROM identificadores_lidos WHERE audio_id = new.id;
END;

-- Decisão do analista sobre um identificador (vale para todas as ocorrências): só os confirmados vão ao relatório.
CREATE TABLE IF NOT EXISTS identificadores_decisoes (
    tipo         TEXT NOT NULL,
    valor_norm   TEXT NOT NULL,
    decisao      TEXT NOT NULL,           -- confirmado | descartado
    nota         TEXT,
    decidido_por TEXT,
    decidido_em  TEXT NOT NULL,
    PRIMARY KEY (tipo, valor_norm)
);

-- v27: vídeos para o navegador. Exame de cada conteúdo (mesmo SHA-256, mesma chave das miniaturas) e, para os que o
-- navegador não toca (HEVC do iPhone, MPEG-4 antigo, 10 bits, HDR…), a cópia H.264 em midia/exibicao (o original fica).
CREATE TABLE IF NOT EXISTS videos_exibicao (
    chave     TEXT PRIMARY KEY,
    situacao  TEXT NOT NULL,              -- compativel | nao_video | converter | convertido | falhou
    codec     TEXT,                       -- codec do vídeo original (ffprobe)
    detalhe   TEXT,                       -- o que pede a cópia (codec, 10 bits, HDR…) ou o erro
    em        TEXT NOT NULL
);

-- ─── v40: acessos às contas (retorno do Google: tabela IP ACTIVITY do SubscriberInfo) ──────────
-- Não são itens: os filtros que importam são IP, aparelho e tipo, e centenas de logins virariam ruído na Análise.
-- Nenhum registro traz porta lógica. Linhas idênticas no mesmo arquivo são legítimas (dois logins no mesmo
-- segundo): ``ocorrencia`` as numera, e a parte repetida da exportação (mesmas linhas) não soma.
CREATE TABLE IF NOT EXISTS acessos_conta (
    id            INTEGER PRIMARY KEY,
    fonte_id      INTEGER NOT NULL REFERENCES fontes(id) ON DELETE CASCADE,
    conta_id      INTEGER REFERENCES contas(id) ON DELETE SET NULL,
    arquivo_id    INTEGER REFERENCES fonte_arquivos(id) ON DELETE SET NULL,  -- zip interno (origem e custódia)
    ts_utc        TEXT NOT NULL,
    ts_epoch      INTEGER NOT NULL,
    tipo          TEXT NOT NULL,      -- login | logout | falha | outro | email (o texto do Google fica em tipo_original)
    tipo_original TEXT,
    ip            TEXT NOT NULL,
    android_id    TEXT,               -- decimal, como o Google nomeia o aparelho
    idfv          TEXT,
    user_agent    TEXT,
    ocorrencia    INTEGER NOT NULL DEFAULT 1,  -- n-ésima linha idêntica no arquivo
    -- v41: ação no Gmail (tipo = 'email'): o e-mail em que foi feita
    item_id       INTEGER REFERENCES audios(id) ON DELETE SET NULL
);
-- ifnull: no SQLite, NULL é sempre diferente de NULL numa chave única, e a releitura duplicaria.
CREATE UNIQUE INDEX IF NOT EXISTS ux_acessos_conta ON acessos_conta(
    fonte_id, ts_utc, ip, tipo, ifnull(tipo_original, ''), ifnull(android_id, ''), ifnull(idfv, ''),
    ifnull(user_agent, ''), ocorrencia
);
CREATE INDEX IF NOT EXISTS ix_acessos_conta_ts ON acessos_conta(ts_epoch);
CREATE INDEX IF NOT EXISTS ix_acessos_conta_ip ON acessos_conta(ip);
CREATE INDEX IF NOT EXISTS ix_acessos_conta_fonte ON acessos_conta(fonte_id, ts_epoch);
CREATE INDEX IF NOT EXISTS ix_acessos_conta_android ON acessos_conta(android_id);
CREATE INDEX IF NOT EXISTS ix_acessos_conta_conta ON acessos_conta(conta_id);
CREATE INDEX IF NOT EXISTS ix_acessos_conta_arquivo ON acessos_conta(arquivo_id);
CREATE INDEX IF NOT EXISTS ix_acessos_conta_item ON acessos_conta(item_id);

-- v44: índice do leitor de e-mails (kinsight.emails), derivado do item e do original. O Message-ID é audios.msg_uid.
-- de: endereço; para/cc/cco/refs/rotulos: lista JSON; fio: ver kinsight.emails.fios.
-- cabecalhos_lidos = 0: importado antes da v44, Cco e encadeamento ainda não lidos do original.
-- contentor_*: onde está o e-mail inteiro (como em anexos; anexos_io.referencia(conn, id, 'emails')).
CREATE TABLE IF NOT EXISTS emails (
    item_id           INTEGER PRIMARY KEY REFERENCES audios(id) ON DELETE CASCADE,
    conta_id          INTEGER REFERENCES contas(id),
    fio               TEXT NOT NULL,
    in_reply_to       TEXT,
    refs              TEXT,
    assunto_norm      TEXT,
    de                TEXT,
    para              TEXT,
    cc                TEXT,
    cco               TEXT,
    pasta             TEXT NOT NULL,
    categoria         TEXT,
    rotulos           TEXT,
    lido              INTEGER,
    tem_anexo         INTEGER NOT NULL DEFAULT 0,
    so_cabecalho      INTEGER NOT NULL DEFAULT 0,
    cabecalhos_lidos  INTEGER NOT NULL DEFAULT 0,
    contentor_id      INTEGER REFERENCES fonte_arquivos(id) ON DELETE SET NULL,
    contentor_offset  INTEGER,
    contentor_tamanho INTEGER,
    contentor_membro  TEXT
);
CREATE INDEX IF NOT EXISTS ix_emails_conta_fio ON emails(conta_id, fio);
CREATE INDEX IF NOT EXISTS ix_emails_fio ON emails(fio);
CREATE INDEX IF NOT EXISTS ix_emails_pasta ON emails(pasta);
CREATE INDEX IF NOT EXISTS ix_emails_contentor ON emails(contentor_id);

-- HTML do corpo do e-mail do UFDR (v45): o relatório do Cellebrite não traz o .eml, só o corpo. Fica fora de
-- audios.texto (que alimenta busca e triagem só com o texto) e de detalhes (lido a cada consulta). html = zlib;
-- sha256 = do corpo como veio no report.xml (UTF-8), conferido a cada abertura (emails.original).
CREATE TABLE IF NOT EXISTS emails_corpo (
    item_id INTEGER PRIMARY KEY REFERENCES audios(id) ON DELETE CASCADE,
    html    BLOB NOT NULL,
    sha256  TEXT NOT NULL
);

-- v46: retorno de dados cadastrais do Google, um registro por ofício (docs/google-cadastrais.md). A conta com cadastro
-- continua sendo fonte (google_telematico, parametros.modalidade = 'cadastral'); o pedido por IMEI não tem conta e
-- fica só aqui, ligado à fonte quando o Android ID a que chegou é aparelho dela.
CREATE TABLE IF NOT EXISTS retornos_google (
    id               INTEGER PRIMARY KEY,
    ref_interna      TEXT NOT NULL UNIQUE,   -- da carta; sem carta, o protocolo do zip externo
    rotulo           TEXT,                   -- nome da pasta do ofício (editável)
    autos            TEXT,
    data_carta       TEXT,                   -- AAAA-MM-DD (a carta escreve MM/DD/AAAA)
    inicio           TEXT,                   -- período pedido, do ExportSummary (UTC)
    fim              TEXT,
    pasta            TEXT NOT NULL,
    carta_nome       TEXT,
    carta_sha256     TEXT,
    anexo_nome       TEXT,
    anexo_sha256     TEXT,
    hashes_carta     INTEGER,                -- quantos hashes a carta lista
    nao_localizados  TEXT,                   -- JSON: identificadores que a carta diz não ter localizado
    importado_em     TEXT NOT NULL,
    importado_por    TEXT,
    atualizado_em    TEXT
);

-- Zip externo e internos de cada ofício. sha512_google é o da carta, conferido par a par com sha512 (o mesmo nome de
-- zip pode vir em dois ofícios, cada um com a sua carta). fonte_arquivo_id: a linha de fonte_arquivos quando o
-- arquivo é de uma conta (lá ele também está, como no retorno telemático).
CREATE TABLE IF NOT EXISTS retorno_arquivos (
    id               INTEGER PRIMARY KEY,
    retorno_id       INTEGER NOT NULL REFERENCES retornos_google(id) ON DELETE CASCADE,
    nome             TEXT NOT NULL,
    caminho          TEXT NOT NULL,          -- do zip externo, no servidor (somente leitura)
    contentor_pai_id INTEGER REFERENCES retorno_arquivos(id) ON DELETE CASCADE,
    tamanho          INTEGER,
    sha256           TEXT,
    sha512           TEXT,
    sha512_google    TEXT,
    fonte_arquivo_id INTEGER REFERENCES fonte_arquivos(id) ON DELETE SET NULL,
    UNIQUE (retorno_id, nome)
);
CREATE INDEX IF NOT EXISTS ix_retorno_arquivos_pai ON retorno_arquivos(contentor_pai_id);
CREATE INDEX IF NOT EXISTS ix_retorno_arquivos_fonte_arquivo ON retorno_arquivos(fonte_arquivo_id);

-- Um identificador consultado: uma linha por zip interno de aparelho ou cadastro (o IMEI com o zip normal e o
-- preservado tem duas) e uma por identificador que a carta diz não ter localizado (arquivo_id NULL).
CREATE TABLE IF NOT EXISTS consultas_google (
    id           INTEGER PRIMARY KEY,
    retorno_id   INTEGER NOT NULL REFERENCES retornos_google(id) ON DELETE CASCADE,
    arquivo_id   INTEGER REFERENCES retorno_arquivos(id) ON DELETE SET NULL,
    tipo         TEXT NOT NULL,              -- imei | email | android_id | conta | outro
    valor        TEXT NOT NULL,
    android_id   TEXT,
    gaia         TEXT,                       -- Google Account ID
    caminho      TEXT,                       -- JSON [[valor, tipo], ...] do Resolution Path
    resultado    TEXT NOT NULL,              -- com_registros | sem_registros | nao_localizado
    preservado   INTEGER,                    -- NNN de Preserved_NNN
    fonte_id     INTEGER REFERENCES fontes(id) ON DELETE SET NULL,
    inicio       TEXT,
    fim          TEXT
);
CREATE INDEX IF NOT EXISTS ix_consultas_google_retorno ON consultas_google(retorno_id);
CREATE INDEX IF NOT EXISTS ix_consultas_google_arquivo ON consultas_google(arquivo_id);
CREATE INDEX IF NOT EXISTS ix_consultas_google_fonte ON consultas_google(fonte_id);
CREATE INDEX IF NOT EXISTS ix_consultas_google_valor ON consultas_google(valor);
CREATE INDEX IF NOT EXISTS ix_consultas_google_android ON consultas_google(android_id);

-- v47: registros de atividade do aparelho (UFDR): ligar/desligar, abrir app, notificação, Bluetooth e tráfego de
-- rede. Não são mensagens (nada disso entra em "audios", nas contagens nem na triagem da IA); cada linha aponta o
-- modelo do report.xml (modelo_id) e some junto com a fonte.
CREATE TABLE IF NOT EXISTS atividade_aparelho (
    id        INTEGER PRIMARY KEY,
    fonte_id  INTEGER NOT NULL REFERENCES fontes(id) ON DELETE CASCADE,
    tipo      TEXT NOT NULL,             -- energia | app | notificacao | conexao | evento | rede | wifi
    ts_epoch  INTEGER,                   -- início (UTC); nulo = o relatório não traz hora
    ts_utc    TEXT,
    fim_epoch INTEGER,                   -- só na rede (janela de contagem)
    app       TEXT,                      -- identificador do pacote (com.exemplo.app), quando há
    origem    TEXT,                      -- "Source" do relatório (Digital Wellbeing, Network Stats, Bluetooth Devices…)
    acao      TEXT,                      -- ligou | desligou | BringToFocus | Paired …
    valor     TEXT,                      -- texto curto para a linha do tempo
    rede      TEXT,                      -- SSID
    bytes_rx  INTEGER,
    bytes_tx  INTEGER,
    modo      TEXT,                      -- Background | Foreground (rede)
    detalhes  TEXT,                      -- JSON com o resto (roaming, tipo de conexão, notas…)
    modelo_id TEXT                       -- id do modelo no report.xml
);
CREATE INDEX IF NOT EXISTS ix_atividade_aparelho_fonte ON atividade_aparelho(fonte_id, tipo, ts_epoch);
CREATE INDEX IF NOT EXISTS ix_atividade_aparelho_app ON atividade_aparelho(fonte_id, app);

-- v48: índice de chaves do caso para o cruzamento entre casos (kinsight.entre_casos.indice). Derivada: a operação
-- "Indexar para o cruzamento entre casos" refaz tudo. Estado em meta['cruz_indice'].
CREATE TABLE IF NOT EXISTS cruz_chaves (
    tipo      TEXT NOT NULL,               -- os de identificadores.TIPOS, grupo ou arquivo
    chave     TEXT NOT NULL,
    papel     TEXT NOT NULL,               -- titular | aparelho | grupo | conversa | pessoa | ... (por que está no caso)
    itens     INTEGER NOT NULL DEFAULT 0,
    conversas INTEGER NOT NULL DEFAULT 0,
    primeira  INTEGER,                     -- epoch UTC
    ultima    INTEGER,
    sinal     TEXT,                        -- servico | circulacao | grupo_grande | lista
    PRIMARY KEY (tipo, chave, papel)
) WITHOUT ROWID;

-- v51: selo da rede de vínculos. Muda (valor novo, ao acaso) quando muda algo que a rede lê; a rede montada
-- e guardada vale enquanto o selo for o mesmo (rede/montagem.py). Ao acaso, e não um contador: uma cópia de
-- segurança restaurada traz o conteúdo e o selo juntos. Tabela nova lida pela rede precisa de gatilhos aqui
-- (tests/test_rede_selo.py confere).
CREATE TABLE IF NOT EXISTS rede_revisao (id INTEGER PRIMARY KEY CHECK (id = 1), selo BLOB NOT NULL);
INSERT OR IGNORE INTO rede_revisao (id, selo) VALUES (1, randomblob(8));
CREATE TRIGGER IF NOT EXISTS selo_aparelhos_ai AFTER INSERT ON aparelhos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_aparelhos_ad AFTER DELETE ON aparelhos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_aparelhos_au AFTER UPDATE ON aparelhos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_audios_ai AFTER INSERT ON audios
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_audios_ad AFTER DELETE ON audios
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_audios_au AFTER UPDATE OF app, conta_id, conversa_id, de_titular, detalhes, duplicata_de, duracao, encaminhada, fonte_id, id, n_ocorrencias, remetente, remetente_nome, resposta_id, sha256, texto, tipo, ts_epoch, ts_local ON audios
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_consultas_google_ai AFTER INSERT ON consultas_google
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_consultas_google_ad AFTER DELETE ON consultas_google
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_consultas_google_au AFTER UPDATE ON consultas_google
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contas_ai AFTER INSERT ON contas
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contas_ad AFTER DELETE ON contas
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contas_au AFTER UPDATE ON contas
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contato_ids_ai AFTER INSERT ON contato_ids
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contato_ids_ad AFTER DELETE ON contato_ids
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contato_ids_au AFTER UPDATE ON contato_ids
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contatos_ai AFTER INSERT ON contatos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contatos_ad AFTER DELETE ON contatos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_contatos_au AFTER UPDATE ON contatos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_conversa_membros_ai AFTER INSERT ON conversa_membros
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_conversa_membros_ad AFTER DELETE ON conversa_membros
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_conversa_membros_au AFTER UPDATE ON conversa_membros
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_conversas_ai AFTER INSERT ON conversas
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_conversas_ad AFTER DELETE ON conversas
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_conversas_au AFTER UPDATE ON conversas
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_entidade_ids_ai AFTER INSERT ON entidade_ids
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_entidade_ids_ad AFTER DELETE ON entidade_ids
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_entidade_ids_au AFTER UPDATE ON entidade_ids
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_entidades_ai AFTER INSERT ON entidades
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_entidades_ad AFTER DELETE ON entidades
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_entidades_au AFTER UPDATE ON entidades
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_fatos_ai AFTER INSERT ON fatos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_fatos_ad AFTER DELETE ON fatos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_fatos_au AFTER UPDATE ON fatos
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_fontes_ai AFTER INSERT ON fontes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_fontes_ad AFTER DELETE ON fontes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_fontes_au AFTER UPDATE ON fontes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_identificadores_ai AFTER INSERT ON identificadores
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_identificadores_ad AFTER DELETE ON identificadores
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_identificadores_au AFTER UPDATE ON identificadores
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_identificadores_decisoes_ai AFTER INSERT ON identificadores_decisoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_identificadores_decisoes_ad AFTER DELETE ON identificadores_decisoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_identificadores_decisoes_au AFTER UPDATE ON identificadores_decisoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_mencoes_ai AFTER INSERT ON mencoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_mencoes_ad AFTER DELETE ON mencoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_mencoes_au AFTER UPDATE ON mencoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_nomes_fonte_ai AFTER INSERT ON nomes_fonte
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_nomes_fonte_ad AFTER DELETE ON nomes_fonte
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_nomes_fonte_au AFTER UPDATE ON nomes_fonte
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_pix_chaves_ai AFTER INSERT ON pix_chaves
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_pix_chaves_ad AFTER DELETE ON pix_chaves
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_pix_chaves_au AFTER UPDATE ON pix_chaves
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_pix_titular_escolhido_ai AFTER INSERT ON pix_titular_escolhido
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_pix_titular_escolhido_ad AFTER DELETE ON pix_titular_escolhido
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_pix_titular_escolhido_au AFTER UPDATE ON pix_titular_escolhido
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_resolucoes_ai AFTER INSERT ON resolucoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_resolucoes_ad AFTER DELETE ON resolucoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_resolucoes_au AFTER UPDATE ON resolucoes
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_retornos_google_ai AFTER INSERT ON retornos_google
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_retornos_google_ad AFTER DELETE ON retornos_google
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;
CREATE TRIGGER IF NOT EXISTS selo_retornos_google_au AFTER UPDATE ON retornos_google
BEGIN UPDATE rede_revisao SET selo = randomblob(8); END;

-- v52: arquivo protegido por senha (PDF, Office, zip) e catálogo de senhas do caso (kinsight.midia.protecao).
-- "chave" é a mesma de midia.arquivos.chave_do_arquivo (pelo SHA-256, ou pelo anexo sem hash): um registro por
-- conteúdo, não por anexo (o mesmo arquivo em vários itens compartilha a proteção e a senha, como a capa do PDF).
CREATE TABLE IF NOT EXISTS senhas (
    id          INTEGER PRIMARY KEY,
    senha       TEXT NOT NULL,      -- texto claro: sensível, nunca vai para auditoria nem para fora do caso
    origem      TEXT NOT NULL,      -- manual | reuso (achou de graça com uma senha já no catálogo) | dicionario | forca_bruta | fatura
    criado_em   TEXT NOT NULL,
    criado_por  TEXT,               -- login de quem informou, ou NULL (achada por quebra automática)
    UNIQUE (senha)
);

CREATE TABLE IF NOT EXISTS protecoes (
    chave       TEXT PRIMARY KEY,
    formato     TEXT NOT NULL,      -- pdf | office | zip
    modo_hash   INTEGER,            -- modo do hashcat (ex.: 10500, 9600); NULL até a quebra por GPU (PR3b, ainda não feito) saber montar
    hash        TEXT,               -- hash pronto para o hashcat; sensível (permite quebra offline fora do caso)
    estado      TEXT NOT NULL DEFAULT 'protegido',  -- protegido | sem_sucesso | aberto
    senha_id    INTEGER REFERENCES senhas(id) ON DELETE SET NULL,
    detectado_em TEXT NOT NULL,
    tentado_em  TEXT,
    detalhe     TEXT                -- JSON livre: parâmetros do PDF/Office, tempo gasto, wordlist usada…
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS ix_protecoes_estado ON protecoes(estado);
