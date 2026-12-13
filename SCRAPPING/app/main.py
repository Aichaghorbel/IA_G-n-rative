"""Point d'entrée FastAPI du microservice Scraper & Synchronisation Vectorielle."""

import logging
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI

from app.api.routes import router as api_router
from app.config import settings
from app.db.connection import db_connection, ensure_schema
from app.db.repository import repository
from app.pipeline.embedder import embedder
from app.worker.sync_worker import sync_worker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("smartcampus.scraper")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_schema()
    logger.info("Schéma PostgreSQL RAG & CDC vérifié.")
    if settings.WORKER_ENABLED:
        sync_worker.start()

    def _preload_embedder() -> None:
        try:
            embedder.get_model()
            logger.info("Modèle d'embedding '%s' préchargé.", settings.EMBEDDING_MODEL)
        except Exception as exc:
            logger.warning("Préchargement du modèle d'embedding différé: %s", exc)

    threading.Thread(target=_preload_embedder, name="rag-embedder-preload", daemon=True).start()
    yield
    sync_worker.stop()


app = FastAPI(
    title=settings.APP_NAME,
    description=(
        "Microservice autonome de scraping, extraction/OCR, prétraitement, "
        "chunking, génération d'embeddings et synchronisation automatique PostgreSQL -> pgvector."
    ),
    version=settings.APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.include_router(api_router, prefix=settings.API_V1_STR)


@app.get("/", tags=["Santé"])
def root():
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "docs": "/docs",
        "health": "/health",
        "api_prefix": settings.API_V1_STR,
    }


@app.get("/health", tags=["Santé"])
def health():
    db_ok = False
    pgvector_ok = False
    docs_count = 0
    chunks_count = 0
    event_counts = {}
    try:
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1;")
                db_ok = cur.fetchone()[0] == 1
                cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector';")
                pgvector_ok = cur.fetchone() is not None
                cur.execute("SELECT COUNT(*) FROM public.rag_documents;")
                docs_count = int(cur.fetchone()[0])
                cur.execute("SELECT COUNT(*) FROM public.document_chunks;")
                chunks_count = int(cur.fetchone()[0])
        event_counts = repository.get_event_status_counts()
    except Exception as exc:
        logger.warning("Health check DB error: %s", exc)

    return {
        "status": "healthy" if (db_ok and pgvector_ok) else "degraded",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": "connected" if db_ok else "disconnected",
        "pgvector_enabled": pgvector_ok,
        "worker_running": sync_worker.is_running(),
        "worker_last_error": sync_worker.last_error,
        "events_processed_session": sync_worker.events_processed_total,
        "documents_count": docs_count,
        "chunks_count": chunks_count,
        "sync_queue_counts": event_counts,
        "embedding_model": settings.EMBEDDING_MODEL,
        "embedding_model_loaded": embedder.is_loaded(),
    }
