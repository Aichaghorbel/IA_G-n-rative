from collections import Counter
from pathlib import Path

from scripts.evaluate_rag_ragas import (
    DEFAULT_QUESTIONS_FILE,
    build_tuning_recommendations,
    check_unknown_refusal,
    compute_hit_and_mrr,
    compute_retrieval_metrics,
    format_html_report,
    parse_rag_test_questions,
)


def test_parse_rag_test_questions_counts_and_fields():
    questions = parse_rag_test_questions(Path(DEFAULT_QUESTIONS_FILE))
    assert len(questions) == 34

    counts = Counter(q["category"] for q in questions)
    assert counts == {"FORM": 8, "PRER": 6, "ADM": 7, "TAR": 6, "UNK": 7}

    for q in questions:
        assert q["question"]
        assert q["ground_truth"]
        assert q["is_unknown"] is (q["category"] == "UNK")
        if not q["is_unknown"]:
            assert len(q["expected_sources"]) >= 1, f"Missing expected sources for {q['id']}"


def test_compute_hit_and_mrr():
    hit, mrr = compute_hit_and_mrr(
        ["iit_prepa_749668", "isb_index_629753"],
        ["iit_prepa_749668"],
    )
    assert hit == 1.0
    assert mrr == 1.0

    hit2, mrr2 = compute_hit_and_mrr(
        ["autre_doc", "faq_orientations_smartcampus.txt"],
        ["backend/data/sample_corpus/faq_orientations_smartcampus.txt"],
    )
    assert hit2 == 1.0
    assert mrr2 == 0.5

    hit_miss, mrr_miss = compute_hit_and_mrr(
        ["doc_non_pertinent"],
        ["iit_architecture-2_7b93d8"],
    )
    assert hit_miss == 0.0
    assert mrr_miss == 0.0


def test_compute_retrieval_metrics():
    # Cas 1 : 2 documents attendus, 1er pertinent au rang 1, 2e non pertinent -> P@2=0.5, R@2=0.5, AP@2=0.5
    m1 = compute_retrieval_metrics(
        ["iit_prepa_749668", "autre_doc"],
        ["iit_prepa_749668", "iit_architecture-2_7b93d8"],
    )
    assert m1 == {"hit": 1.0, "mrr": 1.0, "precision": 0.5, "recall": 0.5, "ap": 0.5}

    # Cas 2 : 1 document attendu trouvé au rang 2 sur 2 -> Hit=1, MRR=0.5, P@2=0.5, R@2=1.0, AP@2=0.5
    m2 = compute_retrieval_metrics(
        ["bruit", "faq_orientations_smartcampus.txt"],
        ["backend/data/sample_corpus/faq_orientations_smartcampus.txt"],
    )
    assert m2 == {"hit": 1.0, "mrr": 0.5, "precision": 0.5, "recall": 1.0, "ap": 0.5}

    # Cas 3 : aucun résultat pertinent
    m3 = compute_retrieval_metrics(["bruit1", "bruit2"], ["iit_mastere_486896"])
    assert m3 == {"hit": 0.0, "mrr": 0.0, "precision": 0.0, "recall": 0.0, "ap": 0.0}

    # Cas 4 : 2 chunks d'un même document attendu -> AP@K reste borné à 1.0
    m4 = compute_retrieval_metrics(
        ["filieres ingenieur genie informatique 2 f26d6e — A", "filieres ingenieur genie informatique 2 f26d6e — B"],
        ["iit_filieres-ingenieur_genie-informatique-2_f26d6e"],
    )
    assert m4["ap"] == 1.0


