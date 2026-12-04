-- Active l'extension pgvector
CREATE EXTENSION IF NOT EXISTS vector;

-- Table des documents sources (gouvernance : statut de publication et autorisation)
CREATE TABLE IF NOT EXISTS documents (
    document_id    TEXT PRIMARY KEY,
    institution    TEXT NOT NULL,
    document_type  TEXT NOT NULL,
    document_title TEXT NOT NULL,
    language       TEXT NOT NULL DEFAULT 'fr',
    source_url     TEXT NOT NULL DEFAULT '',
    is_published   BOOLEAN NOT NULL DEFAULT FALSE,
    is_authorized  BOOLEAN NOT NULL DEFAULT FALSE,
    is_test        BOOLEAN NOT NULL DEFAULT FALSE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Table des passages (chunks) avec vecteurs d'embeddings et flags d'accès pour l'index HNSW partiel
CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id        TEXT PRIMARY KEY,
    document_id     TEXT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    chunk_text      TEXT NOT NULL,
    char_count      INTEGER NOT NULL,
    word_count      INTEGER NOT NULL,
    embedding_model TEXT NOT NULL,
    is_published    BOOLEAN NOT NULL DEFAULT FALSE,
    is_authorized   BOOLEAN NOT NULL DEFAULT FALSE,
    embedding       VECTOR(384) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Migration idempotente si la table existait déjà sans les colonnes de filtrage
ALTER TABLE document_chunks
    ADD COLUMN IF NOT EXISTS is_published BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE document_chunks
    ADD COLUMN IF NOT EXISTS is_authorized BOOLEAN NOT NULL DEFAULT FALSE;

-- Synchronisation des flags existants depuis la table documents
UPDATE document_chunks c
SET is_published = d.is_published,
    is_authorized = d.is_authorized
FROM documents d
WHERE c.document_id = d.document_id
  AND (c.is_published IS DISTINCT FROM d.is_published
       OR c.is_authorized IS DISTINCT FROM d.is_authorized);

-- Trigger pour garder document_chunks toujours synchronisé si un document change de statut
CREATE OR REPLACE FUNCTION sync_chunk_access_flags()
RETURNS TRIGGER AS $$
BEGIN
    UPDATE document_chunks
    SET is_published = NEW.is_published,
        is_authorized = NEW.is_authorized
    WHERE document_id = NEW.document_id;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sync_chunk_access_flags ON documents;
CREATE TRIGGER trg_sync_chunk_access_flags
AFTER UPDATE OF is_published, is_authorized ON documents
FOR EACH ROW
EXECUTE FUNCTION sync_chunk_access_flags();

-- Index relationnels
CREATE INDEX IF NOT EXISTS idx_documents_access
    ON documents (is_published, is_authorized);

CREATE INDEX IF NOT EXISTS idx_documents_institution
    ON documents (institution);

CREATE INDEX IF NOT EXISTS idx_chunks_document_id
    ON document_chunks (document_id);

-- Supprimer l'ancien index HNSW global et utiliser un INDEX HNSW PARTIEL
-- Seuls les passages publiés ET autorisés sont indexés dans HNSW (blocage avant recherche)
DROP INDEX IF EXISTS idx_chunks_embedding_hnsw;

CREATE INDEX IF NOT EXISTS idx_chunks_authorized_hnsw
    ON document_chunks USING hnsw (embedding vector_cosine_ops)
    WHERE is_published = TRUE AND is_authorized = TRUE;

-- Vue sécurisée : le prédicat sur c.is_published / c.is_authorized permet à PostgreSQL
-- d'utiliser directement l'index HNSW partiel idx_chunks_authorized_hnsw
CREATE OR REPLACE VIEW published_authorized_chunks AS
SELECT
    c.chunk_id,
    c.document_id,
    d.institution,
    d.document_type,
    d.document_title,
    d.language,
    d.source_url,
    c.is_published,
    c.is_authorized,
    d.is_test,
    c.chunk_text,
    c.char_count,
    c.word_count,
    c.embedding_model,
    c.embedding
FROM document_chunks c
INNER JOIN documents d ON c.document_id = d.document_id
WHERE c.is_published = TRUE
  AND c.is_authorized = TRUE
  AND d.is_published = TRUE
  AND d.is_authorized = TRUE;
