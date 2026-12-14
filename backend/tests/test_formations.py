from datetime import date, timedelta
from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.user import User


def get_auth_headers(subject="1", role="Administrateur", email="admin@smartcampus.tn"):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email.lower()).first()
        tv = (user.token_version or 0) if user else 0
        uid = str(user.id) if user else subject
    finally:
        db.close()
    token = create_access_token(subject=uid, role=role, email=email, token_version=tv)
    return {"Authorization": f"Bearer {token}"}


def test_formations_catalog_endpoint(client):
    """Vérifie le catalogue public des formations (IIT / ISB)."""
    res = client.get("/api/v1/formations")
    assert res.status_code == 200
    formations = res.json()
    assert isinstance(formations, list)
    assert len(formations) > 0
    first = formations[0]
    assert "nom" in first
    assert "universite" in first
    assert "specialites" in first
    assert "tarifs" in first
    assert "equivalences" in first
    assert "statut_publication" in first
    assert first["statut_publication"] == "publie"


def test_formation_detail_endpoint(client):
    """Vérifie la consultation du détail d'une formation."""
    res = client.get("/api/v1/formations/1")
    assert res.status_code == 200
    formation = res.json()
    assert formation["id"] == 1
    assert "nom" in formation
    assert "conditionsAdmission" in formation


def test_required_fields_validation(client):
    """Contrôle des champs obligatoires : renvoie 422 si un champ requis manque."""
    admin_headers = get_auth_headers(role="Administrateur")

    # Manque 'universite' et 'description'
    invalid_data = {
        "nom": "Formation Incomplète"
    }
    res = client.post("/api/v1/formations/", json=invalid_data, headers=admin_headers)
    assert res.status_code == 422


def test_rbac_access_control(client):
    """Contrôle des autorisations d'accès (RBAC) : seul le Responsable peut modifier."""
    new_formation = {
        "nom": "Licence Test RBAC",
        "universite": "ISB",
        "description": "Description de test d'autorisation RBAC.",
        "duree": 3
    }

    # 1. Candidat tente de créer une formation -> Doit être refusé (403)
    candidat_headers = get_auth_headers(subject="4", role="Candidat", email="sarra.benali@gmail.com")
    res_candidat = client.post("/api/v1/formations/", json=new_formation, headers=candidat_headers)
    assert res_candidat.status_code == 403

    # 2. Utilisateur non authentifié -> Doit être refusé (401)
    res_anon = client.post("/api/v1/formations/", json=new_formation)
    assert res_anon.status_code == 401

    # 3. Responsable / Administrateur -> Doit être accepté (201)
    admin_headers = get_auth_headers(role="Administrateur")
    res_admin = client.post("/api/v1/formations/", json=new_formation, headers=admin_headers)
    assert res_admin.status_code == 201

    # Nettoyage
    created_id = res_admin.json()["id"]
    client.delete(f"/api/v1/formations/{created_id}", headers=admin_headers)


def test_crud_formation_lifecycle(client):
    """Cycle de vie complet : Création, Modification, Consultation et Suppression."""
    admin_headers = get_auth_headers(role="Administrateur")

    # 1. Create
    data = {
        "nom": "Mastère Data Science & IA",
        "universite": "IIT",
        "description": "Formation d'excellence en intelligence artificielle.",
        "duree": 2,
        "conditionsAdmission": "Diplôme de Licence scientifique ou d'ingénieur.",
        "statut_publication": "publie"
    }
    create_res = client.post("/api/v1/formations/", json=data, headers=admin_headers)
    assert create_res.status_code == 201
    form_id = create_res.json()["id"]

    # 2. Read
    get_res = client.get(f"/api/v1/formations/{form_id}")
    assert get_res.status_code == 200
    assert get_res.json()["nom"] == "Mastère Data Science & IA"

    # 3. Update (Conditions d'admission modifiées)
    update_data = {
        "conditionsAdmission": "Licence en Informatique mention Bien + Entretien technique obligatoire."
    }
    put_res = client.put(f"/api/v1/formations/{form_id}", json=update_data, headers=admin_headers)
    assert put_res.status_code == 200
    assert "Entretien technique obligatoire" in put_res.json()["conditionsAdmission"]

    # 4. Delete
    del_res = client.delete(f"/api/v1/formations/{form_id}", headers=admin_headers)
    assert del_res.status_code == 204

    # 5. Verify Not Found (404)
    after_del = client.get(f"/api/v1/formations/{form_id}")
    assert after_del.status_code == 404


