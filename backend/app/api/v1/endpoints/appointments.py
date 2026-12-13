from datetime import datetime, timedelta, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session
from app.api.ownership import assert_can_access_candidat
from app.api.deps import PaginationQuery, get_db, require_roles
from app.core.exceptions import AppException, ResourceNotFoundException
from app.core.rbac import Role
from app.models.appointment import Appointment, Entretien
from app.models.candidate import CandidateProfile
from app.models.qcm import Preinscription, QCM
from app.models.user import User
from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentOutcomeRequest,
    AppointmentRespondRequest,
    AppointmentResponse,
    AppointmentSlotResponse,
    AppointmentUpdate
)
from app.services.appointment_service import appointment_service
from app.services.candidate_service import candidate_service
from app.services.notification_service import notification_service

router = APIRouter()


@router.get(
    "/slots",
    response_model=List[AppointmentSlotResponse],
    summary="Créneaux disponibles pour l'entretien",
    description="Consulte les créneaux autorisés disponibles (filtres par enseignant et dates)."
)
def get_appointment_slots(
    enseignant_id: Optional[int] = Query(None),
    principal=Depends(require_roles("Candidat", "Enseignant")),
    db: Session = Depends(get_db)
):
    now = datetime.now(timezone.utc)
    slots: List[AppointmentSlotResponse] = []
    # Filtre sur les utilisateurs de type Enseignant
    teachers = db.query(User).filter(User.type_user == "Enseignant").all()
    if enseignant_id:
        teachers = [t for t in teachers if t.id == enseignant_id]

    for i, t in enumerate(teachers[:3]):
        for day_offset in range(1, 4):
            slot_date = now + timedelta(days=day_offset, hours=9 + i)
            slots.append(AppointmentSlotResponse(
                id=f"slot_{t.id}_{day_offset}",
                enseignant_id=t.id,
                enseignant_nom=f"{t.prenom} {t.nom}",
                date_creneau=slot_date,
                disponible=True
            ))
    return slots


