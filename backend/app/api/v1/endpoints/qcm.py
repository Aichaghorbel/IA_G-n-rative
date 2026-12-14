"""
Endpoints API pour les QCM adaptatifs.
Strictement conformes au diagramme de classes UML.

QCM lié à Preinscription via preinscription_id.
Question lié à QCM. ReponseQuestion liée à Question uniquement.
"""
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session
from app.api.ownership import assert_can_access_candidat
from app.api.deps import get_db, require_roles
from app.core.exceptions import AppException, ResourceNotFoundException
from app.core.rbac import Role
from app.models.qcm import QCM, Preinscription
from app.schemas.qcm import (
    QuestionDTO,
    QCMResponse,
    QCMResultResponse,
    QCMSubmissionRequest,
    ReponseQuestionDTO,
)
from app.services.qcm_service import qcm_service

router = APIRouter()


def _to_question_dtos(qcm: QCM) -> list[QuestionDTO]:
    dtos: list[QuestionDTO] = []
    for q in sorted(qcm.questions, key=lambda item: item.id):
        sorted_reps = sorted(q.reponses, key=lambda item: item.id)
        resolved_texts = qcm_service.resolve_option_texts(q)
        rep_dtos = [
            ReponseQuestionDTO(
                id=r.id,
                contenu=r.contenu or (resolved_texts[idx] if idx < len(resolved_texts) else f"Option {idx + 1}"),
                estSelectionne=bool(r.estSelectionne),
            )
            for idx, r in enumerate(sorted_reps)
        ]
        dtos.append(
            QuestionDTO(
                id=q.id,
                contenu=q.contenu,
                niveau=q.niveau,
                categorie=q.categorie,
                reponses=rep_dtos,
            )
        )
    return dtos


@router.post(
    "",
    response_model=QCMResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Générer un QCM lié à une Préinscription",
    description="Génère un QCM adaptatif personnalisé pour la préinscription donnée. Selon le diagramme : 1 Preinscription génère 1 QCM."
)
def generate_qcm(
    preinscription_id: int = Query(..., description="ID de la préinscription"),
    principal=Depends(require_roles("Visiteur", "Candidat")),
    db: Session = Depends(get_db)
):
    # Vérifie que la préinscription existe et appartient à l'appelant
    preinscription = db.query(Preinscription).filter(Preinscription.id == preinscription_id).first()
    if not preinscription:
        raise ResourceNotFoundException("préinscription", preinscription_id)
    assert_can_access_candidat(
        db, principal, preinscription.candidat_id,
        resource="préinscription", resource_id=preinscription_id,
    )
    if preinscription.qcm is not None:
        raise AppException(
            status_code=409,
            code="QCM_001",
            message="Un QCM existe déjà pour cette préinscription",
            details={"qcm_id": preinscription.qcm.id, "preinscription_id": preinscription_id},
        )

    qcm = qcm_service.generate_qcm(db, preinscription_id=preinscription_id)

    questions_dto = _to_question_dtos(qcm)
    return QCMResponse(
        id=qcm.id,
        preinscription_id=qcm.preinscription_id,
        score=qcm.score,
        datePassation=qcm.datePassation,
        niveau=qcm.niveau,
        total_questions=len(questions_dto),
        questions=questions_dto
    )


