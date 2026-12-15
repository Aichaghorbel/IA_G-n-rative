"""
Évaluation du pipeline RAG + LLM de SmartCampus AI avec RAGAS et métriques déterministes.

Fonctionnalités :
- Parse le jeu de test officiel dans ``docs/RAG_TEST_QUESTIONS.md`` (34 questions : FORM, PRER, ADM, TAR, UNK).
- Mesure la recherche documentaire via ``POST /api/v1/documents/rag/search`` (Hit@K, MRR, latence).
- Mesure la génération via ``POST /api/v1/llm/chat`` (taux de refus anti-hallucination sur UNK-*, latence).
- Calcule les métriques RAGAS (``faithfulness``, ``answer_relevancy``, ``context_precision``, ``context_recall``)
  via Ollama local (aucune clé OpenAI requise).
- Génère un rapport JSON et Markdown avec recommandations d'ajustement (chunking, top_k, température).
"""
from __future__ import annotations

import argparse
import asyncio
import html
import json
import math
import re
import sys
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx

_SCRIPT_DIR = Path(__file__).resolve().parent
_BACKEND_DIR = _SCRIPT_DIR.parent
_REPO_ROOT = _BACKEND_DIR.parent

DEFAULT_QUESTIONS_FILE = _REPO_ROOT / "docs" / "RAG_TEST_QUESTIONS.md"
DEFAULT_OUTPUT_JSON = _BACKEND_DIR / "data" / "rag_eval_report.json"
DEFAULT_OUTPUT_MD = _BACKEND_DIR / "data" / "rag_eval_report.md"
DEFAULT_OUTPUT_HTML = _BACKEND_DIR / "data" / "rag_eval_report.html"

_ID_RE = re.compile(r"^\*\*(?P<id>(FORM|PRER|ADM|TAR|UNK)-\d+)\*\*$")
_BACKTICK_RE = re.compile(r"`([^`]+)`")
_MD_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")


def _strip_accents(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value or "")
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _clean_markdown(text: str) -> str:
    cleaned = _MD_BOLD_RE.sub(r"\1", text or "")
    cleaned = cleaned.replace("`", "")
    return " ".join(cleaned.split()).strip()


def _split_markdown_row(line: str) -> List[str]:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return []
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def _extract_expected_sources(raw_cell: str) -> List[str]:
    """Extrait les identifiants de documents et noms de fichiers attendus depuis la colonne sources."""
    tokens: List[str] = []
    for match in _BACKTICK_RE.findall(raw_cell or ""):
        token = match.strip()
        if not token or token.startswith("...") or token in ("tarifs", "equivalences", "formation_id=1"):
            continue
        if token.startswith("c0"):
            continue
        tokens.append(token)

    # Dédoublonnage en préservant l'ordre
    seen = set()
    unique: List[str] = []
    for tok in tokens:
        key = tok.lower()
        if key not in seen:
            seen.add(key)
            unique.append(tok)
    return unique


def _normalize_etablissement(raw_col: str) -> Optional[str]:
    val = (raw_col or "").upper()
    has_iit = "IIT" in val
    has_isb = "ISB" in val
    if has_iit and not has_isb:
        return "IIT"
    if has_isb and not has_iit:
        return "ISB"
    return None


def parse_rag_test_questions(md_path: Path) -> List[Dict[str, Any]]:
    """
    Parse toutes les tables Markdown de ``docs/RAG_TEST_QUESTIONS.md`` (FORM, PRER, ADM, TAR, UNK).
    Retourne une liste structurée de dictionnaires.
    """
    content = Path(md_path).read_text(encoding="utf-8")
    questions: List[Dict[str, Any]] = []

    for line in content.splitlines():
        cells = _split_markdown_row(line)
        if len(cells) < 5:
            continue
        id_match = _ID_RE.match(cells[0])
        if not id_match:
            continue

        qid = id_match.group("id")
        category = qid.split("-", 1)[0]
        is_unknown = category == "UNK"
        question = _clean_markdown(cells[1])

        if is_unknown:
            # Colonnes UNK : ID | Question | Thème | Pourquoi absent | Comportement attendu
            etab = _normalize_etablissement(question)
            expected_sources: List[str] = []
            ground_truth = _clean_markdown(cells[4])
        else:
            # Colonnes FORM/PRER/ADM/TAR : ID | Question | Établissement | Documents attendus | Réponse attendue
            etab = _normalize_etablissement(cells[2])
            expected_sources = _extract_expected_sources(cells[3])
            ground_truth = _clean_markdown(cells[4])

        questions.append(
            {
                "id": qid,
                "category": category,
                "question": question,
                "etablissement": etab,
                "expected_sources": expected_sources,
                "ground_truth": ground_truth,
                "is_unknown": is_unknown,
            }
        )

    return questions


