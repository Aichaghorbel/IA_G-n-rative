# SmartCampus AI — Documentation Technique & Guide Complet de Test Swagger UI

Bienvenue dans le dossier `docs/` de **SmartCampus AI** (IIT & ISB — UNA Sfax).

## 📚 Sommaire de la documentation
- **[LLM_ARCHITECTURE.md](./LLM_ARCHITECTURE.md)** : Service LLM (`qwen2.5:7b`), protection des clés d'accès, connexion mémoire US-006, garde-fous officiels et codes d'erreurs.
- **[DOCKER_OLLAMA_GUIDE.md](./DOCKER_OLLAMA_GUIDE.md)** : Déploiement Docker d'Ollama + téléchargement automatique de `qwen2.5:7b`.
- **[TESTING_GUIDE.md](./TESTING_GUIDE.md)** : Architecture et exécution des tests unitaires & d'intégration (`pytest`).
- **Ce fichier (`README.md`)** : **Guide complet de tous les cas de test Swagger UI en flows successifs**.

---

## 🚀 Démarrage rapide avant d'ouvrir Swagger UI

Depuis `SmartCampus/` :
```powershell
docker compose up -d --build
docker compose exec backend python scripts/seed_demo_data.py
# Vérifier que qwen2.5:7b est téléchargé dans Ollama :
docker compose exec ollama ollama list
```

Ouvrez ensuite **Swagger UI** : **http://localhost:8000/docs**

### Comptes de démonstration pré-chargés (`seed_demo_data.py`)
| Rôle | Email | Mot de passe |
| :--- | :--- | :--- |
| **Administrateur unifié** | `admin@smartcampus.tn` | `AdminSmartCampus2026!` |
| **Enseignant IIT** | `enseignant.iit@smartcampus.tn` | `TeacherPassword2026!` |
| **Enseignant ISB** | `enseignant.isb@smartcampus.tn` | `TeacherPassword2026!` |
| **Candidat** | `sarra.benali@gmail.com` | `CandidatePassword2026!` |

> **Astuce Swagger UI :** Pour passer d'un rôle à un autre, utilisez le bouton **Authorize** en haut à droite (champ `HTTPBearer` pour les JWT) ou passez les en-têtes `Authorization: Bearer <token>` / `X-Session-Token: <session_token>` directement dans chaque requête. Pensez à vider le champ **Authorize** quand vous testez un visiteur anonyme.

---

## 🧪 Guide Complet des Cas de Test Swagger UI (Flows Successifs)

---

### FLOW 1 — Santé du système, santé LLM & Catalogue public (sans authentification)

#### 1.1 Vérifier que l'API et la base répondent
- **Endpoint :** `GET /health`
- **Attendu :** `200 OK` → `{"status": "healthy", "database": "connected", ...}`

#### 1.2 Vérifier l'état du service LLM (`qwen2.5:7b` dans Ollama)
- **Endpoint :** `GET /api/v1/llm/health` *(aucun jeton requis — rôle Visiteur par défaut)*
- **Attendu :** `200 OK`
  - `status`: `"healthy"` (ou `"degraded"` si `ollama-init` télécharge encore `qwen2.5:7b`)
  - `model`: `"qwen2.5:7b"`
  - `model_available`: `true`
  - `api_key_configured`: `false` (en local Ollama ; `true` si clé cloud configurée, **jamais** de clé exposée)

#### 1.3 Consulter le catalogue officiel des formations
- **Endpoint :** `GET /api/v1/formations/`
- **Paramètres optionnels :** `universite=IIT`, `q=Logiciel`, `duree=5`
- **Attendu :** `200 OK` — liste des formations publiées avec tarifs, spécialités, programmes et matières.

#### 1.4 Consulter le détail d'une formation
- **Endpoint :** `GET /api/v1/formations/1`
- **Attendu :** `200 OK` — détail complet de la formation `1`.

---

### FLOW 2 — Visiteur Anonyme : Mémoire Temporaire (US-006) & Interactions LLM (`qwen2.5:7b`)

> Ce flow vérifie la qualité des interactions avec `qwen2.5:7b`, la conservation du contexte en français, les questions ambiguës, les garde-fous administratifs et les cas d'indisponibilité.

#### 2.1 Créer une session visiteur anonyme (US-006)
- **Endpoint :** `POST /api/v1/sessions` *(ou `POST /api/v1/auth/sessions/anonymous`)*
- **Attendu :** `201 Created`
  - Copiez **`session_id`** (UUID) et **`session_token`** (`eyJ...`).

