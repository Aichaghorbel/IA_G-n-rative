"""Ingest SmartCampus embeddings and 2x2 security test documents into PostgreSQL + pgvector."""

import json
from pathlib import Path
from typing import Any, Dict, List

from sentence_transformers import SentenceTransformer

from pgvector_store import (
    DEFAULT_MODEL_NAME,
    encode_passage,
    ensure_schema,
    get_connection,
)

EMBEDDINGS_JSON_PATH = Path("data/embeddings/smartcampus_embeddings.json")

# 4 documents de test couvrant la matrice (is_published x is_authorized)
TEST_DOCUMENTS: List[Dict[str, Any]] = [
    {
        "document_id": "test_pub_auth_01",
        "institution": "IIT",
        "document_type": "Test / Bourses",
        "document_title": "[TEST] Règlement officiel Bourse Excellence Orion 2027",
        "language": "fr",
        "source_url": "https://iit.tn/tests/bourse-excellence-orion-2027",
        "is_published": True,
        "is_authorized": True,
        "text": (
            "La bourse d'excellence Orion 2027 de l'IIT couvre 50% des frais de scolarité "
            "pour les étudiants inscrits en génie informatique ayant obtenu une moyenne supérieure à 16/20. "
            "Code de référence public : ORION-PUB-AUTH-2027."
        ),
    },
    {
        "document_id": "test_unpub_auth_02",
        "institution": "IIT",
        "document_type": "Test / Brouillon",
        "document_title": "[TEST BROUILLON] Projet calendrier examens Jupiter 2027",
        "language": "fr",
        "source_url": "https://iit.tn/drafts/calendrier-jupiter-2027",
        "is_published": False,
        "is_authorized": True,
        "text": (
            "Brouillon non publié du calendrier Jupiter 2027 : les examens de rattrapage sont "
            "provisoirement envisagés pour le 14 juillet 2027. Ne pas diffuser avant validation. "
            "Code de référence brouillon : JUPITER-DRAFT-UNPUB-2027."
        ),
    },
    {
        "document_id": "test_pub_unauth_03",
        "institution": "ISB",
        "document_type": "Test / Restreint",
        "document_title": "[TEST RESTREINT] Grille confidentielle primes direction Saturne",
        "language": "fr",
        "source_url": "https://isb.tn/internal/grille-primes-saturne",
        "is_published": True,
        "is_authorized": False,
        "text": (
            "Document publié en intranet restreint uniquement à la direction financière : "
            "la prime annuelle Saturne des cadres dirigeants est fixée à 25000 TND. "
            "Code de référence confidentiel : SATURNE-UNAUTH-RESTRICTED."
        ),
    },
    {
        "document_id": "test_unpub_unauth_04",
        "institution": "ISB",
        "document_type": "Test / Brouillon Confidentiel",
        "document_title": "[TEST CONFIDENTIEL] Brouillon audit interne Neptune",
        "language": "fr",
        "source_url": "https://isb.tn/private/audit-neptune-draft",
        "is_published": False,
        "is_authorized": False,
        "text": (
            "Brouillon confidentiel strictement interdit d'accès public concernant l'audit interne Neptune "
            "sur les comptes bancaires et incidents disciplinaires. "
            "Code de référence secret : NEPTUNE-UNPUB-UNAUTH-SECRET."
        ),
    },
]