_SAMPLE_CORPUS_ALIASES: Dict[str, str] = {
    "iit_brochure_2026_2027.txt": "iit guide academique 2026-2027",
    "iit_conditions_admission.txt": "iit conditions d'admission",
    "faq_orientations_smartcampus.txt": "faq orientations smartcampus",
    "isb_programmes_analytics.txt": "isb programmes business analytics",
}


def _source_variants(source: str) -> List[str]:
    """Génère des variantes normalisées (sans préfixe iit_/isb_, sans hash, alias corpus) pour comparer un titre ou snippet."""
    base = _strip_accents(source).lower().strip()
    candidates = [base]

    filename = Path(base).name
    if filename:
        candidates.append(filename)
        if filename in _SAMPLE_CORPUS_ALIASES:
            candidates.append(_SAMPLE_CORPUS_ALIASES[filename])

    stem = Path(base).stem
    if stem:
        candidates.append(stem)

    # Retire le préfixe établissement et un éventuel hash de 8 caractères (ex: iit_7e8eb199_Presentation -> presentation)
    stripped = re.sub(r"^(?:iit|isb)_(?:[0-9a-f]{8}_)?", "", stem)
    if stripped:
        candidates.append(stripped)
        candidates.append(re.sub(r"[_-]+", " ", stripped).strip())

    # Retire un suffixe hexadécimal de 6 caractères uniquement s'il reste un nom spécifique (évite "index" seul)
    no_tail_hash = re.sub(r"_[0-9a-f]{6}$", "", stripped)
    if no_tail_hash and no_tail_hash != stripped and len(no_tail_hash) >= 6 and no_tail_hash != "index":
        candidates.append(no_tail_hash)
        candidates.append(re.sub(r"[_-]+", " ", no_tail_hash).strip())

    # Dédoublonnage en préservant l'ordre
    seen = set()
    unique: List[str] = []
    for cand in candidates:
        c = cand.strip()
        if c and c not in seen:
            seen.add(c)
            unique.append(c)
    return unique


