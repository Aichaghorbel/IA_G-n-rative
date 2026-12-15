"""
Service de communication avec le modèle LLM (Ollama / Qwen2.5:7b / OpenAI-compatible).

Garanties :
- Protection des clés d'accès : `LLM_API_KEY` (SecretStr) n'est jamais journalisée ni exposée.
- Gestion stricte des timeouts et erreurs réseau (503 LLM_001/LLM_003, 504 LLM_002, 502 LLM_004/LLM_005).
- Connexion à la mémoire temporaire de session (US-006) : profil + messages récents.
- Garde-fous stricts : interdit de présenter des informations administratives non vérifiées comme officielles.
"""
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import (
    LLMAuthException,
    LLMInvalidResponseException,
    LLMOverloadedException,
    LLMTimeoutException,
    LLMUnavailableException,
)
from app.core.observability import log_event
from app.models.formation import Formation

#Prompt de garde-fou :
OFFICIAL_GUARDRAIL_PROMPT = """Tu es SmartCampus AI, l'assistant officiel d'orientation universitaire pour l'IIT (Institut International de Technologie) et l'ISB (International School of Business) de l'UNA Sfax (Tunisie).

RÈGLES IMPÉRATIVES DE FIABILITÉ ET DE SÉCURITÉ :
1. RÉPONDS UNIQUEMENT À PARTIR DES INFORMATIONS VÉRIFIÉES fournies ci-dessous (catalogue officiel des formations et passages documentaires retrouvés). NE JAMAIS INVENTER NI PRÉSENTER COMME OFFICIELLES des informations administratives non vérifiées (seuils de moyenne, frais exacts non fournis, dates limites d'inscription, montants de bourses, règlements internes ou statistiques absents des sources vérifiées), et inclus tous les éléments pertinents présents dans ces passages sans en omettre.
2. Cite naturellement le nom du document ou de la source officielle utilisée lorsque tu t'appuies sur les passages retrouvés.
3. Si une information administrative demandée n'apparaît pas dans les informations vérifiées fournies, indique clairement : « Cette information administrative n'est pas confirmée dans les données officielles actuellement disponibles ; veuillez la vérifier auprès du service des admissions IIT/ISB (contact@smartcampus.tn). »
4. Si la question de l'utilisateur est ambiguë ou incomplète (niveau scolaire inconnu, établissement non précisé, hésitation entre filières), pose 1 ou 2 questions courtes et ciblées pour clarifier son besoin avant de recommander un parcours.
5. Appuie-toi sur l'historique récent de la conversation et le profil mémorisé pour assurer la continuité des échanges et répondre naturellement aux questions de suivi.
6. Réponds dans la langue de l'utilisateur (français par défaut, ou dialecte tunisien / Arabizi s'il écrit ainsi), de manière claire, structurée, concise et sans répétitions."""


@dataclass
class LLMGenerationResult:
    content: str
    model: str
    provider: str
    latency_ms: int
    context_messages_used: int
    usage: Dict[str, Any]


class LLMService:
    @staticmethod
    def _chat_completions_url() -> str:
        base = settings.LLM_API_BASE.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    @staticmethod
    def _ollama_tags_url() -> str:
        base = settings.LLM_API_BASE.rstrip("/")
        if base.endswith("/v1"):
            base = base[:-3]
        return f"{base}/api/tags"

    @staticmethod
    def _build_headers() -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = settings.get_llm_api_key_value()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    @staticmethod
    def get_official_formations_context(db: Session, limit: int = 8) -> tuple[str, List[str]]:
        """Charge un résumé concis des formations officielles publiées en base."""
        try:
            rows = (
                db.query(Formation)
                .filter(Formation.statut_publication == "publie")
                .order_by(Formation.id.asc())
                .limit(limit)
                .all()
            )
        except Exception:
            return "", []

        if not rows:
            return "", []

        lines = []
        titles = []
        for f in rows:
            titles.append(f"{f.universite} - {f.nom}")
            parts = [f"- [{f.universite}] {f.nom} (durée : {f.duree} ans)"]
            if f.prerequis:
                parts.append(f"  Prérequis : {f.prerequis}")
            if f.conditionsAdmission:
                parts.append(f"  Conditions : {f.conditionsAdmission}")
            if getattr(f, "tarifs", None):
                tarif_strs = [
                    f"{t.type}: {t.montant_9mois} {t.devise}/9 mois ({t.Annee})"
                    for t in f.tarifs
                ]
                if tarif_strs:
                    parts.append("  Tarifs : " + " ; ".join(tarif_strs))
            if getattr(f, "equivalences", None):
                eq_strs = [
                    f"{eq.formation_Origine} -> {eq.desciption} ({eq.conditions})"
                    for eq in f.equivalences
                ]
                if eq_strs:
                    parts.append("  Équivalences : " + " ; ".join(eq_strs))
            if f.debouches:
                parts.append(f"  Débouchés : {f.debouches}")
            lines.append("\n".join(parts))
        return "\n".join(lines), titles