@router.post(
    "",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Réserver un rendez-vous d'entretien",
    description="Réserve un créneau de rendez-vous d'admission pour un candidat."
)
def create_appointment(
    data: AppointmentCreate,
    principal=Depends(require_roles("Candidat", "Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    role = Role.normalize(principal.role)
    if role in (Role.ENSEIGNANT, Role.ADMINISTRATEUR):
        if not data.candidat_id:
            raise ResourceNotFoundException("profil candidat", 0)
        profile = db.query(CandidateProfile).filter(CandidateProfile.id == data.candidat_id).first()
        if not profile:
            raise ResourceNotFoundException("profil candidat", data.candidat_id)
        candidat_id = profile.id
        enseignant_id = principal.id if role == Role.ENSEIGNANT else None
    else:
        # Résolution du candidat à partir du compte connecté
        profile = db.query(CandidateProfile).filter(CandidateProfile.user_id == principal.id).first()
        candidat_id = profile.id if profile else None
        if not candidat_id:
            raise ResourceNotFoundException("profil candidat", principal.id)
        enseignant_id = None

    # Règle métier : seuls les candidats ayant déjà passé le QCM peuvent obtenir un entretien
    has_passed_qcm = (
        db.query(QCM.id)
        .join(Preinscription, QCM.preinscription_id == Preinscription.id)
        .filter(Preinscription.candidat_id == candidat_id, QCM.score.isnot(None))
        .first()
    )
    if not has_passed_qcm:
        raise AppException(
            status_code=409,
            code="QCM_REQUIRED",
            message="Le candidat doit d'abord passer le QCM avant de pouvoir planifier un entretien.",
            details={"candidat_id": candidat_id},
        )

    # Crée un RendezVous selon le diagramme de classes
    apt = Appointment(
        candidat_id=candidat_id,
        enseignant_id=enseignant_id,
        dateHeure=data.date_proposee,
        statut="Planifié" if role in (Role.ENSEIGNANT, Role.ADMINISTRATEUR) else "confirmé",
        salleOuLien=data.lieu or "en ligne"
    )
    db.add(apt)
    db.commit()
    db.refresh(apt)

    # Notifier le candidat lorsqu'un enseignant ou admin planifie un entretien
    if role in (Role.ENSEIGNANT, Role.ADMINISTRATEUR) and profile and profile.user_id:
        try:
            dt_str = apt.dateHeure.strftime("%d/%m/%Y à %H:%M") if apt.dateHeure else "date à confirmer"
            teacher_name = f"{principal.prenom} {principal.nom}".strip() or principal.email
            notification_service.create_notification(
                db=db,
                title="Nouvel entretien d'orientation planifié",
                message=f"Entretien fixé le {dt_str} ({apt.salleOuLien}) avec {teacher_name}. Veuillez confirmer votre présence ou demander un report.",
                notif_type="Entretien",
                user_id=profile.user_id,
            )
        except Exception:
            pass
        db.refresh(apt)

    return apt


@router.get(
    "/me",
    response_model=List[AppointmentResponse],
    summary="Mon rendez-vous (Candidat)",
    description="Consulte le rendez-vous d'entretien du candidat connecté."
)
def get_my_appointment(
    principal=Depends(require_roles("Candidat")),
    db: Session = Depends(get_db)
):
    profile = db.query(CandidateProfile).filter(CandidateProfile.user_id == principal.id).first()
    if not profile:
        raise ResourceNotFoundException("profil candidat", principal.id)
    return db.query(Appointment).filter(Appointment.candidat_id == profile.id).all()


@router.get(
    "",
    response_model=List[AppointmentResponse],
    summary="Agenda des rendez-vous (Enseignant / Admin)",
    description="Consulte l'agenda des entretiens (Enseignant ne voit que les siens, Administrateur voit tout)."
)
def list_appointments(
    response: Response,
    pagination: PaginationQuery = Depends(),
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    query = db.query(Appointment)
    if Role.normalize(principal.role) == Role.ENSEIGNANT:
        # L'enseignant ne voit que ses propres rendez-vous
        query = query.filter(Appointment.enseignant_id == principal.id)

    total = query.count()
    response.headers["X-Total-Count"] = str(total)
    return query.order_by(Appointment.dateHeure.desc(), Appointment.id.desc()).offset(pagination.offset).limit(pagination.limit).all()


@router.patch(
    "/{appointment_id}",
    response_model=AppointmentResponse,
    summary="Replanifier ou annuler un rendez-vous",
    description="Met à jour la date, le statut ou le lieu d'un rendez-vous."
)
def update_appointment(
    appointment_id: int,
    data: AppointmentUpdate,
    principal=Depends(require_roles("Candidat", "Enseignant")),
    db: Session = Depends(get_db)
):
    apt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not apt:
        raise ResourceNotFoundException("rendez-vous", appointment_id)

    # Propriétaire (candidat) ou enseignant en charge uniquement
    if Role.normalize(principal.role) == Role.ENSEIGNANT:
        if apt.enseignant_id != principal.id:
            raise ResourceNotFoundException("rendez-vous", appointment_id)
    else:
        assert_can_access_candidat(db, principal, apt.candidat_id, resource="rendez-vous", resource_id=appointment_id)

    if data.date_proposee:
        apt.dateHeure = data.date_proposee
    if data.status:
        apt.statut = data.status
    if data.lieu:
        apt.salleOuLien = data.lieu

    db.commit()
    db.refresh(apt)
    return apt


@router.post(
    "/{appointment_id}/outcome",
    response_model=AppointmentResponse,
    summary="Saisir le résultat de l'entretien (Enseignant affecté)",
    description="Saisie des observations finales. Crée un Entretien associé au RendezVous."
)
def record_outcome(
    appointment_id: int,
    data: AppointmentOutcomeRequest,
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    return appointment_service.record_outcome(
        db=db,
        appointment_id=appointment_id,
        decision_finale=data.decision_finale,
        observations=data.observations,
        current_teacher=principal
    )


@router.post(
    "/{appointment_id}/respond",
    response_model=AppointmentResponse,
    summary="Confirmer ou demander le report d'un entretien (Candidat)",
    description="Permet au candidat de confirmer sa présence ou de demander un report, et notifie l'enseignant."
)
def respond_to_appointment(
    appointment_id: int,
    data: AppointmentRespondRequest,
    principal=Depends(require_roles("Candidat")),
    db: Session = Depends(get_db)
):
    apt = db.query(Appointment).filter(Appointment.id == appointment_id).first()
    if not apt:
        raise ResourceNotFoundException("rendez-vous", appointment_id)

    assert_can_access_candidat(db, principal, apt.candidat_id, resource="rendez-vous", resource_id=appointment_id)

    action = (data.action or "").strip().lower()
    dt_str = apt.dateHeure.strftime("%d/%m/%Y à %H:%M") if apt.dateHeure else ""
    cand_name = f"{principal.prenom} {principal.nom}".strip() or principal.email

    if action == "confirm":
        apt.statut = "confirmé"
        notif_title = "Entretien confirmé par le candidat"
        notif_msg = f"{cand_name} a confirmé sa présence à l'entretien du {dt_str}."
    else:
        apt.statut = "reporté"
        notif_title = "Demande de report d'entretien"
        parts = [f"{cand_name} demande de reporter l'entretien du {dt_str}."]
        if data.proposed_date:
            parts.append(f"Date souhaitée : {data.proposed_date}.")
        if data.motif:
            parts.append(f"Motif : {data.motif}")
        notif_msg = " ".join(parts)

    db.commit()
    db.refresh(apt)

    if apt.enseignant_id:
        notification_service.create_notification(
            db=db,
            title=notif_title,
            message=notif_msg,
            notif_type="Entretien",
            user_id=apt.enseignant_id,
        )

    return apt
