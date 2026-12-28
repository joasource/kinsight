-- kinsight — banco da INSTÂNCIA (data/instancia.db): usuários, sessões, registro de
-- casos, fila de tarefas e auditoria de ações que não pertencem a um caso (login,
-- usuários, criação de casos). Cada caso tem o próprio banco (schema.sql).

CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT
);

-- Acesso.
CREATE TABLE IF NOT EXISTS usuarios (
    id         INTEGER PRIMARY KEY,
    login      TEXT NOT NULL UNIQUE,
    nome       TEXT,
    senha_hash TEXT NOT NULL,
    papel      TEXT NOT NULL DEFAULT 'usuario',    -- admin (todos os casos) | usuario (só os de acessos_caso)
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

-- Tokens de acesso pessoal (cliente MCP): só o hash é guardado; o token aparece uma vez, na criação.
-- Nunca valem mais que o usuário dono: o nível de acesso é recalculado a cada chamada.
CREATE TABLE IF NOT EXISTS tokens_acesso (
    id           INTEGER PRIMARY KEY,
    usuario_id   INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    nome         TEXT NOT NULL,
    token_hash   TEXT NOT NULL UNIQUE,
    casos        TEXT,                -- JSON com os slugs permitidos; NULL = todos os que o usuário enxerga; [] = nenhum
    criado_em    TEXT NOT NULL,
    criado_por   TEXT,
    expira_em    TEXT,
    ultimo_uso_em TEXT,
    revogado_em  TEXT,
    tipo         TEXT NOT NULL DEFAULT 'limitado',  -- admin (tudo, em todos os casos) | limitado
    permissoes   TEXT,                -- JSON; NULL = token anterior à v5: todas menos "cruzar"
    pausado_em   TEXT,
    final        TEXT                 -- 4 últimos caracteres da chave, para reconhecer; NULL nos antigos
);

-- O que cada token fez pelo MCP: só o quê e quanto, sem conteúdo nem parâmetros de busca (esses ficam na
-- auditoria do caso).
CREATE TABLE IF NOT EXISTS tokens_uso (
    id         INTEGER PRIMARY KEY,
    token_id   INTEGER NOT NULL REFERENCES tokens_acesso(id) ON DELETE CASCADE,
    ts         TEXT NOT NULL,
    caso       TEXT,                  -- slug; NULL em listar_casos ou se o caso pedido não existe
    ferramenta TEXT NOT NULL,
    n_itens    INTEGER NOT NULL DEFAULT 0,
    recusado   INTEGER NOT NULL DEFAULT 0,
    motivo     TEXT
);
CREATE INDEX IF NOT EXISTS ix_tokens_uso_ts ON tokens_uso(ts);
CREATE INDEX IF NOT EXISTS ix_tokens_uso_token ON tokens_uso(token_id, id);

-- Casos: cada um com seu banco em <pasta>/caso.db.
CREATE TABLE IF NOT EXISTS casos (
    id         INTEGER PRIMARY KEY,
    slug       TEXT NOT NULL UNIQUE,
    nome       TEXT NOT NULL,
    descricao  TEXT,
    pasta      TEXT NOT NULL UNIQUE,   -- diretório do caso (absoluto)
    arquivado  INTEGER NOT NULL DEFAULT 0,
    criado_em  TEXT NOT NULL,
    criado_por TEXT
);

-- Quem acessa cada caso e como. Admins acessam todos e não precisam constar aqui;
-- sem linha, o usuário nem enxerga o caso.
CREATE TABLE IF NOT EXISTS acessos_caso (
    usuario_id    INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    caso_id       INTEGER NOT NULL REFERENCES casos(id) ON DELETE CASCADE,
    nivel         TEXT NOT NULL CHECK (nivel IN ('leitura', 'escrita')),
    concedido_por TEXT,
    concedido_em  TEXT NOT NULL,
    PRIMARY KEY (usuario_id, caso_id)
);
CREATE INDEX IF NOT EXISTS ix_acessos_caso ON acessos_caso(caso_id);

-- Personalização da interface (só exibição; nada aqui muda dados, provas ou relatórios).
-- Cada escopo guarda só o que difere do padrão, como objeto JSON de chaves pontuadas
-- ({"aparencia.tema": "claro"}): "usuario" vale em qualquer aparelho; "pc" e "celular",
-- só naquele tipo de aparelho. O padrão da instalação e as travas ficam em meta.
CREATE TABLE IF NOT EXISTS preferencias (
    usuario_id    INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    escopo        TEXT NOT NULL CHECK (escopo IN ('usuario', 'pc', 'celular')),
    dados         TEXT NOT NULL,
    atualizado_em TEXT NOT NULL,
    PRIMARY KEY (usuario_id, escopo)
);

-- Fila e andamento das tarefas (importações, reprocessamentos, exportações, LLM…).
-- Fica fora do banco do caso para que o progresso seja visível enquanto a
-- operação grava no caso dentro de uma transação. O registro permanente vai
-- para a tabela "execucoes" do caso ao final.
CREATE TABLE IF NOT EXISTS tarefas (
    id            INTEGER PRIMARY KEY,
    uid           TEXT NOT NULL UNIQUE,
    caso_id       INTEGER NOT NULL REFERENCES casos(id) ON DELETE CASCADE,
    operacao      TEXT NOT NULL,
    titulo        TEXT NOT NULL,
    parametros    TEXT NOT NULL,
    estado        TEXT NOT NULL,          -- fila | executando | concluida | parcial | falhou | cancelada | interrompida
    etapa         TEXT,
    feito         INTEGER,
    total         INTEGER,
    mensagem      TEXT,
    resultado     TEXT,
    erro          TEXT,
    usuario       TEXT,
    origem        TEXT NOT NULL,          -- cli | web
    pid           INTEGER,
    cancelar      INTEGER NOT NULL DEFAULT 0,
    criado_em     TEXT NOT NULL,
    iniciado_em   TEXT,
    finalizado_em TEXT,
    batida_em     TEXT                    -- último sinal de vida (detecta processos que morreram)
);
CREATE INDEX IF NOT EXISTS ix_tarefas_caso ON tarefas(caso_id, id);
CREATE INDEX IF NOT EXISTS ix_tarefas_estado ON tarefas(estado);

CREATE TABLE IF NOT EXISTS tarefa_eventos (
    id        INTEGER PRIMARY KEY,
    tarefa_id INTEGER NOT NULL REFERENCES tarefas(id) ON DELETE CASCADE,
    ts        TEXT NOT NULL,
    nivel     TEXT NOT NULL,              -- info | aviso | erro
    mensagem  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tarefa_eventos ON tarefa_eventos(tarefa_id, id);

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

-- Cruzamento entre casos (v6). Ignorados: chaves que não ligam caso a caso (números do órgão, do analista, de
-- comércio), valem na instalação inteira e só o admin edita. Decisões: o analista confirma ou descarta a chave entre
-- DOIS casos; só quem acessa os dois a vê.
CREATE TABLE IF NOT EXISTS cruz_ignorados (
    tipo       TEXT NOT NULL,
    chave      TEXT NOT NULL,
    motivo     TEXT NOT NULL,
    criado_por TEXT,
    criado_em  TEXT NOT NULL,
    PRIMARY KEY (tipo, chave)
);
CREATE TABLE IF NOT EXISTS cruz_decisoes (
    caso_a       INTEGER NOT NULL REFERENCES casos(id) ON DELETE CASCADE,
    caso_b       INTEGER NOT NULL REFERENCES casos(id) ON DELETE CASCADE,
    tipo         TEXT NOT NULL,
    chave        TEXT NOT NULL,
    decisao      TEXT NOT NULL CHECK (decisao IN ('confirmado', 'descartado')),
    nota         TEXT,
    decidido_por TEXT,
    decidido_em  TEXT NOT NULL,
    PRIMARY KEY (caso_a, caso_b, tipo, chave),
    CHECK (caso_a < caso_b)
);