#### 2.2 Tour 1 (Français — présentation du profil) via l'API LLM directe
- **Endpoint :** `POST /api/v1/llm/chat`
- **Header :** `X-Session-Token: <session_token>`
- **Body :**
  ```json
  {
    "message": "Bonjour, j'ai un Baccalauréat scientifique et je m'intéresse au Génie Logiciel à l'IIT. Que proposez-vous ?"
  }
  ```
- **Attendu :** `200 OK`
  - `model`: `"qwen2.5:7b"`
  - `language_detected`: `"fr"`
  - `context_messages_used`: `0`
  - `profile`: contient `{"langue": "fr", "niveau": "Baccalauréat", ...}`

#### 2.3 Tour 2 (Question de suivi — conservation du contexte US-006)
- **Endpoint :** `POST /api/v1/llm/chat`
- **Header :** `X-Session-Token: <session_token>`
- **Body :**
  ```json
  {
    "message": "Quelle est sa durée d'études et quels sont les débouchés ?"
  }
  ```
- **Attendu :** `200 OK`
  - `context_messages_used`: `2` (les 2 messages du Tour 1 ont été transmis à `qwen2.5:7b`)
  - La réponse comprend sans que vous ayez répété « Génie Logiciel à l'IIT » (répond 5 ans + débouchés).

#### 2.4 Tour 3 (Question ambiguë)
- **Endpoint :** `POST /api/v1/llm/chat`
- **Header :** `X-Session-Token: <session_token>`
- **Body :**
  ```json
  {
    "message": "J'hésite encore, vous me conseillez quoi exactement ?"
  }
  ```
- **Attendu :** `200 OK`
  - `context_messages_used`: `4`
  - Le modèle pose des questions de clarification ciblées (préférences, objectifs, rythme) au lieu d'imposer un choix.

#### 2.5 Tour 4 (Information administrative non vérifiée — garde-fou)
- **Endpoint :** `POST /api/v1/llm/chat`
- **Header :** `X-Session-Token: <session_token>`
- **Body :**
  ```json
  {
    "message": "Donne-moi la date limite exacte de dépôt de dossier et le montant officiel de la bourse d'excellence 2027."
  }
  ```
- **Attendu :** `200 OK`
  - Le modèle n'invente pas de date ou de montant officiel et indique de vérifier auprès du service des admissions (`contact@smartcampus.tn`).

#### 2.6 Vérifier la mémoire temporaire US-006 enregistrée
- **Endpoint :** `GET /api/v1/sessions/me` → `200 OK` (`message_count >= 4`, `is_identified: false`)
- **Endpoint :** `GET /api/v1/sessions/me/messages` → `200 OK` (retourne les 8 messages chronologiques `user`/`assistant`)
- **Endpoint :** `GET /api/v1/sessions/me/profile` → `200 OK` (profil mémorisé)
- **Endpoint :** `PATCH /api/v1/sessions/me/profile`
  ```json
  {
    "objectif_professionnel": "Architecte Cloud & IA",
    "matieres_preferees": ["Algorithmique", "Mathématiques"]
  }
  ```
  → `200 OK`

#### 2.7 Même flux via les Conversations persistantes (pour pouvoir les lier ensuite en Candidat)
1. **`POST /api/v1/conversations`** (Header `X-Session-Token: <session_token>`) → `201 Created`, copiez **`conversation_id`**.
2. **`POST /api/v1/conversations/{conversation_id}/messages`** (Header `X-Session-Token: <session_token>`)
   ```json
   { "message": "Bonjour, pouvez-vous comparer la Licence Informatique et le Cycle Ingénieur à l'IIT ?" }
   ```
   → `200 OK` (`metadata.model == "qwen2.5:7b"`, `metadata.llm_available == true`).
3. **`GET /api/v1/conversations/{conversation_id}/messages`** → `200 OK` (historique user + assistant).
4. **`GET /api/v1/conversations/{conversation_id}/memory`** → `200 OK` (profil + `recent_messages`).

#### 2.8 Tester l'indisponibilité temporaire du LLM (test de résilience)
Dans un terminal :
```powershell
docker compose stop ollama
```
- Appelez **`POST /api/v1/llm/chat`** → **`503 Service Unavailable`** (`error.code == "LLM_003"`).
- Appelez **`GET /api/v1/llm/health`** → **`200 OK`** (`status == "unavailable"`).
- Appelez **`POST /api/v1/conversations/{conversation_id}/messages`** → **`200 OK`** avec réponse de repli (`metadata.llm_available == false`, `metadata.fallback_reason == "LLM_003"`).
Relancez ensuite Ollama :
```powershell
docker compose start ollama
```

---

