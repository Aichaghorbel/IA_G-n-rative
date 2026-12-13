# Architecture LLM & Mémoire Conversationnelle (Qwen 2.5:7b + US-006)

Ce document décrit en détail l'intégration du service LLM dans le backend **SmartCampus AI**, sa connexion au mécanisme de mémoire temporaire de session (**US-006**), la protection des clés d'accès, les garde-fous anti-hallucination administrative et la gestion des erreurs réseau/timeout.

---

## 1. Vue d'ensemble de l'architecture

```mermaid
flowchart LR
    Client["Client / Swagger UI / Frontend"] -->|POST /api/v1/llm/chat ou /conversations/{id}/messages| API["FastAPI Endpoints (llm.py / conversations.py)"]
    API --> Mem["SessionMemoryService (US-006: visitor_sessions & conversation_messages)"]
    API --> DB["PostgreSQL: Formations publiées + Conversations/Messages"]
    API --> LLM["LLMService (llm_service.py)"]
    LLM -->|System Prompt + Garde-fous + Profil + Historique récent| Ollama["Conteneur Ollama (qwen2.5:7b) /v1/chat/completions"]
    Ollama -->|Réponse générée| LLM
    LLM -->|Erreurs typées 502/503/504| API
    API -->|Persistance tour user + assistant + faits profil| Mem
```

### Fichiers impliqués
| Composant | Fichier | Rôle |
| :--- | :--- | :--- |
| **Configuration & Secrets** | `backend/app/core/config.py` | Paramètres LLM (`LLM_MODEL=qwen2.5:7b`, timeouts, fenêtre mémoire) et protection `SecretStr` pour `LLM_API_KEY`. |
| **Exceptions typées** | `backend/app/core/exceptions.py` | Erreurs normalisées `LLM_001` (503), `LLM_002` (504), `LLM_003` (503), `LLM_004` (502), `LLM_005` (502). |
| **Service LLM** | `backend/app/services/llm_service.py` | Construction du prompt système avec garde-fous, chargement des formations officielles, appel HTTP `httpx` sécurisé, `health_check()`. |
| **Schémas API LLM** | `backend/app/schemas/llm.py` | DTOs `LLMChatRequest`, `LLMChatResponse`, `LLMHealthResponse`. |
| **Endpoints LLM** | `backend/app/api/v1/endpoints/llm.py` | Routes `POST /api/v1/llm/chat` et `GET /api/v1/llm/health`. |
| **Mémoire temporaire (US-006)** | `backend/app/services/session_memory_service.py` | Stockage glissant (30j) des messages (`conversation_messages`) et du profil JSONB (`visitor_sessions.profile`). |
| **Service conversationnel** | `backend/app/services/conversation_service.py` | Orchestration des conversations UML, connexion à `LLMService` + `SessionMemoryService`, extraction d'indices de profil et fallback résilient. |
| **Supervision Admin** | `backend/app/api/v1/endpoints/admin.py` | Remontée du statut réel du modèle `qwen2.5:7b` sur `GET /api/v1/admin/agents/status`. |

---

## 2. Paramètres de configuration (`Settings`)

Tous les paramètres sont configurables via `.env` ou les variables d'environnement Docker (`docker-compose.yml`) :

| Variable | Valeur par défaut | Description |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `ollama` | Fournisseur actif (`ollama` ou `openai_compatible`). |
| `LLM_API_BASE` | `http://localhost:11434/v1` (Docker : `http://ollama:11434/v1`) | URL de base OpenAI-compatible exposée par Ollama. |
| `LLM_API_KEY` | `""` (`SecretStr`) | Clé d'API optionnelle (pour un fournisseur cloud externe). Masquée par `SecretStr`. |
| `LLM_MODEL` | `qwen2.5:7b` | Modèle sélectionné dans Ollama. |
| `LLM_TIMEOUT_SECONDS` | `30.0` | Délai maximal d'attente de la réponse complète avant `504 LLM_002`. |
| `LLM_CONNECT_TIMEOUT_SECONDS` | `5.0` | Délai maximal d'établissement de la connexion TCP vers Ollama. |
| `LLM_TEMPERATURE` | `0.3` | Température modérée pour privilégier la précision factuelle et la stabilité des réponses d'orientation. |
| `LLM_MAX_TOKENS` | `700` | Plafond de tokens générés par réponse. |
| `LLM_CONTEXT_WINDOW_MESSAGES` | `12` | Nombre maximal de messages récents transmis au modèle pour le suivi de contexte. |
| `LLM_STRICT_MODE` | `False` | Si `True`, `/conversations/{id}/messages` renvoie `503`/`504` quand Ollama est hors ligne ; si `False`, active un fallback transparent (`llm_available: false`). `/api/v1/llm/chat` est **toujours strict**. |

