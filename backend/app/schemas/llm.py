from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class LLMChatRequest(BaseModel):
    """Requête d'envoi d'une question utilisateur au service LLM."""
    message: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Question ou message de l'utilisateur (français, tunisien ou Arabizi)",
    )
    temperature: Optional[float] = Field(
        None, ge=0.0, le=1.5, description="Température de génération (optionnelle)"
    )
    max_tokens: Optional[int] = Field(
        None, ge=32, le=2048, description="Nombre maximal de tokens générés (optionnel)"
    )


class LLMChatResponse(BaseModel):
    """Réponse structurée générée par le modèle LLM connecté à la mémoire de session."""
    response: str
    model: str
    provider: str
    session_id: Optional[str] = None
    context_messages_used: int = 0
    latency_ms: int = 0
    language_detected: str = "fr"
    profile: Dict[str, Any] = {}
    verified_sources: List[str] = []
    created_at: datetime


class LLMHealthResponse(BaseModel):
    """État de santé et configuration publique (sans secrets) du service LLM."""
    status: str  # healthy | degraded | unavailable
    provider: str
    model: str
    model_available: bool = False
    api_key_configured: bool = False
    timeout_seconds: float
    latency_ms: Optional[float] = None
    detail: Optional[str] = None
