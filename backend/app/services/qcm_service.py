"""
Service QCM — génération et évaluation des QCM adaptatifs.
Strictement conforme au diagramme de classes UML.

QCM lié à Preinscription via preinscription_id.
Question lié à QCM via qcm_id.
ReponseQuestion liée à Question via question_id.
"""
from datetime import date
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from app.core.exceptions import ResourceNotFoundException
from app.models.qcm import Preinscription, QCM, Question, ReponseQuestion
from app.schemas.qcm import QCMResultResponse, ReponseSubmission

IIT_QUESTION_BANK: List[Dict[str, Any]] = [
    {
        "contenu": "Quelle structure de données est la plus adaptée pour une file d'attente FIFO (First In, First Out) ?",
        "options": [
            "Une pile (Stack / LIFO)",
            "Une file d'attente (Queue)",
            "Un graphe non orienté",
            "Une table de constantes",
        ],
        "correctReponse": 2,
        "niveau": "Intermédiaire",
        "categorie": "Algorithmique & Code",
    },
    {
        "contenu": "Quel est le rôle principal d'un middleware dans une architecture API web ?",
        "options": [
            "Intercepter et traiter les requêtes/réponses (authentification, logs, sécurité)",
            "Remplacer intégralement la base de données PostgreSQL",
            "Compiler les feuilles de style CSS dans le navigateur",
            "Désactiver le protocole HTTPS en production",
        ],
        "correctReponse": 1,
        "niveau": "Intermédiaire",
        "categorie": "Algorithmique & Code",
    },
    {
        "contenu": "En Machine Learning, que permet principalement d'éviter la régularisation (L1/L2) ?",
        "options": [
            "L'augmentation de la bande passante réseau",
            "Le surapprentissage (overfitting) sur les données d'entraînement",
            "La perte des clés primaires SQL",
            "La conversion de fichiers PDF en images",
        ],
        "correctReponse": 2,
        "niveau": "Avancé",
        "categorie": "Logique & Math",
    },
    {
        "contenu": "Si la complexité temporelle d'un algorithme passe de O(n²) à O(n log n) pour n = 10 000, quel est l'effet principal ?",
        "options": [
            "Le temps d'exécution augmente fortement",
            "Le temps d'exécution diminue très nettement",
            "Les résultats deviennent aléatoires",
            "La connexion réseau est coupée",
        ],
        "correctReponse": 2,
        "niveau": "Intermédiaire",
        "categorie": "Logique & Math",
    },
    {
        "contenu": "Dans une base de données relationnelle SQL, à quoi sert principalement une clé étrangère (Foreign Key) ?",
        "options": [
            "Garantir l'intégrité référentielle entre deux tables",
            "Modifier automatiquement le thème sombre de l'interface",
            "Supprimer toutes les données sans sauvegarde",
            "Crypter les mots de passe sans sel",
        ],
        "correctReponse": 1,
        "niveau": "Facile",
        "categorie": "Algorithmique & Code",
    },
    {
        "contenu": "Quelle pratique caractérise le mieux la gestion de projet agile (Scrum) en ingénierie ?",
        "options": [
            "Des itérations courtes (sprints) avec validations et retours fréquents",
            "Une livraison unique en fin de projet sans test intermédiaire",
            "L'absence totale de planification et de suivi d'avancement",
            "La suppression systématique des revues de code",
        ],
        "correctReponse": 1,
        "niveau": "Facile",
        "categorie": "Sciences & Technique",
    },
]

