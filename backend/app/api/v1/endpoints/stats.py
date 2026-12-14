import re
from typing import List
from fastapi import APIRouter, Depends
from sqlalchemy import func, text
from sqlalchemy.orm import Session
from app.api.deps import get_db, require_roles
from app.core.rbac import Role
from app.models.appointment import Entretien, RendezVous
from app.models.candidate import Candidat, CandidateProfile, PreRegistration, Visiteur
from app.models.conversation import Conversation
from app.models.formation import Formation
from app.models.qcm import QCM
from app.schemas.stats import (
    FunnelStatsResponse,
    FunnelStep,
    OverviewStatsResponse,
    ProgramDemandItem,
    ProgramsStatsResponse,
    PublicCampusContact,
    PublicCampusHighlight,
    PublicCampusStatsResponse,
    QCMStatItem,
    QCMStatsResponse,
    TeacherStatsResponse,
)

router = APIRouter()


def _clean_snippet(raw: str, max_len: int = 240) -> str:
    cleaned = re.sub(r"\s+", " ", (raw or "").replace("Skip to content", "")).strip()
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


@router.get(
    "/public",
    response_model=PublicCampusStatsResponse,
    summary="Statistiques et actualités publiques du campus (Accueil)",
    description="Compteurs réels des formations publiées, corpus RAG indexé, actualités campus et coordonnées.",
)
def get_public_campus_stats(db: Session = Depends(get_db)):
    published_formations = (
        db.query(Formation).filter(Formation.statut_publication == "publie").all()
    )
    total_formations = len(published_formations)
    iit_count = sum(1 for f in published_formations if (f.universite or "").upper() == "IIT")
    isb_count = sum(1 for f in published_formations if (f.universite or "").upper() == "ISB")

    try:
        rag_docs_count = int(
            db.execute(
                text("SELECT count(*) FROM rag_documents WHERE is_published = true AND is_authorized = true")
            ).scalar()
            or 0
        )
        rag_chunks_count = int(
            db.execute(
                text("SELECT count(*) FROM document_chunks WHERE is_published = true AND is_authorized = true")
            ).scalar()
            or 0
        )
    except Exception:
        rag_docs_count = 0
        rag_chunks_count = 0

    highlights: List[PublicCampusHighlight] = []
    try:
        event_queries = [
            (
                "campus-uk-visit",
                "sparkles",
                "isb_visite-ambassadeur-uk_f34e86",
                "Visite officielle : renforcement des liens avec le Royaume-Uni",
                "assets/images/nau_visit_uk.jpg",
                "Visite officielle de M. Ruddy Drummond, Ambassadeur du Royaume-Uni en Tunisie, au groupe NAU Sfax",
            ),
            (
                "campus-partners",
                "sparkles",
                "iit_partenaires_a24f18",
                "Partenariats académiques et ouverture internationale IIT & ISB",
                "assets/images/nau_visit_canada.jpg",
                "Partenariats internationaux et échanges académiques du réseau NAU Sfax",
            ),
        ]
        for hid, icon, doc_id, fallback_title, img, alt in event_queries:
            chunk_row = db.execute(
                text(
                    "SELECT chunk_text FROM document_chunks "
                    "WHERE document_id = :doc_id AND is_published = true "
                    "ORDER BY chunk_index ASC LIMIT 1"
                ),
                {"doc_id": doc_id},
            ).fetchone()
            if chunk_row and chunk_row[0]:
                highlights.append(
                    PublicCampusHighlight(
                        id=hid,
                        icon=icon,
                        title=fallback_title,
                        summary=_clean_snippet(str(chunk_row[0]), 230),
                        image=img,
                        image_alt=alt,
                    )
                )
    except Exception:
        pass

    highlights.append(
        PublicCampusHighlight(
            id="campus-catalog-live",
            icon="rocket",
            title=f"Orientation IA connectée : {total_formations} formation(s) publiée(s) et {rag_docs_count} documents vérifiés",
            summary=(
                f"Le conseiller SmartCampus AI s'appuie en direct sur {rag_docs_count} documents officiels "
                f"({rag_chunks_count} passages indexés) et {total_formations} formation(s) du catalogue IIT & ISB."
            ),
            image="assets/images/hero_campus_iit.jpg",
            image_alt="Campus universitaire moderne IIT & ISB à Sfax",
        )
    )

    return PublicCampusStatsResponse(
        schools_count=2,
        total_formations=total_formations,
        iit_count=iit_count,
        isb_count=isb_count,
        rag_documents_count=rag_docs_count,
        rag_chunks_count=rag_chunks_count,
        highlights=highlights,
        contact=PublicCampusContact(
            campus_label="Campus IIT & ISB Sfax",
            adresse="Route Mharza Km 1.5, 3000 Sfax, Tunisie",
            telephone="+216 74 465 020",
            email="contact@smartcampus.tn",
        ),
    )


