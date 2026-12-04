"""Shared PostgreSQL + pgvector connection, schema setup, and secure search helpers."""

import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import psycopg
from pgvector.psycopg import register_vector

DEFAULT_MODEL_NAME = "intfloat/multilingual-e5-small"
INIT_SQL_PATH = Path(__file__).parent / "sql" / "init.sql"


def get_dsn() -> str:
    """Build PostgreSQL connection DSN from environment variables with local Docker defaults."""
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]

    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    user = os.getenv("POSTGRES_USER", "smartcampus")
    password = os.getenv("POSTGRES_PASSWORD", "smartcampus_pass")
    dbname = os.getenv("POSTGRES_DB", "smartcampus_db")
    return f"postgresql://{user}:{password}@{host}:{port}/{dbname}"


def get_connection() -> psycopg.Connection:
    """Open a PostgreSQL connection with the pgvector type adapter registered."""
    conn = psycopg.connect(get_dsn())
    # Ensure vector extension exists before registering adapter on fresh databases
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
    conn.commit()
    register_vector(conn)
    return conn


def ensure_schema(conn: psycopg.Connection) -> None:
    """Apply sql/init.sql idempotently so tables, indexes, and views always exist."""
    sql_script = INIT_SQL_PATH.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql_script)
    conn.commit()


def encode_query(model: Any, query_text: str) -> List[float]:
    """Encode a user search query using the E5 'query: ' prefix and L2 normalization."""
    vector = model.encode(
        f"query: {query_text}",
        normalize_embeddings=True,
    )
    return vector.tolist()


def encode_passage(model: Any, passage_text: str) -> List[float]:
    """Encode a document chunk using the E5 'passage: ' prefix and L2 normalization."""
    vector = model.encode(
        f"passage: {passage_text}",
        normalize_embeddings=True,
    )
    return vector.tolist()


def search_authorized_chunks(
    conn: psycopg.Connection,
    model: Any,
    query_text: str,
    top_k: int = 5,
    institution: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Search semantic passages strictly restricted to published AND authorized documents.
    Uses pgvector 0.8+ HNSW iterative scan so restrictive WHERE filters still return up to top_k rows.
    """
    query_vec = encode_query(model, query_text)

    filters = ["1=1"]
    params: List[Any] = [query_vec]

    if institution:
        filters.append("d.institution = %s")
        params.append(institution.upper())

    params.extend([query_vec, top_k])
    where_clause = " AND ".join(filters)

    sql = f"""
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
            1 - (c.embedding <=> %s::vector) AS similarity,
            c.chunk_text
        FROM document_chunks c
        INNER JOIN documents d ON c.document_id = d.document_id
        WHERE c.is_published = TRUE
          AND c.is_authorized = TRUE
          AND d.is_published = TRUE
          AND d.is_authorized = TRUE
          AND {where_clause}
        ORDER BY c.embedding <=> %s::vector
        LIMIT %s;
    """

    with conn.cursor() as cur:
        # pgvector 0.8+ iterative scan ensures filtered HNSW queries return complete top_k results
        cur.execute("SET LOCAL hnsw.iterative_scan = strict_order;")
        cur.execute(sql, params)
        columns = [desc.name for desc in cur.description]
        rows = [dict(zip(columns, row)) for row in cur.fetchall()]
    conn.commit()
    return rows
