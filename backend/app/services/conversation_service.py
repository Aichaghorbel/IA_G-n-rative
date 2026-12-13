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
from app.services.document_service import document_service
from app.services.llm_service import llm_service
from app.services.session_memory_service import session_memory_service


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ConversationService:
    @staticmethod
    def normalize_language(raw: Optional[str]) -> Optional[str]:
        """Normalise un code langue (Accept-Language ou profil) vers 'fr', 'en', 'ar', 'tn' ou 'arabizi'."""
        if not raw:
            return None
        token = raw.split(",")[0].split(";")[0].strip().lower()
        if not token:
            return None
        base = token.split("-")[0].split("_")[0]
        if base in ("fr", "french", "francais", "français"):
            return "fr"
        if base in ("en", "english", "anglais"):
            return "en"
        if token in ("ar-tn", "tn", "tunisian", "tunisien"):
            return "tn"
        if base in ("ar", "arabic", "arabe"):
            return "ar"
        if base == "arabizi":
            return "arabizi"
        return None

    @staticmethod
    def detect_language(text: str, preferred_language: Optional[str] = None) -> str:
        """
        Détecte la langue parmi : 'fr' (Français), 'en' (Anglais), 'ar' (Arabe), 'tn' (Tunisien) et 'arabizi'.
        """
        text_lower = text.lower()
        arabizi_pattern = re.compile(r"\b\w*[235789]\w*\b")
        if arabizi_pattern.search(text_lower) or any(
            w in text_lower for w in ["chnowa", "kifech", "wa9tech", "barcha", "3aslema", "n7eb", "mar7ba"]
        ):
            return "arabizi"

        if re.search(r"[\u0600-\u06FF]", text):
            tn_keywords = ["شكون", "وقتاش", "كيفاش", "برشا", "عسلامة", "نحب", "فما", "شنوة", "قداش", "باهي", "يزي", "توا"]
            if any(w in text for w in tn_keywords):
                return "tn"
            return "ar"

        en_words = {
            "what", "which", "how", "when", "where", "who", "why", "can", "could", "would", "should",
            "is", "are", "do", "does", "tell", "about", "program", "programs", "course", "courses",
            "fee", "fees", "tuition", "admission", "requirements", "hello", "hi", "please", "thank",
            "thanks", "university", "engineering", "business", "degree", "bachelor", "master",
            "apply", "application", "available", "offer", "offers", "need", "want", "looking",
            "the", "your", "my", "with", "for",
        }
        fr_words = {
            "bonjour", "bonsoir", "salut", "merci", "quel", "quelle", "quels", "quelles",
            "comment", "quand", "pourquoi", "combien", "frais", "inscription", "préinscription",
            "formation", "formations", "programme", "programmes", "école", "université",
            "ingénieur", "licence", "mastère", "je", "suis", "veux", "souhaite", "pour",
            "dans", "avec", "sur", "des", "les", "une", "est", "sont", "avoir", "être",
            "vous", "plaît", "voudrais",
        }
        tokens = re.findall(r"[a-zàâäéèêëîïôöùûüç']+", text_lower)
        en_score = sum(1 for t in tokens if t in en_words)
        fr_score = sum(1 for t in tokens if t in fr_words)
        if re.search(r"[àâäéèêëîïôöùûüç]", text_lower):
            fr_score += 2

        if en_score > fr_score and en_score >= 1:
            return "en"
        if fr_score > 0:
            return "fr"

        normalized_pref = ConversationService.normalize_language(preferred_language)
        if normalized_pref:
            return normalized_pref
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

        if "iit" in lowered:
            facts["etablissement_vise"] = "IIT"
        elif "isb" in lowered:
            facts["etablissement_vise"] = "ISB"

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
    def build_rag_query(user_text: str, session_context: Optional[Dict[str, Any]] = None) -> tuple[str, Optional[str]]:
        """
        Enrichit la requête RAG avec l'établissement ou la formation mémorisée
        lorsque la question de suivi est elliptique (ex. « Et les tarifs ? »).
        """
        profile = (session_context or {}).get("profile") or {}
        profile_etab = (profile.get("etablissement_vise") or "").upper()
        upper_text = (user_text or "").upper()
        etab_filter = (
            "IIT" if "IIT" in upper_text
            else ("ISB" if "ISB" in upper_text else (profile_etab if profile_etab in ("IIT", "ISB") else None))
        )

        rag_query = (user_text or "").strip()
        words = re.findall(r"[a-zA-Z0-9\u0600-\u06FFàâäéèêëîïôöùûüç]{2,}", rag_query.lower())
        formation_hint = (profile.get("formation_envisagee") or "").strip()
        if len(words) <= 8:
            additions: List[str] = []
            if etab_filter and etab_filter.lower() not in rag_query.lower():
                additions.append(etab_filter)
            if formation_hint and formation_hint.lower() not in rag_query.lower():
                additions.append(formation_hint)
            if additions:
                rag_query = f"{rag_query} ({' '.join(additions)})"
        return rag_query, etab_filter

    @staticmethod
    def compute_rag_top_k(user_text: str) -> int:
        """Adapte le nombre de passages RAG récupérés selon la complexité de la question (3 à 5)."""
        lowered = (user_text or "").lower()
        commas = lowered.count(",")
        comparative = sum(
            1 for kw in ("différence", "difference", " vs ", "entre ", "ou en ")
            if kw in lowered
        )
        if commas >= 2 or (comparative >= 1 and commas >= 1):
            return 5
        if comparative >= 1 or commas >= 1 or "dates limites" in lowered or ("licences" in lowered and "mastères" in lowered):
            return 4
        return 3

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
        if lang in ("tn", "ar"):
            return (
                "مرحباً بك في SmartCampus AI! خدمة الذكاء الاصطناعي غير متوفرة مؤقتاً. "
                "تقدم IIT مسارات الإجازة والتحضيرية والهندسة، وتقدم ISB مسارات إدارة الأعمال وتحليل البيانات. "
                "للمعلومات الإدارية الرسمية يرجى التواصل مع مصلحة القبول (contact@smartcampus.tn)."
            )
        if lang == "en":
            return (
                "The LLM service is temporarily unavailable. "
                "As a reminder, IIT offers Bachelor, Preparatory, and Engineering programs, "
                "and ISB offers Business Analytics, Finance, and Management programs. "
                "For official administrative details (exact tuition fees, deadlines), please contact the admissions office (contact@smartcampus.tn)."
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
        preferred_language: Optional[str] = None,
    ) -> MessageResponse:
        """
        Traite un message (Visiteur ou Candidat) selon le diagramme de classes :
        Message (question) -> 1 Reponse (réponse générée).
        1. Détection de langue et d'intention
        2. Chargement du contexte mémoire US-006 (ou historique conversation) + catalogue officiel + passages RAG
        3. Appel au service LLM (Qwen 2.5 7B via Ollama) avec garde-fous officiels
        4. Enregistrement du Message/Reponse et mise à jour de la mémoire temporaire US-006
        """
        visitor_session = ConversationService.resolve_visitor_session(db, conversation)
        ConversationService.assert_rate_limit(db, conversation, visitor_session)
        now = _utcnow()
        profile_data = (
            session_memory_service.get_context(db, visitor_session).get("profile") or {}
            if visitor_session is not None
            else {}
        )
        # Historique strictement isolé à la conversation courante (évite qu'une ancienne conversation n'empoisonne une nouvelle)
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

        # Ne réutilise l'établissement/formation mémorisé pour le RAG que sur un tour de suivi dans la même conversation
        effective_profile = dict(profile_data)
        if not prev_msgs:
            effective_profile.pop("etablissement_vise", None)
            effective_profile.pop("formation_envisagee", None)
        session_context = {"profile": effective_profile, "messages": hist}

        session_lang = (session_context.get("profile") or {}).get("langue")
        lang = ConversationService.detect_language(
            user_text,
            preferred_language=preferred_language or session_lang,
        )
        intent = ConversationService.detect_intent(user_text)

        official_context, _ = llm_service.get_official_formations_context(db)

        rag_query, etab_filter = ConversationService.build_rag_query(user_text, session_context)
        rag_top_k = ConversationService.compute_rag_top_k(user_text)
        try:
            retrieved_passages = document_service.semantic_search(
                db=db,
                query=rag_query,
                etablissement=etab_filter,
                top_k=rag_top_k,
            )
        except Exception:
            retrieved_passages = []

        use_strict = settings.LLM_STRICT_MODE if strict_llm is None else strict_llm
        meta: Dict[str, Any] = {}
        try:
            llm_res = llm_service.generate_reply(
                user_message=user_text,
                session_context=session_context,
                official_context=official_context,
                retrieved_passages=retrieved_passages,
                language=lang,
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
            source=retrieved_passages[0].title[:255] if retrieved_passages else None,
        )
        db.add(reponse)
        conversation.dateDernierModification = reponse.date
        db.commit()
        db.refresh(reponse)

        if visitor_session is not None:
            try:
                if meta.get("llm_available", True):
                    session_memory_service.add_message(db, visitor_session, "user", user_text)
                    session_memory_service.add_message(db, visitor_session, "assistant", reply_text)
                facts = ConversationService.extract_profile_facts(user_text, lang)
                if facts:
                    session_memory_service.update_profile(db, visitor_session, facts)
            except RateLimitExceededException:
                raise
            except Exception as exc:
                log_event("WARNING", "llm", f"Synchronisation mémoire session ignorée ({type(exc).__name__})")

        msg_sources = [
            MessageSource(document_id=p.document_id, title=p.title, page=p.page)
            for p in retrieved_passages
        ]

        return MessageResponse(
            message_id=user_msg.idMessage,
            response=reply_text,
            language_detected=lang,
            intent_detected=intent,
            sources=msg_sources,
            metadata=meta,
            created_at=reponse.date,
        )


conversation_service = ConversationService()
