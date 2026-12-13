import uuid
from app.core.database import SessionLocal
from app.models.document import Document, VersionDocument
from app.models.formation import Formation
from app.services.document_service import DocumentService

API = "/api/v1"


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_upload_stores_file_and_postgres_metadata(client, admin_token):
    """
    Vérifie qu'un fichier importé est stocké physiquement et que ses métadonnées
    (titre, catégorie, formation associée, version, statut de publication) sont
    enregistrées dans PostgreSQL avec un lien conservé vers le fichier.
    """
    db = SessionLocal()
    try:
        formation = db.query(Formation).first()
        assert formation is not None
        formation_id = formation.id
        formation_nom = formation.nom
    finally:
        db.close()

    unique = uuid.uuid4().hex[:8]
    file_bytes = f"Programme officiel Génie Logiciel {unique}".encode("utf-8")
    filename = f"programme_{unique}.txt"

    res = client.post(
        f"{API}/documents",
        headers=_bearer(admin_token),
        data={
            "titre": f"Guide Programme GL {unique}",
            "categorie": "Formation",
            "etablissement": "IIT",
            "formation_id": str(formation_id),
            "version": "1.0",
            "statut_publication": "publie",
            "description": "Brochure officielle liée à la formation IIT",
        },
        files={"file": (filename, file_bytes, "text/plain")},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    doc_id = body["id"]

    assert body["titre"] == f"Guide Programme GL {unique}"
    assert body["categorie"] == "Formation"
    assert body["formation_id"] == formation_id
    assert body["formation_nom"] == formation_nom
    assert body["version"] == "1.0"
    assert body["statut_publication"] == "publie"
    assert body["chemin_fichier"]
    assert len(body["versions"]) == 1
    assert body["versions"][0]["version"] == "1.0"
    assert body["versions"][0]["nom_fichier"] == filename

    # Vérification directe en base PostgreSQL et sur le disque
    db = SessionLocal()
    try:
        doc_db = db.query(Document).filter(Document.id == doc_id).first()
        assert doc_db is not None
        assert doc_db.nom == f"Guide Programme GL {unique}"
        assert doc_db.categorie == "Formation"
        assert doc_db.formation_id == formation_id
        assert doc_db.statut_publication == "publie"

        v_db = db.query(VersionDocument).filter(VersionDocument.document_id == doc_id).first()
        assert v_db is not None
        assert v_db.version == "1.0"
        assert v_db.nomFichier == filename
        stored_path = DocumentService.resolve_file_path(v_db.cheminFichier)
        assert stored_path is not None and stored_path.is_file()
        assert stored_path.read_bytes() == file_bytes
    finally:
        db.close()

    # Vérification du téléchargement via l'API
    dl = client.get(f"{API}/documents/{doc_id}/download", headers=_bearer(admin_token))
    assert dl.status_code == 200
    assert dl.content == file_bytes

    # Nettoyage + vérification suppression du fichier physique
    del_res = client.delete(f"{API}/documents/{doc_id}", headers=_bearer(admin_token))
    assert del_res.status_code == 204
    assert not stored_path.exists()


def test_document_versioning_update_and_filters(client, admin_token):
    """
    Vérifie l'ajout d'une nouvelle version, la mise à jour des métadonnées
    (statut de publication, titre, catégorie, formation) et les filtres de liste.
    """
    db = SessionLocal()
    try:
        formation = db.query(Formation).first()
        assert formation is not None
        formation_id = formation.id
    finally:
        db.close()

    unique = uuid.uuid4().hex[:8]
    v1_bytes = f"Contenu v1 {unique}".encode("utf-8")
    v2_bytes = f"Contenu v2 {unique}".encode("utf-8")

    create_res = client.post(
        f"{API}/documents",
        headers=_bearer(admin_token),
        data={
            "titre": f"Guide Initial {unique}",
            "categorie": "Guide",
            "etablissement": "IIT",
            "version": "1.0",
            "statut_publication": "brouillon",
        },
        files={"file": (f"guide_v1_{unique}.txt", v1_bytes, "text/plain")},
    )
    assert create_res.status_code == 201, create_res.text
    doc_id = create_res.json()["id"]
    v1_id = create_res.json()["versions"][0]["id"]

    # Filtre par statut_publication=brouillon
    list_res = client.get(
        f"{API}/documents",
        headers=_bearer(admin_token),
        params={"statut_publication": "brouillon", "limit": 100},
    )
    assert list_res.status_code == 200
    assert any(d["id"] == doc_id for d in list_res.json())

    # Mise à jour vers publie + association formation
    patch_res = client.patch(
        f"{API}/documents/{doc_id}",
        headers=_bearer(admin_token),
        json={
            "titre": f"Guide Publié {unique}",
            "categorie": "Formation",
            "formation_id": formation_id,
            "statut_publication": "publie",
        },
    )
    assert patch_res.status_code == 200, patch_res.text
    patched = patch_res.json()
    assert patched["titre"] == f"Guide Publié {unique}"
    assert patched["categorie"] == "Formation"
    assert patched["formation_id"] == formation_id
    assert patched["statut_publication"] == "publie"

    # Ajout d'une version 2.0
    v2_res = client.post(
        f"{API}/documents/{doc_id}/versions",
        headers=_bearer(admin_token),
        data={"version": "2.0"},
        files={"file": (f"guide_v2_{unique}.txt", v2_bytes, "text/plain")},
    )
    assert v2_res.status_code == 201, v2_res.text
    v2_body = v2_res.json()
    assert v2_body["version"] == "2.0"
    assert len(v2_body["versions"]) == 2

    # Téléchargement dernière version (v2) vs version spécifique (v1)
    dl_latest = client.get(f"{API}/documents/{doc_id}/download", headers=_bearer(admin_token))
    assert dl_latest.status_code == 200
    assert dl_latest.content == v2_bytes

    dl_v1 = client.get(
        f"{API}/documents/{doc_id}/download",
        headers=_bearer(admin_token),
        params={"version_id": v1_id},
    )
    assert dl_v1.status_code == 200
    assert dl_v1.content == v1_bytes

    # Nettoyage
    assert client.delete(f"{API}/documents/{doc_id}", headers=_bearer(admin_token)).status_code == 204


def test_documents_reserved_for_authorized_accounts(client, admin_token, teacher_token, candidate_token):
    """
    Vérifie que l'ajout, la consultation, la modification, la publication de version
    et le retrait d'un document sont réservés au Responsable / Administrateur.
    """
    unique = uuid.uuid4().hex[:8]
    content = f"Document protégé RBAC {unique}".encode("utf-8")

    # Création par l'administrateur (Responsable)
    create_res = client.post(
        f"{API}/documents",
        headers=_bearer(admin_token),
        data={"titre": f"RBAC Doc {unique}", "categorie": "Guide", "statut_publication": "brouillon"},
        files={"file": (f"rbac_{unique}.txt", content, "text/plain")},
    )
    assert create_res.status_code == 201
    doc_id = create_res.json()["id"]

    # Visiteur anonyme (sans jeton) -> 401 sur toutes les opérations
    assert client.get(f"{API}/documents").status_code == 401
    assert client.get(f"{API}/documents/{doc_id}").status_code == 401
    assert client.get(f"{API}/documents/{doc_id}/download").status_code == 401
    assert client.post(
        f"{API}/documents",
        data={"titre": "Anon", "categorie": "Guide"},
        files={"file": ("anon.txt", b"anon", "text/plain")},
    ).status_code == 401
    assert client.patch(f"{API}/documents/{doc_id}", json={"titre": "Hack"}).status_code == 401
    assert client.post(
        f"{API}/documents/{doc_id}/versions",
        data={"version": "2.0"},
        files={"file": ("v2.txt", b"v2", "text/plain")},
    ).status_code == 401
    assert client.delete(f"{API}/documents/{doc_id}").status_code == 401

    # Candidat et Enseignant -> 403 sur toutes les opérations
    for role_token in (candidate_token, teacher_token):
        headers = _bearer(role_token)
        assert client.get(f"{API}/documents", headers=headers).status_code == 403
        assert client.get(f"{API}/documents/{doc_id}", headers=headers).status_code == 403
        assert client.get(f"{API}/documents/{doc_id}/download", headers=headers).status_code == 403
        assert client.post(
            f"{API}/documents",
            headers=headers,
            data={"titre": "Forbidden", "categorie": "Guide"},
            files={"file": ("forbidden.txt", b"forbidden", "text/plain")},
        ).status_code == 403
        assert client.patch(f"{API}/documents/{doc_id}", headers=headers, json={"titre": "Forbidden"}).status_code == 403
        assert client.post(
            f"{API}/documents/{doc_id}/versions",
            headers=headers,
            data={"version": "2.0"},
            files={"file": ("v2.txt", b"v2", "text/plain")},
        ).status_code == 403
        assert client.delete(f"{API}/documents/{doc_id}", headers=headers).status_code == 403

    # Publication d'une nouvelle version avec statut_publication='publie' par l'Admin
    v2_res = client.post(
        f"{API}/documents/{doc_id}/versions",
        headers=_bearer(admin_token),
        data={"version": "2.0", "statut_publication": "publie"},
        files={"file": (f"rbac_v2_{unique}.txt", f"V2 {unique}".encode("utf-8"), "text/plain")},
    )
    assert v2_res.status_code == 201
    assert v2_res.json()["version"] == "2.0"
    assert v2_res.json()["statut_publication"] == "publie"

    # Retrait par l'Admin -> 204
    assert client.delete(f"{API}/documents/{doc_id}", headers=_bearer(admin_token)).status_code == 204


def test_upload_invalid_formation_and_duplicate_file(client, admin_token):
    """Vérifie le rejet d'une formation inexistante (404) et d'un doublon SHA-256 (409)."""
    unique = uuid.uuid4().hex[:8]
    content = f"Contenu unique {unique}".encode("utf-8")

    # Formation inexistante -> 404
    bad_res = client.post(
        f"{API}/documents",
        headers=_bearer(admin_token),
        data={"titre": "Test", "categorie": "Guide", "formation_id": "999999"},
        files={"file": (f"bad_{unique}.txt", content, "text/plain")},
    )
    assert bad_res.status_code == 404

    # Upload valide
    ok_res = client.post(
        f"{API}/documents",
        headers=_bearer(admin_token),
        data={"titre": f"Original {unique}", "categorie": "Guide"},
        files={"file": (f"ok_{unique}.txt", content, "text/plain")},
    )
    assert ok_res.status_code == 201
    doc_id = ok_res.json()["id"]

    # Doublon SHA-256 -> 409 DOC_002
    dup_res = client.post(
        f"{API}/documents",
        headers=_bearer(admin_token),
        data={"titre": f"Copie {unique}", "categorie": "Guide"},
        files={"file": (f"dup_{unique}.txt", content, "text/plain")},
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["error"]["code"] == "DOC_002"

    # Nettoyage
    assert client.delete(f"{API}/documents/{doc_id}", headers=_bearer(admin_token)).status_code == 204


def test_documents_reserved_for_authorized_accounts(client, admin_token, teacher_token, candidate_token):
    """
    Vérifie que l'ajout, la consultation, la modification, la publication de version
    et le retrait d'un document sont réservés au Responsable / Administrateur.
    """
    unique = uuid.uuid4().hex[:8]
    content = f"Document protégé RBAC {unique}".encode("utf-8")

    # Création par l'administrateur (Responsable)
    create_res = client.post(
        f"{API}/documents",
        headers=_bearer(admin_token),
        data={"titre": f"RBAC Doc {unique}", "categorie": "Guide", "statut_publication": "brouillon"},
        files={"file": (f"rbac_{unique}.txt", content, "text/plain")},
    )
    assert create_res.status_code == 201
    doc_id = create_res.json()["id"]

    # Visiteur anonyme (sans jeton) -> 401 sur toutes les opérations
    assert client.get(f"{API}/documents").status_code == 401
    assert client.get(f"{API}/documents/{doc_id}").status_code == 401
    assert client.get(f"{API}/documents/{doc_id}/download").status_code == 401
    assert client.post(
        f"{API}/documents",
        data={"titre": "Anon", "categorie": "Guide"},
        files={"file": ("anon.txt", b"anon", "text/plain")},
    ).status_code == 401
    assert client.patch(f"{API}/documents/{doc_id}", json={"titre": "Hack"}).status_code == 401
    assert client.post(
        f"{API}/documents/{doc_id}/versions",
        data={"version": "2.0"},
        files={"file": ("v2.txt", b"v2", "text/plain")},
    ).status_code == 401
    assert client.delete(f"{API}/documents/{doc_id}").status_code == 401

    # Candidat et Enseignant -> 403 sur toutes les opérations
    for role_token in (candidate_token, teacher_token):
        headers = _bearer(role_token)
        assert client.get(f"{API}/documents", headers=headers).status_code == 403
        assert client.get(f"{API}/documents/{doc_id}", headers=headers).status_code == 403
        assert client.get(f"{API}/documents/{doc_id}/download", headers=headers).status_code == 403
        assert client.post(
            f"{API}/documents",
            headers=headers,
            data={"titre": "Forbidden", "categorie": "Guide"},
            files={"file": ("forbidden.txt", b"forbidden", "text/plain")},
        ).status_code == 403
        assert client.patch(f"{API}/documents/{doc_id}", headers=headers, json={"titre": "Forbidden"}).status_code == 403
        assert client.post(
            f"{API}/documents/{doc_id}/versions",
            headers=headers,
            data={"version": "2.0"},
            files={"file": ("v2.txt", b"v2", "text/plain")},
        ).status_code == 403
        assert client.delete(f"{API}/documents/{doc_id}", headers=headers).status_code == 403

    # Publication d'une nouvelle version avec statut_publication='publie' par l'Admin
    v2_res = client.post(
        f"{API}/documents/{doc_id}/versions",
        headers=_bearer(admin_token),
        data={"version": "2.0", "statut_publication": "publie"},
        files={"file": (f"rbac_v2_{unique}.txt", f"V2 {unique}".encode("utf-8"), "text/plain")},
    )
    assert v2_res.status_code == 201
    assert v2_res.json()["version"] == "2.0"
    assert v2_res.json()["statut_publication"] == "publie"

    # Retrait par l'Admin -> 204
    assert client.delete(f"{API}/documents/{doc_id}", headers=_bearer(admin_token)).status_code == 204
