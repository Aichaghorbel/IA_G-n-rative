from typing import List, Optional
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session
from app.api.deps import PaginationQuery, get_db, require_roles
from app.core.exceptions import ResourceNotFoundException
from app.api.ownership import assert_teacher_access, get_candidat_of
from app.core.rbac import Role
from app.models.appointment import RendezVous
from app.models.candidate import Candidat, CandidateProfile, ProfilCandidat
from app.models.recommendation import Recommandation
from app.schemas.candidate import (
    AssignRequest,
    AssignmentDetailResponse,
    AutoAssignResponse,
    CandidateProfileResponse,
    CandidateProfileUpdate,
    CandidateSummaryResponse,
    ValidateOrientationRequest
)
from app.services.candidate_service import candidate_service

router = APIRouter()


def _latest_assignment_rdv(profile: Candidat) -> Optional[RendezVous]:
    assigned = [r for r in (profile.rendezvous or []) if r.enseignant_id is not None]
    if not assigned:
        return None
    return max(assigned, key=lambda r: r.id)


def _to_candidate_response(profile: Candidat) -> CandidateProfileResponse:
    user = profile.user
    profil = profile.profil
    rdv = _latest_assignment_rdv(profile)
    statut_dossier = candidate_service.compute_status(profile)
    orientation_validee = None
    orientation_statut = None

    recos = sorted(getattr(profile, "recommandations", None) or [], key=lambda r: r.id, reverse=True)
    for r in recos:
        st = (r.statut or "").strip().lower()
        if st in ("validée", "validee", "ajustée", "ajustee"):
            orientation_statut = "Orientation ajustée" if "ajust" in st else "Orientation validée"
            orientation_validee = r.nom
            statut_dossier = "ORIENTATION_AJUSTEE" if "ajust" in st else "ORIENTATION_VALIDEE"
            break

    if not orientation_validee and rdv and rdv.entretien and rdv.entretien.oriantationFinale:
        orientation_validee = rdv.entretien.oriantationFinale
        orientation_statut = "Orientation validée"
        statut_dossier = "ORIENTATION_VALIDEE"

    latest_prereg = (
        max(profile.preinscriptions, key=lambda p: p.id or 0)
        if profile.preinscriptions
        else None
    )
    diplome_souhaite = profil.diplomeSouhaite if profil else None
    if not diplome_souhaite and latest_prereg and latest_prereg.formation:
        diplome_souhaite = latest_prereg.formation.nom
    if not diplome_souhaite and profile.formations:
        diplome_souhaite = profile.formations[0].nom

    qcm_id = None
    qcm_score = None
    qcm_niveau = None
    qcm_date = None
    for p in sorted(profile.preinscriptions or [], key=lambda x: x.id or 0, reverse=True):
        if p.qcm is not None:
            if qcm_id is None:
                qcm_id = p.qcm.id
            if p.qcm.score is not None:
                qcm_id = p.qcm.id
                qcm_score = p.qcm.score
                qcm_niveau = p.qcm.niveau
                qcm_date = p.qcm.datePassation
                break

    return CandidateProfileResponse(
        id=profile.id,
        nom=user.nom if user else "",
        prenom=user.prenom if user else "",
        email=user.email if user else "",
        telephone=user.telephone if user else None,
        CIN=profile.CIN,
        passport=profile.passport,
        pays=profile.pays,
        dateNaissance=profile.dateNaissance,
        sexe=profile.sexe,
        adresse=profile.adresse,
        universite=profile.universite,
        dernierDiplomeObtenu=profil.dernierDiplomeObtenu if profil else None,
        anneeObtention=profil.anneeObtention if profil else None,
        diplomeSouhaite=diplome_souhaite,
        niveau=profil.niveau if profil else None,
        cours=profil.cours if profil else None,
        sourceConnaissanceUniversite=profil.sourceConnaissanceUniversite if profil else None,
        niveau_etudes=profil.dernierDiplomeObtenu if profil else None,
        etablissement_vise=profile.universite or "indifférent",
        statut_dossier=statut_dossier,
        enseignant_affecte_id=rdv.enseignant_id if rdv else None,
        affectation_statut="valide" if rdv else None,
        orientationValidee=orientation_validee,
        orientationStatut=orientation_statut,
        preregistration_id=latest_prereg.id if latest_prereg else None,
        preinscription_statut=latest_prereg.statut if latest_prereg else None,
        qcm_id=qcm_id,
        qcm_score=qcm_score,
        qcm_niveau=qcm_niveau,
        qcm_date=qcm_date,
    )