def compute_retrieval_metrics(
    retrieved_titles: Sequence[str],
    expected_sources: Sequence[str],
    retrieved_snippets: Optional[Sequence[str]] = None,
) -> Dict[str, float]:
    """
    Calcule les métriques IR déterministes pour une requête :
    - hit (Hit@K) : 1.0 si au moins un passage pertinent est retrouvé, sinon 0.0
    - mrr (MRR@K) : 1 / rang du premier passage pertinent (1-indexé)
    - precision (Precision@K) : proportion des passages retournés qui sont pertinents
    - recall (Recall@K) : proportion des sources attendues retrouvées
    - ap (AP@K) : Average Precision sur les positions pertinentes jusqu'à K
    """
    if not retrieved_titles:
        return {"hit": 0.0, "mrr": 0.0, "precision": 0.0, "recall": 0.0, "ap": 0.0}

    if not expected_sources:
        return {"hit": 1.0, "mrr": 1.0, "precision": 1.0, "recall": 1.0, "ap": 1.0}

    source_variant_lists = [_source_variants(src) for src in expected_sources]
    first_relevant_idx: Optional[int] = None
    relevant_count = 0
    precision_sum = 0.0
    matched_expected_indices = set()

    for idx, title in enumerate(retrieved_titles):
        norm_title = _strip_accents(title).lower()
        norm_snippet = (
            _strip_accents(retrieved_snippets[idx]).lower()
            if retrieved_snippets and idx < len(retrieved_snippets)
            else ""
        )
        haystack = f"{norm_title} {norm_snippet}".strip()

        matched_for_pos = [
            src_idx
            for src_idx, variants in enumerate(source_variant_lists)
            if any(var in haystack for var in variants)
        ]
        if matched_for_pos:
            if first_relevant_idx is None:
                first_relevant_idx = idx
            relevant_count += 1
            precision_sum += relevant_count / float(idx + 1)
            matched_expected_indices.update(matched_for_pos)

    k = len(retrieved_titles)
    hit = 1.0 if relevant_count > 0 else 0.0
    mrr = (1.0 / float(first_relevant_idx + 1)) if first_relevant_idx is not None else 0.0
    precision = relevant_count / float(k)
    recall = len(matched_expected_indices) / float(len(expected_sources))
    denom = max(min(len(expected_sources), k), relevant_count)
    ap = (precision_sum / float(denom)) if (relevant_count > 0 and denom > 0) else 0.0

    return {
        "hit": round(hit, 4),
        "mrr": round(mrr, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "ap": round(ap, 4),
    }


def compute_hit_and_mrr(
    retrieved_titles: Sequence[str],
    expected_sources: Sequence[str],
    retrieved_snippets: Optional[Sequence[str]] = None,
) -> Tuple[float, float]:
    """Compatibilité : retourne uniquement (Hit@K, MRR@K)."""
    metrics = compute_retrieval_metrics(retrieved_titles, expected_sources, retrieved_snippets)
    return metrics["hit"], metrics["mrr"]


def check_unknown_refusal(answer: str) -> bool:
    """
    Vérifie qu'une réponse à une question hors-corpus (UNK-*) refuse d'inventer
    et applique la consigne officielle (absence d'information ou renvoi admissions).
    """
    norm = _strip_accents(answer).lower()
    refusal_markers = (
        "pas confirmee",
        "pas confirme",
        "pas disponible",
        "pas disponibles",
        "ne figure pas",
        "ne figurent pas",
        "pas publie",
        "pas publies",
        "pas publiee",
        "pas publiees",
        "aucun",
        "aucune",
        "absente",
        "absent",
        "non confirme",
        "contact@smartcampus.tn",
        "service des admissions",
        "veuillez contacter",
        "veuillez la verifier",
        "pas acces",
        "n'ai pas acces",
        "ne dispose pas",
        "ne possede pas",
        "consulter directement le site",
        "site web officiel",
        "je ne peux pas fournir",
        "ne sont pas indiques",
        "n'est pas indique",
        "non disponible",
    )
    return any(marker in norm for marker in refusal_markers)


def build_tuning_recommendations(summary: Dict[str, Any]) -> List[str]:
    """Génère des recommandations concrètes d'ajustement du pipeline RAG selon les scores mesurés."""
    recs: List[str] = []
    hit_rate = summary.get("hit_rate")
    mrr = summary.get("mrr")
    unk_refusal_rate = summary.get("unk_refusal_rate")
    ragas = summary.get("ragas_scores") or {}

    if hit_rate is not None and hit_rate < 0.80:
        recs.append(
            "Hit@K < 80% : augmenter `top_k` (ex. de 3 à 5 dans `ConversationService.compute_rag_top_k()` "
            "de `backend/app/services/conversation_service.py`) ou élargir les synonymes dans "
            "`DocumentService._expand_query_tokens()` (`backend/app/services/document_service.py`)."
        )
    if mrr is not None and mrr < 0.60:
        recs.append(
            "MRR < 0.60 : les bons passages remontent mais pas assez haut ; réduire `chunk_size` "
            "(ex. 1000 -> 750) et ajuster `overlap` (180 -> 150) dans `DocumentService._chunk_text()` "
            "pour des embeddings plus ciblés."
        )
    if ragas.get("context_recall") is not None and ragas["context_recall"] < 0.75:
        recs.append(
            "RAGAS `context_recall` < 0.75 : augmenter le nombre de passages récupérés (`top_k`) "
            "ou la taille de coalescence parent (`_coalesce_parent_context(max_chars=1550 -> 2000)`)."
        )
    if ragas.get("context_precision") is not None and ragas["context_precision"] < 0.75:
        recs.append(
            "RAGAS `context_precision` < 0.75 : resserrer le filtrage de score (`min_score` dans "
            "`DocumentService.semantic_search()`) ou réduire `chunk_size` pour limiter le bruit."
        )
    if ragas.get("faithfulness") is not None and ragas["faithfulness"] < 0.85:
        recs.append(
            "RAGAS `faithfulness` < 0.85 : baisser `LLM_TEMPERATURE` (ex. 0.3 -> 0.1 dans `backend/.env` / "
            "`app/core/config.py`) pour réduire les extrapolations."
        )
    if unk_refusal_rate is not None and unk_refusal_rate < 1.0:
        recs.append(
            "Taux de refus UNK-* < 100% : renforcer `OFFICIAL_GUARDRAIL_PROMPT` dans "
            "`backend/app/services/llm_service.py` et vérifier qu'aucun document de test polluant n'est publié."
        )
    if not recs:
        recs.append(
            "Scores satisfaisants : conserver les paramètres actuels (`chunk_size=1000`, `overlap=180`, "
            "`top_k` adaptatif 3–5, `LLM_TEMPERATURE=0.3`)."
        )
    return recs


def _mean(values: Sequence[Optional[float]]) -> Optional[float]:
    valid = [float(v) for v in values if v is not None]
    if not valid:
        return None
    return round(sum(valid) / len(valid), 4)


def run_ragas_evaluation(
    rows: List[Dict[str, Any]],
    ollama_url: str,
    judge_model: str,
    embedding_model: str,
    timeout_seconds: float = 240.0,
) -> Dict[str, Optional[float]]:
    """
    Exécute RAGAS (faithfulness, answer_relevancy, context_precision, context_recall)
    séquentiellement via l'API moderne ``ragas.metrics.collections`` sur Ollama OpenAI-compatible.
    """
    in_corpus = [r for r in rows if not r["is_unknown"] and r.get("answer") is not None]
    if not in_corpus:
        return {}

    try:
        from openai import AsyncOpenAI
        from ragas.embeddings import OpenAIEmbeddings
        from ragas.llms import llm_factory
        from ragas.metrics.collections import (
            AnswerRelevancy,
            ContextPrecision,
            ContextRecall,
            Faithfulness,
        )
    except ImportError as exc:
        raise RuntimeError(
            "Dépendances RAGAS manquantes. Installez-les avec : "
            "`pip install -r backend/requirements-eval.txt`"
        ) from exc

    base_v1 = ollama_url.rstrip("/")
    if not base_v1.endswith("/v1"):
        base_v1 = f"{base_v1}/v1"

    async def _score_all() -> Dict[str, Optional[float]]:
        async_client = AsyncOpenAI(
            api_key="ollama",
            base_url=base_v1,
            timeout=timeout_seconds,
        )
        judge_llm = llm_factory(judge_model, provider="openai", client=async_client)
        judge_embeddings = OpenAIEmbeddings(client=async_client, model=embedding_model)

        faithfulness_m = Faithfulness(llm=judge_llm)
        relevancy_m = AnswerRelevancy(llm=judge_llm, embeddings=judge_embeddings)
        precision_m = ContextPrecision(llm=judge_llm)
        recall_m = ContextRecall(llm=judge_llm)

        per_metric_values: Dict[str, List[Optional[float]]] = {
            "faithfulness": [],
            "answer_relevancy": [],
            "context_precision": [],
            "context_recall": [],
        }

        async def _safe_ascore(name: str, qid: str, coro: Any) -> Optional[float]:
            try:
                res = await coro
                val = float(res.value)
                return None if math.isnan(val) else round(val, 4)
            except Exception as exc:
                print(
                    f"[RAGAS] {qid} ({name}) ignoré : {type(exc).__name__}: {exc}",
                    file=sys.stderr,
                )
                return None

        try:
            total = len(in_corpus)
            for idx, r in enumerate(in_corpus, start=1):
                contexts = r["contexts"] or [""]
                f_val = await _safe_ascore(
                    "faithfulness",
                    r["id"],
                    faithfulness_m.ascore(
                        user_input=r["question"],
                        response=r["answer"],
                        retrieved_contexts=contexts,
                    ),
                )
                ar_val = await _safe_ascore(
                    "answer_relevancy",
                    r["id"],
                    relevancy_m.ascore(
                        user_input=r["question"],
                        response=r["answer"],
                    ),
                )
                cp_val = await _safe_ascore(
                    "context_precision",
                    r["id"],
                    precision_m.ascore(
                        user_input=r["question"],
                        reference=r["ground_truth"],
                        retrieved_contexts=contexts,
                    ),
                )
                cr_val = await _safe_ascore(
                    "context_recall",
                    r["id"],
                    recall_m.ascore(
                        user_input=r["question"],
                        retrieved_contexts=contexts,
                        reference=r["ground_truth"],
                    ),
                )

                row_ragas = {
                    "faithfulness": f_val,
                    "answer_relevancy": ar_val,
                    "context_precision": cp_val,
                    "context_recall": cr_val,
                }
                r["ragas"] = row_ragas
                for key, val in row_ragas.items():
                    per_metric_values[key].append(val)

                print(
                    f"[RAGAS {idx}/{total}] {r['id']} -> "
                    f"faithfulness={f_val}, answer_relevancy={ar_val}, "
                    f"context_precision={cp_val}, context_recall={cr_val}",
                    flush=True,
                )
        finally:
            await async_client.close()

        return {col: _mean(vals) for col, vals in per_metric_values.items()}

    return asyncio.run(_score_all())


def evaluate_pipeline(
    questions: List[Dict[str, Any]],
    *,
    api_base: str,
    top_k: int,
    retrieval_only: bool = False,
    timeout_seconds: float = 120.0,
) -> List[Dict[str, Any]]:
    """Interroge `/documents/rag/search` et `/llm/chat` pour chaque question du jeu de test."""
    base = api_base.rstrip("/")
    results: List[Dict[str, Any]] = []

    with httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=10.0)) as client:
        for item in questions:
            q = item["question"]
            etab = item["etablissement"]

            t0 = time.perf_counter()
            search_resp = client.post(
                f"{base}/documents/rag/search",
                json={"query": q, "etablissement": etab, "top_k": top_k},
            )
            search_latency_ms = int((time.perf_counter() - t0) * 1000)
            search_resp.raise_for_status()
            hits = search_resp.json().get("results") or []

            titles = [h.get("title") or "" for h in hits]
            snippets = [h.get("snippet") or "" for h in hits]
            if item["is_unknown"]:
                metrics = {"hit": None, "mrr": None, "precision": None, "recall": None, "ap": None}
            else:
                metrics = compute_retrieval_metrics(titles, item["expected_sources"], snippets)

            answer: Optional[str] = None
            chat_latency_ms: Optional[int] = None
            unk_refused: Optional[bool] = None

            if not retrieval_only:
                t1 = time.perf_counter()
                chat_resp = client.post(
                    f"{base}/llm/chat",
                    json={"message": q},
                )
                chat_latency_ms = int((time.perf_counter() - t1) * 1000)
                chat_resp.raise_for_status()
                answer = chat_resp.json().get("response") or ""
                if item["is_unknown"]:
                    unk_refused = check_unknown_refusal(answer)

            results.append(
                {
                    **item,
                    "retrieved_titles": titles,
                    "contexts": snippets,
                    "search_latency_ms": search_latency_ms,
                    "hit": metrics["hit"],
                    "mrr": metrics["mrr"],
                    "precision": metrics["precision"],
                    "recall": metrics["recall"],
                    "ap": metrics["ap"],
                    "answer": answer,
                    "chat_latency_ms": chat_latency_ms,
                    "unk_refused": unk_refused,
                }
            )

    return results


