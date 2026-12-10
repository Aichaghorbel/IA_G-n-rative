import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.exceptions import AppException, RateLimitExceededException
from app.core.observability import log_event
from app.models.conversation import Conversation, Message, Reponse
from app.models.visitor_session import VisitorSession as VisitorSessionModel
from app.schemas.conversation import MessageResponse, MessageSource
from app.services.llm_service import llm_service
from app.services.session_memory_service import session_memory_service


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ConversationService:
    @staticmethod
    def detect_language(text: str) -> str:
        """
        Détecte la langue parmi : 'fr' (Français), 'tn' (Tunisien en arabe ou translittéré), 'arabizi' (Arabizi avec chiffres 3, 7, 9, 5).
        """
        text_lower = text.lower()
        # Arabizi pattern: chiffres intégrés comme lettres (3=ayn, 7=ha, 5=kha, 9=qaf)
        arabizi_pattern = re.compile(r"\b\w*[235789]\w*\b")
        if arabizi_pattern.search(text_lower) or any(w in text_lower for w in ["chnowa", "kifech", "wa9tech", "barcha", "3aslema", "n7eb"]):
            return "arabizi"

        # Tunisian dialect en caractères arabes ou mots courants
        tn_keywords = ["شكون", "وقتاش", "كيفاش", "برشا", "عسلامة", "نحب", "فما", "شنوة", "قداش"]
        if any(w in text for w in tn_keywords):
            return "tn"

        return "fr"

    @staticmethod
    def detect_intent(text: str) -> str:
        """Détecte l'intention principale de l'utilisateur."""
        text_lower = text.lower()
        if any(w in text_lower for w in ["preinscr", "préinscr", "dossier", "inscr", "candidat"]):
            return "preinscription"
        elif any(w in text_lower for w in ["rdv", "rendez-vous", "entretien", "date", "creneau"]):
            return "rdv"
        elif any(w in text_lower for w in ["qcm", "quiz", "test", "evaluation", "score"]):
            return "qcm"
        elif any(w in text_lower for w in ["orientation", "conseil", "hesite", "choisir", "mieux"]):
            return "orientation"
        elif any(w in text_lower for w in ["programme", "iit", "isb", "licence", "prepa", "ingénieur", "frais", "debouche"]):
            return "info_programme"
        return "autre"

    @staticmethod
    def extract_profile_facts(text: str, lang: str) -> Dict[str, Any]:
        """Extrait des indices de profil non intrusifs pour enrichir la mémoire temporaire (US-006)."""
        lowered = text.lower()
        facts: Dict[str, Any] = {"langue": lang}

        if "bac" in lowered:
            facts["niveau"] = "Baccalauréat"
        elif "licence" in lowered:
            facts["niveau"] = "Licence"
        elif "prépa" in lowered or "prepa" in lowered:
            facts["niveau"] = "Prépa"
        elif "master" in lowered or "mastère" in lowered:
            facts["niveau"] = "Mastère"

        if "génie logiciel" in lowered or "genie logiciel" in lowered:
            facts["formation_envisagee"] = "Cycle Ingénieur en Génie Logiciel & Informatique"
        elif "business analytics" in lowered:
            facts["formation_envisagee"] = "Licence Business Analytics"
        elif "informatique" in lowered:
            facts["formation_envisagee"] = "Informatique (IIT)"
        elif "finance" in lowered or "gestion" in lowered:
            facts["formation_envisagee"] = "Gestion / Finance (ISB)"

        interets = []
        for kw, label in (
            ("math", "Mathématiques"),
            ("info", "Informatique"),
            ("ia", "Intelligence Artificielle"),
            ("data", "Data / Analytics"),
            ("finance", "Finance"),
            ("marketing", "Marketing"),
        ):
            if kw in lowered:
                interets.append(label)
        if interets:
            facts["interets"] = interets
        return facts

    @staticmethod
    def resolve_visitor_session(db: Session, conversation: Conversation) -> Optional[VisitorSessionModel]:
        """Retrouve la VisitorSession US-006 associée à la conversation (si existante)."""
        token_uuid = None
        if conversation.visiteur and conversation.visiteur.sessionToken:
            token_uuid = conversation.visiteur.sessionToken
        elif conversation.candidat and conversation.candidat.visiteur:
            token_uuid = conversation.candidat.visiteur.sessionToken
        if not token_uuid:
            return None
        try:
            return db.get(VisitorSessionModel, uuid.UUID(str(token_uuid)))
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _fallback_reply(lang: str) -> str:
        if lang == "arabizi":
            return (
                "Mar7ba bik f SmartCampus AI! L'assistant LLM est temporairement indisponible, "
                "ama tnajjem tchouf l'IIT (Licence Informatique, Prépa, Ingénieur) w l'ISB (Business Analytics, Finance). "
                "L'information administrative détaillée te5ouha mel service admissions (contact@smartcampus.tn)."
            )
        if lang == "tn":
            return (
                "مرحباً بك في SmartCampus AI! خدمة الذكاء الاصطناعي غير متوفرة مؤقتاً. "
                "تقدم IIT مسارات الإجازة والتحضيرية والهندسة، وتقدم ISB مسارات إدارة الأعمال وتحليل البيانات. "
                "للمعلومات الإدارية الرسمية يرجى التواصل مع مصلحة القبول."
            )
        return (
            "Le service de génération LLM est temporairement indisponible. "
            "Pour rappel, l'IIT propose des parcours Licence, Cycle Préparatoire et Cycle Ingénieur, "
            "et l'ISB des parcours en Business Analytics, Finance et Management. "
            "Pour toute information administrative officielle (frais exacts, dates limites), veuillez contacter le service des admissions (contact@smartcampus.tn)."
        )

    @staticmethod
    def assert_rate_limit(
        db: Session,
        conversation: Conversation,
        visitor_session: Optional[VisitorSessionModel] = None,
    ) -> None:
        """Anti-abus du chat ouvert aux visiteurs : N messages / minute / conversation."""
        if (
            visitor_session is not None
            and visitor_session.user_message_count >= settings.SESSION_MAX_USER_MESSAGES
        ):
            raise RateLimitExceededException(retry_after=3600, limit=settings.SESSION_MAX_USER_MESSAGES)
        since = _utcnow() - timedelta(minutes=1)
        recent = (
            db.query(func.count(Message.idMessage))
            .filter(Message.conversation_id == conversation.idConversation, Message.dateEnvoi >= since)
            .scalar()
        )
        if recent >= settings.SESSION_MESSAGES_PER_MINUTE:
            raise RateLimitExceededException(retry_after=60, limit=settings.SESSION_MESSAGES_PER_MINUTE)

    @staticmethod
    def process_message(
        db: Session,
        conversation: Conversation,
        user_text: str,
        *,
        strict_llm: Optional[bool] = None,
    ) -> MessageResponse:
        """
        Traite un message (Visiteur ou Candidat) selon le diagramme de classes :
        Message (question) -> 1 Reponse (réponse générée).
        1. Détection de langue et d'intention
        2. Chargement du contexte mémoire US-006 (ou historique conversation) + catalogue officiel
        3. Appel au service LLM (Qwen 2.5 7B via Ollama) avec garde-fous officiels
        4. Enregistrement du Message/Reponse et mise à jour de la mémoire temporaire US-006
        """
        visitor_session = ConversationService.resolve_visitor_session(db, conversation)
        ConversationService.assert_rate_limit(db, conversation, visitor_session)
        lang = ConversationService.detect_language(user_text)
        intent = ConversationService.detect_intent(user_text)
        now = _utcnow()
        if visitor_session is not None:
            session_context = session_memory_service.get_context(db, visitor_session)
        else:
            # Fallback sur l'historique de la conversation elle-même (ex. candidat sans session visiteur)
            prev_msgs = (
                db.query(Message)
                .filter(Message.conversation_id == conversation.idConversation)
                .order_by(Message.idMessage.asc())
                .all()
            )
            hist: List[Dict[str, str]] = []
            for m in prev_msgs[-settings.LLM_CONTEXT_WINDOW_MESSAGES:]:
                hist.append({"role": "user", "content": m.contenu})
                if m.reponse:
                    hist.append({"role": "assistant", "content": m.reponse.contenu})
            session_context = {"profile": {}, "messages": hist}

        official_context, _ = llm_service.get_official_formations_context(db)

        use_strict = settings.LLM_STRICT_MODE if strict_llm is None else strict_llm
        meta: Dict[str, Any] = {}
        try:
            llm_res = llm_service.generate_reply(
                user_message=user_text,
                session_context=session_context,
                official_context=official_context,
            )
            reply_text = llm_res.content[:2000]
            meta = {
                "model": llm_res.model,
                "provider": llm_res.provider,
                "latency_ms": llm_res.latency_ms,
                "context_messages_used": llm_res.context_messages_used,
                "llm_available": True,
            }
        except AppException as exc:
            if use_strict:
                raise
            log_event("WARNING", "llm", f"Fallback conversationnel activé ({exc.code})")
            reply_text = ConversationService._fallback_reply(lang)
            meta = {
                "model": "fallback",
                "provider": settings.LLM_PROVIDER,
                "context_messages_used": len(session_context.get("messages") or []),
                "llm_available": False,
                "fallback_reason": exc.code,
            }

        user_msg = Message(
            conversation_id=conversation.idConversation,
            contenu=user_text[:2000],
            dateEnvoi=now,
        )
        db.add(user_msg)
        db.flush()

        reponse = Reponse(
            message_id=user_msg.idMessage,
            contenu=reply_text[:2000],
            date=_utcnow(),
            source=None,
        )
        db.add(reponse)
        conversation.dateDernierModification = reponse.date
        db.commit()
        db.refresh(reponse)

        if visitor_session is not None:
            try:
                session_memory_service.add_message(db, visitor_session, "user", user_text)
                session_memory_service.add_message(db, visitor_session, "assistant", reply_text)
                facts = ConversationService.extract_profile_facts(user_text, lang)
                if facts:
                    session_memory_service.update_profile(db, visitor_session, facts)
            except RateLimitExceededException:
                raise
            except Exception as exc:
                log_event("WARNING", "llm", f"Synchronisation mémoire session ignorée ({type(exc).__name__})")

        return MessageResponse(
            message_id=user_msg.idMessage,
            response=reply_text,
            language_detected=lang,
            intent_detected=intent,
            sources=[],
            metadata=meta,
            created_at=reponse.date,
        )


conversation_service = ConversationService()
