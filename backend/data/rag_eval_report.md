# Rapport d'Évaluation RAG & RAGAS — SmartCampus AI

- **Date (UTC)** : 2026-12-15T18:47:40.243647+00:00
- **Questions évaluées** : 3 (2 dans le corpus, 1 hors-corpus `UNK-*`)
- **Paramètre `top_k`** : 3

## 1. Métriques Globales

| Métrique | Score |
| :--- | :---: |
| **Retrieval Hit@3** | 0.5 |
| **Retrieval MRR@3** | 0.5 |
| **Retrieval Precision@3** | 0.5 |
| **Retrieval Recall@3** | 0.5 |
| **Retrieval MAP@3** | 0.5 |
| **Taux de refus anti-hallucination (`UNK-*`)** | 0.0 |
| **Latence moyenne recherche (ms)** | 3062.3333 |
| **Latence moyenne LLM chat (ms)** | 12240.0 |
| **RAGAS Faithfulness** | 0.25 |
| **RAGAS Answer Relevancy** | 0.7318 |
| **RAGAS Context Precision** | 1.0 |
| **RAGAS Context Recall** | 1.0 |

## 2. Recommandations d'Ajustement

- Hit@K < 80% : augmenter `top_k` (ex. de 3 à 5 dans `ConversationService.compute_rag_top_k()` de `backend/app/services/conversation_service.py`) ou élargir les synonymes dans `DocumentService._expand_query_tokens()` (`backend/app/services/document_service.py`).
- MRR < 0.60 : les bons passages remontent mais pas assez haut ; réduire `chunk_size` (ex. 1000 -> 750) et ajuster `overlap` (180 -> 150) dans `DocumentService._chunk_text()` pour des embeddings plus ciblés.
- RAGAS `faithfulness` < 0.85 : baisser `LLM_TEMPERATURE` (ex. 0.3 -> 0.1 dans `backend/.env` / `app/core/config.py`) pour réduire les extrapolations.
- Taux de refus UNK-* < 100% : renforcer `OFFICIAL_GUARDRAIL_PROMPT` dans `backend/app/services/llm_service.py` et vérifier qu'aucun document de test polluant n'est publié.

## 3. Détail par Question

| ID | Cat. | Hit | MRR | Prec | Rec | AP | Refus UNK | Sources retrouvées |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| FORM-01 | FORM | 1.0 | 1.0 | 1.0 | 1.0 | 1.0 | None | filieres ingenieur genie informatique 2 f26d6e — Cycle Ingénieur Génie Informatique à Sfax | IIT (IIT), filieres ingenieur genie informatique 2 f26d6e — GLID – Génie Logiciel et Informatique Décisionnelle (IIT) |
| TAR-01 | TAR | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | None | test procedure et frais dinscription fe5a38 — Frais d'Inscription IIT Sfax | Procédure d'Admission (IIT), prepa 749668 — Cycle Préparatoire Ingénieur à Sfax | IIT (IIT), Presentation Passeport des Etudes — Frais de scolarité : (IIT) |
| UNK-01 | UNK | None | None | None | None | None | False | index cb2a85 — Qu'est-ce qu'un Master of Science (MSc) in Finance ? (ISB), index b6dade — Qu'est-ce qu'un Master of Business Administration (MBA) ? (ISB), index 629753 — Quels débouchés après une Licence en Business Administration ? (ISB) |
