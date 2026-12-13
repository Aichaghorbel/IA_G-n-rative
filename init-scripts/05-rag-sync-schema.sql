-- ============================================================================
-- SmartCampus AI — Schéma RAG, Capture Automatique des Changements (CDC)
-- et Synchronisation Vectorielle (pgvector)
-- Idempotent : peut être rejoué sans risque sur une base existante.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Table canonique des documents du corpus RAG (scrapés, importés ou backend)
CREATE TABLE IF NOT EXISTS public.rag_documents (
    document_id        TEXT PRIMARY KEY,
    source_document_id INTEGER NULL,
    institution        TEXT NOT NULL DEFAULT 'IIT',
    category           TEXT NOT NULL DEFAULT 'documents',
    document_type      TEXT NOT NULL DEFAULT 'Autre / Général',
    document_title     TEXT NOT NULL,
    language           TEXT NOT NULL DEFAULT 'fr',
    source_url         TEXT NOT NULL DEFAULT '',
    file_path          TEXT NOT NULL DEFAULT '',
    content_hash       TEXT NOT NULL DEFAULT '',
    raw_content        TEXT NOT NULL DEFAULT '',
    is_published       BOOLEAN NOT NULL DEFAULT TRUE,
    is_authorized      BOOLEAN NOT NULL DEFAULT TRUE,
    is_test            BOOLEAN NOT NULL DEFAULT FALSE,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Table des chunks PARENTS (sections / articles complets retournés au LLM)
CREATE TABLE IF NOT EXISTS public.parent_chunks (
    parent_id     TEXT PRIMARY KEY,
    document_id   TEXT NOT NULL REFERENCES public.rag_documents(document_id) ON DELETE CASCADE,
    section_title TEXT NOT NULL DEFAULT '',
    parent_text   TEXT NOT NULL,
    char_count    INTEGER NOT NULL,
    word_count    INTEGER NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Table des passages vectorisés (chunks ENFANTS) avec contrôle d'accès et index HNSW partiel
CREATE TABLE IF NOT EXISTS public.document_chunks (
    chunk_id        TEXT PRIMARY KEY,
    parent_id       TEXT REFERENCES public.parent_chunks(parent_id) ON DELETE CASCADE,
    document_id     TEXT NOT NULL REFERENCES public.rag_documents(document_id) ON DELETE CASCADE,
    chunk_index     INTEGER NOT NULL DEFAULT 0,
    chunk_text      TEXT NOT NULL,
    chunk_hash      TEXT NOT NULL DEFAULT '',
    char_count      INTEGER NOT NULL,
    word_count      INTEGER NOT NULL,
    embedding_model TEXT NOT NULL,
    is_published    BOOLEAN NOT NULL DEFAULT TRUE,
    is_authorized   BOOLEAN NOT NULL DEFAULT TRUE,
    embedding       VECTOR(384) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.document_chunks
    ADD COLUMN IF NOT EXISTS parent_id TEXT REFERENCES public.parent_chunks(parent_id) ON DELETE CASCADE;
ALTER TABLE public.document_chunks
    ADD COLUMN IF NOT EXISTS chunk_index INTEGER NOT NULL DEFAULT 0;
ALTER TABLE public.document_chunks
    ADD COLUMN IF NOT EXISTS chunk_hash TEXT NOT NULL DEFAULT '';
ALTER TABLE public.document_chunks
    ADD COLUMN IF NOT EXISTS is_published BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE public.document_chunks
    ADD COLUMN IF NOT EXISTS is_authorized BOOLEAN NOT NULL DEFAULT TRUE;

-- 3. Table dédiée d'historique et de suivi de synchronisation (CDC / Outbox)
-- Pas de FK ON DELETE CASCADE afin de conserver l'historique complet même après suppression !
CREATE TABLE IF NOT EXISTS public.document_change_events (
    id                BIGSERIAL PRIMARY KEY,
    document_id       TEXT NOT NULL,
    operation         TEXT NOT NULL CHECK (operation IN ('AJOUT', 'MODIFICATION', 'SUPPRESSION')),
    status            TEXT NOT NULL DEFAULT 'en_attente'
                      CHECK (status IN ('en_attente', 'en_cours', 'termine', 'echoue')),
    content_hash      TEXT NOT NULL DEFAULT '',
    document_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    chunks_processed  INTEGER NOT NULL DEFAULT 0,
    error_message     TEXT,
    retry_count       INTEGER NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at        TIMESTAMPTZ,
    completed_at      TIMESTAMPTZ,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Table de suivi des exécutions de pipeline (scrape / extract / full pipeline)
CREATE TABLE IF NOT EXISTS public.pipeline_jobs (
    job_id        TEXT PRIMARY KEY,
    job_type      TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'en_attente'
                  CHECK (status IN ('en_attente', 'en_cours', 'termine', 'echoue')),
    params        JSONB NOT NULL DEFAULT '{}'::jsonb,
    result        JSONB,
    error_message TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at    TIMESTAMPTZ,
    completed_at  TIMESTAMPTZ
);

-- 5. Index relationnels & HNSW partiel (seuls les passages publiés ET autorisés sont indexés)
CREATE INDEX IF NOT EXISTS idx_rag_documents_access
    ON public.rag_documents (is_published, is_authorized);

CREATE INDEX IF NOT EXISTS idx_rag_documents_institution
    ON public.rag_documents (institution);

CREATE INDEX IF NOT EXISTS idx_parents_document_id
    ON public.parent_chunks (document_id);

CREATE INDEX IF NOT EXISTS idx_chunks_document_id
    ON public.document_chunks (document_id);

CREATE INDEX IF NOT EXISTS idx_chunks_parent_id
    ON public.document_chunks (parent_id);

CREATE INDEX IF NOT EXISTS idx_chunks_hash
    ON public.document_chunks (chunk_hash);

CREATE INDEX IF NOT EXISTS idx_doc_change_events_status_id
    ON public.document_change_events (status, id);

CREATE INDEX IF NOT EXISTS idx_doc_change_events_document_id
    ON public.document_change_events (document_id, id DESC);

CREATE INDEX IF NOT EXISTS idx_doc_change_events_created_at
    ON public.document_change_events (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_chunks_authorized_hnsw
    ON public.document_chunks USING hnsw (embedding vector_cosine_ops)
    WHERE is_published = TRUE AND is_authorized = TRUE;

-- 6. Trigger : propagation immédiate des flags d'accès vers document_chunks
CREATE OR REPLACE FUNCTION public.sync_chunk_access_flags()
RETURNS TRIGGER AS $$
BEGIN
    UPDATE public.document_chunks
    SET is_published = NEW.is_published,
        is_authorized = NEW.is_authorized
    WHERE document_id = NEW.document_id
      AND (is_published IS DISTINCT FROM NEW.is_published
           OR is_authorized IS DISTINCT FROM NEW.is_authorized);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_sync_chunk_access_flags ON public.rag_documents;
CREATE TRIGGER trg_sync_chunk_access_flags
AFTER UPDATE OF is_published, is_authorized ON public.rag_documents
FOR EACH ROW
EXECUTE FUNCTION public.sync_chunk_access_flags();

-- 7. Trigger CDC : enregistrement automatique de chaque AJOUT, MODIFICATION ou SUPPRESSION
--    dans public.document_change_events + notification asynchrone pg_notify
CREATE OR REPLACE FUNCTION public.fn_record_rag_document_change()
RETURNS TRIGGER AS $$
DECLARE
    v_has_changes BOOLEAN;
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO public.document_change_events (
            document_id, operation, status, content_hash, document_snapshot
        ) VALUES (
            NEW.document_id,
            'AJOUT',
            'en_attente',
            COALESCE(NEW.content_hash, ''),
            to_jsonb(NEW)
        );
        PERFORM pg_notify('document_change_channel', NEW.document_id);
        RETURN NEW;

    ELSIF TG_OP = 'UPDATE' THEN
        v_has_changes := (
            OLD.file_path    IS DISTINCT FROM NEW.file_path OR
            OLD.content_hash IS DISTINCT FROM NEW.content_hash OR
            OLD.raw_content  IS DISTINCT FROM NEW.raw_content
        );

        IF v_has_changes THEN
            INSERT INTO public.document_change_events (
                document_id, operation, status, content_hash, document_snapshot
            ) VALUES (
                NEW.document_id,
                'MODIFICATION',
                'en_attente',
                COALESCE(NEW.content_hash, ''),
                jsonb_build_object('old', to_jsonb(OLD), 'new', to_jsonb(NEW))
            );
            PERFORM pg_notify('document_change_channel', NEW.document_id);
        END IF;
        RETURN NEW;

    ELSIF TG_OP = 'DELETE' THEN
        INSERT INTO public.document_change_events (
            document_id, operation, status, content_hash, document_snapshot
        ) VALUES (
            OLD.document_id,
            'SUPPRESSION',
            'en_attente',
            COALESCE(OLD.content_hash, ''),
            to_jsonb(OLD)
        );
        PERFORM pg_notify('document_change_channel', OLD.document_id);
        RETURN OLD;
    END IF;

    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_rag_documents_audit ON public.rag_documents;
CREATE TRIGGER trg_rag_documents_audit
AFTER INSERT OR UPDATE OR DELETE ON public.rag_documents
FOR EACH ROW
EXECUTE FUNCTION public.fn_record_rag_document_change();

-- 8. Vue sécurisée hiérarchique pour la recherche vectorielle (HNSW partiel)
CREATE OR REPLACE VIEW public.published_authorized_chunks AS
SELECT
    c.chunk_id,
    c.parent_id,
    c.document_id,
    c.chunk_index,
    d.institution,
    d.document_type,
    d.document_title,
    COALESCE(p.section_title, d.document_title) AS section_title,
    d.language,
    d.source_url,
    c.is_published,
    c.is_authorized,
    d.is_test,
    c.chunk_text AS matched_child_text,
    COALESCE(p.parent_text, c.chunk_text) AS chunk_text,
    c.chunk_hash,
    c.char_count,
    c.word_count,
    c.embedding_model,
    c.embedding
FROM public.document_chunks c
INNER JOIN public.rag_documents d ON c.document_id = d.document_id
LEFT JOIN public.parent_chunks p ON c.parent_id = p.parent_id
WHERE c.is_published = TRUE
  AND c.is_authorized = TRUE
  AND d.is_published = TRUE
  AND d.is_authorized = TRUE;

-- 9. Droits applicatifs pour smartcampus_app si le rôle existe
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartcampus_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON
            public.rag_documents,
            public.parent_chunks,
            public.document_chunks,
            public.document_change_events,
            public.pipeline_jobs
        TO smartcampus_app;
        GRANT USAGE, SELECT ON SEQUENCE public.document_change_events_id_seq TO smartcampus_app;
    END IF;
END
$$;

-- Compatibility: migrate legacy document_chunks (id/document_id/content) if present.
-- The RAG schema requires document_chunks.chunk_id and TEXT document_id.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'document_chunks'
          AND column_name = 'id'
    ) AND EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'document_chunks'
          AND column_name = 'content'
    ) THEN
        IF NOT EXISTS (
            SELECT 1 FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relname = 'document_chunks_legacy'
        ) THEN
            ALTER TABLE public.document_chunks RENAME TO document_chunks_legacy;
        ELSE
            ALTER TABLE public.document_chunks RENAME TO document_chunks_legacy_extra;
        END IF;
    END IF;
END
$$;