#2. Associer question du candidat + contexte de conversation + passages retrouvés
    @staticmethod
    def build_messages(
        user_message: str,
        session_context: Optional[Dict[str, Any]] = None,
        official_context: Optional[str] = None,
        retrieved_passages: Optional[List[Any]] = None,
        language: Optional[str] = None,
    ) -> tuple[List[Dict[str, str]], int]:
        """Construit la liste de messages OpenAI-compatible avec garde-fous, profil, passages retrouvés et historique."""
        system_parts = [OFFICIAL_GUARDRAIL_PROMPT]
        lang_map = {
            "fr": "LANGUE DE RÉPONSE OBLIGATOIRE : Réponds en français clair et structuré.",
            "en": "RESPONSE LANGUAGE REQUIREMENT: Always reply in clear, natural English.",
            "ar": "لغة الرد المطلوبة: أجب دائماً باللغة العربية الفصحى بشكل واضح ومنظم.",
            "tn": "LANGUE DE RÉPONSE : Réponds en dialecte tunisien (ou arabe tunisien).",
            "arabizi": "LANGUE DE RÉPONSE : Réponds en Arabizi tunisien.",
        }
        if language and language in lang_map:
            system_parts.append(lang_map[language])
   # 1) Profil mémorisé du candidat 
        profile = (session_context or {}).get("profile") or {}
        if profile:
            profile_lines = [f"- {k}: {v}" for k, v in profile.items() if v]
            if profile_lines:
                system_parts.append("PROFIL MÉMORISÉ DE L'UTILISATEUR (session) :\n" + "\n".join(profile_lines))
# 2) Catalogue officiel des formations vérifiées
        has_verified_data = False
        if official_context and official_context.strip():
            has_verified_data = True
            system_parts.append(
                "DONNÉES OFFICIELLES VÉRIFIÉES (CATALOGUE IIT / ISB) :\n" + official_context.strip()
            )
    # 3) Passages documentaires retrouvés par la recherche sémantique (RAG)
        if retrieved_passages:
            passage_lines: List[str] = []
            for idx, item in enumerate(retrieved_passages, start=1):
                if isinstance(item, dict):
                    title = item.get("title") or "Document officiel"
                    page = item.get("page")
                    score = item.get("score")
                    snippet = (item.get("snippet") or "").strip()
                else:
                    title = getattr(item, "title", None) or "Document officiel"
                    page = getattr(item, "page", None)
                    score = getattr(item, "score", None)
                    snippet = (getattr(item, "snippet", None) or "").strip()
                if not snippet:
                    continue
                meta_parts = [f"Source #{idx}: {title}"]
                if page is not None:
                    meta_parts.append(f"passage {page}")
                if score is not None:
                    meta_parts.append(f"score {score}")
                passage_lines.append(f"- [{' | '.join(meta_parts)}] {snippet}")
            if passage_lines:
                has_verified_data = True
                system_parts.append(
                    "PASSAGES RETROUVÉS (SOURCES OFFICIELLES VÉRIFIÉES — RÉPONDRE UNIQUEMENT À PARTIR DE CES INFORMATIONS) :\n"
                    + "\n".join(passage_lines)
                )

        if not has_verified_data:
            system_parts.append(
                "AUCUNE DONNÉE ADMINISTRATIVE DÉTAILLÉE N'EST FOURNIE EN CONTEXTE : "
                "ne donne ni tarif chiffré ni date limite précise comme officielle."
            )