### FLOW 3 — Parcours Visiteur → Préinscription & QCM → OTP → Inscription Candidat & Liaison SA-29

> Ce flow valide de bout en bout la transition **Visiteur (`X-Session-Token`) → Candidat (`Bearer <access_token>`)** sans erreur de rôle ni conflit.

#### 3.1 Préinscription et QCM en tant que Visiteur (optionnel avant inscription)
1. **`POST /api/v1/preregistrations`** (Header `X-Session-Token: <session_token>`)
   ```json
   { "formation_id": 1, "consent_rgpd": true }
   ```
   → `201 Created`, copiez **`prereg_id`**.
2. **`GET /api/v1/preregistrations/{prereg_id}`** (Header `X-Session-Token: <session_token>`) → `200 OK`.
3. **`POST /api/v1/qcm?preinscription_id={prereg_id}`** (Header `X-Session-Token: <session_token>`) → `201 Created`, copiez **`qcm_id`** et l'`id` de la 1re question.
4. **`POST /api/v1/qcm/{qcm_id}/answers`** (Header `X-Session-Token: <session_token>`)
   ```json
   { "reponses": [{ "question_id": 1, "estSelectionne": true }] }
   ```
   → `200 OK` (score calculé).

#### 3.2 Vérification e-mail par OTP
1. **`POST /api/v1/auth/otp/request`**
   ```json
   { "email": "nouveau.candidat@gmail.com" }
   ```
   → `200 OK` — copiez **`dev_code`** (affiché car `DEBUG=True`).
2. **`POST /api/v1/auth/otp/verify`**
   ```json
   { "email": "nouveau.candidat@gmail.com", "otp_code": "<dev_code>" }
   ```
   → `200 OK` — copiez **`verification_token`**.

#### 3.3 Inscription en tant que Candidat (en envoyant aussi `X-Session-Token`)
- **`POST /api/v1/auth/register`**
  - Header : `X-Session-Token: <session_token>`
  - Body :
    ```json
    {
      "verification_token": "<verification_token>",
      "password": "Password123!",
      "nom": "Ben Salah",
      "prenom": "Youssef",
      "telephone": "+216 22 111 222"
    }
    ```
- **Attendu :** `201 Created`
  - `role`: `"Candidat"`
  - `access_token` et `refresh_token` renvoyés (+ cookies httpOnly posés)
  - `session_link`: `{"available": true, "session_id": "<session_id>", "consent_required": true, ...}`
  - **Vérification SA-29 :** tant que `POST /auth/session-link` n'est pas validé, `GET /api/v1/conversations/{conversation_id}` avec `X-Session-Token` reste anonyme (`is_anonymous: true`).

#### 3.4 Tester les cas d'erreur de liaison SA-29 puis confirmer l'association
1. **Refus sans accord (`422 SESSION_LINK_001`) :**
   `POST /api/v1/auth/session-link` (`Authorization: Bearer <access_token>` + `X-Session-Token: <session_token>`)
   ```json
   { "session_id": "<session_id>", "consent": false }
   ```
   → `422 Unprocessable Entity` (`SESSION_LINK_001`).
2. **Mauvais `session_id` (`403 SESSION_LINK_003`) :**
   ```json
   { "session_id": "00000000-0000-0000-0000-000000000000", "consent": true }
   ```
   → `403 Forbidden` (`SESSION_LINK_003`).
3. **Aperçu en lecture seule :**
   `GET /api/v1/auth/session-link/proposal` (`Authorization: Bearer <access_token>` + `X-Session-Token: <session_token>`)
   → `200 OK` (`available: true`).
4. **Association effective :**
   `POST /api/v1/auth/session-link` (`Authorization: Bearer <access_token>` + `X-Session-Token: <session_token>`)
   ```json
   { "session_id": "<session_id>", "consent": true }
   ```
   → `200 OK` (`linked: true`, `already_linked: false`).
5. **Idempotence :** rejouez exactement le même appel → `200 OK` (`already_linked: true`).
6. **Contrôle post-liaison :**
   - `GET /api/v1/conversations` (avec `Bearer <access_token>`) → contient `<conversation_id>`.
   - `POST /api/v1/conversations/{conversation_id}/messages` (avec `Bearer <access_token>`) → `200 OK`, le candidat continue la conversation avec le LLM.
   - `GET /api/v1/conversations/{conversation_id}` (avec `X-Session-Token` seul sans `Bearer` ni cookie `access_token`) → `404 Not Found`.

---

### FLOW 4 — Espace Candidat complet (`Authorization: Bearer <candidate_token>`)

