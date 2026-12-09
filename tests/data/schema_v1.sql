-- kinsight — esquema do banco de análise (SQLite).
-- Versão controlada por PRAGMA user_version (ver db/__init__.py).

CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT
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
    iped_id             INTEGER UNIQUE,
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
    hash_ok             INTEGER  -- 1 confere, 0 diverge, NULL não verificado
);

CREATE INDEX IF NOT EXISTS ix_audios_conv_ts ON audios(conversa_id, ts_epoch);
CREATE INDEX IF NOT EXISTS ix_audios_ts ON audios(ts_epoch);
CREATE INDEX IF NOT EXISTS ix_audios_sha ON audios(sha256);
CREATE INDEX IF NOT EXISTS ix_audios_conta ON audios(conta_id);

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

-- Acesso.
CREATE TABLE IF NOT EXISTS usuarios (
    id         INTEGER PRIMARY KEY,
    login      TEXT NOT NULL UNIQUE,
    nome       TEXT,
    senha_hash TEXT NOT NULL,
    papel      TEXT NOT NULL DEFAULT 'analista',   -- admin | analista | leitor
    ativo      INTEGER NOT NULL DEFAULT 1,
    criado_em  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessoes (
    token_hash TEXT PRIMARY KEY,
    usuario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    criado_em  TEXT NOT NULL,
    expira_em  TEXT NOT NULL,
    ip         TEXT,
    user_agent TEXT
);

-- Trilha de auditoria: quem fez o quê e quando.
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

-- Registro de execuções (reprodutibilidade).
CREATE TABLE IF NOT EXISTS execucoes (
    id            INTEGER PRIMARY KEY,
    tipo          TEXT NOT NULL,
    iniciado_em   TEXT NOT NULL,
    finalizado_em TEXT,
    parametros    TEXT,
    resultado     TEXT
);