# Nettoyage et ajout de l'historique de conversation
        messages: List[Dict[str, str]] = [{"role": "system", "content": "\n\n".join(system_parts)}]

        history = list((session_context or {}).get("messages") or [])
        window = max(0, settings.LLM_CONTEXT_WINDOW_MESSAGES)
        if window and len(history) > window:
            history = history[-window:]

        normalized_current = " ".join((user_message or "").strip().lower().split())
        valid_history = 0
        skip_next_assistant = False
        for item in history:
            role = item.get("role")
            content = (item.get("content") or "").strip()
            if skip_next_assistant:
                skip_next_assistant = False
                if role == "assistant":
                    continue
            if role == "user" and " ".join(content.lower().split()) == normalized_current:
                # Évite qu'une régénération ou relance identique ne copie une réponse précédente
                skip_next_assistant = True
                continue
            if role == "assistant" and content.startswith(_FALLBACK_PREFIXES):
                if len(messages) > 1 and messages[-1].get("role") == "user":
                    messages.pop()
                    valid_history = max(0, valid_history - 1)
                continue
            if role in ("user", "assistant") and content:
                messages.append({"role": role, "content": content[: settings.SESSION_MAX_MESSAGE_CHARS]})
                valid_history += 1
    # 4) Historique récent utile de la conversation (fenêtre glissante LLM_CONTEXT_WINDOW_MESSAGES)
    #    en filtrant les doublons et anciens messages de fallback

    # 5) Question actuelle du candidat
        messages.append({"role": "user", "content": user_message.strip()[: settings.SESSION_MAX_MESSAGE_CHARS]})
        return messages, valid_history