@router.get(
    "/overview",
    response_model=OverviewStatsResponse,
    summary="Vue d'ensemble des statistiques (Admin)",
    description="Conversations, orientations, préinscriptions, entretiens et inscriptions.",
)
def get_stats_overview(
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    total_conv = db.query(Conversation).count()
    total_candidates = db.query(CandidateProfile).count()
    total_preinscr = db.query(PreRegistration).count()
    total_admis = db.query(RendezVous).count()
    total_inscrits = db.query(Entretien).filter(Entretien.staut == "Terminé").count()

    return OverviewStatsResponse(
        conversations=total_conv,
        orientations=total_candidates,
        preinscriptions=total_preinscr,
        entretiens=total_admis,
        inscriptions=total_inscrits,
    )


@router.get(
    "/programs",
    response_model=ProgramsStatsResponse,
    summary="Formations les plus demandées (Admin)",
    description="Statistiques réelles par formation et comparaison IIT vs ISB depuis PostgreSQL.",
)
def get_stats_programs(
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    preregs = db.query(PreRegistration).all()
    total_iit = 0
    total_isb = 0

    for pr in preregs:
        uni = (
            (pr.formation.universite if pr.formation else None)
            or (pr.candidat.universite if pr.candidat else None)
            or "IIT"
        )
        if str(uni).upper() == "ISB":
            total_isb += 1
        else:
            total_iit += 1

    if total_iit == 0 and total_isb == 0:
        total_iit = db.query(Candidat).filter(func.upper(func.coalesce(Candidat.universite, "IIT")) != "ISB").count()
        total_isb = db.query(Candidat).filter(func.upper(Candidat.universite) == "ISB").count()

    formations = db.query(Formation).all()
    top_items: List[ProgramDemandItem] = []
    for f in formations:
        f_preregs = [p for p in preregs if p.formation_id == f.id]
        scores = [
            float(p.qcm.score)
            for p in f_preregs
            if p.qcm is not None and p.qcm.score is not None
        ]
        avg_score = round(sum(scores) / len(scores), 1) if scores else 0.0
        top_items.append(
            ProgramDemandItem(
                formation_nom=f.nom,
                etablissement="ISB" if (f.universite or "").upper() == "ISB" else "IIT",
                candidatures_count=len(f_preregs),
                score_moyen=avg_score,
            )
        )

    top_items.sort(key=lambda item: (-item.candidatures_count, -item.score_moyen, item.formation_nom))
    return ProgramsStatsResponse(
        total_iit=total_iit,
        total_isb=total_isb,
        top_formations=top_items[:10],
    )


@router.get(
    "/funnel",
    response_model=FunnelStatsResponse,
    summary="Entonnoir de conversion (Admin)",
    description="Taux de transformation réels : visiteur → préinscription → QCM → entretien → inscription.",
)
def get_stats_funnel(
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    visiteurs_count = db.query(Visiteur).count()
    preregs_count = db.query(PreRegistration).count()
    qcms_count = db.query(QCM).filter(QCM.score.isnot(None)).count()
    entretiens_count = db.query(RendezVous).count()
    termines_count = db.query(Entretien).filter(Entretien.staut == "Terminé").count()

    base = max(1, visiteurs_count, preregs_count)

    def pct(val: int) -> float:
        return round((val / base) * 100.0, 1)

    steps = [
        FunnelStep(step="Visiteurs", count=visiteurs_count, conversion_rate=pct(visiteurs_count)),
        FunnelStep(step="Préinscriptions", count=preregs_count, conversion_rate=pct(preregs_count)),
        FunnelStep(step="QCM passés", count=qcms_count, conversion_rate=pct(qcms_count)),
        FunnelStep(step="Entretiens planifiés", count=entretiens_count, conversion_rate=pct(entretiens_count)),
        FunnelStep(step="Entretiens clôturés", count=termines_count, conversion_rate=pct(termines_count)),
    ]
    return FunnelStatsResponse(
        steps=steps,
        taux_global_conversion=pct(termines_count),
    )


@router.get(
    "/qcm",
    response_model=QCMStatsResponse,
    summary="Résultats agrégés des QCM (Enseignant / Admin)",
    description="Moyenne réelle des scores et distribution par formation depuis la table qcms.",
)
def get_stats_qcm(
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(
            Formation.nom,
            Formation.universite,
            func.avg(QCM.score).label("avg_score"),
            func.count(QCM.id).label("nb"),
        )
        .join(PreRegistration, PreRegistration.formation_id == Formation.id)
        .join(QCM, QCM.preinscription_id == PreRegistration.id)
        .filter(QCM.score.isnot(None))
        .group_by(Formation.id, Formation.nom, Formation.universite)
        .all()
    )

    stats = [
        QCMStatItem(
            formation_nom=f"{nom} ({uni or 'IIT'})",
            moyenne_score=round(float(avg_score or 0.0), 1),
            nb_evaluations=int(nb or 0),
        )
        for nom, uni, avg_score, nb in rows
    ]
    return QCMStatsResponse(statistiques=stats)


@router.get(
    "/teacher",
    response_model=TeacherStatsResponse,
    summary="Statistiques dynamiques de l'enseignant (Enseignant / Admin)",
    description="Retourne le nombre de candidats affectés, entretiens et personnes ayant une orientation finale pour l'enseignant connecté.",
)
def get_teacher_stats(
    principal=Depends(require_roles("Enseignant", "Administrateur")),
    db: Session = Depends(get_db),
):
    is_teacher = Role.normalize(principal.role) == Role.ENSEIGNANT
    teacher_id = principal.id if is_teacher else None

    rdv_q = db.query(RendezVous)
    if is_teacher:
        rdv_q = rdv_q.filter(RendezVous.enseignant_id == principal.id)

    entretiens_total = rdv_q.count()
    candidats_affectes = (
        rdv_q.with_entities(func.count(func.distinct(RendezVous.candidat_id))).scalar() or 0
    )

    ent_q = db.query(Entretien).join(RendezVous, Entretien.rendezvous_id == RendezVous.id)
    if is_teacher:
        ent_q = ent_q.filter(RendezVous.enseignant_id == principal.id)

    entretiens_termines = ent_q.filter(Entretien.staut == "Terminé").count()
    orientations_finales_count = (
        ent_q.filter(
            Entretien.oriantationFinale.isnot(None),
            func.trim(Entretien.oriantationFinale) != "",
        )
        .with_entities(func.count(func.distinct(RendezVous.candidat_id)))
        .scalar()
        or 0
    )

    return TeacherStatsResponse(
        enseignant_id=teacher_id,
        candidats_affectes=candidats_affectes,
        entretiens_total=entretiens_total,
        entretiens_termines=entretiens_termines,
        orientations_finales_count=orientations_finales_count,
        orientations_validees=orientations_finales_count,
    )
