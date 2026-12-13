# Guide des Tests Unitaires et d'Intégration Backend

Ce document détaille l'ensemble des tests automatisés présents dans `SmartCampus/backend/tests/` et explique comment les exécuter et les interpréter.

---

## 1. Inventaire des suites de tests (`backend/tests/`)

| Fichier | Portée | Points vérifiés |
| :--- | :--- | :--- |
| `test_llm.py` | **Service LLM, US-006 & Résilience** | Protection de `LLM_API_KEY` (`SecretStr`, masquage logs/santé/401), garde-fous officiels dans le prompt système, fenêtre de contexte, échanges multi-tours en français via `/api/v1/llm/chat` et `/api/v1/conversations/{id}/messages`, questions ambiguës, questions administratives non vérifiées, erreurs `503 LLM_001/LLM_003`, `504 LLM_002`, `502 LLM_004/LLM_005`, mode fallback vs strict. |
| `test_security_roles.py` | **Sécurité, RBAC & SA-29** | Rotation/réutilisation de refresh tokens, révocation au logout, verrouillage brute-force `423 AUTH_005`, changement obligatoire de mot de passe `AUTH_010`, matrice des rôles (`Visiteur`, `Candidat`, `Enseignant`, `Administrateur`), chat libre visiteur, WebSocket, OTP, liaison de session `SA-29`, préinscription & QCM visiteur transférés à l'inscription, `/stats`, `/documents`, `/notifications`. |
| `test_auth.py` | **Authentification de base** | Création de session anonyme, login valide/invalide, flux OTP, `/auth/me`. |
| `test_formations.py` | **Catalogue Formations & CRUD** | Liste publique, détails, validation 422, RBAC, cycle de vie Formations / Tarifs / Spécialités / Programmes / Matières, règle de publication (`brouillon` invisible aux candidats/visiteurs). |
| `test_class_diagram_models.py` | **Conformité Diagramme UML** | Vérification stricte de toutes les tables, attributs et relations SQLAlchemy conformes à `SmartCampus-ClassDiagram.jpg`. |
| `test_error_handling.py` | **Format d'erreurs officiel** | Format standard JSON (`error.code`, `message`, `details`, `timestamp`, `request_id`) sur 404, 422, 403 et consentement RGPD manquant (`CANDIDATE_002`). |
| `test_api_docs.py` | **OpenAPI & Swagger** | Disponibilité de `/docs`, `/redoc` et `/api/v1/openapi.json`. |

---

## 2. Exécution des tests

### Option A — Dans Docker (recommandé, utilise PostgreSQL du conteneur)
```powershell
cd SmartCampus
docker compose exec backend pytest -v
```

Pour cibler uniquement les tests LLM :
```powershell
docker compose exec backend pytest tests/test_llm.py -v
```

### Option B — En local (depuis `SmartCampus/backend` avec Python 3.12)
```powershell
cd SmartCampus\backend
pytest -v
```

---

## 3. Stratégie de test du LLM (`test_llm.py`)

Les tests automatisés `test_llm.py` utilisent `httpx.MockTransport` sur `app.services.llm_service.httpx.Client` afin :
1. D'être **100 % déterministes et rapides** en CI même sans GPU ni modèle de 4.7 Go chargé ;
2. D'inspecter exactement les **payloads JSON transmis à Ollama** (vérification du prompt système avec garde-fous, injection du profil US-006 et de l'historique des tours précédents) ;
3. De simuler de manière fiable les pannes réseau (`ConnectError`), dépassements de délai (`ReadTimeout`), saturations (`503`), erreurs d'authentification (`401` sans fuite de `LLM_API_KEY`) et réponses vides (`502`).

Pour tester ensuite avec le **vrai modèle `qwen2.5:7b` en direct**, suivez les flows pas à pas du fichier [docs/README.md](./README.md).
