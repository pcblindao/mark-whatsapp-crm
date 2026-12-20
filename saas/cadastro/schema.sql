CREATE TABLE IF NOT EXISTS cadastros (
    id INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    whatsapp_hash TEXT NOT NULL UNIQUE,
    whatsapp_contato TEXT,
    empresa TEXT NOT NULL,
    nome TEXT NOT NULL,
    segmento TEXT,
    segmento_outro TEXT,
    cargo TEXT,
    senha_hash TEXT,
    codigo_hash TEXT,
    chances INTEGER NOT NULL DEFAULT 5,
    codigo_expira_em INTEGER NOT NULL,
    codigo_enviado_em INTEGER,
    confirmacao_link_hash TEXT,
    reenvio_liberado_em INTEGER,
    criado_em INTEGER NOT NULL,
    aceite_em INTEGER NOT NULL,
    termos_versao TEXT NOT NULL,
    privacidade_versao TEXT NOT NULL,
    verificado_em INTEGER,
    entrada_hash TEXT,
    estado TEXT NOT NULL DEFAULT 'pendente',
    plano_inicial TEXT NOT NULL DEFAULT 'teste',
    trial_expira_em INTEGER,
    boas_vindas_pendente INTEGER NOT NULL DEFAULT 0,
    avisado_em INTEGER,
    suspenso_em INTEGER,
    bloqueio_avisado_em INTEGER,
    exclusao_prevista_em INTEGER,
    aviso_exclusao_em INTEGER,
    link_checkout_hash TEXT,
    link_checkout_expira_em INTEGER,
    link_acesso_em INTEGER,
    numeros INTEGER,
    armazenamento_extra INTEGER,
    pedido_preparado_em INTEGER,
    pago_em INTEGER,
    proxima_tentativa INTEGER NOT NULL DEFAULT 0,
    origem TEXT,
    meta_event_id TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS testes_encerrados (
    slug_hash TEXT PRIMARY KEY,
    email_hash TEXT NOT NULL UNIQUE,
    whatsapp_hash TEXT NOT NULL UNIQUE,
    expira_em INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS limites (
    acao TEXT NOT NULL,
    chave TEXT NOT NULL,
    momento INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS limites_busca ON limites(acao, chave, momento);
CREATE INDEX IF NOT EXISTS limites_limpeza ON limites(momento);
CREATE INDEX IF NOT EXISTS cadastro_trabalhos ON cadastros(estado, proxima_tentativa);
CREATE INDEX IF NOT EXISTS cadastro_prazos ON cadastros(estado, trial_expira_em);
