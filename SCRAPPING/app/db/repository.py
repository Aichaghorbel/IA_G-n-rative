"""Repository PostgreSQL pour rag_documents, document_chunks, document_change_events et pipeline_jobs."""

import json
from typing import Any, Dict, List, Optional

from app.db.connection import db_connection


class DocumentSyncRepository:
    """Opérations atomiques sur les documents, chunks vectoriels et événements CDC."""

    # ------------------------------------------------------------------
    # CRUD rag_documents (déclenche automatiquement le trigger CDC)
    # ------------------------------------------------------------------
    @staticmethod
    def upsert_document(
        *,
        document_id: str,
        institution: str,
        document_title: str,
        document_type: str = "Autre / Général",
        category: str = "documents",
        language: str = "fr",
        source_url: str = "",
        file_path: str = "",
        content_hash: str = "",
        raw_content: str = "",
        is_published: bool = True,
        is_authorized: bool = True,
        is_test: bool = False,
        source_document_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        sql = """
            INSERT INTO public.rag_documents (
                document_id, source_document_id, institution, category,
                document_type, document_title, language, source_url,
                file_path, content_hash, raw_content,
                is_published, is_authorized, is_test, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            ON CONFLICT (document_id) DO UPDATE SET
                source_document_id = COALESCE(EXCLUDED.source_document_id, public.rag_documents.source_document_id),
                institution        = EXCLUDED.institution,
                category           = EXCLUDED.category,
                document_type      = EXCLUDED.document_type,
                document_title     = EXCLUDED.document_title,
                language           = EXCLUDED.language,
                source_url         = EXCLUDED.source_url,
                file_path          = EXCLUDED.file_path,
                content_hash       = EXCLUDED.content_hash,
                raw_content        = EXCLUDED.raw_content,
                is_published       = EXCLUDED.is_published,
                is_authorized      = EXCLUDED.is_authorized,
                is_test            = EXCLUDED.is_test,
                updated_at         = NOW()
            RETURNING *;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    sql,
                    (
                        document_id,
                        source_document_id,
                        institution.upper(),
                        category,
                        document_type,
                        document_title,
                        language,
                        source_url,
                        file_path,
                        content_hash,
                        raw_content,
                        is_published,
                        is_authorized,
                        is_test,
                    ),
                )
                row = cur.fetchone()
            conn.commit()
            return dict(row)

    @staticmethod
    def update_document(document_id: str, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        allowed = {
            "institution",
            "category",
            "document_type",
            "document_title",
            "language",
            "source_url",
            "file_path",
            "content_hash",
            "raw_content",
            "is_published",
            "is_authorized",
            "is_test",
        }
        updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if not updates:
            return DocumentSyncRepository.get_document(document_id)

        if "institution" in updates:
            updates["institution"] = str(updates["institution"]).upper()

        set_clauses = [f"{col} = %s" for col in updates]
        set_clauses.append("updated_at = NOW()")
        values = list(updates.values()) + [document_id]

        sql = f"""
            UPDATE public.rag_documents
            SET {', '.join(set_clauses)}
            WHERE document_id = %s
            RETURNING *;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, values)
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    @staticmethod
    def delete_document(document_id: str) -> Optional[Dict[str, Any]]:
        sql = "DELETE FROM public.rag_documents WHERE document_id = %s RETURNING *;"
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (document_id,))
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    @staticmethod
    def get_document(document_id: str) -> Optional[Dict[str, Any]]:
        sql = """
            SELECT
                d.*,
                (SELECT COUNT(*) FROM public.document_chunks c WHERE c.document_id = d.document_id) AS chunks_count,
                (
                    SELECT status FROM public.document_change_events e
                    WHERE e.document_id = d.document_id
                    ORDER BY e.id DESC LIMIT 1
                ) AS latest_sync_status
            FROM public.rag_documents d
            WHERE d.document_id = %s;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (document_id,))
                row = cur.fetchone()
            return dict(row) if row else None

    @staticmethod
    def get_document_by_hash(content_hash: str) -> Optional[Dict[str, Any]]:
        """Retourne un document existant portant exactement le même hash de contenu."""
        sql = """
            SELECT
                d.*,
                (SELECT COUNT(*) FROM public.document_chunks c WHERE c.document_id = d.document_id) AS chunks_count,
                (
                    SELECT status FROM public.document_change_events e
                    WHERE e.document_id = d.document_id
                    ORDER BY e.id DESC LIMIT 1
                ) AS latest_sync_status
            FROM public.rag_documents d
            WHERE d.content_hash = %s
            ORDER BY d.updated_at DESC, d.created_at DESC
            LIMIT 1;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (content_hash,))
                row = cur.fetchone()
            return dict(row) if row else None

    @staticmethod
    def list_documents(
        *,
        institution: Optional[str] = None,
        is_published: Optional[bool] = None,
        is_authorized: Optional[bool] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        filters = ["1=1"]
        params: List[Any] = []
        if institution:
            filters.append("d.institution = %s")
            params.append(institution.upper())
        if is_published is not None:
            filters.append("d.is_published = %s")
            params.append(is_published)
        if is_authorized is not None:
            filters.append("d.is_authorized = %s")
            params.append(is_authorized)

        params.extend([limit, offset])
        sql = f"""
            SELECT
                d.*,
                (SELECT COUNT(*) FROM public.document_chunks c WHERE c.document_id = d.document_id) AS chunks_count,
                (
                    SELECT status FROM public.document_change_events e
                    WHERE e.document_id = d.document_id
                    ORDER BY e.id DESC LIMIT 1
                ) AS latest_sync_status
            FROM public.rag_documents d
            WHERE {' AND '.join(filters)}
            ORDER BY d.updated_at DESC, d.document_id ASC
            LIMIT %s OFFSET %s;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------------------
    # Vector Chunks & Parents (remplacement atomique sans doublons)
    # ------------------------------------------------------------------
    @staticmethod
    def replace_document_chunks(
        document_id: str,
        chunk_rows: List[tuple],
        parent_rows: Optional[List[tuple]] = None,
    ) -> int:
        """
        Remplace atomiquement les parents et passages d'un document dans une seule transaction.
        Garantit l'absence de doublons lors d'une modification ou d'une relance,
        et supprime les anciens passages devenus obsolètes.
        """
        delete_chunks_sql = "DELETE FROM public.document_chunks WHERE document_id = %s;"
        delete_parents_sql = "DELETE FROM public.parent_chunks WHERE document_id = %s;"
        insert_parent_sql = """
            INSERT INTO public.parent_chunks (
                parent_id, document_id, section_title, parent_text, char_count, word_count
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (parent_id) DO UPDATE SET
                document_id   = EXCLUDED.document_id,
                section_title = EXCLUDED.section_title,
                parent_text   = EXCLUDED.parent_text,
                char_count    = EXCLUDED.char_count,
                word_count    = EXCLUDED.word_count;
        """
        insert_chunk_sql = """
            INSERT INTO public.document_chunks (
                chunk_id, parent_id, document_id, chunk_index, chunk_text, chunk_hash,
                char_count, word_count, embedding_model, is_published, is_authorized, embedding
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (chunk_id) DO UPDATE SET
                parent_id       = EXCLUDED.parent_id,
                document_id     = EXCLUDED.document_id,
                chunk_index     = EXCLUDED.chunk_index,
                chunk_text      = EXCLUDED.chunk_text,
                chunk_hash      = EXCLUDED.chunk_hash,
                char_count      = EXCLUDED.char_count,
                word_count      = EXCLUDED.word_count,
                embedding_model = EXCLUDED.embedding_model,
                is_published    = EXCLUDED.is_published,
                is_authorized   = EXCLUDED.is_authorized,
                embedding       = EXCLUDED.embedding;
        """
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute(delete_chunks_sql, (document_id,))
                cur.execute(delete_parents_sql, (document_id,))
                if parent_rows:
                    cur.executemany(insert_parent_sql, parent_rows)
                if chunk_rows:
                    cur.executemany(insert_chunk_sql, chunk_rows)
            conn.commit()
        return len(chunk_rows)

    @staticmethod
    def ingest_precomputed_document(
        *,
        doc_meta: Dict[str, Any],
        chunk_rows: List[tuple],
        parent_rows: Optional[List[tuple]] = None,
    ) -> int:
        """
        Insère/met à jour un document avec ses parents et chunks pré-calculés dans une transaction atomique
        et marque l'événement CDC généré par le trigger comme 'termine' avant le COMMIT.
        Évite toute course avec le worker en arrière-plan.
        """
        doc_sql = """
            INSERT INTO public.rag_documents (
                document_id, source_document_id, institution, category,
                document_type, document_title, language, source_url,
                file_path, content_hash, raw_content,
                is_published, is_authorized, is_test, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            ON CONFLICT (document_id) DO UPDATE SET
                institution    = EXCLUDED.institution,
                category       = EXCLUDED.category,
                document_type  = EXCLUDED.document_type,
                document_title = EXCLUDED.document_title,
                language       = EXCLUDED.language,
                source_url     = EXCLUDED.source_url,
                file_path      = EXCLUDED.file_path,
                content_hash   = EXCLUDED.content_hash,
                raw_content    = EXCLUDED.raw_content,
                is_published   = EXCLUDED.is_published,
                is_authorized  = EXCLUDED.is_authorized,
                is_test        = EXCLUDED.is_test,
                updated_at     = NOW();
        """
        delete_chunks_sql = "DELETE FROM public.document_chunks WHERE document_id = %s;"
        delete_parents_sql = "DELETE FROM public.parent_chunks WHERE document_id = %s;"
        insert_parent_sql = """
            INSERT INTO public.parent_chunks (
                parent_id, document_id, section_title, parent_text, char_count, word_count
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (parent_id) DO UPDATE SET
                document_id   = EXCLUDED.document_id,
                section_title = EXCLUDED.section_title,
                parent_text   = EXCLUDED.parent_text,
                char_count    = EXCLUDED.char_count,
                word_count    = EXCLUDED.word_count;
        """
        insert_chunk_sql = """
            INSERT INTO public.document_chunks (
                chunk_id, parent_id, document_id, chunk_index, chunk_text, chunk_hash,
                char_count, word_count, embedding_model, is_published, is_authorized, embedding
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (chunk_id) DO UPDATE SET
                parent_id       = EXCLUDED.parent_id,
                document_id     = EXCLUDED.document_id,
                chunk_index     = EXCLUDED.chunk_index,
                chunk_text      = EXCLUDED.chunk_text,
                chunk_hash      = EXCLUDED.chunk_hash,
                char_count      = EXCLUDED.char_count,
                word_count      = EXCLUDED.word_count,
                embedding_model = EXCLUDED.embedding_model,
                is_published    = EXCLUDED.is_published,
                is_authorized   = EXCLUDED.is_authorized,
                embedding       = EXCLUDED.embedding;
        """
        complete_ev_sql = """
            UPDATE public.document_change_events
            SET status           = 'termine',
                chunks_processed = %s,
                started_at       = NOW(),
                completed_at     = NOW(),
                updated_at       = NOW()
            WHERE document_id = %s AND status = 'en_attente';
        """
        doc_id = doc_meta["document_id"]
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    doc_sql,
                    (
                        doc_id,
                        doc_meta.get("source_document_id"),
                        str(doc_meta["institution"]).upper(),
                        doc_meta.get("category", "documents"),
                        doc_meta.get("document_type", "Autre / Général"),
                        doc_meta["document_title"],
                        doc_meta.get("language", "fr"),
                        doc_meta.get("source_url", ""),
                        doc_meta.get("file_path", ""),
                        doc_meta.get("content_hash", ""),
                        doc_meta.get("raw_content", ""),
                        bool(doc_meta.get("is_published", True)),
                        bool(doc_meta.get("is_authorized", True)),
                        bool(doc_meta.get("is_test", False)),
                    ),
                )
                cur.execute(delete_chunks_sql, (doc_id,))
                cur.execute(delete_parents_sql, (doc_id,))
                if parent_rows:
                    cur.executemany(insert_parent_sql, parent_rows)
                if chunk_rows:
                    cur.executemany(insert_chunk_sql, chunk_rows)
                cur.execute(complete_ev_sql, (len(chunk_rows), doc_id))
            conn.commit()
        return len(chunk_rows)

    @staticmethod
    def delete_document_chunks(document_id: str) -> int:
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM public.document_chunks WHERE document_id = %s;", (document_id,))
                deleted = cur.rowcount or 0
                cur.execute("DELETE FROM public.parent_chunks WHERE document_id = %s;", (document_id,))
            conn.commit()
        return deleted

    @staticmethod
    def delete_legacy_flat_chunks() -> int:
        """Supprime les anciens chunks plats (sans parent_id) lors du passage au chunking hiérarchique."""
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM public.document_chunks WHERE parent_id IS NULL;")
                deleted = cur.rowcount or 0
            conn.commit()
        return deleted

    @staticmethod
    def count_document_chunks(document_id: Optional[str] = None) -> int:
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                if document_id:
                    cur.execute(
                        "SELECT COUNT(*) FROM public.document_chunks WHERE document_id = %s;",
                        (document_id,),
                    )
                else:
                    cur.execute("SELECT COUNT(*) FROM public.document_chunks;")
                return int(cur.fetchone()[0])

    # ------------------------------------------------------------------
    # Change Events Queue & Audit Log (en_attente, en_cours, termine, echoue)
    # ------------------------------------------------------------------
    @staticmethod
    def claim_next_pending_event() -> Optional[Dict[str, Any]]:
        """Verrouille et réclame le prochain événement 'en_attente' (FOR UPDATE SKIP LOCKED)."""
        sql = """
            WITH next_ev AS (
                SELECT id
                FROM public.document_change_events
                WHERE status = 'en_attente'
                ORDER BY id ASC
                LIMIT 1
                FOR UPDATE SKIP LOCKED
            )
            UPDATE public.document_change_events e
            SET status       = 'en_cours',
                started_at   = NOW(),
                updated_at   = NOW(),
                error_message = NULL
            FROM next_ev
            WHERE e.id = next_ev.id
            RETURNING e.*;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    @staticmethod
    def mark_event_completed(event_id: int, chunks_processed: int = 0) -> Optional[Dict[str, Any]]:
        sql = """
            UPDATE public.document_change_events
            SET status           = 'termine',
                chunks_processed = %s,
                error_message    = NULL,
                completed_at     = NOW(),
                updated_at       = NOW()
            WHERE id = %s
            RETURNING *;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (chunks_processed, event_id))
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    @staticmethod
    def mark_event_failed(event_id: int, error_message: str) -> Optional[Dict[str, Any]]:
        sql = """
            UPDATE public.document_change_events
            SET status        = 'echoue',
                error_message = %s,
                completed_at  = NOW(),
                updated_at    = NOW()
            WHERE id = %s
            RETURNING *;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (error_message[:2000], event_id))
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    @staticmethod
    def recover_stale_events() -> int:
        """Remet en file d'attente les traitements restés en 'en_cours' après arrêt brutal."""
        sql = """
            UPDATE public.document_change_events
            SET status     = 'en_attente',
                started_at = NULL,
                updated_at = NOW()
            WHERE status = 'en_cours';
        """
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                count = cur.rowcount or 0
            conn.commit()
        return count

    @staticmethod
    def retry_failed_event(event_id: int) -> Optional[Dict[str, Any]]:
        """Relance un événement en statut 'echoue' sans créer de doublon d'événement."""
        sql = """
            UPDATE public.document_change_events
            SET status        = 'en_attente',
                retry_count   = retry_count + 1,
                error_message = NULL,
                started_at    = NULL,
                completed_at  = NULL,
                updated_at    = NOW()
            WHERE id = %s AND status = 'echoue'
            RETURNING *;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (event_id,))
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    @staticmethod
    def retry_all_failed_events() -> List[Dict[str, Any]]:
        """Relance tous les traitements échoués."""
        sql = """
            UPDATE public.document_change_events
            SET status        = 'en_attente',
                retry_count   = retry_count + 1,
                error_message = NULL,
                started_at    = NULL,
                completed_at  = NULL,
                updated_at    = NOW()
            WHERE status = 'echoue'
            RETURNING *;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                rows = cur.fetchall()
            conn.commit()
            return [dict(r) for r in rows]

    @staticmethod
    def get_change_event(event_id: int) -> Optional[Dict[str, Any]]:
        sql = "SELECT * FROM public.document_change_events WHERE id = %s;"
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (event_id,))
                row = cur.fetchone()
            return dict(row) if row else None

    @staticmethod
    def list_change_events(
        *,
        status: Optional[str] = None,
        operation: Optional[str] = None,
        document_id: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        filters = ["1=1"]
        params: List[Any] = []
        if status:
            filters.append("status = %s")
            params.append(status)
        if operation:
            filters.append("operation = %s")
            params.append(operation)
        if document_id:
            filters.append("document_id = %s")
            params.append(document_id)
        params.extend([limit, offset])

        sql = f"""
            SELECT *
            FROM public.document_change_events
            WHERE {' AND '.join(filters)}
            ORDER BY id DESC
            LIMIT %s OFFSET %s;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return [dict(r) for r in cur.fetchall()]

    @staticmethod
    def get_event_status_counts() -> Dict[str, int]:
        counts = {"en_attente": 0, "en_cours": 0, "termine": 0, "echoue": 0}
        sql = "SELECT status, COUNT(*) FROM public.document_change_events GROUP BY status;"
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                for st, cnt in cur.fetchall():
                    counts[st] = int(cnt)
        return counts

    # ------------------------------------------------------------------
    # Recherche sémantique hiérarchique pgvector (publiés & autorisés uniquement)
    # ------------------------------------------------------------------
    @staticmethod
    def search_authorized_chunks(
        query_vec: List[float],
        *,
        top_k: int = 5,
        institution: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        filters = ["1=1"]
        params: List[Any] = [query_vec]
        if institution:
            filters.append("d.institution = %s")
            params.append(institution.upper())

        candidate_limit = max(top_k * 4, 20)
        params.extend([query_vec, candidate_limit])

        sql = f"""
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
                1 - (c.embedding <=> %s::vector) AS similarity,
                c.chunk_text AS matched_child_text,
                COALESCE(p.parent_text, c.chunk_text) AS chunk_text
            FROM public.document_chunks c
            INNER JOIN public.rag_documents d ON c.document_id = d.document_id
            LEFT JOIN public.parent_chunks p ON c.parent_id = p.parent_id
            WHERE c.is_published = TRUE
              AND c.is_authorized = TRUE
              AND d.is_published = TRUE
              AND d.is_authorized = TRUE
              AND {' AND '.join(filters)}
            ORDER BY c.embedding <=> %s::vector
            LIMIT %s;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL hnsw.iterative_scan = strict_order;")
                cur.execute(sql, params)
                raw_rows = [dict(r) for r in cur.fetchall()]
            conn.commit()

        # Déduplication par parent_id (conserve le meilleur score cosinus)
        unique_results: List[Dict[str, Any]] = []
        seen_parents = set()
        for row in raw_rows:
            dedup_key = row.get("parent_id") or row["chunk_id"]
            if dedup_key in seen_parents:
                continue
            seen_parents.add(dedup_key)
            unique_results.append(row)
            if len(unique_results) >= top_k:
                break
        return unique_results

    # ------------------------------------------------------------------
    # Pipeline Jobs tracking
    # ------------------------------------------------------------------
    @staticmethod
    def create_pipeline_job(job_id: str, job_type: str, params: Dict[str, Any]) -> Dict[str, Any]:
        sql = """
            INSERT INTO public.pipeline_jobs (job_id, job_type, status, params)
            VALUES (%s, %s, 'en_attente', %s::jsonb)
            RETURNING *;
        """
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (job_id, job_type, json.dumps(params)))
                row = cur.fetchone()
            conn.commit()
            return dict(row)

    @staticmethod
    def update_pipeline_job(
        job_id: str,
        *,
        status: str,
        result: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        sql = """
            UPDATE public.pipeline_jobs
            SET status        = %s,
                result        = COALESCE(%s::jsonb, result),
                error_message = %s,
                started_at    = CASE WHEN %s = 'en_cours' AND started_at IS NULL THEN NOW() ELSE started_at END,
                completed_at  = CASE WHEN %s IN ('termine', 'echoue') THEN NOW() ELSE completed_at END
            WHERE job_id = %s
            RETURNING *;
        """
        res_json = json.dumps(result) if result is not None else None
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (status, res_json, error_message, status, status, job_id))
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    @staticmethod
    def get_pipeline_job(job_id: str) -> Optional[Dict[str, Any]]:
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM public.pipeline_jobs WHERE job_id = %s;", (job_id,))
                row = cur.fetchone()
            return dict(row) if row else None

    @staticmethod
    def list_pipeline_jobs(limit: int = 50) -> List[Dict[str, Any]]:
        with db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM public.pipeline_jobs ORDER BY created_at DESC LIMIT %s;",
                    (limit,),
                )
                return [dict(r) for r in cur.fetchall()]


repository = DocumentSyncRepository()