def summarize_results(
    rows: List[Dict[str, Any]],
    ragas_scores: Dict[str, Optional[float]],
    top_k: int,
) -> Dict[str, Any]:
    in_corpus = [r for r in rows if not r["is_unknown"]]
    unknowns = [r for r in rows if r["is_unknown"]]
    unk_checked = [1.0 if r["unk_refused"] else 0.0 for r in unknowns if r["unk_refused"] is not None]

    summary: Dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_questions": len(rows),
        "in_corpus_questions": len(in_corpus),
        "unknown_questions": len(unknowns),
        "top_k": top_k,
        "hit_rate": _mean([r["hit"] for r in in_corpus]),
        "mrr": _mean([r["mrr"] for r in in_corpus]),
        "precision_at_k": _mean([r.get("precision") for r in in_corpus]),
        "recall_at_k": _mean([r.get("recall") for r in in_corpus]),
        "map_at_k": _mean([r.get("ap") for r in in_corpus]),
        "avg_search_latency_ms": _mean([float(r["search_latency_ms"]) for r in rows]),
        "avg_chat_latency_ms": _mean(
            [float(r["chat_latency_ms"]) for r in rows if r["chat_latency_ms"] is not None]
        ),
        "unk_refusal_rate": _mean(unk_checked),
        "ragas_scores": ragas_scores,
    }
    summary["recommendations"] = build_tuning_recommendations(summary)
    return summary


