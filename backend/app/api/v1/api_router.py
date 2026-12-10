from fastapi import APIRouter
from app.api.v1.endpoints import (
    admin,
    appointments,
    auth,
    candidates,
    conversations,
    documents,
    formations,
    llm,
    notifications,
    preregistrations,
    qcm,
    recommendations,
    stats,
    sessions,
    session_link,
)

api_router = APIRouter()

# Routes conformes à la spécification et au diagramme de classes
api_router.include_router(auth.router, prefix="/auth", tags=["Authentification & Comptes"])
api_router.include_router(formations.router, prefix="/formations", tags=["Formations & Programmes"])
api_router.include_router(candidates.router, prefix="/candidates", tags=["Candidats & Profils"])
api_router.include_router(preregistrations.router, prefix="/preregistrations", tags=["Préinscriptions"])
api_router.include_router(conversations.router, prefix="/conversations", tags=["Conversations & IA Multimodale"])
api_router.include_router(llm.router, prefix="/llm", tags=["LLM & Génération Conversationnelle"])
api_router.include_router(documents.router, prefix="/documents", tags=["Documents & Corpus RAG"])
api_router.include_router(recommendations.router, prefix="/recommendations", tags=["Recommandations de Parcours"])
api_router.include_router(qcm.router, prefix="/qcm", tags=["QCM Adaptatif"])
api_router.include_router(appointments.router, prefix="/appointments", tags=["Rendez-vous & Entretiens"])
api_router.include_router(notifications.router, tags=["Notifications & Emails"])
api_router.include_router(stats.router, prefix="/stats", tags=["Statistiques & Décision"])
api_router.include_router(admin.router, prefix="/admin", tags=["Administration & Supervision"])
api_router.include_router(sessions.router, tags=["Sessions Visiteurs & Mémoire"])
api_router.include_router(session_link.router, prefix="/auth/session-link", tags=["Sessions Visiteurs & Mémoire"])