@router.get(
    "/me",
    response_model=CandidateProfileResponse,
    summary="Consulter mon dossier candidat",
    description="Consulte le dossier du candidat connecté (profil, statut, étape du parcours)."
)
def get_my_candidate_profile(
    principal=Depends(require_roles("Candidat")),
    db: Session = Depends(get_db)
):
    profile = get_candidat_of(db, principal)
    if not profile:
        profile = Candidat(user_id=principal.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return _to_candidate_response(profile)


@router.patch(
    "/me/profile",
    response_model=CandidateProfileResponse,
    summary="Modifier mon profil candidat",
    description="Modifie son profil (niveau, matières préférées, intérêts, contraintes, objectifs)."
)
def update_my_candidate_profile(
    data: CandidateProfileUpdate,
    principal=Depends(require_roles("Candidat")),
    db: Session = Depends(get_db)
):
    profile = get_candidat_of(db, principal)
    if not profile:
        profile = Candidat(user_id=principal.id)
        db.add(profile)
        db.flush()

    update_dict = data.model_dump(exclude_unset=True)

    # Champs sur User
    if profile.user:
        for u_field in ("nom", "prenom", "telephone"):
            if u_field in update_dict and update_dict[u_field] is not None:
                setattr(profile.user, u_field, update_dict[u_field])

    # Champs directs sur Candidat (UML)
    for c_field in ("CIN", "passport", "pays", "dateNaissance", "sexe", "adresse", "universite"):
        if c_field in update_dict and update_dict[c_field] is not None:
            setattr(profile, c_field, update_dict[c_field])
    if "etablissement_vise" in update_dict and update_dict["etablissement_vise"] in ("IIT", "ISB"):
        profile.universite = update_dict["etablissement_vise"]

    # Champs sur ProfilCandidat (UML)
    profil_fields = (
        "dernierDiplomeObtenu", "anneeObtention", "diplomeSouhaite",
        "niveau", "cours", "sourceConnaissanceUniversite",
    )
    wants_profil = any(k in update_dict for k in (*profil_fields, "niveau_etudes"))
    if wants_profil:
        if profile.profil is None:
            profile.profil = ProfilCandidat(candidat_id=profile.id)
            db.add(profile.profil)
        for p_field in profil_fields:
            if p_field in update_dict and update_dict[p_field] is not None:
                setattr(profile.profil, p_field, update_dict[p_field])
        if "niveau_etudes" in update_dict and update_dict["niveau_etudes"] and not profile.profil.dernierDiplomeObtenu:
            profile.profil.dernierDiplomeObtenu = update_dict["niveau_etudes"]

    db.commit()
    db.refresh(profile)
    return _to_candidate_response(profile)


@router.get(
    "",
    response_model=List[CandidateProfileResponse],
    summary="Liste des candidats avec filtres et pagination",
    description="Consulte la liste des candidats avec filtres (établissement, statut, affectation)."
)
def list_candidates(
    response: Response,
    etablissement: Optional[str] = Query(None, description="Filtre IIT ou ISB"),
    statut: Optional[str] = Query(None, description="Filtre par statut de dossier"),
    orientes: bool = Query(
        True,
        description="Si true (défaut), filtre uniquement les candidats orientés (recommandation, préinscription, rendez-vous, formation ou diplôme souhaité)",
    ),
    en_attente_orientation: bool = Query(
        False,
        description="Si true, filtre uniquement les candidats ayant passé le QCM mais n'ayant pas encore d'orientation finale",
    ),
    qcm_passe: bool = Query(
        False,
        description="Si true, filtre uniquement les candidats ayant déjà passé le QCM (score non nul)",
    ),
    pagination: PaginationQuery = Depends(),
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    query = db.query(CandidateProfile)

    if etablissement and isinstance(etablissement, str):
        query = query.filter(CandidateProfile.universite == etablissement)

    all_items = query.order_by(CandidateProfile.id.desc()).all()

    # Enseignant -> voit tous les candidats de son université (IIT ou ISB)
    if Role.normalize(principal.role) == Role.ENSEIGNANT:
        teacher_uni = (getattr(principal, "universite", None) or "").strip().upper()
        if teacher_uni:
            def _cand_uni(c: CandidateProfile) -> str:
                u = (c.universite or "").strip().upper()
                if u:
                    return u
                for p in (c.preinscriptions or []):
                    if p.formation and p.formation.universite:
                        return p.formation.universite.strip().upper()
                return "IIT"
            all_items = [c for c in all_items if _cand_uni(c) == teacher_uni]
    if orientes:
        all_items = [
            c for c in all_items
            if any(
                (p.statut or "").strip().lower() in ("accepté", "acceptée", "accepte", "acceptee")
                for p in (c.preinscriptions or [])
            )
        ]
    if qcm_passe:
        all_items = [
            c for c in all_items
            if any(p.qcm is not None and p.qcm.score is not None for p in (c.preinscriptions or []))
        ]

    if en_attente_orientation:
        def _has_qcm(c: CandidateProfile) -> bool:
            return any(p.qcm is not None and p.qcm.score is not None for p in (c.preinscriptions or []))

        def _has_final_orientation(c: CandidateProfile) -> bool:
            has_entretien_ori = any(
                r.entretien is not None
                and r.entretien.oriantationFinale is not None
                and r.entretien.oriantationFinale.strip() != ""
                for r in (c.rendezvous or [])
            )
            has_reco_ori = any(
                (rec.statut or "").strip().lower() in ("validée", "validee", "ajustée", "ajustee")
                for rec in (getattr(c, "recommandations", None) or [])
            )
            return has_entretien_ori or has_reco_ori

        all_items = [c for c in all_items if _has_qcm(c) and not _has_final_orientation(c)]

    if statut and isinstance(statut, str):
        all_items = [c for c in all_items if candidate_service.compute_status(c) == statut]

    response.headers["X-Total-Count"] = str(len(all_items))
    page_items = all_items[pagination.offset : pagination.offset + pagination.limit]
    return [_to_candidate_response(c) for c in page_items]


@router.get(
    "/{candidate_id}",
    response_model=CandidateProfileResponse,
    summary="Consulter la fiche détaillée d'un candidat",
    description="Consulte la fiche détaillée d'un candidat (Enseignant affecté ou Administrateur)."
)
def get_candidate_detail(
    candidate_id: int,
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    profile = db.query(CandidateProfile).filter(CandidateProfile.id == candidate_id).first()
    if not profile:
        raise ResourceNotFoundException("candidat", candidate_id)

    if Role.normalize(principal.role) == Role.ENSEIGNANT:
        assert_teacher_access(db, principal, profile)

    return _to_candidate_response(profile)


@router.get(
    "/{candidate_id}/summary",
    response_model=CandidateSummaryResponse,
    summary="Synthèse du parcours conversationnel pour l'entretien",
    description="Consulte la synthèse du parcours conversationnel et les points à approfondir (Enseignant affecté ou Administrateur)."
)
def get_candidate_summary(
    candidate_id: int,
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    profile = db.query(CandidateProfile).filter(CandidateProfile.id == candidate_id).first()
    if not profile:
        raise ResourceNotFoundException("candidat", candidate_id)

    if Role.normalize(principal.role) == Role.ENSEIGNANT:
        assert_teacher_access(db, principal, profile)

    profil = profile.profil
    qcm_score = None
    qcm_niveau = None
    qcm_date = None
    for p in (profile.preinscriptions or []):
        if p.qcm and p.qcm.score is not None:
            qcm_score = p.qcm.score
            qcm_niveau = p.qcm.niveau
            qcm_date = p.qcm.datePassation.isoformat() if p.qcm.datePassation else None
            break
    cible = (
        (profil.diplomeSouhaite if profil else None)
        or profile.universite
        or ""
    )

    reco_desc = ""
    if getattr(profile, "recommandations", None):
        latest_reco = sorted(profile.recommandations, key=lambda r: r.id, reverse=True)[0]
        reco_desc = (getattr(latest_reco, "nom", None) or "").strip()

    return CandidateSummaryResponse(
        candidate_id=profile.id,
        nom_complet=f"{profile.prenom} {profile.nom}".strip() or f"Candidat #{profile.id}",
        parcours_actuel=(profil.dernierDiplomeObtenu if profil else None) or "",
        synthese_conversationnelle=reco_desc,
        points_a_approfondir=[],
        formations_ciblees=[cible] if cible else [],
        qcm_score=qcm_score,
        qcm_niveau=qcm_niveau,
        qcm_date=qcm_date
    )


@router.post(
    "/{candidate_id}/auto-assign",
    response_model=AutoAssignResponse,
    summary="Affectation automatique par LangGraph (Admin)",
    description="Le système propose le meilleur enseignant selon disponibilité, spécialisation et charge de travail."
)
def trigger_auto_assignment(
    candidate_id: int,
    db: Session = Depends(get_db),
    admin=Depends(require_roles("Administrateur"))
):
    teacher, score, motif = candidate_service.auto_assign_teacher(db, candidate_id)
    return AutoAssignResponse(
        candidate_id=candidate_id,
        enseignant_propose_id=teacher.id,
        enseignant_nom=f"{teacher.prenom} {teacher.nom}",
        statut="auto_proposed",
        score_affinite=score,
        motif=motif
    )


@router.get(
    "/{candidate_id}/assignment",
    response_model=AssignmentDetailResponse,
    summary="Consulter l'affectation actuelle du candidat",
    description="Consulte l'affectation actuelle (Candidat propriétaire, Enseignant affecté ou Administrateur)."
)
def get_assignment_status(
    candidate_id: int,
    principal=Depends(require_roles("Candidat", "Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    profile = db.query(CandidateProfile).filter(CandidateProfile.id == candidate_id).first()
    if not profile:
        raise ResourceNotFoundException("candidat", candidate_id)

    role = Role.normalize(principal.role)
    if role == Role.CANDIDAT:
        own = get_candidat_of(db, principal)
        if not own or own.id != profile.id:
            raise ResourceNotFoundException("candidat", candidate_id)  # on ne révèle pas l'existence
    elif role == Role.ENSEIGNANT:
        assert_teacher_access(db, principal, profile)

    rdv = _latest_assignment_rdv(profile)
    teacher_nom = None
    if rdv and rdv.enseignant:
        teacher_nom = f"{rdv.enseignant.prenom} {rdv.enseignant.nom}"

    return AssignmentDetailResponse(
        candidate_id=profile.id,
        enseignant_id=rdv.enseignant_id if rdv else None,
        enseignant_nom=teacher_nom,
        statut=rdv.statut if rdv else None,
        date_affectation=rdv.dateHeure if rdv else None,
        motif=rdv.salleOuLien if rdv else None,
    )


@router.patch(
    "/{candidate_id}/assign",
    response_model=CandidateProfileResponse,
    summary="Valider ou modifier l'affectation (Admin)",
    description="Valide ou modifie l'affectation proposée automatiquement et passe le dossier à ENTRETIEN_PLANIFIE."
)
def assign_teacher_to_candidate(
    candidate_id: int,
    data: AssignRequest,
    db: Session = Depends(get_db),
    admin=Depends(require_roles("Administrateur"))
):
    profile = candidate_service.confirm_or_change_assignment(
        db=db,
        candidate_id=candidate_id,
        teacher_id=data.enseignant_id,
        motif=data.motif
    )
    return _to_candidate_response(profile)


@router.post(
    "/{candidate_id}/validate-orientation",
    response_model=CandidateProfileResponse,
    summary="Valider ou ajuster l'orientation finale d'un candidat (Enseignant / Admin)",
    description="Enregistre l'orientation finale validée ou ajustée en base PostgreSQL."
)
def validate_candidate_orientation(
    candidate_id: int,
    data: ValidateOrientationRequest,
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db)
):
    profile = db.query(CandidateProfile).filter(CandidateProfile.id == candidate_id).first()
    if not profile:
        raise ResourceNotFoundException("candidat", candidate_id)

    if Role.normalize(principal.role) == Role.ENSEIGNANT:
        assert_teacher_access(db, principal, profile)

    st_norm = "ajustée" if "ajust" in (data.statut or "").lower() else "validée"
    recos = sorted(getattr(profile, "recommandations", None) or [], key=lambda r: r.id, reverse=True)
    if recos:
        reco = recos[0]
        reco.nom = data.filiere
        reco.statut = st_norm
        if data.motif:
            reco.justification = data.motif
    else:
        reco = Recommandation(
            candidat_id=profile.id,
            nom=data.filiere,
            scoreComptabilite=1.0,
            justification=data.motif or "Orientation validée par l'enseignant.",
            statut=st_norm,
        )
        db.add(reco)

    rdv = _latest_assignment_rdv(profile)
    if rdv and rdv.entretien:
        rdv.entretien.oriantationFinale = data.filiere

    db.commit()
    db.refresh(profile)
    return _to_candidate_response(profile)
