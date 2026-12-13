"""
Endpoints dédiés à l'interaction directe avec le modèle LLM (Qwen 2.5 7B via Ollama).

- POST /api/v1/llm/chat   : envoie une question avec contexte mémoire US-006 et garde-fous officiels.
- GET  /api/v1/llm/health : état du serveur LLM et configuration publique (aucune clé exposée).
"""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.api.deps import VisitorSession, chat_access, get_db, require_roles
from app.api.ownership import get_candidat_of
from app.core.rbac import Role
from app.models.visitor_session import VisitorSession as VisitorSessionModel
from app.schemas.llm import LLMChatRequest, LLMChatResponse, LLMHealthResponse
from app.services.conversation_service import conversation_service
from app.services.document_service import document_service
from app.services.llm_service import llm_service
from app.services.session_memory_service import session_memory_service

router = APIRouter()


def _resolve_visitor_session(db: Session, principal) -> Optional[VisitorSessionModel]:
    role = Role.normalize(principal.role)
    if isinstance(principal, VisitorSession) and principal.session_id:
        try:
            return db.get(VisitorSessionModel, uuid.UUID(principal.session_id))
        except ValueError:
            return None
    if role == Role.CANDIDAT:
        candidat = get_candidat_of(db, principal)
        if candidat and candidat.visiteur_id:
            return (
                db.query(VisitorSessionModel)
                .filter(VisitorSessionModel.candidate_id == candidat.id)
                .order_by(VisitorSessionModel.last_seen_at.desc())
                .first()
            )
    return None


@router.post(
    "/chat",
    response_model=LLMChatResponse,
    summary="Envoyer une question au LLM (avec mémoire de session US-006)",
    description="Transmet la question et l'historique récent de la session au modèle LLM configuré "
                "avec garde-fous anti-hallucination administrative. Renvoie 503/504 si le LLM est indisponible ou lent.",
)
def llm_chat(
    data: LLMChatRequest,
    accept_language: Optional[str] = Header(default=None, alias="Accept-Language"),
    principal=Depends(chat_access("Visiteur", "Candidat")),
    db: Session = Depends(get_db),
):
    visitor_session = _resolve_visitor_session(db, principal)
    session_context = (
        session_memory_service.get_context(db, visitor_session)
        if visitor_session is not None
        else {"profile": {}, "messages": []}
    )
    official_context, verified_sources = llm_service.get_official_formations_context(db)
    session_lang = (session_context.get("profile") or {}).get("langue")
    lang = conversation_service.detect_language(
        data.message,
        preferred_language=accept_language or session_lang,
    )

    rag_query, etab_filter = conversation_service.build_rag_query(data.message, session_context)
    rag_top_k = conversation_service.compute_rag_top_k(data.message)
    try:
        retrieved_passages = document_service.semantic_search(
            db=db,
            query=rag_query,
            etablissement=etab_filter,
            top_k=rag_top_k,
        )
    except Exception:
        retrieved_passages = []

    for p in retrieved_passages:
        if p.title and p.title not in verified_sources:
            verified_sources.append(p.title)

    result = llm_service.generate_reply(
        user_message=data.message,
        session_context=session_context,
        official_context=official_context,
        retrieved_passages=retrieved_passages,
        language=lang,
        temperature=data.temperature,
        max_tokens=data.max_tokens,
    )

    updated_profile = dict(session_context.get("profile") or {})
    if visitor_session is not None:
        session_memory_service.add_message(db, visitor_session, "user", data.message)
        session_memory_service.add_message(db, visitor_session, "assistant", result.content)
        facts = conversation_service.extract_profile_facts(data.message, lang)
        if facts:
            updated_profile = session_memory_service.update_profile(db, visitor_session, facts)

    return LLMChatResponse(
        response=result.content,
        model=result.model,
        provider=result.provider,
        session_id=str(visitor_session.id) if visitor_session else None,
        context_messages_used=result.context_messages_used,
        latency_ms=result.latency_ms,
        language_detected=lang,
        profile=updated_profile,
        verified_sources=verified_sources,
        created_at=datetime.now(timezone.utc),
    )


@router.get(
    "/health",
    response_model=LLMHealthResponse,
    summary="État de santé du service LLM",
    description="Vérifie la disponibilité d'Ollama et du modèle configuré sans exposer de clé d'accès.",
)
def llm_health(
    _principal=Depends(require_roles("Visiteur", "Candidat", "Enseignant", "Administrateur")),
):
    return LLMHealthResponse(**llm_service.health_check())