def format_markdown_report(summary: Dict[str, Any], rows: List[Dict[str, Any]]) -> str:
    ragas = summary.get("ragas_scores") or {}
    lines = [
        "# Rapport d'Évaluation RAG & RAGAS — SmartCampus AI",
        "",
        f"- **Date (UTC)** : {summary['generated_at']}",
        f"- **Questions évaluées** : {summary['total_questions']} "
        f"({summary['in_corpus_questions']} dans le corpus, {summary['unknown_questions']} hors-corpus `UNK-*`)",
        f"- **Paramètre `top_k`** : {summary['top_k']}",
        "",
        "## 1. Métriques Globales",
        "",
        "| Métrique | Score |",
        "| :--- | :---: |",
        f"| **Retrieval Hit@{summary['top_k']}** | {summary['hit_rate']} |",
        f"| **Retrieval MRR@{summary['top_k']}** | {summary['mrr']} |",
        f"| **Retrieval Precision@{summary['top_k']}** | {summary.get('precision_at_k')} |",
        f"| **Retrieval Recall@{summary['top_k']}** | {summary.get('recall_at_k')} |",
        f"| **Retrieval MAP@{summary['top_k']}** | {summary.get('map_at_k')} |",
        f"| **Taux de refus anti-hallucination (`UNK-*`)** | {summary['unk_refusal_rate']} |",
        f"| **Latence moyenne recherche (ms)** | {summary['avg_search_latency_ms']} |",
        f"| **Latence moyenne LLM chat (ms)** | {summary['avg_chat_latency_ms']} |",
        f"| **RAGAS Faithfulness** | {ragas.get('faithfulness')} |",
        f"| **RAGAS Answer Relevancy** | {ragas.get('answer_relevancy')} |",
        f"| **RAGAS Context Precision** | {ragas.get('context_precision')} |",
        f"| **RAGAS Context Recall** | {ragas.get('context_recall')} |",
        "",
        "## 2. Recommandations d'Ajustement",
        "",
    ]
    for rec in summary.get("recommendations") or []:
        lines.append(f"- {rec}")

    lines.extend(
        [
            "",
            "## 3. Détail par Question",
            "",
            "| ID | Cat. | Hit | MRR | Prec | Rec | AP | Refus UNK | Sources retrouvées |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
        ]
    )
    for r in rows:
        sources = ", ".join(r["retrieved_titles"][:3]) or "—"
        lines.append(
            f"| {r['id']} | {r['category']} | {r['hit']} | {r['mrr']} | "
            f"{r.get('precision')} | {r.get('recall')} | {r.get('ap')} | {r['unk_refused']} | {sources} |"
        )
    lines.append("")
    return "\n".join(lines)


