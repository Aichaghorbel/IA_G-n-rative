# SmartCampus AI — Frontend Angular

Application web moderne développée en **Angular** pour la plateforme SmartCampus AI. Elle offre le chat multimodal (texte, audio tunisien/Arabizi/français), l'espace candidat (profil, recommandations, QCM, rendez-vous), l'espace enseignant (conduite d'entretien, consultation des dossiers affectés) et le tableau de bord administrateur (IIT & ISB, statistiques, gestion des documents RAG et supervision des agents).

## Prérequis
- **Node.js** >= 18.x ou 20.x
- **npm** >= 9.x
- **Angular CLI** >= 17 (`npm install -g @angular/cli`)

## Installation
```bash
cd frontend
npm install
```

## Configuration du proxy de développement
Le fichier `proxy.conf.json` redirige les requêtes `/api` et `/ws` vers le backend FastAPI local (`http://localhost:8000`).

## Démarrage en mode développement
```bash
npm start
# ou
ng serve --proxy-config proxy.conf.json
```
L'application sera accessible sur : **http://localhost:4200**

## Rôles gérés côté client
1. **Visiteur (V)** : Chat anonyme, exploration des filières IIT/ISB, demande d'OTP et préinscription.
2. **Candidat (C)** : Accès au profil enrichi, passage du QCM, suivi du rendez-vous d'admission.
3. **Enseignant (E)** : Fiches des candidats affectés, saisie de l'évaluation d'entretien (`POST /appointments/{id}/outcome`).
4. **Administrateur (A)** : Gestion globale (IIT & ISB unifiés), téléversement de documents RAG, validation d'affectation automatique.
