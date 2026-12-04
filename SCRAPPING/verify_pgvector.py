"""Verify that pgvector search returns ONLY chunks from published and authorized documents."""

from sentence_transformers import SentenceTransformer

from pgvector_store import (
    DEFAULT_MODEL_NAME,
    encode_query,
    get_connection,
    search_authorized_chunks,
)


def raw_unfiltered_top_match(conn, model, query_text: str):
    """Sanity helper (for test audit only) to prove restricted test docs exist in DB."""
    q_vec = encode_query(model, query_text)
    sql = """
        SELECT c.chunk_id, d.document_id, d.is_published, d.is_authorized,
               1 - (c.embedding <=> %s::vector) AS similarity
        FROM document_chunks c
        JOIN documents d ON c.document_id = d.document_id
        ORDER BY c.embedding <=> %s::vector
        LIMIT 1;
    """
    with conn.cursor() as cur:
        cur.execute(sql, (q_vec, q_vec))
        return cur.fetchone()


def assert_all_authorized(results, context: str) -> None:
    """Assert every single returned chunk belongs to a published AND authorized document."""
    for r in results:
        assert r["is_published"] is True, f"[{context}] Fuite document NON PUBLIÉ : {r['document_id']}"
        assert r["is_authorized"] is True, f"[{context}] Fuite document NON AUTORISÉ : {r['document_id']}"


def run_verification() -> None:
    print("[*] Chargement du modèle de requête :", DEFAULT_MODEL_NAME)
    model = SentenceTransformer(DEFAULT_MODEL_NAME)

    with get_connection() as conn:
        # Vérifier que l'index HNSW partiel est bien créé dans PostgreSQL
        with conn.cursor() as cur:
            cur.execute("""
                SELECT indexname, indexdef
                FROM pg_indexes
                WHERE tablename = 'document_chunks' AND indexname = 'idx_chunks_authorized_hnsw';
            """)
            idx_row = cur.fetchone()
            assert idx_row is not None, "Index HNSW partiel idx_chunks_authorized_hnsw introuvable !"
            print(f"[INFO] Index actif : {idx_row[0]}")
            print(f"       Définition  : {idx_row[1]}")

        print("\n==================================================")
        print("1. VÉRIFICATION DU CONTRÔLE D'ACCÈS (MATRICE 2x2)")
        print("==================================================")

        # Test 1 : Document publié ET autorisé -> DOIT apparaître
        q1 = "bourse d'excellence Orion 2027 frais de scolarité ORION-PUB-AUTH-2027"
        res1 = search_authorized_chunks(conn, model, q1, top_k=5)
        assert_all_authorized(res1, "Test 1")
        ids1 = [r["document_id"] for r in res1]
        assert "test_pub_auth_01" in ids1, "ECHEC Test 1 : le document publié et autorisé n'a pas été retrouvé !"
        print(f"[PASS] Test 1 (published=True, authorized=True)  -> Retrouvé au rang #{ids1.index('test_pub_auth_01') + 1} (sim={res1[ids1.index('test_pub_auth_01')]['similarity']:.4f})")

        # Test 2 : Brouillon non publié (published=False, authorized=True) -> DOIT être bloqué
        q2 = "calendrier Jupiter 2027 examens de rattrapage 14 juillet JUPITER-DRAFT-UNPUB-2027"
        raw2 = raw_unfiltered_top_match(conn, model, q2)
        res2 = search_authorized_chunks(conn, model, q2, top_k=5)
        assert_all_authorized(res2, "Test 2")
        assert "test_unpub_auth_02" not in [r["document_id"] for r in res2], "ECHEC Test 2 : fuite d'un document non publié !"
        print(f"[PASS] Test 2 (published=False, authorized=True) -> Bloqué ! (sans filtre il était #1: {raw2[1]}, sim={raw2[4]:.4f})")

        # Test 3 : Document publié mais non autorisé (published=True, authorized=False) -> DOIT être bloqué
        q3 = "grille confidentielle primes direction Saturne 25000 TND SATURNE-UNAUTH-RESTRICTED"
        raw3 = raw_unfiltered_top_match(conn, model, q3)
        res3 = search_authorized_chunks(conn, model, q3, top_k=5)
        assert_all_authorized(res3, "Test 3")
        assert "test_pub_unauth_03" not in [r["document_id"] for r in res3], "ECHEC Test 3 : fuite d'un document non autorisé !"
        print(f"[PASS] Test 3 (published=True, authorized=False) -> Bloqué ! (sans filtre il était #1: {raw3[1]}, sim={raw3[4]:.4f})")

        # Test 4 : Brouillon confidentiel (published=False, authorized=False) -> DOIT être bloqué
        q4 = "audit interne Neptune comptes bancaires NEPTUNE-UNPUB-UNAUTH-SECRET"
        raw4 = raw_unfiltered_top_match(conn, model, q4)
        res4 = search_authorized_chunks(conn, model, q4, top_k=5)
        assert_all_authorized(res4, "Test 4")
        assert "test_unpub_unauth_04" not in [r["document_id"] for r in res4], "ECHEC Test 4 : fuite d'un document brouillon confidentiel !"
        print(f"[PASS] Test 4 (published=False, authorized=False)-> Bloqué ! (sans filtre il était #1: {raw4[1]}, sim={raw4[4]:.4f})")

        print("\n==================================================")
        print("2. RECHERCHE RÉELLE SUR LE CORPUS IIT & ISB")
        print("==================================================")
        real_queries = [
            ("IIT : Critères d'admission et règlement intérieur", None),
            ("ISB : Master in Finance programme et cours", "ISB"),
        ]

        for query, inst in real_queries:
            print(f"\n[Requête] {query} (filtre institution={inst})")
            results = search_authorized_chunks(conn, model, query, top_k=3, institution=inst)
            assert_all_authorized(results, f"Real query: {query}")
            assert len(results) > 0, f"Aucun résultat pour : {query}"

            for idx, r in enumerate(results, start=1):
                snippet = r["chunk_text"][:140].replace("\n", " ")
                print(f"  {idx}. [{r['institution']}] {r['document_title']} (sim={r['similarity']:.4f})")
                print(f"     Source : {r['source_url']}")
                print(f"     Extrait: {snippet}...")

    print("\n[SUCCÈS] Toutes les vérifications de sécurité et de recherche pgvector sont passées !")


if __name__ == "__main__":
    run_verification()