ISB_QUESTION_BANK: List[Dict[str, Any]] = [
    {
        "contenu": "Quel indicateur financier mesure directement le rendement d'un investissement par rapport à son coût initial ?",
        "options": [
            "Le ROI (Return on Investment)",
            "Le taux de rotation des bureaux",
            "Le nombre d'e-mails internes échangés",
            "L'ancienneté du parc informatique",
        ],
        "correctReponse": 1,
        "niveau": "Facile",
        "categorie": "Finance & Comptabilité",
    },
    {
        "contenu": "Dans un bilan comptable, quels éléments relèvent principalement de l'actif circulant ?",
        "options": [
            "Les stocks, créances clients et disponibilités à court terme",
            "Les terrains et brevets détenus durablement",
            "Le capital social apporté par les associés",
            "Les emprunts obligataires à échéance de 15 ans",
        ],
        "correctReponse": 1,
        "niveau": "Intermédiaire",
        "categorie": "Finance & Comptabilité",
    },
    {
        "contenu": "Quel est l'objectif principal d'un tableau de bord de Business Intelligence (BI) ?",
        "options": [
            "Transformer les données brutes en indicateurs fiables pour la prise de décision",
            "Remplacer entièrement le droit du travail",
            "Archiver des vidéos sans indexation",
            "Désactiver la comptabilité analytique",
        ],
        "correctReponse": 1,
        "niveau": "Facile",
        "categorie": "Logique & Analyse",
    },
    {
        "contenu": "Si le chiffre d'affaires progresse de 20 % tandis que les charges variables augmentent de 5 %, que se passe-t-il pour la marge sur coûts variables ?",
        "options": [
            "Elle progresse significativement en valeur",
            "Elle devient obligatoirement nulle",
            "Elle disparaît du compte de résultat",
            "Elle impose une réduction immédiate du capital",
        ],
        "correctReponse": 1,
        "niveau": "Intermédiaire",
        "categorie": "Logique & Analyse",
    },
    {
        "contenu": "À quoi sert l'analyse SWOT dans l'élaboration d'une stratégie d'entreprise ?",
        "options": [
            "Évaluer les Forces, Faiblesses, Opportunités et Menaces d'une organisation",
            "Calculer les retenues à la source sur les salaires",
            "Configurer un serveur DNS d'entreprise",
            "Imprimer des contrats commerciaux sans relecture",
        ],
        "correctReponse": 1,
        "niveau": "Facile",
        "categorie": "Management & Stratégie",
    },
    {
        "contenu": "Quelle approche caractérise un marketing digital piloté par la donnée (data-driven) ?",
        "options": [
            "La segmentation des audiences, le suivi des conversions et la personnalisation",
            "L'envoi non ciblé de prospectus sans mesure d'impact",
            "La suppression de tout canal d'écoute client",
            "La fixation des prix sans étude de la demande",
        ],
        "correctReponse": 1,
        "niveau": "Intermédiaire",
        "categorie": "Management & Stratégie",
    },
]

LEGACY_OPTIONS_MAP: Dict[str, List[str]] = {
    "Quelle structure de données est la plus adaptée pour une file d'attente FIFO ?": IIT_QUESTION_BANK[0]["options"],
    "Quel est le rôle principal d'un middleware dans une architecture API web ?": IIT_QUESTION_BANK[1]["options"],
    "En Machine Learning, que permet d'éviter la régularisation ?": IIT_QUESTION_BANK[2]["options"],
}