def test_crud_tarifs(client):
    """Gestion des frais de scolarité."""
    admin_headers = get_auth_headers(role="Administrateur")

    # Créer une formation support
    form_res = client.post("/api/v1/formations/", json={
        "nom": "Formation Test Tarifs",
        "universite": "ISB",
        "description": "Description test tarifs.",
        "duree": 3
    }, headers=admin_headers)
    form_id = form_res.json()["id"]

    try:
        # 1. Ajouter un tarif
        tarif_data = {
            "montant_9mois": 5800.0,
            "type": "fraisNational",
            "Annee": "2026-2027",
            "devise": "DT",
        }
        res_t = client.post(f"/api/v1/formations/{form_id}/tarifs", json=tarif_data, headers=admin_headers)
        assert res_t.status_code == 201
        tarif_id = res_t.json()["id"]
        assert "modalites_paiement" not in res_t.json()

        # 2. Modifier le tarif
        update_t = {
            "montant_9mois": 6000.0,
        }
        res_put = client.put(f"/api/v1/formations/tarifs/{tarif_id}", json=update_t, headers=admin_headers)
        assert res_put.status_code == 200
        assert res_put.json()["montant_9mois"] == 6000.0

        # 3. Supprimer le tarif
        del_t = client.delete(f"/api/v1/formations/tarifs/{tarif_id}", headers=admin_headers)
        assert del_t.status_code == 204

    finally:
        client.delete(f"/api/v1/formations/{form_id}", headers=admin_headers)


def test_hierarchy_specialite_programme_matiere(client):
    """Gestion hiérarchique : Formation -> Spécialité -> Programme -> Matières."""
    admin_headers = get_auth_headers(role="Administrateur")

    # Formation
    form_res = client.post("/api/v1/formations/", json={
        "nom": "Génie Civil & Environnement",
        "universite": "IIT",
        "description": "Cursus ingénieur en structures et environnement.",
        "duree": 5
    }, headers=admin_headers)
    form_id = form_res.json()["id"]

    try:
        # 1. Spécialité
        spec_res = client.post(f"/api/v1/formations/{form_id}/specialites", json={
            "nom": "Bâtiments & Ouvrages d'Art",
            "description": "Conception parasismique et matériaux innovants."
        }, headers=admin_headers)
        assert spec_res.status_code == 201
        spec_id = spec_res.json()["id"]

        # 2. Programme (Semestre 1)
        prog_res = client.post(f"/api/v1/formations/specialites/{spec_id}/programmes", json={
            "nom": "Tronc Commun Structures",
            "semestre": 1
        }, headers=admin_headers)
        assert prog_res.status_code == 201
        prog_id = prog_res.json()["id"]

        # 3. Matière (Résistance des Matériaux)
        mat_res = client.post(f"/api/v1/formations/programmes/{prog_id}/matieres", json={
            "nom": "Résistance des Matériaux (RDM)",
            "description": "Calculs des contraintes et déformations.",
            "coefficient": 3,
            "volumeHoraire": 60
        }, headers=admin_headers)
        assert mat_res.status_code == 201
        assert mat_res.json()["coefficient"] == 3
        assert mat_res.json()["volumeHoraire"] == 60

        # 4. Vérifier la hiérarchie dans la consultation de la formation
        detail = client.get(f"/api/v1/formations/{form_id}").json()
        assert len(detail["specialites"]) == 1
        assert detail["specialites"][0]["nom"] == "Bâtiments & Ouvrages d'Art"
        assert len(detail["specialites"][0]["programmes"]) == 1
        assert detail["specialites"][0]["programmes"][0]["matieres"][0]["nom"] == "Résistance des Matériaux (RDM)"

    finally:
        client.delete(f"/api/v1/formations/{form_id}", headers=admin_headers)


