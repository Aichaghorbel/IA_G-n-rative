import uuid
from datetime import datetime, timedelta, timezone
from app.core.database import SessionLocal
from app.models.appointment import Appointment
from app.models.candidate import CandidateProfile
from app.models.qcm import Preinscription, QCM
from app.models.user import User

API = "/api/v1"


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_appointments_require_completed_qcm(client, admin_token):
    """
    Vérifie que :
    - Un candidat sans QCM passé ne peut pas avoir d'entretien (409 QCM_REQUIRED)
    - La liste des entretiens n'affiche que les candidats ayant déjà passé le QCM
    """
    db = SessionLocal()
    try:
        # Créer un candidat sans QCM
        email = f"noqcm_{uuid.uuid4().hex[:8]}@test.tn"
        u = User(
            email=email,
            hashed_password="x",
            role="Candidat",
            nom="SansQCM",
            prenom="Test",
            is_active=True,
        )
        db.add(u)
        db.flush()
        cand = CandidateProfile(user_id=u.id, universite="IIT")
        db.add(cand)
        db.commit()
        db.refresh(cand)
        no_qcm_cand_id = cand.id

        # Trouver un candidat qui a passé le QCM
        qcm_cand = (
            db.query(Preinscription.candidat_id)
            .join(QCM, QCM.preinscription_id == Preinscription.id)
            .filter(QCM.score.isnot(None))
            .first()
        )
        assert qcm_cand is not None
        qcm_cand_id = qcm_cand[0]
    finally:
        db.close()

    try:
        dt = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        # 1. Refus 409 QCM_REQUIRED si aucun QCM passé
        res_fail = client.post(
            f"{API}/appointments",
            headers=_bearer(admin_token),
            json={"candidat_id": no_qcm_cand_id, "date_proposee": dt, "lieu": "Salle B12"},
        )
        assert res_fail.status_code == 409, res_fail.text
        assert res_fail.json()["error"]["code"] == "QCM_REQUIRED"

        # 2. La liste des entretiens ne contient que des candidats ayant un QCM passé
        list_res = client.get(f"{API}/appointments", headers=_bearer(admin_token))
        assert list_res.status_code == 200
        items = list_res.json()

        db = SessionLocal()
        try:
            scored_ids = {
                row[0]
                for row in db.query(Preinscription.candidat_id)
                .join(QCM, QCM.preinscription_id == Preinscription.id)
                .filter(QCM.score.isnot(None))
                .all()
            }
        finally:
            db.close()

        assert all(item["candidat_id"] in scored_ids for item in items)
        assert any(item["candidat_id"] == qcm_cand_id for item in items) or len(items) == 0
    finally:
        db = SessionLocal()
        try:
            db.query(Appointment).filter(Appointment.candidat_id == no_qcm_cand_id).delete()
            c = db.query(CandidateProfile).filter(CandidateProfile.id == no_qcm_cand_id).first()
            if c:
                uid = c.user_id
                db.delete(c)
                db.flush()
                if uid:
                    db.query(User).filter(User.id == uid).delete()
            db.commit()
        finally:
            db.close()


def test_teacher_stats_final_orientations_count(client, teacher_token, candidate_token):
    """Vérifie GET /api/v1/stats/teacher et le refus 403 pour un candidat."""
    assert client.get(f"{API}/stats/teacher", headers=_bearer(candidate_token)).status_code == 403

    res = client.get(f"{API}/stats/teacher", headers=_bearer(teacher_token))
    assert res.status_code == 200, res.text
    body = res.json()
    assert "orientations_finales_count" in body
    assert "orientations_validees" in body
    assert body["orientations_finales_count"] == body["orientations_validees"]
    assert body["candidats_affectes"] >= body["orientations_finales_count"] >= 0


def test_candidates_en_attente_orientation_filter(client, teacher_token):
    """
    Vérifie que GET /api/v1/candidates?en_attente_orientation=true ne retourne que
    les candidats ayant un qcm_score non nul et aucune orientation finale.
    """
    res = client.get(
        f"{API}/candidates",
        headers=_bearer(teacher_token),
        params={"en_attente_orientation": True, "orientes": False},
    )
    assert res.status_code == 200, res.text
    for item in res.json():
        assert item["qcm_score"] is not None
        assert not item["orientationValidee"]
        assert not item["orientationStatut"]


def test_candidates_qcm_passe_filter(client, teacher_token):
    """Vérifie que GET /api/v1/candidates?qcm_passe=true ne retourne que les candidats ayant passé le QCM."""
    res = client.get(
        f"{API}/candidates",
        headers=_bearer(teacher_token),
        params={"qcm_passe": True, "orientes": False},
    )
    assert res.status_code == 200, res.text
    items = res.json()
    assert len(items) >= 1
    assert all(item["qcm_score"] is not None for item in items)
