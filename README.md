# 🎓 SmartCampus AI — Plateforme Agentique d'Orientation Universitaire

> **Projet N°3 — IA Générative (3ème année Génie Informatique, Semestre 1 · 2026-2027)**  
> **Établissements :** Institut International de Technologie (**IIT**) & International School of Business (**ISB**)  
> **Université :** Université Nord-Américaine (**UNA**), Sfax, Tunisie  
> **Enseignant responsable :** Taoufik Ben Abdallah

---

## 📑 Sommaire
1. [Présentation du Système](#-présentation-du-système)
2. [Conformité Stricte au Diagramme de Classes UML](#-conformité-stricte-au-diagramme-de-classes-uml)
3. [Architecture Technique & Principes SOLID](#-architecture-technique--principes-solid)
4. [Design Patterns Implémentés](#-design-patterns-implémentés)
5. [Documentation Interactive Swagger UI & OpenAPI](#-documentation-interactive-swagger-ui--openapi)
6. [Configuration & Variables d'Environnement (.env)](#-configuration--variables-denvironnement-env)
7. [Déploiement Docker Compose (PostgreSQL, pgAdmin, Redis, Backend)](#-déploiement-docker-compose)
8. [Script de Démarrage & Seeding de la Base](#-script-de-démarrage--seeding-de-la-base)
9. [Suites de Tests & Validation (pytest)](#-suites-de-tests--validation-pytest)
10. [Comptes & Identifiants de Démonstration](#-comptes--identifiants-de-démonstration)

---

## 🌟 Présentation du Système

**SmartCampus AI** est une solution complète d'orientation universitaire guidée par des agents IA autonomes et multimodaux. Elle accompagne les futurs étudiants tunisiens et internationaux dans le choix de leur parcours d'ingénierie à l'**IIT** ou de management/finance à l'**ISB**.

### Fonctionnalités Clés :
- 🗣️ **Chat Multimodal & Trilingue :** Support natif du Français, du Dialecte Tunisien (Derja) et de l'Arabizi avec transcription vocale Whisper.
- 📚 **RAG Hybride Spécialisé :** Recherche sémantique vectorielle (`pgvector`) sur les règlements d'études, programmes de cours et brochures officielles.
- 🎯 **QCMs Adaptatifs :** Évaluation des prérequis scientifiques et managériaux avec calcul de niveau automatique.
- 🧭 **Recommandations Sur-Mesure :** Moteur d'affinité académique croisant compétences, cursus souhaité et débouchés.
- 📅 **Cycle de Vie Candidat :** Gestion de la session anonyme du Visiteur, conversion en Candidat officiel, préinscription, prise de rendez-vous et entretien de sélection avec les enseignants.

---

## 📐 Conformité Stricte au Diagramme de Classes UML

Le backend reflète **strictement et sans ajout superflu** le diagramme de classes officiel (`SmartCampus.drawio` Page 1 et `SmartCampus-ClassDiagram.jpg`).

```mermaid
classDiagram
    direction TB

    class Utilisateur {
        +int id
        +String nom
        +String prenom
        +String email
        +String motDePasse
        +String telephone
    }

    class Enseignant {
        +Departement departement
        +Grade gradAcademique
        +String specialite
        +Universite universite
    }

    class Responsable {
        +Universite universite
    }

    Utilisateur <|-- Enseignant : Héritage
    Utilisateur <|-- Responsable : Héritage

    class Notification {
        +int id
        +typeNotif type
        +String contenu
        +Date dateEnvoi
        +bool envoyee
    }
    Utilisateur "1" --> "0..*" Notification : recevoir

    class Visiteur {
        +int id
        +String sessionToken
        +String ip_address
        +Date dateVisite
    }

    class Candidat {
        +String CIN
        +String passport
        +String pays
        +Date dateNaissance
        +Sexe sexe
        +String adresse
        +Universite universite
    }
    Visiteur "1" --> "1" Candidat : devenir

    class ProfilCandidat {
        +int id
        +Diplome dernierDiplomeObtenu
        +String anneeObtention
        +DiplomeSouhaite diplomeSouhaite
        +Niveau niveau
        +Cours cours
        +Source sourceConnaissanceUniversite
    }
    Candidat "1" --> "1" ProfilCandidat : avoir

    class Formation {
        +int id
        +String nom
        +Universite universite
        +String description
        +String objectif
        +int duree
        +String debouches
        +String conditionsAdmission
        +String prerequis
    }

    Candidat "0..*" -- "0..*" Formation : s'inscrire

    class Tarif {
        +int id
        +float montant_9mois
        +TypeTarif type
        +String Annee
        +Devise devise
    }
    Formation "1" --> "1..*" Tarif : posseder

    class Equivalence {
        +int id
        +String desciption
        +String conditions
        +Diplome formation_Origine
    }
    Formation "1" --> "0..*" Equivalence : concerner

    class Specialite {
        +int id
        +String nom
        +String description
    }
    Formation "1" --> "1..*" Specialite

    class ProgrammeEtude {
        +int id
        +String nom
        +String description
        +int semestre
    }
    Specialite "1" --> "1..*" ProgrammeEtude

    class Matiere {
        +int id
        +String nom
        +String description
        +int coefficient
        +int volumeHoraire
    }
    ProgrammeEtude "1" --> "1..*" Matiere

    class Preinscription {
        +int id
        +Date dateCreation
        +StatutPreinscription statut
    }
    Candidat "1" --> "0..*" Preinscription
    Formation "1" --> "0..*" Preinscription

    class QCM {
        +int id
        +float score
        +Date datePassation
        +NiveauQSM niveau
    }
    Preinscription "1" --> "1" QCM : generer

    class Question {
        +int id
        +String contenu
        +id correctReponse
        +NiveauQuestion niveau
        +Categorie categorie
    }
    QCM "1" --> "1..*" Question

    class ReponseQuestion {
        +int id
        +bool estSelectionne
    }
    Question "1" --> "1..*" ReponseQuestion : Reponse

    class Recommandation {
        +int id
        +String nom
        +float scoreComptabilite
        +String justification
        +DateTime dateGeneration
        +StatutRecommandation statut
    }
    Candidat "1" --> "0..*" Recommandation : recevoir
    Formation "1" --> "0..*" Recommandation : concerner

    class RendezVous {
        +int id
        +DateTime dateHeure
        +StatutRDV statut
        +String salleOuLien
    }
    Responsable "1" --> "0..*" RendezVous : organiser
    Enseignant "1" --> "0..*" RendezVous : organiser
    Candidat "1" --> "0..*" RendezVous : agir

    class Entretien {
        +int id
        +Avis avisEnseignant
        +String notes
        +DiplomeSouhaite oriantationFinale
        +stautEntretien staut
    }
    RendezVous "1" --> "0..1" Entretien : mener
    Enseignant "1" --> "0..1" Entretien : mener

    class Conversation {
        +int idConversation
        +String titre
        +bool estFavori
        +Date dateDernierModification
    }
    Visiteur "1" --> "0..*" Conversation : demarrer
    Candidat "1" --> "0..*" Conversation : demarrer
    Enseignant "1" --> "0..*" Conversation : agir

    class Message {
        +int idMessage
        +String contenu
        +Date dateEnvoi
    }
    Conversation "1" --> "1..*" Message

    class Reponse {
        +int id
        +String contenu
        +Date date
        +String source
    }
    Message "1" --> "1" Reponse : ReponseGeneree

    class Document {
        +int id
        +String nom
        +String description
        +CategorieDoc categorie
    }
    Responsable "1" --> "0..*" Document : importer

    class VersionDocument {
        +int id
        +String nomFichier
        +String cheminFichier
        +float taille
        +Date dateAjout
    }
    Document "1" --> "1..*" VersionDocument

    class TraitementDocument {
        +int id
        +TraitementType type
        +Date date
        +stautDoc statut
    }
    Document "1" --> "1..*" TraitementDocument : effectuer
```

### Table des Classes & Entités Métier

| # | Entité UML | Table PostgreSQL | Clés Étrangères (FK) | Respect Strict du Diagramme |
|---|---|---|---|---|
| 1 | **`Utilisateur`** | `users` | - | Classe de base avec nom, prénom, email, motDePasse, téléphone |
| 2 | **`Enseignant`** | `users` (STI) | - | Hérite de `Utilisateur`, possède `departement`, `gradAcademique`, `specialite`, `universite` |
| 3 | **`Responsable`** | `users` (STI) | - | Hérite de `Utilisateur`, possède `universite` |
| 4 | **`Notification`** | `notifications` | `user_id -> users.id` | Notification adressée à un `Utilisateur` |
| 5 | **`Visiteur`** | `visiteurs` | - | Jeton de session anonyme, IP et date de visite |
| 6 | **`Candidat`** | `candidats` | `visiteur_id -> visiteurs.id`, `user_id -> users.id` | Profil officiel d'état civil issu de la conversion du `Visiteur` |
| 7 | **`ProfilCandidat`** | `profils_candidat` | `candidat_id -> candidats.id` | Dossier académique (diplômes, niveau, cours jour/soir, source) |
| 8 | **`Formation`** | `formations` | - | Cursus de formation avec description, durée, débouchés, admission |
| 9 | **`Tarif`** | `tarifs` | `formation_id -> formations.id` | Montant 9 mois, type (frais national / international), devise |
| 10 | **`Equivalence`** | `equivalences` | `formation_id -> formations.id` | Description, conditions d'équivalence, diplôme d'origine |
| 11 | **`Specialite`** | `specialites` | `formation_id -> formations.id` | Spécialité d'ingénierie ou de management rattachée à une Formation |
| 12 | **`ProgrammeEtude`** | `programmes_etude` | `specialite_id -> specialites.id` | Programme semestriel d'une Spécialité |
| 13 | **`Matiere`** | `matieres` | `programme_id -> programmes_etude.id` | Matière avec coefficient et volume horaire |
| 14 | **`Preinscription`** | `preinscriptions` | `candidat_id`, `formation_id` | Candidature officielle avec date et statut |
| 15 | **`QCM`** | `qcms` | `preinscription_id -> preinscriptions.id` (1-to-1) | Généré par la préinscription. **Aucune FK superflue** |
| 16 | **`Question`** | `questions` | `qcm_id -> qcms.id` | Question rattachée au QCM avec énoncé, catégorie et bonne réponse |
| 17 | **`Reponse` (QCM)** | `reponses_question` | `question_id -> questions.id` | Option de réponse liée **uniquement à sa question** (`estSélectionné`) |
| 18 | **`Recommandation`** | `recommendations` | `candidat_id`, `formation_id` | Recommandation personnalisée avec score d'affinité et justification |
| 19 | **`Conversation`** | `conversations` | `visiteur_id`, `candidat_id`, `enseignant_id` | Fil de discussion contextuel démarré par un Visiteur ou Candidat |
| 20 | **`Message`** | `messages` | `conversation_id -> conversations.idConversation` | Message textuel de la conversation |
| 21 | **`ReponseGeneree`** | `reponses` | `message_id -> messages.idMessage` (1-to-1) | Réponse synthétisée par l'agent IA avec source documentaire |
| 22 | **`RendezVous`** | `rendezvous` | `responsable_id`, `enseignant_id`, `candidat_id` | Rendez-vous sur campus ou visio |
| 23 | **`Entretien`** | `entretiens` | `rendezvous_id`, `enseignant_id` | Entretien d'orientation mené par l'enseignant avec avis et notes |
| 24 | **`Document`** | `documents` | `responsable_id -> users.id` | Document importé par le responsable pour le RAG |
| 25 | **`VersionDocument`** | `version_documents` | `document_id -> documents.id` | Historique des versions de fichiers physiques |
| 26 | **`TraitementDocument`** | `traitement_documents`| `document_id -> documents.id` | Journalisation des traitements (Ajout, Modification, Suppression) |

### Énumérations Officielles (14 Enums) :
1. `Universite` : `IIT`, `ISB`
2. `Diplome` : `Baccalauréat`, `Prépa`, `Licence`, `Mastère`
3. `Sexe` : `Homme`, `Femme`
4. `Niveau` : `1`, `2`, `3`
5. `Cours` : `cours de jour`, `cours de soir`
6. `TypeTarif` : `fraisNational`, `frais international`
7. `Devise` : `DT`, `€`
8. `Source` : `Réseaux sociaux`, `Amis/Parents`, `Site Web`, `SMS`, `Presse`, `Foire`, `Tourné Lycée`, `Evenement`, `Email`, `Radio/TV`, `Autre`
9. `DiplomeSouhaite` : 27 cursus officiels IIT & ISB
10. `StatutRDV` : `confirmé`, `reporté`, `Annulé`
11. `StatutPreinscription` : `accepté`, `refusé`
12. `StatutRecommandation` : `validée`, `ajustée`, `à validée`
13. `NiveauQSM` : `facile`, `difficile`, `moyenne`, `Avancé`, `Intermédiaire`, `A considérer`
14. `Categorie` : `Algorithmique`, `logiqueMath`, `gestionEtEconomie`
15. `Avis` : `Favorable`, `Défavorable`
16. `Departement` : 13 départements IIT & ISB
17. `SatutEntretien` : `Planifié`, `Terminé`
18. `CategorieDoc` : `Guide`, `Formation`
19. `TypeNotif` : `Confirmation`, `Annonce`
20. `TraitementType` : `Ajout`, `Modification`, `Suppression`
21. `StautDoc` : `En cours`, `Terminé`, `Erreur`
22. `Grade` : `MaitreAssistant`, `Assistant`, `ExpertProfessionnel`, `ProfesseurEnseignementSuperieur`, `MaitreConferences`

---

## 🏛️ Architecture Technique & Principes SOLID

### Les 5 Principes SOLID :
1. **Single Responsibility Principle (SRP) :**
   - Chaque fichier sous `app/models/` isole un agrégat métier précis (`candidate.py`, `formation.py`, `qcm.py`, `appointment.py`, `document.py`, `conversation.py`).
   - La validation est déléguée aux schémas Pydantic (`app/schemas/`), les règles métier aux services (`app/services/`), et l'exposition HTTP aux routeurs (`app/api/v1/endpoints/`).
2. **Open/Closed Principle (OCP) :**
   - L'héritage polymorphique SQLAlchemy `Single Table Inheritance` permet d'ajouter de nouveaux profils d'utilisateurs sans altérer la table centrale `users`.
   - La chaîne de composition `Formation -> Specialite -> ProgrammeEtude -> Matiere` est extensible sans modification du modèle parent.
3. **Liskov Substitution Principle (LSP) :**
   - `Enseignant` et `Responsable` dérivent de `User` / `Utilisateur` et peuvent se substituer à la classe de base dans les requêtes et les middlewares d'authentification.
4. **Interface Segregation Principle (ISP) :**
   - Schémas Pydantic spécialisés par cas d'usage (`CandidateProfileResponse`, `PreRegistrationResponse`, `QCMQuestionDTO`, `AppointmentResponse`).
5. **Dependency Inversion Principle (DIP) :**
   - Les contrôleurs dépendent de sessions abstraites via l'injection de dépendances FastAPI (`Depends(get_db)`), rendant le système agnostique du moteur de persistance.

---

## 🧩 Design Patterns Implémentés

| Design Pattern | Implémentation | Bénéfice |
|---|---|---|
| **Single Table Inheritance (STI)** | `User`, `Enseignant`, `Responsable` sur la table `users` avec colonne discriminateur `type_user` | Évite les jointures complexes et unifie l'authentification |
| **Domain-Driven Design (DDD) Aggregate** | Agrégat `Preinscription -> QCM -> Question -> ReponseQuestion` | Garantit la cohérence transactionnelle et évite les dépendances circulaires |
| **Composite Pattern** | `Formation -> Specialite -> ProgrammeEtude -> Matiere` | Modélisation arborescente naturelle de l'offre académique universitaire |
| **Data Transfer Object (DTO)** | Schémas Pydantic V2 (`app/schemas/`) | Découple la couche de persistance relationnelle de la sérialisation API |
| **State / Transition Pattern** | Cycle de vie du candidat : `Visiteur (session anonyme)` -> `Candidat (inscrit)` -> `Preinscription` | Suivi rigoureux de l'entonnoir d'admission |
| **Observer / Event Notification** | Modèle `Notification` lié à `User` pour les confirmations d'inscription et de rendez-vous | Traçabilité des alertes utilisateur |

---

## 📖 Documentation Interactive Swagger UI & OpenAPI

L'application intègre nativement une documentation Swagger interactive complète conforme à la spécification **OpenAPI 3.1** :

- **Swagger UI Interactive :** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Documentation ReDoc :** [http://localhost:8000/redoc](http://localhost:8000/redoc)
- **Spécification OpenAPI (JSON) :** [http://localhost:8000/api/v1/openapi.json](http://localhost:8000/api/v1/openapi.json)

### Sections Documentées dans Swagger UI :
- **`/api/v1/auth`** : Connexion, Déconnexion, Rafraîchissement de token JWT, Sessions anonymes visiteurs, OTP.
- **`/api/v1/formations`** : Consultation de l'offre de formations, tarifs, spécialités, matières et équivalences.
- **`/api/v1/candidates`** : Gestion des profils de candidature et états civils.
- **`/api/v1/preregistrations`** : Dépôt et validation des dossiers de préinscription.
- **`/api/v1/qcm`** : Génération de QCMs adaptatifs, soumission de réponses et calcul du score.
- **`/api/v1/recommendations`** : Algorithme d'orientation et recommandations personnalisées.
- **`/api/v1/appointments`** : Planification de rendez-vous et comptes-rendus d'entretiens.
- **`/api/v1/conversations`** : Historique conversationnel, streaming SSE et transcription vocale.
- **`/api/v1/documents`** : Gestion documentaire, vectorisation et recherche RAG.
- **`/api/v1/notifications`** : Boîte de réception des alertes candidats et enseignants.
- **`/api/v1/admin`** : Supervision, métriques et gestion globale de la plateforme.

---

## ⚙️ Configuration & Variables d'Environnement (.env)

Le fichier `.env` à la racine et dans `backend/.env` fournit toutes les variables nécessaires :

```env
# Mode & Environnement
ENVIRONMENT=development
DEBUG=True
APP_NAME="SmartCampus AI"
API_V1_STR="/api/v1"

# Base de données PostgreSQL 16 + pgvector
POSTGRES_USER=smartcampus
POSTGRES_PASSWORD=smartcampus_password
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=smartcampus
DATABASE_URL=postgresql+psycopg2://smartcampus:smartcampus_password@localhost:5432/smartcampus

# pgAdmin 4
PGADMIN_DEFAULT_EMAIL=admin@smartcampus.tn
PGADMIN_DEFAULT_PASSWORD=admin_password_2026
PGADMIN_PORT=5050

# Redis Cache & Sessions
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_URL=redis://localhost:6379/0

# MinIO S3 Object Storage
MINIO_ENDPOINT=localhost:9000
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=minioadmin_secret
MINIO_SECURE=False
MINIO_BUCKET_DOCS=smartcampus-docs
MINIO_BUCKET_AUDIO=smartcampus-audio

# Mailpit SMTP (Emails & OTP de test)
SMTP_HOST=localhost
SMTP_PORT=1025
EMAILS_FROM_EMAIL=contact@smartcampus.tn
EMAILS_FROM_NAME="SmartCampus AI"

# Sécurité & Tokens JWT
SECRET_KEY=smartcampus-super-secret-key-change-me-in-production-2026!
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=15
REFRESH_TOKEN_EXPIRE_DAYS=7
VISITOR_SESSION_EXPIRE_DAYS=30

# CORS & Frontend
FRONTEND_URL=http://localhost:4200
CORS_ORIGINS=["http://localhost:4200","http://127.0.0.1:4200","http://localhost:8000"]
```

---

## 🐳 Déploiement Docker Compose

L'ensemble de la pile logicielle est conteneurisée :

### 1. Démarrer les Services
```bash
docker compose up -d
```

### 2. Vérifier l'État des Conteneurs
```bash
docker compose ps
```
Résultat attendu :
- `smartcampus-postgres` (Port 5432) : PostgreSQL 16 avec extension `pgvector`
- `smartcampus-pgadmin` (Port 5050) : Interface d'administration web PostgreSQL
- `smartcampus-redis` (Port 6379) : Cache et gestion de sessions
- `smartcampus-backend` (Port 8000) : API FastAPI avec rechargement automatique

### 3. Accès aux Interfaces Web :
- **Swagger UI :** [http://localhost:8000/docs](http://localhost:8000/docs)
- **pgAdmin 4 :** [http://localhost:5050](http://localhost:5050) (Login: `admin@smartcampus.tn` / Password: `admin_password_2026`)
- **API Health Check :** [http://localhost:8000/health](http://localhost:8000/health)

---

## 🌱 Script de Démarrage & Seeding de la Base

Le script de seeding peuple la base de données PostgreSQL avec l'intégralité des données de démonstration conformes au diagramme :

```bash
docker compose exec backend python scripts/seed_demo_data.py
```
*Données injectées :*
- 1 Responsable de plateforme (`admin@smartcampus.tn`)
- 2 Enseignants académiques (IIT et ISB)
- Cursus complets IIT (Cycle Ingénieur Génie Logiciel) et ISB (Licence Business Analytics)
- Spécialités, Programmes semestriels et Matières
- Tarifs nationaux (DT) et internationaux (€)
- Équivalences et passerelles
- Candidats, Visiteurs, Profils académiques
- Préinscriptions, QCMs, Questions et Réponses
- Recommandations d'orientation
- Rendez-vous et Entretiens
- Documents RAG et Versions

---

## 🧪 Suites de Tests & Validation (pytest)

Le projet intègre une suite de tests unitaires et d'intégration validant le respect absolu du diagramme de classes et des endpoints :

```bash
docker compose exec backend pytest
```

### Détail des Tests :
- **`tests/test_class_diagram_models.py`** :
  * Instanciation et conformité des 22 classes du diagramme UML.
  * Validation stricte de la chaîne QCM (`Preinscription -> QCM -> Question -> ReponseQuestion`).
  * Vérification qu'aucune FK erronée n'existe sur `ReponseQuestion`.
  * Validation de la chaîne de composition académique (`Formation -> Specialite -> ProgrammeEtude -> Matiere`).
  * Validation des Rendez-vous, Entretiens et Notifications.
  * Validation du cycle de vie des Conversations et Réponses IA.
- **`tests/test_api_docs.py`** : Disponibilité et structure d'OpenAPI / Swagger UI.
- **`tests/test_auth.py`** : Authentification JWT, rôles RBAC et sessions anonymes.
- **`tests/test_formations.py`** : Récupération du catalogue des filières.
- **`tests/test_error_handling.py`** : Format standardisé des erreurs 4xx/5xx.

---

## 🔑 Comptes & Identifiants de Démonstration

| Rôle | Email | Mot de Passe | Établissement | Périmètre |
|---|---|---|---|---|
| **Responsable / Admin** | `admin@smartcampus.tn` | `AdminSmartCampus2026!` | IIT & ISB | Gestion globale, corpus RAG, supervision |
| **Enseignant IIT** | `enseignant.iit@smartcampus.tn` | `TeacherPassword2026!` | IIT | Génie Logiciel, entretiens, modération chat |
| **Enseignant ISB** | `enseignant.isb@smartcampus.tn` | `TeacherPassword2026!` | ISB | Business Analytics, entretiens |
| **Candidat IIT** | `sarra.benali@gmail.com` | `CandidatePassword2026!` | IIT | Espace candidat, QCM, préinscription |
| **Candidat ISB** | `youssef.trabelsi@gmail.com` | `CandidatePassword2026!` | ISB | Espace candidat, recommandations |

---

*SmartCampus AI © 2026-2027 — Université Nord-Américaine (IIT & ISB Sfax)*