---

## 3. Protection des clés d'accès

1. **Stockage en `SecretStr` (`pydantic.SecretStr`) :** `settings.LLM_API_KEY` est encapsulé afin de ne jamais apparaître en clair dans `repr(settings)` ou dans les dumps de configuration.
2. **Méthodes dédiées :**
   - `settings.has_llm_api_key()` retourne uniquement un booléen (`True` / `False`) pour les endpoints de statut (`/api/v1/llm/health`).
   - `settings.get_llm_api_key_value()` n'est utilisée que pour construire l'en-tête HTTP sortant `Authorization: Bearer <key>`, et ignore les valeurs factices locales (`not-needed-for-local`, `none`).
3. **Isolation des erreurs et journaux :**
   - En cas d'erreur `401`/`403` du fournisseur, le backend journalise uniquement le code HTTP (`Accès refusé par le fournisseur LLM (HTTP 401)`) et renvoie `502 LLM_004` sans jamais copier la clé ni les en-têtes dans la réponse ou dans `observability.py`.

---

## 4. Connexion à la mémoire temporaire US-006 & Garde-fous officiels

### 4.1 Flux de mémoire de session (US-006)
1. Lors d'un appel à `POST /api/v1/llm/chat` (ou `POST /api/v1/conversations/{id}/messages`) :
   - Si aucun jeton n'est fourni, `chat_access()` crée automatiquement une `VisitorSession` persistée (30 jours glissants) et renvoie `X-Session-Token` (en-tête + cookie `session_token`).
   - `SessionMemoryService.get_context(db, visitor_session)` récupère le profil mémorisé (`profile` JSONB) et les derniers messages chronologiques (`conversation_messages`).
2. `LLMService.build_messages(...)` assemble la requête envoyée à `qwen2.5:7b` :
   - **Message `system`** :
     - Instructions impératives (`OFFICIAL_GUARDRAIL_PROMPT`) ;
     - Profil mémorisé de la session (`niveau`, `interets`, `formation_envisagee`, `langue`) ;
     - Résumé des formations officiellement publiées en base PostgreSQL (`Formation.statut_publication == "publie"`).
   - **Messages d'historique** : les `LLM_CONTEXT_WINDOW_MESSAGES` (12 par défaut) derniers tours `user`/`assistant`.
   - **Message courant** : la nouvelle question de l'utilisateur.
3. Après réception de la réponse :
   - Les tours `user` et `assistant` sont enregistrés via `SessionMemoryService.add_message(...)` (bornés par `SESSION_MAX_STORED_MESSAGES=50`, expiration glissante renouvelée).
   - `ConversationService.extract_profile_facts(...)` enrichit `visitor_sessions.profile` (ex. `Baccalauréat`, `Génie Logiciel`, `Informatique`).

### 4.2 Garde-fous contre les informations administratives non vérifiées
Le prompt système (`OFFICIAL_GUARDRAIL_PROMPT`) impose au modèle :
- De **ne jamais inventer ni présenter comme officielles** des données administratives absentes du contexte vérifié (frais exacts non fournis, dates limites d'inscription, bourses, seuils de score, règlements internes).
- De signaler explicitement lorsqu'une information administrative n'est pas confirmée et d'orienter vers le service des admissions (`contact@smartcampus.tn`).
- De poser **1 ou 2 questions de clarification ciblées** face à une question ambiguë au lieu d'imposer ou de deviner un parcours.

---

## 5. Gestion des erreurs LLM

| Situation | Exception levée | Code HTTP | Code métier (`error.code`) |
| :--- | :--- | :---: | :--- |
| Serveur Ollama injoignable (`ConnectError`, `RequestError`) | `LLMUnavailableException` | `503` | `LLM_003` |
| Dépassement du délai (`ReadTimeout`, `ConnectTimeout`, `> 30s`) | `LLMTimeoutException` | `504` | `LLM_002` |
| Fournisseur saturé ou erreur serveur (`429`, `5xx`) | `LLMOverloadedException` | `503` | `LLM_001` |
| Clé API refusée par fournisseur externe (`401`, `403`) | `LLMAuthException` | `502` | `LLM_004` |
| Réponse vide, JSON invalide ou HTTP `4xx` inattendu | `LLMInvalidResponseException` | `502` | `LLM_005` |

Toutes les erreurs respectent le format standard SmartCampus (`error.code`, `error.message`, `error.details`, `error.timestamp`, `error.request_id`).
