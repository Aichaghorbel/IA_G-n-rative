"""Tests d'intégration CDC PostgreSQL, worker d'arrière-plan, retry sans doublons et APIs Scraper."""

import time
import uuid
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.db.connection import db_connection, ensure_schema
from app.db.repository import repository
from app.main import app


@pytest.fixture(scope="module", autouse=True)
def init_db_schema():
    ensure_schema()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _wait_for_doc_sync(document_id: str, expected_op: str, timeout: float = 20.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        events = repository.list_change_events(document_id=document_id, operation=expected_op, limit=5)
        if events and events[0]["status"] in ("termine", "echoue"):
            return events[0]
        time.sleep(0.3)
    raise AssertionError(f"Timeout en attendant {expected_op} pour '{document_id}'")


def test_health_endpoint(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["database"] == "connected"
    assert body["pgvector_enabled"] is True
    assert body["worker_running"] is True


def test_cdc_insert_update_delete_and_search_lifecycle(client: TestClient):
    doc_id = f"test_cdc_{uuid.uuid4().hex[:8]}"
    try:
        # 1. AJOUT via API -> trigger PostgreSQL -> en_attente -> worker -> termine
        create_res = client.post(
            "/api/v1/documents",
            json={
                "document_id": doc_id,
                "institution": "IIT",
                "document_type": "Formation & Programmes",
                "document_title": "Programme Intelligence Artificielle Quantique 2027",
                "language": "fr",
                "source_url": "https://iit.tn/test/ia-quantique",
                "raw_content": (
                    "Le Master Intelligence Artificielle Quantique Alpha-99 de l'IIT forme des ingénieurs "
                    "spécialisés en calcul quantique et apprentissage profond appliqué à la robotique.\n\n"
                    "Ce deuxième paragraphe contient suffisamment de texte pour créer plusieurs passages "
                    "distincts lors du découpage initial afin de vérifier la mise à jour ultérieure. "
                    + ("Détail complémentaire sur les travaux pratiques en laboratoire de Sfax. " * 20)
                ),
                "is_published": True,
                "is_authorized": True,
                "is_test": True,
            },
        )
        assert create_res.status_code == 201, create_res.text
        ev_add = _wait_for_doc_sync(doc_id, "AJOUT")
        assert ev_add["status"] == "termine", ev_add
        assert ev_add["chunks_processed"] >= 2
        initial_chunk_count = repository.count_document_chunks(doc_id)
        assert initial_chunk_count == ev_add["chunks_processed"]

        # Recherche sémantique retrouve le nouveau contenu
        search1 = client.post(
            "/api/v1/search",
            json={"query": "Master Intelligence Artificielle Quantique Alpha-99 IIT", "top_k": 5},
        )
        assert search1.status_code == 200
        hit_ids = [r["document_id"] for r in search1.json()["results"]]
        assert doc_id in hit_ids

        # 2. MODIFICATION (contenu plus court -> anciens chunks excédentaires supprimés, zéro doublon)
        upd_res = client.patch(
            f"/api/v1/documents/{doc_id}",
            json={
                "raw_content": (
                    "Le nouveau programme CyberSécurité Avancée Beta-77 remplace l'ancien cursus "
                    "et se concentre uniquement sur la cryptographie post-quantique à l'IIT."
                )
            },
        )
        assert upd_res.status_code == 200, upd_res.text
        ev_mod = _wait_for_doc_sync(doc_id, "MODIFICATION")
        assert ev_mod["status"] == "termine", ev_mod
        assert ev_mod["chunks_processed"] == 1
        assert repository.count_document_chunks(doc_id) == 1

        # L'ancien texte Alpha-99 ne doit plus exister dans les chunks du document
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT chunk_text FROM public.document_chunks WHERE document_id = %s;",
                    (doc_id,),
                )
                texts = [r[0] for r in cur.fetchall()]
        assert len(texts) == 1
        assert "Beta-77" in texts[0]
        assert "Alpha-99" not in texts[0]

        # 3. SUPPRESSION -> historique conservé dans document_change_events, chunks supprimés
        del_res = client.delete(f"/api/v1/documents/{doc_id}")
        assert del_res.status_code == 200
        ev_del = _wait_for_doc_sync(doc_id, "SUPPRESSION")
        assert ev_del["status"] == "termine"
        assert repository.count_document_chunks(doc_id) == 0

        # Vérifier l'historique complet conservé (AJOUT, MODIFICATION, SUPPRESSION)
        hist = client.get(f"/api/v1/sync/events?document_id={doc_id}").json()["events"]
        ops = [h["operation"] for h in hist]
        assert "AJOUT" in ops and "MODIFICATION" in ops and "SUPPRESSION" in ops
    finally:
        repository.delete_document(doc_id)


def test_direct_sql_cdc_and_failed_retry_without_duplicates(client: TestClient, tmp_path: Path):
    """Vérifie qu'un INSERT SQL direct avec chemin manquant échoue ('echoue'), puis réussit au retry sans doublons."""
    doc_id = f"test_retry_{uuid.uuid4().hex[:8]}"
    missing_file = tmp_path / "future_doc.txt"

    try:
        # Insertion directe en SQL PostgreSQL (sans passer par l'API) avec un fichier inexistant -> doit échouer
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO public.rag_documents (
                        document_id, institution, category, document_type,
                        document_title, file_path, content_hash, raw_content,
                        is_published, is_authorized, is_test
                    )
                    VALUES (%s, 'ISB', 'documents', 'Test / Retry', 'Doc Retry Test', %s, 'h1', '', TRUE, TRUE, TRUE);
                    """,
                    (doc_id, str(missing_file)),
                )
            conn.commit()

        ev_fail = _wait_for_doc_sync(doc_id, "AJOUT")
        assert ev_fail["status"] == "echoue"
        assert ev_fail["error_message"]
        assert repository.count_document_chunks(doc_id) == 0

        # Créer le fichier manquant puis relancer le traitement échoué via l'API retry
        missing_file.write_text(
            "Règlement officiel ISB pour le Master Finance Quantitative Delta-55 à Sfax.\n\n"
            "Les candidatures sont ouvertes aux titulaires d'une licence en économie ou gestion.",
            encoding="utf-8",
        )
        retry_res = client.post(f"/api/v1/sync/events/{ev_fail['id']}/retry")
        assert retry_res.status_code == 200, retry_res.text
        assert retry_res.json()["retry_count"] == 1

        ev_ok = _wait_for_doc_sync(doc_id, "AJOUT")
        assert ev_ok["status"] == "termine"
        chunks_after_first_retry = repository.count_document_chunks(doc_id)
        assert chunks_after_first_retry >= 1

        # Une nouvelle tentative sur un événement déjà 'termine' doit être refusée (409) pour éviter doublons
        second_retry = client.post(f"/api/v1/sync/events/{ev_fail['id']}/retry")
        assert second_retry.status_code == 409

        # Vérifier en base qu'il n'y a aucun doublon de chunk_id ou chunk_hash
        with db_connection(dict_rows=False) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*), COUNT(DISTINCT chunk_id) FROM public.document_chunks WHERE document_id = %s;",
                    (doc_id,),
                )
                total, distinct_ids = cur.fetchone()
        assert total == distinct_ids == chunks_after_first_retry
    finally:
        repository.delete_document(doc_id)
