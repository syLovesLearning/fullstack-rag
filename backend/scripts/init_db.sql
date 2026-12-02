-- Fullstack RAG PostgreSQL + pgvector + BM25(tsvector) + Eval Cases 建表脚本
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username        TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'user'
                    CHECK (role IN ('admin', 'user', 'readonly')),
    groups          TEXT[] NOT NULL DEFAULT ARRAY['public'],
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS rag_documents (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    file_name        TEXT NOT NULL,
    file_hash        TEXT NOT NULL UNIQUE,
    file_size        BIGINT NOT NULL DEFAULT 0,
    status           TEXT NOT NULL DEFAULT 'PENDING'
                     CHECK (status IN ('PENDING', 'PROCESSING', 'READY', 'FAILED')),
    total_chunks     INTEGER NOT NULL DEFAULT 0,
    processed_chunks INTEGER NOT NULL DEFAULT 0,
    error_msg        TEXT NOT NULL DEFAULT '',
    claims           JSONB NOT NULL DEFAULT '[]'::jsonb,
    outcomes         JSONB NOT NULL DEFAULT '[]'::jsonb,
    favor_party      TEXT NOT NULL DEFAULT 'unknown'
                     CHECK (favor_party IN ('employee', 'employer', 'partial', 'unknown')),
    favor_reason     TEXT NOT NULL DEFAULT '',
    case_detail      JSONB NOT NULL DEFAULT '{}'::jsonb,
    owner_id         UUID REFERENCES users(id) ON DELETE SET NULL,
    visibility_groups TEXT[] NOT NULL DEFAULT ARRAY['public'],
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE rag_documents ADD COLUMN IF NOT EXISTS claims JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE rag_documents ADD COLUMN IF NOT EXISTS outcomes JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE rag_documents ADD COLUMN IF NOT EXISTS favor_party TEXT NOT NULL DEFAULT 'unknown';
ALTER TABLE rag_documents ADD COLUMN IF NOT EXISTS favor_reason TEXT NOT NULL DEFAULT '';
ALTER TABLE rag_documents ADD COLUMN IF NOT EXISTS case_detail JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE rag_documents ADD COLUMN IF NOT EXISTS visibility_groups TEXT[] NOT NULL DEFAULT ARRAY['public'];

CREATE INDEX IF NOT EXISTS idx_rag_documents_created ON rag_documents (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_rag_documents_favor ON rag_documents (favor_party);
CREATE INDEX IF NOT EXISTS idx_rag_documents_groups ON rag_documents USING gin (visibility_groups);

CREATE TABLE IF NOT EXISTS rag_chunks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id          UUID NOT NULL REFERENCES rag_documents(id) ON DELETE CASCADE,
    chunk_index     INTEGER NOT NULL,
    content         TEXT NOT NULL,
    tsv             tsvector,
    embedding       vector(1024) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE rag_chunks ADD COLUMN IF NOT EXISTS tsv tsvector;

CREATE INDEX IF NOT EXISTS idx_rag_chunks_doc_id ON rag_chunks (doc_id, chunk_index ASC);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_embedding ON rag_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_rag_chunks_tsv ON rag_chunks USING gin (tsv);

CREATE TABLE IF NOT EXISTS rag_eval_cases (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    question          TEXT NOT NULL,
    expected_keyword  TEXT NOT NULL DEFAULT '',
    expected_answer   TEXT NOT NULL DEFAULT '',
    source_doc_id     UUID REFERENCES rag_documents(id) ON DELETE SET NULL,
    source_chunk_idx  INTEGER,
    category          TEXT NOT NULL DEFAULT 'manual',
    context_history   JSONB NOT NULL DEFAULT '[]'::jsonb,
    last_hit          BOOLEAN,
    last_rank         INTEGER,
    last_score        DOUBLE PRECISION,
    last_faithful     BOOLEAN,
    last_faithfulness_detail JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE rag_eval_cases ADD COLUMN IF NOT EXISTS context_history JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE rag_eval_cases ADD COLUMN IF NOT EXISTS last_faithful BOOLEAN;
ALTER TABLE rag_eval_cases ADD COLUMN IF NOT EXISTS last_faithfulness_detail JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE INDEX IF NOT EXISTS idx_rag_eval_cases_created ON rag_eval_cases (created_at DESC);

CREATE TABLE IF NOT EXISTS chat_threads (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id     UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT NOT NULL DEFAULT '新会话',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_threads_user ON chat_threads (user_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS chat_messages (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id        UUID NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE,
    mode             TEXT NOT NULL DEFAULT 'ask',
    question         TEXT NOT NULL,
    answer           TEXT NOT NULL DEFAULT '',
    meta_info        TEXT NOT NULL DEFAULT '',
    elapsed_ms       INTEGER NOT NULL DEFAULT 0,
    ttft_ms          INTEGER,
    rewritten_query  TEXT,
    refused          BOOLEAN NOT NULL DEFAULT FALSE,
    mcp_fallback     BOOLEAN NOT NULL DEFAULT FALSE,
    traces           JSONB NOT NULL DEFAULT '[]'::jsonb,
    sources          JSONB NOT NULL DEFAULT '[]'::jsonb,
    pkulaw_sources   JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chat_messages_thread ON chat_messages (thread_id, created_at DESC);