@router.get(
    "/results",
    summary="Liste des résultats QCM depuis la table qcms (Enseignant / Admin)",
    description="Retourne directement les enregistrements de la table qcms avec les informations candidat et formation."
)
def list_qcm_results(
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    qcms = db.query(QCM).order_by(QCM.id.desc()).all()
    teacher_uni = (getattr(principal, "universite", None) or "").strip().upper()
    is_teacher = Role.normalize(principal.role) == Role.ENSEIGNANT

    results = []
    for q in qcms:
        prereg = q.preinscription
        cand = prereg.candidat if prereg else None
        user = cand.user if cand else None
        formation = prereg.formation if prereg else None
        profil = cand.profil if cand else None

        uni = (
            (cand.universite if cand else None)
            or (formation.universite if formation else None)
            or "IIT"
        )
        if is_teacher and teacher_uni and uni.upper() != teacher_uni:
            continue

        nom = f"{user.prenom} {user.nom}".strip() if user else f"Candidat #{cand.id if cand else q.id}"
        filiere = (
            (formation.nom if formation else None)
            or (profil.diplomeSouhaite if profil else None)
            or ""
        )
        reco = ""
        if cand and getattr(cand, "recommandations", None):
            latest_reco = sorted(cand.recommandations, key=lambda r: r.id, reverse=True)[0]
            reco = (getattr(latest_reco, "nom", None) or "").strip()

        results.append({
            "qcm_id": q.id,
            "candidat_id": cand.id if cand else None,
            "nom": nom or (user.email if user else f"Candidat #{q.id}"),
            "email": user.email if user else "",
            "phone": user.telephone if user else "",
            "bac": (profil.dernierDiplomeObtenu if profil else None) or "",
            "universite": "ISB" if str(uni).upper() == "ISB" else "IIT",
            "filiereSouhaitee": filiere,
            "score": q.score,
            "datePassation": q.datePassation.isoformat() if q.datePassation else None,
            "niveau": q.niveau,
            "recommandationIA": reco
        })

    return results


@router.get(
    "/{qcm_id}",
    response_model=QCMResponse,
    summary="Consulter les questions d'un QCM",
    description="Récupère les questions sans les réponses correctes (pour éviter la triche)."
)
def get_qcm(
    qcm_id: int,
    principal=Depends(require_roles("Visiteur", "Candidat")),
    db: Session = Depends(get_db)
):
    qcm = db.query(QCM).filter(QCM.id == qcm_id).first()
    if not qcm:
        raise ResourceNotFoundException("QCM", qcm_id)
    prereg = db.query(Preinscription).filter(Preinscription.id == qcm.preinscription_id).first()
    if not prereg:
        raise ResourceNotFoundException("QCM", qcm_id)
    assert_can_access_candidat(db, principal, prereg.candidat_id, resource="QCM", resource_id=qcm_id)

    questions_dto = _to_question_dtos(qcm)
    return QCMResponse(
        id=qcm.id,
        preinscription_id=qcm.preinscription_id,
        score=qcm.score,
        datePassation=qcm.datePassation,
        niveau=qcm.niveau,
        total_questions=len(questions_dto),
        questions=questions_dto
    )


@router.post(
    "/{qcm_id}/answers",
    response_model=QCMResultResponse,
    summary="Soumettre les réponses du QCM",
    description="Soumet les réponses en lot et retourne la note finale."
)
def submit_answers(
    qcm_id: int,
    data: QCMSubmissionRequest,
    principal=Depends(require_roles("Visiteur", "Candidat")),
    db: Session = Depends(get_db)
):
    qcm = db.query(QCM).filter(QCM.id == qcm_id).first()
    if not qcm:
        raise ResourceNotFoundException("QCM", qcm_id)
    prereg = db.query(Preinscription).filter(Preinscription.id == qcm.preinscription_id).first()
    if not prereg:
        raise ResourceNotFoundException("QCM", qcm_id)
    assert_can_access_candidat(db, principal, prereg.candidat_id, resource="QCM", resource_id=qcm_id)
    return qcm_service.evaluate_qcm(db, qcm_id, data.reponses)


@router.get(
    "/{qcm_id}/result",
    response_model=QCMResultResponse,
    summary="Consulter le résultat du QCM",
    description="Score pour le candidat ; analyse détaillée pour l'enseignant et l'admin."
)
def get_qcm_result(
    qcm_id: int,
    principal=Depends(require_roles("Candidat", "Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    qcm = db.query(QCM).filter(QCM.id == qcm_id).first()
    if not qcm:
        raise ResourceNotFoundException("QCM", qcm_id)
    prereg = db.query(Preinscription).filter(Preinscription.id == qcm.preinscription_id).first()
    if not prereg:
        raise ResourceNotFoundException("QCM", qcm_id)
    assert_can_access_candidat(db, principal, prereg.candidat_id, resource="QCM", resource_id=qcm_id)

    details = qcm_service.build_qcm_details(db, qcm)

    return QCMResultResponse(
        qcm_id=qcm.id,
        score=qcm.score or 0.0,
        niveau=qcm.niveau,
        datePassation=qcm.datePassation,
        details=details
    )


@router.get(
    "/candidate/{candidate_id}",
    summary="Consulter le QCM détaillé d'un candidat (Enseignant / Admin)",
    description="Retourne les questions et réponses enregistrées en base pour le QCM du candidat."
)
def get_candidate_qcm_detail(
    candidate_id: int,
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    preregs = (
        db.query(Preinscription)
        .filter(Preinscription.candidat_id == candidate_id)
        .order_by(Preinscription.id.desc())
        .all()
    )
    qcm = None
    for prereg in preregs:
        if prereg.qcm is not None:
            qcm = prereg.qcm
            break

    if not qcm:
        raise ResourceNotFoundException("QCM", candidate_id)

    questions = []
    for q in sorted(qcm.questions, key=lambda item: item.id):
        resolved_texts = qcm_service.resolve_option_texts(q)
        reponses = [
            {
                "id": r.id,
                "contenu": r.contenu or (resolved_texts[idx] if idx < len(resolved_texts) else f"Option {idx + 1}"),
                "estSelectionne": bool(r.estSelectionne)
            }
            for idx, r in enumerate(sorted(q.reponses, key=lambda item: item.id))
        ]
        questions.append({
            "id": q.id,
            "contenu": q.contenu,
            "niveau": q.niveau,
            "categorie": q.categorie,
            "correctReponse": q.correctReponse,
            "reponses": reponses
        })

    return {
        "qcm_id": qcm.id,
        "preinscription_id": qcm.preinscription_id,
        "score": qcm.score,
        "niveau": qcm.niveau,
        "datePassation": qcm.datePassation.isoformat() if qcm.datePassation else None,
        "questions": questions
    }