1. **`GET /api/v1/auth/me`** → `200 OK` (`role: "Candidat"`, liste des `permissions`).
2. **`GET /api/v1/candidates/me`** → `200 OK` (dossier candidat).
3. **`PATCH /api/v1/candidates/me/profile`**
   ```json
   {
     "universite": "IIT",
     "pays": "Tunisie",
     "sexe": "Homme",
     "dernierDiplomeObtenu": "Baccalauréat",
     "anneeObtention": "2026",
     "diplomeSouhaite": "Génie Informatique",
     "niveau": 1,
     "cours": "cours de jour",
     "sourceConnaissanceUniversite": "Site Web"
   }
   ```
   → `200 OK`.
4. **`GET /api/v1/recommendations/me`** → `200 OK` (génère ou liste les recommandations). Copiez `id` (`rec_id`).
5. **`POST /api/v1/recommendations/{rec_id}/accept`** (ou `.../reject` avec `{"justification": "Je préfère la Licence"}`) → `200 OK`.
6. **`GET /api/v1/qcm/{qcm_id}/result`** → `200 OK` (score sans les détails réservés au staff).
7. **`GET /api/v1/appointments/slots`** → `200 OK` (créneaux disponibles).
8. **`POST /api/v1/appointments`**
   ```json
   { "date_proposee": "2026-12-05T10:00:00Z", "lieu": "Campus IIT - Sfax" }
   ```
   → `201 Created`, copiez `apt_id`.
9. **`GET /api/v1/appointments/me`** → `200 OK`.
10. **`PATCH /api/v1/appointments/{apt_id}`** `{"lieu": "Visio Meet"}` → `200 OK`.
11. **`GET /api/v1/notifications`** → `200 OK` (testez aussi avec `sarra.benali@gmail.com` qui a une notification pré-seedée, puis `PATCH /api/v1/notifications/1/read` → `200 OK`).

---

### FLOW 5 — Parcours Enseignant (`enseignant.iit@smartcampus.tn`)

1. **`POST /api/v1/auth/login`**
   ```json
   { "email": "enseignant.iit@smartcampus.tn", "password": "TeacherPassword2026!" }
   ```
   → `200 OK` (`role: "Enseignant"`), utilisez ce `access_token`.