def test_search_and_filters(client):
    """Recherche plein texte et filtrage multi-critères."""
    # Recherche par université
    res_iit = client.get("/api/v1/formations?universite=IIT")
    assert res_iit.status_code == 200
    for f in res_iit.json():
        assert f["universite"] == "IIT"

    # Recherche par mot-clé
    res_search = client.get("/api/v1/formations?q=Logiciel")
    assert res_search.status_code == 200
    assert len(res_search.json()) >= 1
    assert "Logiciel" in res_search.json()[0]["nom"]


def test_publication_and_validity_rule(client):
    """
    Règle Métier :
    - Les candidats et l'IA ne voient QUE les formations 'publie' et valides.
    - Le responsable peut voir les 'brouillon'.
    """
    admin_headers = get_auth_headers(role="Administrateur")
    candidat_headers = get_auth_headers(subject="4", role="Candidat", email="sarra.benali@gmail.com")

    # 1. Le Responsable crée une formation en BROUILLON (pas encore officielle)
    draft_res = client.post("/api/v1/formations/", json={
        "nom": "Formation Secrète Brouillon 2027",
        "universite": "IIT",
        "description": "Formation en cours de conception.",
        "duree": 3,
        "statut_publication": "brouillon"
    }, headers=admin_headers)
    draft_id = draft_res.json()["id"]

    try:
        # 2. Le Responsable consulte avec filtre statut=brouillon -> Il la voit
        admin_list = client.get("/api/v1/formations?statut=brouillon", headers=admin_headers).json()
        assert any(f["id"] == draft_id for f in admin_list)

        # 3. Le Candidat consulte la liste -> La formation brouillon N'APPARAÎT PAS
        cand_list = client.get("/api/v1/formations", headers=candidat_headers).json()
        assert not any(f["id"] == draft_id for f in cand_list)

        # 4. Le Candidat tente d'accéder directement au détail du brouillon -> 404 Not Found
        cand_detail = client.get(f"/api/v1/formations/{draft_id}", headers=candidat_headers)
        assert cand_detail.status_code == 404

        # 5. Le Responsable publie la formation
        client.put(f"/api/v1/formations/{draft_id}", json={"statut_publication": "publie"}, headers=admin_headers)

        # 6. Maintenant le Candidat peut la voir !
        cand_list_after = client.get("/api/v1/formations", headers=candidat_headers).json()
        assert any(f["id"] == draft_id for f in cand_list_after)

    finally:
        client.delete(f"/api/v1/formations/{draft_id}", headers=admin_headers)