class QCMService:
    @staticmethod
    def resolve_option_texts(question: Question) -> List[str]:
        sorted_reps = sorted(question.reponses, key=lambda r: r.id)
        if sorted_reps and all(getattr(r, "contenu", None) for r in sorted_reps):
            return [str(r.contenu) for r in sorted_reps]
        legacy = LEGACY_OPTIONS_MAP.get(question.contenu)
        if legacy:
            return legacy
        letters = ["A", "B", "C", "D", "E", "F"]
        count = max(4, len(sorted_reps))
        return [f"Option {letters[i] if i < len(letters) else i + 1}" for i in range(count)]

    @staticmethod
    def _detect_universite(db: Session, preinscription_id: int) -> tuple[str, str]:
        prereg = db.query(Preinscription).filter(Preinscription.id == preinscription_id).first()
        if not prereg:
            return "IIT", ""
        formation_nom = prereg.formation.nom if prereg.formation else ""
        uni_raw = (
            (prereg.formation.universite if prereg.formation else None)
            or (prereg.candidat.universite if prereg.candidat else None)
            or "IIT"
        )
        uni = "ISB" if str(uni_raw).strip().upper() == "ISB" else "IIT"
        return uni, formation_nom

    @staticmethod
    def _is_question_correct(question: Question, sorted_reps: List[ReponseQuestion]) -> Optional[bool]:
        selected_indices = [idx for idx, r in enumerate(sorted_reps) if bool(r.estSelectionne)]
        if not selected_indices:
            return False
        correct_val = question.correctReponse
        if correct_val is None:
            return True
        for idx in selected_indices:
            rep_obj = sorted_reps[idx]
            if rep_obj.id == correct_val or (idx + 1) == correct_val:
                return True
        return False

    @staticmethod
    def build_qcm_details(db: Session, qcm: QCM) -> Dict[str, Any]:
        questions = sorted(qcm.questions, key=lambda q: q.id)
        total = len(questions)
        correct_count = 0
        domain_totals: Dict[str, int] = {}
        domain_correct: Dict[str, int] = {}

        for q in questions:
            sorted_reps = sorted(q.reponses, key=lambda r: r.id)
            cat = q.categorie or "Général"
            domain_totals[cat] = domain_totals.get(cat, 0) + 1
            if QCMService._is_question_correct(q, sorted_reps):
                correct_count += 1
                domain_correct[cat] = domain_correct.get(cat, 0) + 1

        score_par_domaine = {
            cat: round((domain_correct.get(cat, 0) / count) * 100)
            for cat, count in domain_totals.items()
            if count > 0
        }

        uni, formation_nom = QCMService._detect_universite(db, qcm.preinscription_id)
        score_val = round(qcm.score) if qcm.score is not None else round((correct_count / max(1, total)) * 100)
        niveau = qcm.niveau or ("Avancé" if score_val >= 70 else ("Intermédiaire" if score_val >= 40 else "Débutant"))

        if not formation_nom:
            formation_nom = (
                "Licence Business Intelligence & Management (ISB)"
                if uni == "ISB"
                else "Cycle Ingénieur en Génie Logiciel & Informatique (IIT)"
            )

        recommandation_ia = (
            f"Évaluation {uni} validée avec un score de {score_val}% (niveau {niveau}). "
            f"Profil compatible avec la filière « {formation_nom} »."
        )

        return {
            "questions_total": total,
            "questions_correctes": correct_count,
            "score_par_domaine": score_par_domaine,
            "universite_suggeree": uni,
            "filiere_suggeree": formation_nom,
            "recommandation_ia": recommandation_ia,
        }

    @staticmethod
    def generate_qcm(db: Session, preinscription_id: int) -> QCM:
        """
        Génère un QCM lié à une Preinscription avec des questions et options réelles
        adaptées à l'établissement ciblé (IIT ou ISB).
        """
        uni, _ = QCMService._detect_universite(db, preinscription_id)
        question_bank = ISB_QUESTION_BANK if uni == "ISB" else IIT_QUESTION_BANK

        qcm = QCM(
            preinscription_id=preinscription_id,
            datePassation=date.today(),
            niveau="Intermédiaire",
        )
        db.add(qcm)
        db.flush()

        for q_data in question_bank:
            question = Question(
                qcm_id=qcm.id,
                contenu=q_data["contenu"],
                correctReponse=q_data["correctReponse"],
                niveau=q_data["niveau"],
                categorie=q_data["categorie"],
            )
            db.add(question)
            db.flush()
            for opt_text in q_data["options"]:
                rq = ReponseQuestion(
                    question_id=question.id,
                    contenu=opt_text,
                    estSelectionne=False,
                )
                db.add(rq)

        db.commit()
        db.refresh(qcm)
        return qcm

    @staticmethod
    def evaluate_qcm(db: Session, qcm_id: int, reponses: List[ReponseSubmission]) -> QCMResultResponse:
        """
        Corrige le QCM en vérifiant l'option réellement choisie par rapport à `correctReponse`,
        enregistre le choix en base et calcule le score (0-100) + détail par domaine.
        """
        qcm = db.query(QCM).filter(QCM.id == qcm_id).first()
        if not qcm:
            raise ResourceNotFoundException("QCM", qcm_id)

        questions = {q.id: q for q in qcm.questions}
        correct_count = 0

        for rep in reponses:
            q = questions.get(rep.question_id)
            if not q:
                continue

            sorted_reps = sorted(q.reponses, key=lambda r: r.id)
            if not sorted_reps:
                continue

            if rep.reponse_id is not None:
                chosen_idx = next((idx for idx, r in enumerate(sorted_reps) if r.id == rep.reponse_id), None)
                for idx, r in enumerate(sorted_reps):
                    r.estSelectionne = (idx == chosen_idx)
            elif rep.selected_index is not None and 0 <= rep.selected_index < len(sorted_reps):
                for idx, r in enumerate(sorted_reps):
                    r.estSelectionne = (idx == rep.selected_index)
            else:
                # Compatibilité avec d'anciens clients envoyant seulement estSelectionne=True
                for idx, r in enumerate(sorted_reps):
                    if idx == 0:
                        r.estSelectionne = bool(rep.estSelectionne)
                    else:
                        r.estSelectionne = False
                if rep.estSelectionne:
                    correct_count += 1
                continue

            if QCMService._is_question_correct(q, sorted_reps):
                correct_count += 1

        total = max(1, len(questions))
        score = round((correct_count / total) * 100, 1)
        niveau = "Avancé" if score >= 70 else ("Intermédiaire" if score >= 40 else "Débutant")

        qcm.score = score
        qcm.niveau = niveau
        qcm.datePassation = date.today()
        db.commit()
        db.refresh(qcm)

        details = QCMService.build_qcm_details(db, qcm)
        return QCMResultResponse(
            qcm_id=qcm.id,
            score=score,
            niveau=qcm.niveau,
            datePassation=qcm.datePassation,
            details=details,
        )


qcm_service = QCMService()
