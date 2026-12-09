-- audikin — esquema do banco de um CASO (SQLite): data/casos/<slug>/caso.db.
-- Usuários, sessões e o registro de casos ficam no banco da instância (instancia.sql).
-- Versão controlada por PRAGMA user_version; migrações em db/migracoes.py.

CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT
);

-- Fonte de dados importada (ex.: um CSV do IPED + a pasta dos áudios).
-- Um caso pode ter várias fontes (outra apreensão, reextração, etc.).
CREATE TABLE IF NOT EXISTS fontes (
    id            INTEGER PRIMARY KEY,
    tipo          TEXT NOT NULL,          -- iped_csv (Etapa 4: whatsapp_ios, whatsapp_android)
    rotulo        TEXT,
    caminho       TEXT NOT NULL,          -- arquivo de origem (absoluto)
    sha256        TEXT,                   -- hash do arquivo de origem no momento da importação
    tamanho       INTEGER,
    pasta_audios  TEXT,                   -- pasta onde os arquivos de áudio foram localizados
    parametros    TEXT,                   -- JSON com os parâmetros usados
    itens         INTEGER DEFAULT 0,
    importado_em  TEXT NOT NULL,
    importado_por TEXT,
    atualizado_em TEXT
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
    notas   TEXT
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
    UNIQUE (conta_id, jid)
);

-- Uma linha por item do IPED (ocorrência). O mesmo conteúdo (sha256) pode
-- aparecer em várias ocorrências: espelho entre contas ou encaminhamento.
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
    UNIQUE (fonte_id, iped_id)
);

CREATE INDEX IF NOT EXISTS ix_audios_conv_ts ON audios(conversa_id, ts_epoch);
CREATE INDEX IF NOT EXISTS ix_audios_ts ON audios(ts_epoch);
CREATE INDEX IF NOT EXISTS ix_audios_sha ON audios(sha256);
CREATE INDEX IF NOT EXISTS ix_audios_conta ON audios(conta_id);
CREATE INDEX IF NOT EXISTS ix_audios_fonte ON audios(fonte_id);

CREATE VIRTUAL TABLE IF NOT EXISTS audios_fts USING fts5(
    transcricao,
    content='audios',
    content_rowid='id',
    tokenize = "unicode61 remove_diacritics 2"
);

CREATE TRIGGER IF NOT EXISTS audios_ai AFTER INSERT ON audios BEGIN
    INSERT INTO audios_fts(rowid, transcricao) VALUES (new.id, new.transcricao);
END;
CREATE TRIGGER IF NOT EXISTS audios_ad AFTER DELETE ON audios BEGIN
    INSERT INTO audios_fts(audios_fts, rowid, transcricao) VALUES ('delete', old.id, old.transcricao);
END;
CREATE TRIGGER IF NOT EXISTS audios_au AFTER UPDATE OF transcricao ON audios BEGIN
    INSERT INTO audios_fts(audios_fts, rowid, transcricao) VALUES ('delete', old.id, old.transcricao);
    INSERT INTO audios_fts(rowid, transcricao) VALUES (new.id, new.transcricao);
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
    versao        TEXT,                   -- versão do audikin
    tarefa_uid    TEXT
);