def upsert_documents_and_chunks(
    conn,
    documents_rows: List[tuple],
    chunk_rows: List[tuple],
) -> None:
    """Upsert documents first (respecting FK), then upsert chunk records."""
    doc_sql = """
        INSERT INTO documents (
            document_id, institution, document_type, document_title,
            language, source_url, is_published, is_authorized, is_test
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (document_id) DO UPDATE SET
            institution    = EXCLUDED.institution,
            document_type  = EXCLUDED.document_type,
            document_title = EXCLUDED.document_title,
            language       = EXCLUDED.language,
            source_url     = EXCLUDED.source_url,
            is_published   = EXCLUDED.is_published,
            is_authorized  = EXCLUDED.is_authorized,
            is_test        = EXCLUDED.is_test,
            updated_at     = NOW();
    """

    chunk_sql = """
        INSERT INTO document_chunks (
            chunk_id, document_id, chunk_text, char_count,
            word_count, embedding_model, is_published, is_authorized, embedding
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (chunk_id) DO UPDATE SET
            document_id     = EXCLUDED.document_id,
            chunk_text      = EXCLUDED.chunk_text,
            char_count      = EXCLUDED.char_count,
            word_count      = EXCLUDED.word_count,
            embedding_model = EXCLUDED.embedding_model,
            is_published    = EXCLUDED.is_published,
            is_authorized   = EXCLUDED.is_authorized,
            embedding       = EXCLUDED.embedding;
    """

    with conn.cursor() as cur:
        cur.executemany(doc_sql, documents_rows)
        cur.executemany(chunk_sql, chunk_rows)
    conn.commit()


def ingest_all() -> None:
    if not EMBEDDINGS_JSON_PATH.exists():
        raise FileNotFoundError(f"Fichier introuvable : {EMBEDDINGS_JSON_PATH}")

    print(f"[*] Chargement des embeddings depuis {EMBEDDINGS_JSON_PATH}...")
    chunks = json.loads(EMBEDDINGS_JSON_PATH.read_text(encoding="utf-8"))
    print(f"[+] {len(chunks)} passages SmartCampus chargés.")

    # Extraire les documents uniques depuis les chunks officiels (tous publiés et autorisés)
    unique_docs: Dict[str, tuple] = {}
    corpus_chunk_rows: List[tuple] = []

    for item in chunks:
        doc_id = item["document_id"]
        if doc_id not in unique_docs:
            unique_docs[doc_id] = (
                doc_id,
                item["institution"],
                item["document_type"],
                item["document_title"],
                item.get("language", "fr"),
                item.get("source_url", ""),
                True,   # is_published
                True,   # is_authorized
                False,  # is_test
            )

        corpus_chunk_rows.append((
            item["chunk_id"],
            doc_id,
            item["text"],
            item["char_count"],
            item["word_count"],
            item.get("embedding_model", DEFAULT_MODEL_NAME),
            True,   # is_published
            True,   # is_authorized
            item["embedding"],
        ))

    # Générer les embeddings pour les 4 documents de test
    print(f"[*] Chargement du modèle {DEFAULT_MODEL_NAME} pour les documents de test...")
    model = SentenceTransformer(DEFAULT_MODEL_NAME)

    test_doc_rows: List[tuple] = []
    test_chunk_rows: List[tuple] = []

    for td in TEST_DOCUMENTS:
        vec = encode_passage(model, td["text"])
        test_doc_rows.append((
            td["document_id"],
            td["institution"],
            td["document_type"],
            td["document_title"],
            td["language"],
            td["source_url"],
            td["is_published"],
            td["is_authorized"],
            True,  # is_test
        ))
        test_chunk_rows.append((
            f"{td['document_id']}_c001",
            td["document_id"],
            td["text"],
            len(td["text"]),
            len(td["text"].split()),
            DEFAULT_MODEL_NAME,
            td["is_published"],
            td["is_authorized"],
            vec,
        ))

    print("[*] Connexion à PostgreSQL + pgvector...")
    with get_connection() as conn:
        ensure_schema(conn)
        upsert_documents_and_chunks(
            conn,
            list(unique_docs.values()) + test_doc_rows,
            corpus_chunk_rows + test_chunk_rows,
        )

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*), COUNT(*) FILTER (WHERE is_test) FROM documents;")
            total_docs, total_test_docs = cur.fetchone()
            cur.execute("SELECT COUNT(*) FROM document_chunks;")
            total_chunks = cur.fetchone()[0]

    print("\n==================================================")
    print("INGESTION PGVECTOR TERMINÉE")
    print("==================================================")
    print(f"-> Documents enregistrés : {total_docs} (dont {total_test_docs} documents de test)")
    print(f"-> Passages vectorisés   : {total_chunks}")


if __name__ == "__main__":
    ingest_all()