def test_format_html_report():
    summary = {
        "generated_at": "2026-12-15T18:00:00+00:00",
        "total_questions": 1,
        "in_corpus_questions": 1,
        "unknown_questions": 0,
        "top_k": 3,
        "hit_rate": 1.0,
        "mrr": 1.0,
        "precision_at_k": 1.0,
        "recall_at_k": 1.0,
        "map_at_k": 1.0,
        "avg_search_latency_ms": 120.0,
        "unk_refusal_rate": None,
        "ragas_scores": {"faithfulness": 0.9, "answer_relevancy": 0.88, "context_precision": 1.0, "context_recall": 1.0},
        "recommendations": ["Scores satisfaisants"],
    }
    rows = [
        {
            "id": "FORM-01",
            "category": "FORM",
            "question": "Question test",
            "hit": 1.0,
            "mrr": 1.0,
            "precision": 1.0,
            "recall": 1.0,
            "ap": 1.0,
            "unk_refused": None,
            "retrieved_titles": ["Doc 1"],
        }
    ]
    doc = format_html_report(summary, rows)
    for expected_label in ("Hit@3", "MRR@3", "Precision@3", "Recall@3", "MAP@3", "Faithfulness"):
        assert expected_label in doc
    assert "NDCG" not in doc


def test_check_unknown_refusal():
    assert check_unknown_refusal(
        "Cette information administrative n'est pas confirmée dans les données officielles ; "
        "veuillez la vérifier auprès de contact@smartcampus.tn."
    )
    assert check_unknown_refusal(
        "Je suis désolé, mais je n'ai pas accès à la base de données pour obtenir les informations "
        "spécifiques sur les frais de scolarité exacts. Je vous suggère de consulter directement "
        "le site web officiel de l'ISB."
    )
    assert not check_unknown_refusal("Les frais du MBA sont de 8500 DT par an.")


def test_build_tuning_recommendations():
    low_summary = {
        "hit_rate": 0.65,
        "mrr": 0.5,
        "unk_refusal_rate": 0.85,
        "ragas_scores": {
            "faithfulness": 0.72,
            "context_precision": 0.6,
            "context_recall": 0.6,
        },
    }
    recs = build_tuning_recommendations(low_summary)
    assert len(recs) >= 5
    joined = " ".join(recs)
    assert "top_k" in joined
    assert "chunk_size" in joined
    assert "LLM_TEMPERATURE" in joined

    good_summary = {
        "hit_rate": 0.95,
        "mrr": 0.85,
        "unk_refusal_rate": 1.0,
        "ragas_scores": {
            "faithfulness": 0.92,
            "context_precision": 0.88,
            "context_recall": 0.9,
        },
    }
    good_recs = build_tuning_recommendations(good_summary)
    assert len(good_recs) == 1
    assert "satisfaisants" in good_recs[0].lower()


def test_source_variants_matching():
    # Préfixe iit_ retiré + tirets remplacés par espaces
    m_iit = compute_retrieval_metrics(
        ["filieres ingenieur genie informatique 2 f26d6e — Cycle Ingénieur Génie Informatique"],
        ["iit_filieres-ingenieur_genie-informatique-2_f26d6e"],
    )
    assert m_iit["hit"] == 1.0

    # Préfixe iit_ + hash 8 caractères retirés
    m_pdf = compute_retrieval_metrics(
        ["Presentation Passeport des Etudes — Frais de scolarité : (IIT)"],
        ["iit_7e8eb199_Presentation-Passeport-des-Etudes"],
    )
    assert m_pdf["hit"] == 1.0

    # isb_index_629753 doit matcher index 629753 mais PAS index 665616
    m_isb_ok = compute_retrieval_metrics(
        ["index 629753 — Licence Business Administration en Tunisie | ISB Sfax"],
        ["isb_index_629753"],
    )
    assert m_isb_ok["hit"] == 1.0

    m_isb_other = compute_retrieval_metrics(
        ["index 665616 — Actualités ISB | International School of Business"],
        ["isb_index_629753"],
    )
    assert m_isb_other["hit"] == 0.0

    # Alias sample_corpus
    m_alias = compute_retrieval_metrics(
        ["IIT Guide Académique 2026-2027 — 3. PARCOURS LICENCE EN INFORMATIQUE"],
        ["iit_brochure_2026_2027.txt"],
    )
    assert m_alias["hit"] == 1.0