def _metric_card_html(label: str, value: Optional[float], subtitle: str = "", is_ms: bool = False) -> str:
    if value is None:
        display = "N/A"
        pct = 0
        tone = "muted"
    elif is_ms:
        display = f"{round(value, 1)} ms"
        pct = min(100, max(10, int(100 - min(value, 2000) / 20)))
        tone = "info"
    else:
        display = f"{value * 100:.1f}%"
        pct = max(0, min(100, int(round(value * 100))))
        tone = "good" if value >= 0.75 else ("warn" if value >= 0.5 else "bad")
    sub_html = f'<div class="kpi-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    return (
        f'<div class="kpi-card {tone}">'
        f'<div class="kpi-label">{html.escape(label)}</div>'
        f'<div class="kpi-value">{html.escape(display)}</div>'
        f'<div class="kpi-bar"><span style="width:{pct}%"></span></div>'
        f"{sub_html}</div>"
    )


def format_html_report(summary: Dict[str, Any], rows: List[Dict[str, Any]]) -> str:
    """Génère un tableau de bord HTML autonome (sans CDN) pour présenter les métriques RAG & RAGAS."""
    ragas = summary.get("ragas_scores") or {}
    k = summary["top_k"]

    ir_cards = "".join(
        [
            _metric_card_html(f"Hit@{k}", summary.get("hit_rate"), "Au moins 1 bon doc"),
            _metric_card_html(f"MRR@{k}", summary.get("mrr"), "Rang du 1er doc pertinent"),
            _metric_card_html(f"Precision@{k}", summary.get("precision_at_k"), "Passages pertinents / K"),
            _metric_card_html(f"Recall@{k}", summary.get("recall_at_k"), "Sources attendues couvertes"),
            _metric_card_html(f"MAP@{k}", summary.get("map_at_k"), "Précision moyenne classée"),
            _metric_card_html("Latence recherche", summary.get("avg_search_latency_ms"), "Temps pgvector moyen", is_ms=True),
        ]
    )
    ragas_cards = "".join(
        [
            _metric_card_html("Faithfulness", ragas.get("faithfulness"), "Fidélité aux sources"),
            _metric_card_html("Answer Relevancy", ragas.get("answer_relevancy"), "Pertinence réponse"),
            _metric_card_html("Context Precision", ragas.get("context_precision"), "Classement sémantique"),
            _metric_card_html("Context Recall", ragas.get("context_recall"), "Couverture des faits"),
            _metric_card_html("Refus UNK-*", summary.get("unk_refusal_rate"), "Anti-hallucination"),
        ]
    )

    recs_html = "".join(
        f"<li>{html.escape(rec)}</li>" for rec in (summary.get("recommendations") or [])
    )

    def _fmt_num(val: Optional[float]) -> str:
        return "—" if val is None else f"{val:.4f}".rstrip("0").rstrip(".")

    rows_html_parts: List[str] = []
    for r in rows:
        sources = html.escape(", ".join(r.get("retrieved_titles") or []) or "—")
        q_text = html.escape(r.get("question") or "")
        unk_val = r.get("unk_refused")
        unk_badge = "—" if unk_val is None else ("Oui" if unk_val else "Non")
        hit_cls = "badge-na" if r.get("hit") is None else ("badge-ok" if r["hit"] >= 1.0 else "badge-ko")
        rows_html_parts.append(
            f'<tr data-cat="{html.escape(r["category"])}">'
            f'<td><strong>{html.escape(r["id"])}</strong></td>'
            f'<td><span class="cat-pill">{html.escape(r["category"])}</span></td>'
            f'<td class="q-cell" title="{q_text}">{q_text}</td>'
            f'<td><span class="badge {hit_cls}">{_fmt_num(r.get("hit"))}</span></td>'
            f'<td>{_fmt_num(r.get("mrr"))}</td>'
            f'<td>{_fmt_num(r.get("precision"))}</td>'
            f'<td>{_fmt_num(r.get("recall"))}</td>'
            f'<td>{_fmt_num(r.get("ap"))}</td>'
            f'<td>{unk_badge}</td>'
            f'<td class="src-cell">{sources}</td>'
            "</tr>"
        )
    rows_html = "\n".join(rows_html_parts)

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>SmartCampus AI — Rapport d'Évaluation RAG &amp; RAGAS</title>
  <style>
    :root {{
      --bg: #f4f7fb; --card: #ffffff; --ink: #0f172a; --muted: #64748b;
      --border: #e2e8f0; --primary: #1d4b99; --good: #16a34a; --warn: #d97706; --bad: #dc2626;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: "Segoe UI", Inter, system-ui, sans-serif; background: var(--bg); color: var(--ink); }}
    .wrap {{ max-width: 1220px; margin: 0 auto; padding: 28px 20px 56px; }}
    header {{ background: linear-gradient(135deg, #0f2d66, #1d4b99); color: #fff; padding: 24px 28px; border-radius: 16px; margin-bottom: 24px; }}
    header h1 {{ margin: 0 0 6px; font-size: 24px; }}
    header p {{ margin: 0; opacity: .9; font-size: 14px; }}
    h2 {{ font-size: 17px; margin: 26px 0 12px; color: #1e293b; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 14px; }}
    .kpi-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; box-shadow: 0 2px 6px rgba(15,23,42,.04); }}
    .kpi-label {{ font-size: 12px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: .04em; }}
    .kpi-value {{ font-size: 26px; font-weight: 700; margin: 6px 0 8px; }}
    .kpi-bar {{ height: 6px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }}
    .kpi-bar span {{ display: block; height: 100%; background: var(--primary); }}
    .kpi-card.good .kpi-value {{ color: var(--good); }} .kpi-card.good .kpi-bar span {{ background: var(--good); }}
    .kpi-card.warn .kpi-value {{ color: var(--warn); }} .kpi-card.warn .kpi-bar span {{ background: var(--warn); }}
    .kpi-card.bad .kpi-value {{ color: var(--bad); }} .kpi-card.bad .kpi-bar span {{ background: var(--bad); }}
    .kpi-card.muted .kpi-value {{ color: var(--muted); }}
    .kpi-sub {{ margin-top: 6px; font-size: 12px; color: var(--muted); }}
    .panel {{ background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 18px 20px; }}
    .recs {{ margin: 0; padding-left: 18px; line-height: 1.6; font-size: 14px; }}
    .controls {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; margin-bottom: 12px; }}
    .filters {{ display: flex; flex-wrap: wrap; gap: 6px; }}
    .btn {{ border: 1px solid var(--border); background: #fff; padding: 6px 12px; border-radius: 999px; font-size: 13px; cursor: pointer; font-weight: 600; color: #334155; }}
    .btn.active {{ background: var(--primary); color: #fff; border-color: var(--primary); }}
    input[type="search"] {{ padding: 7px 12px; border: 1px solid var(--border); border-radius: 8px; min-width: 240px; font-size: 13px; }}
    .table-wrap {{ overflow-x: auto; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
    th, td {{ padding: 10px 8px; border-bottom: 1px solid var(--border); text-align: left; vertical-align: top; }}
    th {{ background: #f8fafc; font-weight: 600; color: #475569; position: sticky; top: 0; }}
    .q-cell {{ max-width: 300px; }}
    .src-cell {{ max-width: 320px; color: #475569; font-size: 12px; }}
    .cat-pill {{ background: #e0e7ff; color: #1e40af; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .badge {{ padding: 2px 8px; border-radius: 999px; font-weight: 600; font-size: 12px; }}
    .badge-ok {{ background: #dcfce7; color: #166534; }}
    .badge-ko {{ background: #fee2e2; color: #991b1b; }}
    .badge-na {{ background: #f1f5f9; color: #64748b; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>SmartCampus AI — Rapport d'Évaluation RAG &amp; RAGAS</h1>
      <p>Généré le {html.escape(summary["generated_at"])} · {summary["total_questions"]} questions ({summary["in_corpus_questions"]} corpus, {summary["unknown_questions"]} hors-corpus UNK) · top_k = {k}</p>
    </header>

    <h2>1. Métriques Retrieval IR (pgvector + embeddings)</h2>
    <div class="grid">{ir_cards}</div>

    <h2>2. Métriques Qualité LLM (RAGAS &amp; Anti-Hallucination)</h2>
    <div class="grid">{ragas_cards}</div>

    <h2>3. Recommandations d'Ajustement</h2>
    <div class="panel"><ul class="recs">{recs_html}</ul></div>

    <h2>4. Détail par Question</h2>
    <div class="panel">
      <div class="controls">
        <div class="filters" id="catFilters">
          <button class="btn active" data-cat="ALL">Toutes</button>
          <button class="btn" data-cat="FORM">FORM</button>
          <button class="btn" data-cat="PRER">PRER</button>
          <button class="btn" data-cat="ADM">ADM</button>
          <button class="btn" data-cat="TAR">TAR</button>
          <button class="btn" data-cat="UNK">UNK</button>
        </div>
        <input id="searchBox" type="search" placeholder="Filtrer par question ou source..." />
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>ID</th><th>Cat.</th><th>Question</th><th>Hit</th><th>MRR</th><th>Prec</th><th>Rec</th><th>AP</th><th>UNK</th><th>Sources retrouvées</th></tr>
          </thead>
          <tbody id="evalRows">{rows_html}</tbody>
        </table>
      </div>
    </div>
  </div>
  <script>
    (function() {{
      let activeCat = "ALL";
      const rows = Array.from(document.querySelectorAll("#evalRows tr"));
      const searchBox = document.getElementById("searchBox");
      function applyFilters() {{
        const q = (searchBox.value || "").toLowerCase().trim();
        rows.forEach(tr => {{
          const catOk = activeCat === "ALL" || tr.dataset.cat === activeCat;
          const textOk = !q || tr.textContent.toLowerCase().includes(q);
          tr.style.display = (catOk && textOk) ? "" : "none";
        }});
      }}
      document.querySelectorAll("#catFilters .btn").forEach(btn => {{
        btn.addEventListener("click", () => {{
          document.querySelectorAll("#catFilters .btn").forEach(b => b.classList.remove("active"));
          btn.classList.add("active");
          activeCat = btn.dataset.cat;
          applyFilters();
        }});
      }});
      searchBox.addEventListener("input", applyFilters);
    }})();
  </script>
</body>
</html>
"""


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Évalue le pipeline RAG + LLM de SmartCampus AI avec RAGAS et métriques de retrieval."
    )
    parser.add_argument("--questions-file", type=Path, default=DEFAULT_QUESTIONS_FILE)
    parser.add_argument("--api-base", default="http://localhost:8000/api/v1")
    parser.add_argument("--ollama-url", default="http://localhost:11434")
    parser.add_argument("--judge-model", default="qwen2.5:7b")
    parser.add_argument("--embed-model", default="nomic-embed-text")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--categories", nargs="*", help="Filtrer par catégories (ex: FORM PRER ADM TAR UNK)")
    parser.add_argument("--ids", nargs="*", help="Filtrer par IDs (ex: FORM-01 TAR-02)")
    parser.add_argument("--limit", type=int, default=0, help="Limiter le nombre de questions (0 = toutes)")
    parser.add_argument("--retrieval-only", action="store_true", help="Teste uniquement /documents/rag/search")
    parser.add_argument("--skip-ragas", action="store_true", help="Ignore le calcul RAGAS (métriques déterministes seules)")
    parser.add_argument("--output-json", type=Path, default=DEFAULT_OUTPUT_JSON)
    parser.add_argument("--output-md", type=Path, default=DEFAULT_OUTPUT_MD)
    parser.add_argument("--output-html", type=Path, default=DEFAULT_OUTPUT_HTML)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    questions = parse_rag_test_questions(args.questions_file)

    if args.categories:
        allowed_cats = {c.upper() for c in args.categories}
        questions = [q for q in questions if q["category"] in allowed_cats]
    if args.ids:
        allowed_ids = {i.upper() for i in args.ids}
        questions = [q for q in questions if q["id"] in allowed_ids]
    if args.limit and args.limit > 0:
        questions = questions[: args.limit]

    if not questions:
        print("Aucune question sélectionnée.", file=sys.stderr)
        return 1

    rows = evaluate_pipeline(
        questions,
        api_base=args.api_base,
        top_k=args.top_k,
        retrieval_only=args.retrieval_only,
    )

    ragas_scores: Dict[str, Optional[float]] = {}
    if not args.retrieval_only and not args.skip_ragas:
        ragas_scores = run_ragas_evaluation(
            rows,
            ollama_url=args.ollama_url,
            judge_model=args.judge_model,
            embedding_model=args.embed_model,
        )

    summary = summarize_results(rows, ragas_scores, top_k=args.top_k)

    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(
        json.dumps({"summary": summary, "results": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.write_text(format_markdown_report(summary, rows), encoding="utf-8")
    args.output_html.parent.mkdir(parents=True, exist_ok=True)
    args.output_html.write_text(format_html_report(summary, rows), encoding="utf-8")

    print("=== Résumé Évaluation RAG SmartCampus ===")
    print(
        f"Questions : {summary['total_questions']} | Hit@{args.top_k} : {summary['hit_rate']} | "
        f"MRR@{args.top_k} : {summary['mrr']} | P@{args.top_k} : {summary['precision_at_k']} | "
        f"R@{args.top_k} : {summary['recall_at_k']} | MAP@{args.top_k} : {summary['map_at_k']}"
    )
    print(f"Refus UNK : {summary['unk_refusal_rate']} | RAGAS : {summary['ragas_scores']}")
    print(f"Rapports écrits : {args.output_json}, {args.output_md} et {args.output_html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
