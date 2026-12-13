"""Script de vérification pgvector hiérarchique (matrice d'accès 2x2 + recherche sur le corpus IIT & ISB)."""

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.db.connection import db_connection
from app.db.repository import repository
from app.pipeline.embedder import embedder


def raw_unfiltered_top_match(query_text: str):
    q_vec = embedder.encode_query(query_text)
    sql = """
        SELECT c.chunk_id, d.document_id, d.is_published, d.is_authorized,
               1 - (c.embedding <=> %s::vector) AS similarity
        FROM public.document_chunks c
        JOIN public.rag_documents d ON c.document_id = d.document_id
        ORDER BY c.embedding <=> %s::vector
        LIMIT 1;
    """
    with db_connection(dict_rows=False) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (q_vec, q_vec))
            return cur.fetchone()


def assert_all_authorized(results, context: str) -> None:
    for r in results:
        assert r["is_published"] is True, f"[{context}] Fuite document NON PUBLIÉ : {r['document_id']}"
        assert r["is_authorized"] is True, f"[{context}] Fuite document NON AUTORISÉ : {r['document_id']}"


def run_verification() -> None:
    with db_connection(dict_rows=False) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT indexname, indexdef
                FROM pg_indexes
                WHERE tablename = 'document_chunks' AND indexname = 'idx_chunks_authorized_hnsw';
            """)
            idx_row = cur.fetchone()
            assert idx_row is not None, "Index HNSW partiel idx_chunks_authorized_hnsw introuvable !"
            print(f"[INFO] Index actif : {idx_row[0]}")

            cur.execute("SELECT COUNT(*) FROM public.document_chunks WHERE parent_id IS NULL;")
            orphans = cur.fetchone()[0]
            assert orphans == 0, f"{orphans} anciens chunks plats (sans parent_id) encore présents !"
            print("[INFO] Intégrité hiérarchique OK : 0 chunk orphelin.")

    # 1. Matrice 2x2 + vérification retour du Parent complet
    q1 = "bourse d'excellence Orion 2027 50% frais de scolarité génie informatique"
    res1 = repository.search_authorized_chunks(embedder.encode_query(q1), top_k=5)
    assert_all_authorized(res1, "Test 1")
    ids1 = [r["document_id"] for r in res1]
    assert "test_pub_auth_01" in ids1
    match1 = res1[ids1.index("test_pub_auth_01")]
    assert "ORION-PUB-AUTH-2027" in match1["chunk_text"], (
        "ECHEC Hiérarchique : le parent complet n'a pas été remonté !"
    )
    print(f"[PASS] Test 1 (published=True, authorized=True) -> rang #{ids1.index('test_pub_auth_01') + 1} (parent={len(match1['chunk_text'])} car.)")

    q2 = "calendrier Jupiter 2027 examens de rattrapage 14 juillet JUPITER-DRAFT-UNPUB-2027"
    raw2 = raw_unfiltered_top_match(q2)
    res2 = repository.search_authorized_chunks(embedder.encode_query(q2), top_k=5)
    assert_all_authorized(res2, "Test 2")
    assert "test_unpub_auth_02" not in [r["document_id"] for r in res2]
    print(f"[PASS] Test 2 (published=False, authorized=True) -> Bloqué (brut={raw2[1]})")

    q3 = "grille confidentielle primes direction Saturne 25000 TND SATURNE-UNAUTH-RESTRICTED"
    raw3 = raw_unfiltered_top_match(q3)
    res3 = repository.search_authorized_chunks(embedder.encode_query(q3), top_k=5)
    assert_all_authorized(res3, "Test 3")
    assert "test_pub_unauth_03" not in [r["document_id"] for r in res3]
    print(f"[PASS] Test 3 (published=True, authorized=False) -> Bloqué (brut={raw3[1]})")

    q4 = "audit interne Neptune comptes bancaires NEPTUNE-UNPUB-UNAUTH-SECRET"
    raw4 = raw_unfiltered_top_match(q4)
    res4 = repository.search_authorized_chunks(embedder.encode_query(q4), top_k=5)
    assert_all_authorized(res4, "Test 4")
    assert "test_unpub_unauth_04" not in [r["document_id"] for r in res4]
    print(f"[PASS] Test 4 (published=False, authorized=False) -> Bloqué (brut={raw4[1]})")

    # 2. Requêtes réelles
    for query, inst in [
        ("IIT : Critères d'admission et règlement intérieur", None),
        ("ISB : Master in Finance programme et cours", "ISB"),
    ]:
        results = repository.search_authorized_chunks(
            embedder.encode_query(query), top_k=3, institution=inst
        )
        assert_all_authorized(results, query)
        assert len(results) > 0, f"Aucun résultat pour {query}"
        print(f"[PASS] Requête '{query}' -> {len(results)} parents uniques")

    print("\n[SUCCÈS] Toutes les vérifications hiérarchiques et de sécurité pgvector sont passées !")


if __name__ == "__main__":
    run_verification()