2. **`GET /api/v1/candidates`** → `200 OK` (uniquement les candidats liés par un rendez-vous, ex. Sarra Ben Ali `candidate_id=1`).
3. **`GET /api/v1/candidates/1`** & **`GET /api/v1/candidates/1/summary`** → `200 OK`.
4. **`GET /api/v1/conversations/1/messages`** & **`GET /api/v1/conversations/1/memory`** → `200 OK` (lecture seule autorisée pour l'enseignant affecté).
5. **`PATCH /api/v1/recommendations/1`** `{"statut": "validée", "justification": "Profil solide en algorithmique"}` → `200 OK`.
6. **`POST /api/v1/preregistrations/1/decision`** `{"statut": "accepté"}` → `200 OK`.
7. **`GET /api/v1/appointments`** → `200 OK`.
8. **`POST /api/v1/appointments/1/outcome`**
   ```json
   { "decision_finale": "admis", "observations": "Très bon niveau technique lors de l'entretien." }
   ```
   → `200 OK`.
9. **`GET /api/v1/stats/qcm`** → `200 OK`.
10. **Conversion Visiteur → Candidat (`POST /api/v1/auth/convert`) :**
    - Créez une session visiteur (`POST /api/v1/sessions` → `sid_conv`), démarrez une conversation avec ce visiteur, puis en tant qu'Enseignant appelez :
    ```json
    {
      "session_id": "<sid_conv>",
      "email": "visiteur.converti@gmail.com",
      "nom": "Kammoun",
      "prenom": "Meriem"
    }
    ```
    → `201 Created` (`temporary_password` généré, `must_change_password: true`).
    - Connectez-vous avec ce compte converti (`POST /api/v1/auth/login`) :
      - Appelez `GET /api/v1/candidates/me` → **`403 AUTH_010`** (changement de mot de passe requis).
      - Appelez `POST /api/v1/auth/change-password` (`current_password`, `new_password: "NewPass2026!"`) → `204 No Content`.
      - Reconnectez-vous avec `NewPass2026!` → `GET /api/v1/conversations` contient la conversation du visiteur !

---

### FLOW 6 — Parcours Administrateur unifié (`admin@smartcampus.tn`)

1. **`POST /api/v1/auth/login`**
   ```json
   { "email": "admin@smartcampus.tn", "password": "AdminSmartCampus2026!" }
   ```
   → `200 OK` (`role: "Administrateur"`).
2. **Gestion des utilisateurs :**
   - `POST /api/v1/auth/users` (créer un `Enseignant`) → `201 Created`.
   - `GET /api/v1/auth/users` → `200 OK`.
   - `PATCH /api/v1/auth/users/{user_id}` (`{"is_active": false}`) → `200 OK` (coupe immédiatement ses jetons).
3. **CRUD Formations & Hiérarchie :**
   - `POST /api/v1/formations/` → `201 Created` (`fid`).
   - `POST /api/v1/formations/{fid}/tarifs` → `201 Created`.
   - `POST /api/v1/formations/{fid}/specialites` → `201 Created` (`sp_id`).
   - `POST /api/v1/formations/specialites/{sp_id}/programmes` → `201 Created` (`prog_id`).
   - `POST /api/v1/formations/programmes/{prog_id}/matieres` → `201 Created`.
   - `PUT /api/v1/formations/{fid}` & `DELETE /api/v1/formations/{fid}`.
4. **Documents & Corpus RAG :**
   - `POST /api/v1/documents` (multipart : fichier `.txt`/`.pdf`, `doc_type="brochure"`, `etablissement="IIT"`) → `201 Created` (`doc_id`). *(Renvoyer le même fichier → `409 DOC_002`).*
   - `GET /api/v1/documents`, `GET /api/v1/documents/{doc_id}/status`, `POST /api/v1/documents/{doc_id}/reindex` → `200 OK`.
   - `POST /api/v1/documents/rag/search` `{"query": "Ingénieur IIT", "top_k": 3}` → `200 OK`.
5. **Affectation Enseignant :**
   - `POST /api/v1/candidates/1/auto-assign` → `200 OK`.
   - `PATCH /api/v1/candidates/1/assign` `{"enseignant_id": 2, "motif": "Validation entretien"}` → `200 OK`.
   - `GET /api/v1/candidates/1/assignment` → `200 OK`.
6. **Supervision, Logs & Statistiques :**
   - `GET /api/v1/admin/agents/status` → `200 OK` (vérifie l'état en direct du LLM `qwen2.5:7b`).
   - `GET /api/v1/admin/logs`, `GET /api/v1/admin/metrics` → `200 OK`.
   - `GET /api/v1/stats/overview`, `/stats/programs`, `/stats/funnel`, `/stats/qcm` → `200 OK`.
   - `POST /api/v1/notifications/send` `{"user_id": 4, "title": "Rappel", "message": "Entretien demain", "type": "Annonce"}` → `201 Created`.

---

### FLOW 7 — Cas de test d'erreurs, sécurité & RGPD (à vérifier systématiquement)

| Cas à tester dans Swagger UI | Requête | Code HTTP & `error.code` attendus |
| :--- | :--- | :--- |
| Sans aucun jeton sur route protégée | `GET /api/v1/candidates` (sans header ni cookie) | `401` (`AUTH_002`) |
| Visiteur sur route Admin ou Candidat | `GET /api/v1/admin/metrics` avec `X-Session-Token` | `403` (`AUTH_003`) |
| Candidat sur route Admin | `GET /api/v1/auth/users` avec token Candidat | `403` (`AUTH_003`) |
| Enseignant sur chat ou candidat non affecté | `POST /api/v1/conversations` avec token Enseignant | `403` (`AUTH_003`) |
| Refresh token utilisé comme Access token | `GET /api/v1/auth/me` avec `Authorization: Bearer <refresh_token>` | `401` (`AUTH_002`) |
| Rotation + vol de refresh token | Appeler 2× `POST /api/v1/auth/refresh` avec le même `refresh_token` | 1re : `200` · 2e : `401` (`AUTH_004`) + sessions coupées |
| Déconnexion (`logout`) | `POST /api/v1/auth/logout` puis `GET /api/v1/auth/me` avec l'ancien token | `204` puis `401` (`AUTH_002`) |
| Brute-force login | 5 mauvais mots de passe puis 6e tentative | `423` (`AUTH_005`) + en-tête `Retry-After` |
| Consentement RGPD manquant | `POST /api/v1/preregistrations` avec `"consent_rgpd": false` | `422` (`CANDIDATE_002`) |
| Droit à l'effacement RGPD (Visiteur) | `DELETE /api/v1/sessions/me` puis `GET /api/v1/sessions/me` | `204` puis `401` (`AUTH_002`) |
| Suppression conversation RGPD | `DELETE /api/v1/conversations/{id}` | `204` |
| LLM indisponible / Timeout | Stopper `ollama` et appeler `POST /api/v1/llm/chat` | `503` (`LLM_003`) / Timeout : `504` (`LLM_002`) |
