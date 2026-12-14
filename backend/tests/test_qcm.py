from fastapi.testclient import TestClient
from app.core.database import SessionLocal
from app.models.qcm import Preinscription, QCM, Question

API = "/api/v1"


def test_qcm_returns_real_options_and_evaluates_accuracy(client: TestClient, admin_token: str):
    """Vérifie que le QCM retourne de vrais libellés d'options et note réellement selon correctReponse."""
    sess = client.post(f"{API}/auth/sessions/anonymous")
    assert sess.status_code == 201
    vis_h = {"X-Session-Token": sess.json()["session_token"]}

    prereg = client.post(
        f"{API}/preregistrations",
        headers=vis_h,
        json={"formation_id": 1, "consent_rgpd": True},
    )
    assert prereg.status_code == 201, prereg.text
    prereg_id = prereg.json()["id"]

    qcm_res = client.post(f"{API}/qcm?preinscription_id={prereg_id}", headers=vis_h)
    assert qcm_res.status_code == 201, qcm_res.text
    qcm_data = qcm_res.json()
    questions = qcm_data["questions"]
    assert len(questions) == 6

    for q in questions:
        assert len(q["reponses"]) == 4
        for rep in q["reponses"]:
            assert rep["contenu"]
            assert not rep["contenu"].startswith("Option ")

    db = SessionLocal()
    try:
        submissions = []
        for idx, q_dto in enumerate(questions):
            q_db = db.query(Question).filter(Question.id == q_dto["id"]).first()
            assert q_db is not None
            sorted_reps = sorted(q_db.reponses, key=lambda r: r.id)
            correct_idx = (q_db.correctReponse or 1) - 1
            chosen_idx = correct_idx if idx < 3 else (correct_idx + 1) % len(sorted_reps)
            submissions.append(
                {
                    "question_id": q_dto["id"],
                    "reponse_id": sorted_reps[chosen_idx].id,
                    "selected_index": chosen_idx,
                    "estSelectionne": True,
                }
            )

        ans_res = client.post(
            f"{API}/qcm/{qcm_data['id']}/answers",
            headers=vis_h,
            json={"reponses": submissions},
        )
        assert ans_res.status_code == 200, ans_res.text
        body = ans_res.json()
        assert body["score"] == 50.0
        assert body["niveau"] == "Intermédiaire"
        assert body["details"]["questions_total"] == 6
        assert body["details"]["questions_correctes"] == 3
        assert len(body["details"]["score_par_domaine"]) >= 2
        assert body["details"]["filiere_suggeree"]

        # GET /qcm/{id}/result doit exposer ces détails après évaluation
        res_get = client.get(
            f"{API}/qcm/{qcm_data['id']}/result",
            headers={"Authorization": f"Bearer {admin_token}"},
        )
        assert res_get.status_code == 200, res_get.text
        assert res_get.json()["details"]["questions_correctes"] == 3
    finally:
        qcm_obj = db.query(QCM).filter(QCM.id == qcm_data["id"]).first()
        if qcm_obj:
            db.delete(qcm_obj)
            db.flush()
        pr_obj = db.query(Preinscription).filter(Preinscription.id == prereg_id).first()
        if pr_obj:
            db.delete(pr_obj)
        db.commit()
        db.close()
        client.delete(f"{API}/sessions/me", headers=vis_h)
