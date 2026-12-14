import time
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.api.deps import PaginationQuery, get_db, require_roles
from app.core.config import settings
from app.core.observability import get_logs, get_metrics
from app.models.qcm import Preinscription, QCM
from app.models.user import User
from app.models.visitor_session import VisitorSession
from app.schemas.admin import (
    AgentDetailStatus,
    AgentSupervisionResponse,
    LogEntryResponse,
    TechMetricsResponse,
)
from app.services.llm_service import llm_service

router = APIRouter()


def _db_audit_logs(db: Session, limit: int = 20) -> List[dict]:
    """Construit des entrées d'audit réelles depuis PostgreSQL en complément du buffer mémoire."""
    entries: List[dict] = []

    try:
        events = db.execute(
            text(
                "SELECT id, event_type, source_document_id, status, created_at "
                "FROM document_change_events ORDER BY id DESC LIMIT :lim"
            ),
            {"lim": limit},
        ).fetchall()
        for ev_id, ev_type, src_id, ev_status, created_at in events:
            entries.append(
                {
                    "id": f"db_doc_{ev_id}",
                    "timestamp": created_at or datetime.now(timezone.utc),
                    "level": "INFO",
                    "service": "rag",
                    "message": f"Événement corpus '{ev_type}' sur document {src_id} ({ev_status})",
                    "request_id": None,
                }
            )
    except Exception:
        pass

    users = (
        db.query(User)
        .filter(User.last_login_at.isnot(None))
        .order_by(User.last_login_at.desc())
        .limit(limit)
        .all()
    )
    for u in users:
        entries.append(
            {
                "id": f"db_auth_{u.id}",
                "timestamp": u.last_login_at or datetime.now(timezone.utc),
                "level": "INFO",
                "service": "auth",
                "message": f"Connexion enregistrée ({u.role}) : {u.email}",
                "request_id": None,
            }
        )

    qcms = (
        db.query(QCM)
        .filter(QCM.score.isnot(None))
        .order_by(QCM.id.desc())
        .limit(limit)
        .all()
    )
    for q in qcms:
        dt = (
            datetime.combine(q.datePassation, datetime.min.time(), tzinfo=timezone.utc)
            if q.datePassation
            else datetime.now(timezone.utc)
        )
        entries.append(
            {
                "id": f"db_qcm_{q.id}",
                "timestamp": dt,
                "level": "INFO",
                "service": "api",
                "message": f"QCM #{q.id} évalué : score {q.score}% ({q.niveau or 'N/A'})",
                "request_id": None,
            }
        )

    entries.sort(
        key=lambda item: item["timestamp"].replace(tzinfo=timezone.utc)
        if getattr(item["timestamp"], "tzinfo", None) is None
        else item["timestamp"],
        reverse=True,
    )
    return entries


@router.get(
    "/logs",
    response_model=List[LogEntryResponse],
    summary="Journaux système et d'erreurs (Admin)",
    description="Liste paginée des journaux réels (mémoire + événements base). Strictement réservé à l'Administrateur.",
)
def get_system_logs(
    response: Response,
    level: Optional[str] = Query(None, description="INFO, WARNING, ERROR"),
    service: Optional[str] = Query(None, description="auth, rag, llm, whisper, appointment, admin, api"),
    pagination: PaginationQuery = Depends(),
    admin=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    level_filter = level.upper() if isinstance(level, str) and level.strip() else None
    service_filter = service.lower() if isinstance(service, str) and service.strip() else None

    mem_items, mem_total = get_logs(
        level=level_filter,
        service=service_filter,
        offset=pagination.offset,
        limit=pagination.limit,
    )

    if mem_items:
        response.headers["X-Total-Count"] = str(mem_total)
        return [LogEntryResponse(**item) for item in mem_items]

    db_items = _db_audit_logs(db, limit=max(pagination.limit + pagination.offset, 20))
    if level_filter:
        db_items = [item for item in db_items if item["level"] == level_filter]
    if service_filter:
        db_items = [item for item in db_items if item["service"] == service_filter]

    response.headers["X-Total-Count"] = str(len(db_items))
    sliced = db_items[pagination.offset : pagination.offset + pagination.limit]
    return [LogEntryResponse(**item) for item in sliced]


@router.get(
    "/agents/status",
    response_model=AgentSupervisionResponse,
    summary="Supervision des agents IA (Admin)",
    description="Statut réel des agents IA (LLM, RAG, Whisper) : disponibilité, latence et modèle configuré.",
)
def get_agents_status(
    admin=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    llm_health = llm_service.health_check()

    rag_start = time.perf_counter()
    try:
        chunk_count = db.execute(
            text("SELECT count(*) FROM document_chunks WHERE is_published = true AND is_authorized = true")
        ).scalar() or 0
        rag_latency_ms = round((time.perf_counter() - rag_start) * 1000, 1)
        rag_status = "healthy" if chunk_count > 0 else "degraded"
    except Exception:
        rag_latency_ms = round((time.perf_counter() - rag_start) * 1000, 1)
        rag_status = "unavailable"

    whisper_start = time.perf_counter()
    try:
        import faster_whisper  # noqa: F401
        whisper_status = "healthy"
    except Exception:
        whisper_status = "degraded"
    whisper_latency_ms = round((time.perf_counter() - whisper_start) * 1000, 1)

    return AgentSupervisionResponse(
        llm=AgentDetailStatus(
            status=llm_health["status"],
            latency_ms=llm_health["latency_ms"] or 0.0,
            queue_length=0,
            model_name=settings.LLM_MODEL,
        ),
        rag=AgentDetailStatus(
            status=rag_status,
            latency_ms=rag_latency_ms,
            queue_length=0,
            model_name=settings.EMBEDDING_MODEL,
        ),
        whisper=AgentDetailStatus(
            status=whisper_status,
            latency_ms=whisper_latency_ms,
            queue_length=0,
            model_name=settings.WHISPER_MODEL,
        ),
        timestamp=now,
    )


@router.get(
    "/metrics",
    response_model=TechMetricsResponse,
    summary="Métriques techniques de la plateforme (Admin)",
    description="Métriques techniques réelles du processus FastAPI et des sessions actives.",
)
def get_technical_metrics(
    admin=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    metrics = get_metrics()
    try:
        db_active_sessions = (
            db.query(VisitorSession)
            .filter(VisitorSession.expires_at > datetime.now(timezone.utc).replace(tzinfo=None))
            .count()
        )
        metrics["active_sessions"] = max(int(metrics.get("active_sessions", 0)), db_active_sessions)
    except Exception:
        pass
    return TechMetricsResponse(**metrics)