# 4. Transmission réseau au LLM
    @staticmethod
    def generate_reply(
        user_message: str,
        *,
        session_context: Optional[Dict[str, Any]] = None,
        official_context: Optional[str] = None,
        retrieved_passages: Optional[List[Any]] = None,
        language: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        transport: Optional[httpx.BaseTransport] = None,
    ) -> LLMGenerationResult:
        """
        Envoie la requête au serveur LLM configuré (Ollama / OpenAI-compatible) et retourne la réponse.
        Lève des exceptions métier typées en cas d'erreur réseau, timeout, auth ou réponse invalide.
        """
        messages, context_used = LLMService.build_messages(
            user_message=user_message,
            session_context=session_context,
            official_context=official_context,
            retrieved_passages=retrieved_passages,
            language=language,
        )

        payload = {
            "model": settings.LLM_MODEL,
            "messages": messages,
            "temperature": settings.LLM_TEMPERATURE if temperature is None else temperature,
            "max_tokens": settings.LLM_MAX_TOKENS if max_tokens is None else max_tokens,
            "stream": False,
        }

        timeout = httpx.Timeout(
            timeout=settings.LLM_TIMEOUT_SECONDS,
            connect=settings.LLM_CONNECT_TIMEOUT_SECONDS,
        )

        started = time.perf_counter()
        try:
            with httpx.Client(timeout=timeout, transport=transport) as client:
                resp = client.post(
                    LLMService._chat_completions_url(),
                    headers=LLMService._build_headers(),
                    json=payload,
                )
        except httpx.TimeoutException:
            log_event("ERROR", "llm", f"Timeout LLM après {settings.LLM_TIMEOUT_SECONDS}s (modèle={settings.LLM_MODEL})")
            raise LLMTimeoutException()
        except httpx.RequestError as exc:
            log_event("ERROR", "llm", f"Connexion LLM impossible ({type(exc).__name__})")
            raise LLMUnavailableException()

        elapsed_ms = int((time.perf_counter() - started) * 1000)

        if resp.status_code in (401, 403):
            log_event("ERROR", "llm", f"Accès refusé par le fournisseur LLM (HTTP {resp.status_code})")
            raise LLMAuthException()
        if resp.status_code == 429 or resp.status_code >= 500:
            log_event("ERROR", "llm", f"Fournisseur LLM indisponible/saturé (HTTP {resp.status_code})")
            raise LLMOverloadedException()
        if resp.status_code >= 400:
            log_event("WARNING", "llm", f"Réponse HTTP inattendue du LLM ({resp.status_code})")
            raise LLMInvalidResponseException()

        try:
            data = resp.json()
            choices = data.get("choices") or []
            content = ((choices[0].get("message") or {}).get("content") or "").strip()
        except Exception:
            log_event("ERROR", "llm", "Réponse JSON LLM malformée")
            raise LLMInvalidResponseException()

        if not content:
            log_event("WARNING", "llm", "Réponse LLM vide")
            raise LLMInvalidResponseException()

        log_event(
            "INFO",
            "llm",
            f"Réponse générée (modèle={settings.LLM_MODEL}, contexte={context_used} msgs, latence={elapsed_ms}ms)",
        )
        return LLMGenerationResult(
            content=content,
            model=data.get("model") or settings.LLM_MODEL,
            provider=settings.LLM_PROVIDER,
            latency_ms=elapsed_ms,
            context_messages_used=context_used,
            usage=data.get("usage") or {},
        )

    @staticmethod
    def health_check(transport: Optional[httpx.BaseTransport] = None) -> Dict[str, Any]:
        """Vérifie la joignabilité du serveur LLM et la présence du modèle configuré (sans fuite de secret)."""
        started = time.perf_counter()
        timeout = httpx.Timeout(timeout=5.0, connect=min(3.0, settings.LLM_CONNECT_TIMEOUT_SECONDS))
        try:
            with httpx.Client(timeout=timeout, transport=transport) as client:
                resp = client.get(LLMService._ollama_tags_url(), headers=LLMService._build_headers())
            latency_ms = round((time.perf_counter() - started) * 1000, 1)
            if resp.status_code >= 400:
                return {
                    "status": "degraded",
                    "provider": settings.LLM_PROVIDER,
                    "model": settings.LLM_MODEL,
                    "model_available": False,
                    "api_key_configured": settings.has_llm_api_key(),
                    "timeout_seconds": settings.LLM_TIMEOUT_SECONDS,
                    "latency_ms": latency_ms,
                    "detail": f"HTTP {resp.status_code} depuis le serveur LLM",
                }
            models = [m.get("name", "") for m in (resp.json().get("models") or [])]
            target = settings.LLM_MODEL
            model_available = any(m == target or m.startswith(f"{target}:") for m in models)
            return {
                "status": "healthy" if model_available else "degraded",
                "provider": settings.LLM_PROVIDER,
                "model": settings.LLM_MODEL,
                "model_available": model_available,
                "api_key_configured": settings.has_llm_api_key(),
                "timeout_seconds": settings.LLM_TIMEOUT_SECONDS,
                "latency_ms": latency_ms,
                "detail": None if model_available else f"Modèle '{target}' non encore téléchargé dans Ollama",
            }
        except httpx.TimeoutException:
            return {
                "status": "unavailable",
                "provider": settings.LLM_PROVIDER,
                "model": settings.LLM_MODEL,
                "model_available": False,
                "api_key_configured": settings.has_llm_api_key(),
                "timeout_seconds": settings.LLM_TIMEOUT_SECONDS,
                "latency_ms": None,
                "detail": "Délai de connexion au serveur LLM dépassé",
            }
        except httpx.RequestError as exc:
            return {
                "status": "unavailable",
                "provider": settings.LLM_PROVIDER,
                "model": settings.LLM_MODEL,
                "model_available": False,
                "api_key_configured": settings.has_llm_api_key(),
                "timeout_seconds": settings.LLM_TIMEOUT_SECONDS,
                "latency_ms": None,
                "detail": f"Serveur LLM inaccessible ({type(exc).__name__})",
            }


_FALLBACK_PREFIXES = (
    "Le service de génération LLM est temporairement indisponible",
    "The LLM service is temporarily unavailable",
    "Mar7ba bik f SmartCampus AI! L'assistant LLM est temporairement indisponible",
    "مرحباً بك في SmartCampus AI! خدمة الذكاء الاصطناعي غير متوفرة مؤقتاً",
)


llm_service = LLMService()

