"""Connexion PostgreSQL + pgvector et initialisation idempotente du schéma."""

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from app.config import settings

SCHEMA_SQL_PATH = Path(__file__).parent / "schema.sql"


def get_connection(*, dict_rows: bool = False) -> psycopg.Connection:
    """Ouvre une connexion PostgreSQL avec l'adaptateur pgvector enregistré."""
    kwargs = {"row_factory": dict_row} if dict_rows else {}
    conn = psycopg.connect(settings.get_dsn(), **kwargs)
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
    conn.commit()
    register_vector(conn)
    return conn


@contextmanager
def db_connection(*, dict_rows: bool = True) -> Iterator[psycopg.Connection]:
    """Gestionnaire de contexte sécurisé pour les connexions PostgreSQL."""
    conn = get_connection(dict_rows=dict_rows)
    try:
        yield conn
    finally:
        conn.close()


def ensure_schema() -> None:
    """Applique app/db/schema.sql de manière idempotente."""
    sql_script = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    with db_connection(dict_rows=False) as conn:
        with conn.cursor() as cur:
            cur.execute(sql_script)
        conn.commit()