def test_formation_contact_field(client):
    """Vérifie la création, lecture, recherche et mise à jour de l'attribut contact d'une formation."""
    admin_headers = get_auth_headers(role="Administrateur")
    create_res = client.post(
        "/api/v1/formations/",
        json={
            "nom": "Licence Cybersécurité & Réseaux",
            "universite": "IIT",
            "description": "Formation dédiée à la sécurité des systèmes et réseaux.",
            "duree": 3,
            "contact": "cyber.iit@smartcampus.tn",
            "statut_publication": "publie",
        },
        headers=admin_headers,
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    fid = created["id"]
    assert created["contact"] == "cyber.iit@smartcampus.tn"

    try:
        # Lecture détail
        detail = client.get(f"/api/v1/formations/{fid}")
        assert detail.status_code == 200
        assert detail.json()["contact"] == "cyber.iit@smartcampus.tn"

        # Mise à jour du contact
        upd = client.put(
            f"/api/v1/formations/{fid}",
            json={"contact": "+216 74 111 222"},
            headers=admin_headers,
        )
        assert upd.status_code == 200
        assert upd.json()["contact"] == "+216 74 111 222"

        # Recherche par contact
        search_res = client.get("/api/v1/formations?q=74%20111%20222")
        assert search_res.status_code == 200
        assert any(f["id"] == fid for f in search_res.json())
    finally:
        client.delete(f"/api/v1/formations/{fid}", headers=admin_headers)


def test_specialite_tarif_contact_and_matiere_description(client):
    """Vérifie le tarif par spécialité, le contact dans spécialité et la description de matière."""
    admin_headers = get_auth_headers(role="Administrateur")
    form_res = client.post(
        "/api/v1/formations/",
        json={
            "nom": "Cycle Ingénieur Test Spécialité",
            "universite": "IIT",
            "description": "Formation test pour tarif/contact par spécialité.",
            "duree": 5,
            "statut_publication": "publie",
        },
        headers=admin_headers,
    )
    assert form_res.status_code == 201
    fid = form_res.json()["id"]

    try:
        # 1. Créer une spécialité avec contact
        spec_res = client.post(
            f"/api/v1/formations/{fid}/specialites",
            json={
                "nom": "Intelligence Artificielle",
                "description": "Parcours IA appliquée",
                "contact": "ia.iit@smartcampus.tn",
            },
            headers=admin_headers,
        )
        assert spec_res.status_code == 201, spec_res.text
        sid = spec_res.json()["id"]
        assert spec_res.json()["contact"] == "ia.iit@smartcampus.tn"

        # Modifier le contact de la spécialité
        spec_upd = client.put(
            f"/api/v1/formations/specialites/{sid}",
            json={"contact": "+216 74 333 444"},
            headers=admin_headers,
        )
        assert spec_upd.status_code == 200
        assert spec_upd.json()["contact"] == "+216 74 333 444"

        # 2. Ajouter un tarif spécifique à cette spécialité
        tarif_res = client.post(
            f"/api/v1/formations/specialites/{sid}/tarifs",
            json={
                "montant_9mois": 6800.0,
                "type": "fraisNational",
                "Annee": "2026-2027",
                "devise": "DT",
            },
            headers=admin_headers,
        )
        assert tarif_res.status_code == 201, tarif_res.text
        assert tarif_res.json()["specialite_id"] == sid
        assert tarif_res.json()["formation_id"] == fid

        # 3. Programme + Matière avec description
        prog_res = client.post(
            f"/api/v1/formations/specialites/{sid}/programmes",
            json={"nom": "Semestre 1", "semestre": 1},
            headers=admin_headers,
        )
        assert prog_res.status_code == 201
        pid = prog_res.json()["id"]

        mat_res = client.post(
            f"/api/v1/formations/programmes/{pid}/matieres",
            json={
                "nom": "Machine Learning",
                "description": "Apprentissage supervisé et non supervisé",
                "coefficient": 3,
                "volumeHoraire": 42,
            },
            headers=admin_headers,
        )
        assert mat_res.status_code == 201
        assert mat_res.json()["description"] == "Apprentissage supervisé et non supervisé"

        # Vérification dans le détail de la formation
        detail = client.get(f"/api/v1/formations/{fid}")
        assert detail.status_code == 200
        specs = detail.json()["specialites"]
        assert len(specs) == 1
        assert specs[0]["contact"] == "+216 74 333 444"
        assert len(specs[0]["tarifs"]) == 1
        assert specs[0]["tarifs"][0]["montant_9mois"] == 6800.0
    finally:
        client.delete(f"/api/v1/formations/{fid}", headers=admin_headers)


def test_public_formations_with_expired_or_invalid_token(client):
    """Un jeton expiré ou invalide sur le catalogue public retombe en visiteur (200, sans brouillons)."""
    admin_headers = get_auth_headers(role="Administrateur")
    draft_res = client.post(
        "/api/v1/formations/",
        json={
            "nom": "Formation Brouillon Public Fallback",
            "universite": "IIT",
            "description": "Ne doit pas apparaître avec un jeton invalide ou expiré.",
            "duree": 3,
            "statut_publication": "brouillon",
        },
        headers=admin_headers,
    )
    assert draft_res.status_code == 201, draft_res.text
    draft_id = draft_res.json()["id"]

    try:
        expired_token = create_access_token(
            subject="1",
            role="Administrateur",
            email="admin@smartcampus.tn",
            expires_delta=timedelta(minutes=-5),
        )
        for bad_headers in [
            {"Authorization": "Bearer invalid-expired-token"},
            {"Authorization": f"Bearer {expired_token}"},
        ]:
            res = client.get("/api/v1/formations/", headers=bad_headers)
            assert res.status_code == 200, res.text
            items = res.json()
            assert isinstance(items, list)
            assert len(items) > 0
            assert not any(f["id"] == draft_id for f in items)
            assert all(f["statut_publication"] == "publie" for f in items)
    finally:
        client.delete(f"/api/v1/formations/{draft_id}", headers=admin_headers)
