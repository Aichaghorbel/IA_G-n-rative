"""Module de découpage hiérarchique (Parent-Enfant) + sémantique et déduplication multi-niveaux."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from app.config import settings

HEADING_REGEX = re.compile(
    r"^(?:"
    r"(?:article|chapitre|titre|section|annexe|partie|semestre|module)\s+[\divx]+|"
    r"(?:préambule|objectifs?|débouchés|admission|inscription|programme|frais|contact|calendar)|"
    r"(?:1ère|2ème|3ème|\d+(?:er|ème|e))\s+année|"
    r"(?:\d+(?:\.\d+)*[.)]\s+\S+)"
    r")",
    re.IGNORECASE,
)

SIMILARITY_PERCENTILE = 25
MIN_BREAK_THRESHOLD = 0.72
MAX_BREAK_THRESHOLD = 0.86
JACCARD_DUP_THRESHOLD = 0.88


def normalize_for_hashing(text: str) -> str:
    """Normalise le texte pour la détection de doublons stricts et quasi-doublons."""
    t = text.lower()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"[^\w\s]", "", t)
    return t.strip()


def compute_content_hash(text: str) -> str:
    return hashlib.sha256(normalize_for_hashing(text).encode("utf-8")).hexdigest()


def get_words_set(text: str) -> Set[str]:
    return set(normalize_for_hashing(text).split())


def jaccard_similarity(set_a: Set[str], set_b: Set[str]) -> float:
    if not set_a or not set_b:
        return 0.0
    union = len(set_a.union(set_b))
    return len(set_a.intersection(set_b)) / union if union > 0 else 0.0


def is_heading_line(line: str) -> bool:
    """Détecte les titres structurels (articles, semestres, titres courts)."""
    stripped = line.strip()
    if not stripped or len(stripped) > 90:
        return False
    if HEADING_REGEX.match(stripped):
        return True
    if len(stripped) <= 65 and not stripped.endswith((".", ",", ";", ":")):
        words = stripped.split()
        if 1 <= len(words) <= 9 and stripped[0].isupper():
            return True
    return False


def split_into_sentences(text: str) -> List[str]:
    """Découpe en phrases/lignes cohérentes sans couper les mots ni les nombres décimaux."""
    units: List[str] = []
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-ÖØ-Ý0-9«\"(\[])", line)
        for p in parts:
            p = p.strip()
            if p:
                units.append(p)
    return units


def split_long_unit_on_words(text: str, max_chars: int) -> List[str]:
    """Découpe aux frontières de mots si un bloc OCR dépasse max_chars sans ponctuation."""
    if len(text) <= max_chars:
        return [text.strip()] if text.strip() else []

    words = text.split()
    pieces: List[str] = []
    current: List[str] = []
    current_len = 0

    for word in words:
        added = len(word) + (1 if current else 0)
        if current and current_len + added > max_chars:
            pieces.append(" ".join(current))
            current = [word]
            current_len = len(word)
        else:
            current.append(word)
            current_len += added

    if current:
        pieces.append(" ".join(current))
    return pieces


class SemanticChunker:
    """Découpe hiérarchiquement (Parents -> Enfants sémantiques) et déduplique les passages."""

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        parent_min_chars: Optional[int] = None,
        parent_max_chars: Optional[int] = None,
        child_min_chars: Optional[int] = None,
        child_max_chars: Optional[int] = None,
        min_chunk_chars: Optional[int] = None,
        model: Any = None,
    ):
        self.data_dir = Path(data_dir or settings.DATA_DIR)
        self.parent_min_chars = parent_min_chars or settings.PARENT_MIN_CHARS
        self.parent_max_chars = parent_max_chars or settings.PARENT_MAX_CHARS
        self.child_min_chars = child_min_chars or settings.CHILD_MIN_CHARS
        self.child_max_chars = child_max_chars or settings.CHILD_MAX_CHARS
        self.min_chunk_chars = min_chunk_chars if min_chunk_chars is not None else settings.MIN_CHUNK_CHARS
        self._model = model

    def _get_model(self):
        if self._model is None:
            from app.pipeline.embedder import embedder

            self._model = embedder.get_model()
        return self._model

    def _compute_sentence_similarities(self, units: List[str]) -> np.ndarray:
        if len(units) < 2:
            return np.array([])
        model = self._get_model()
        vecs = model.encode(
            [f"passage: {u}" for u in units],
            batch_size=64,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        return np.sum(vecs[:-1] * vecs[1:], axis=1)

    def _semantic_group_units(
        self,
        units: List[str],
        *,
        min_chars: int,
        max_chars: int,
    ) -> List[str]:
        normalized_units: List[str] = []
        for u in units:
            if len(u) > max_chars:
                normalized_units.extend(split_long_unit_on_words(u, max_chars))
            else:
                normalized_units.append(u)

        if not normalized_units:
            return []
        if len(normalized_units) == 1:
            return normalized_units

        total_len = sum(len(u) for u in normalized_units) + len(normalized_units)
        if total_len <= max_chars:
            return [" ".join(normalized_units).strip()]

        sims = self._compute_sentence_similarities(normalized_units)
        if len(sims) > 0:
            dyn_thresh = float(np.percentile(sims, SIMILARITY_PERCENTILE))
            threshold = max(MIN_BREAK_THRESHOLD, min(MAX_BREAK_THRESHOLD, dyn_thresh))
        else:
            threshold = MIN_BREAK_THRESHOLD

        chunks: List[str] = []
        current_parts: List[str] = [normalized_units[0]]
        current_len = len(normalized_units[0])

        for idx in range(1, len(normalized_units)):
            unit = normalized_units[idx]
            sim_to_prev = float(sims[idx - 1]) if idx - 1 < len(sims) else 1.0
            projected_len = current_len + 1 + len(unit)

            semantic_drop = sim_to_prev < threshold and current_len >= min_chars
            exceeds_max = projected_len > max_chars

            if semantic_drop or exceeds_max:
                chunks.append(" ".join(current_parts).strip())
                current_parts = [unit]
                current_len = len(unit)
            else:
                current_parts.append(unit)
                current_len = projected_len

        if current_parts:
            last_chunk = " ".join(current_parts).strip()
            if chunks and len(last_chunk) < min_chars and (len(chunks[-1]) + 1 + len(last_chunk)) <= max_chars + 120:
                chunks[-1] = f"{chunks[-1]} {last_chunk}".strip()
            else:
                chunks.append(last_chunk)

        return [c for c in chunks if c]

    def _build_parent_sections(self, content: str, doc_title: str) -> List[Tuple[str, str]]:
        sections: List[Tuple[str, List[str]]] = []
        current_title = doc_title
        current_lines: List[str] = []

        for raw_line in content.split("\n"):
            line = raw_line.strip()
            if not line:
                continue
            if is_heading_line(line) and current_lines:
                sections.append((current_title, current_lines))
                current_title = line[:100]
                current_lines = [line]
            else:
                if not current_lines and is_heading_line(line):
                    current_title = line[:100]
                current_lines.append(line)

        if current_lines:
            sections.append((current_title, current_lines))

        merged_sections: List[Tuple[str, str]] = []
        buf_title = ""
        buf_text = ""

        for sec_title, lines in sections:
            sec_text = "\n".join(lines).strip()
            if not sec_text:
                continue
            if not buf_text:
                buf_title, buf_text = sec_title, sec_text
            elif len(buf_text) < self.parent_min_chars and (len(buf_text) + 2 + len(sec_text)) <= self.parent_max_chars:
                buf_text = f"{buf_text}\n\n{sec_text}"
            else:
                merged_sections.append((buf_title, buf_text))
                buf_title, buf_text = sec_title, sec_text

        if buf_text:
            merged_sections.append((buf_title, buf_text))

        final_parents: List[Tuple[str, str]] = []
        for sec_title, sec_text in merged_sections:
            if len(sec_text) <= self.parent_max_chars:
                final_parents.append((sec_title, sec_text))
            else:
                units = split_into_sentences(sec_text)
                parent_blocks = self._semantic_group_units(
                    units,
                    min_chars=self.parent_min_chars,
                    max_chars=self.parent_max_chars,
                )
                for block in parent_blocks:
                    final_parents.append((sec_title, block))

        return final_parents

    def chunk_document(
        self,
        *,
        document_id: str,
        content: str,
        institution: str = "IIT",
        document_type: str = "Autre / Général",
        document_title: str = "",
        language: str = "fr",
        source_url: str = "",
    ) -> List[Dict[str, Any]]:
        """Découpe un document unique en Parents + Enfants sémantiques dédupliqués."""
        cleaned = (content or "").strip()
        if not cleaned:
            return []

        title = document_title or document_id
        # Cas document très court : 1 seul parent = 1 seul enfant (sans perte dans les tests/uploads)
        if len(cleaned) <= self.child_max_chars and len(cleaned) >= 15:
            parent_id = f"{document_id}_p001"
            c_hash = compute_content_hash(cleaned)
            return [
                {
                    "chunk_id": f"{document_id}_c001",
                    "chunk_index": 1,
                    "parent_id": parent_id,
                    "document_id": document_id,
                    "institution": institution,
                    "document_type": document_type,
                    "document_title": title,
                    "section_title": title,
                    "language": language,
                    "source_url": source_url,
                    "chunk_hash": c_hash,
                    "char_count": len(cleaned),
                    "word_count": len(cleaned.split()),
                    "text": cleaned,
                    "parent_text": cleaned,
                    "parent_char_count": len(cleaned),
                    "parent_word_count": len(cleaned.split()),
                }
            ]

        parent_sections = self._build_parent_sections(cleaned, title)
        if not parent_sections:
            return []

        seen_hashes: Set[str] = set()
        seen_word_sets: List[Set[str]] = []
        results: List[Dict[str, Any]] = []

        parent_idx = 0
        child_idx = 0

        for section_title, parent_text in parent_sections:
            if len(parent_text) < 15:
                continue

            parent_idx += 1
            parent_id = f"{document_id}_p{parent_idx:03d}"
            units = split_into_sentences(parent_text)
            raw_children = self._semantic_group_units(
                units,
                min_chars=self.child_min_chars,
                max_chars=self.child_max_chars,
            )

            effective_min = 15 if len(parent_sections) == 1 and len(raw_children) == 1 and len(parent_text) >= 15 else self.min_chunk_chars

            for child_text in raw_children:
                if len(child_text) < effective_min:
                    continue
                c_hash = compute_content_hash(child_text)
                if c_hash in seen_hashes:
                    continue
                words_set = get_words_set(child_text)
                if any(jaccard_similarity(words_set, prev) >= JACCARD_DUP_THRESHOLD for prev in seen_word_sets):
                    continue

                seen_hashes.add(c_hash)
                seen_word_sets.append(words_set)
                child_idx += 1
                results.append(
                    {
                        "chunk_id": f"{document_id}_c{child_idx:03d}",
                        "chunk_index": child_idx,
                        "parent_id": parent_id,
                        "document_id": document_id,
                        "institution": institution,
                        "document_type": document_type,
                        "document_title": title,
                        "section_title": section_title,
                        "language": language,
                        "source_url": source_url,
                        "chunk_hash": c_hash,
                        "char_count": len(child_text),
                        "word_count": len(child_text.split()),
                        "text": child_text,
                        "parent_text": parent_text,
                        "parent_char_count": len(parent_text),
                        "parent_word_count": len(parent_text.split()),
                    }
                )

        return results

    def run_corpus_chunking(self) -> Dict[str, Any]:
        corpus_file = self.data_dir / "normalized" / "smartcampus_corpus.json"
        if not corpus_file.exists():
            raise FileNotFoundError(f"Fichier introuvable : {corpus_file}")

        chunks_dir = self.data_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        out_parents_file = chunks_dir / "smartcampus_parents.json"
        out_chunks_file = chunks_dir / "smartcampus_chunks.json"

        corpus = json.loads(corpus_file.read_text(encoding="utf-8"))
        official_docs = [d for d in corpus if d.get("category") == "documents"]
        web_pages = [d for d in corpus if d.get("category") == "pages"]

        unique_docs: List[Dict[str, Any]] = []
        seen_doc_hashes: Set[str] = set()
        for d in official_docs + web_pages:
            c = d.get("content", "").strip()
            if not c or len(c) < 70:
                continue
            h = compute_content_hash(c)
            if h not in seen_doc_hashes:
                seen_doc_hashes.add(h)
                unique_docs.append(d)

        all_parents: List[Dict[str, Any]] = []
        all_children: List[Dict[str, Any]] = []
        seen_chunk_hashes: Set[str] = set()
        seen_chunk_word_sets: List[Set[str]] = []
        exact_skipped = 0
        near_skipped = 0
        short_skipped = 0

        for doc in unique_docs:
            doc_id = doc["id"]
            title = doc["title"]
            parent_sections = self._build_parent_sections(doc.get("content", ""), title)

            p_local_idx = 0
            c_local_idx = 0
            for section_title, parent_text in parent_sections:
                if len(parent_text) < self.min_chunk_chars:
                    continue
                p_local_idx += 1
                parent_id = f"{doc_id}_p{p_local_idx:03d}"

                units = split_into_sentences(parent_text)
                raw_children = self._semantic_group_units(
                    units,
                    min_chars=self.child_min_chars,
                    max_chars=self.child_max_chars,
                )
                surviving_children: List[Dict[str, Any]] = []

                for child_text in raw_children:
                    if len(child_text) < self.min_chunk_chars:
                        short_skipped += 1
                        continue
                    c_hash = compute_content_hash(child_text)
                    if c_hash in seen_chunk_hashes:
                        exact_skipped += 1
                        continue
                    words_set = get_words_set(child_text)
                    if any(jaccard_similarity(words_set, prev) >= JACCARD_DUP_THRESHOLD for prev in seen_chunk_word_sets[-150:]):
                        near_skipped += 1
                        continue

                    seen_chunk_hashes.add(c_hash)
                    seen_chunk_word_sets.append(words_set)
                    c_local_idx += 1
                    surviving_children.append(
                        {
                            "chunk_id": f"{doc_id}_c{c_local_idx:03d}",
                            "chunk_index": c_local_idx,
                            "parent_id": parent_id,
                            "document_id": doc_id,
                            "institution": doc["institution"],
                            "document_type": doc["document_type"],
                            "document_title": title,
                            "section_title": section_title,
                            "language": doc.get("language", "fr"),
                            "source_url": doc.get("source_url", ""),
                            "chunk_hash": c_hash,
                            "char_count": len(child_text),
                            "word_count": len(child_text.split()),
                            "text": child_text,
                        }
                    )

                if surviving_children:
                    all_parents.append(
                        {
                            "parent_id": parent_id,
                            "document_id": doc_id,
                            "institution": doc["institution"],
                            "document_type": doc["document_type"],
                            "document_title": title,
                            "section_title": section_title,
                            "language": doc.get("language", "fr"),
                            "source_url": doc.get("source_url", ""),
                            "char_count": len(parent_text),
                            "word_count": len(parent_text.split()),
                            "text": parent_text,
                        }
                    )
                    all_children.extend(surviving_children)

        out_parents_file.write_text(json.dumps(all_parents, ensure_ascii=False, indent=2), encoding="utf-8")
        out_chunks_file.write_text(json.dumps(all_children, ensure_ascii=False, indent=2), encoding="utf-8")

        return {
            "initial_documents": len(corpus),
            "unique_documents": len(unique_docs),
            "parents_generated": len(all_parents),
            "chunks_generated": len(all_children),
            "exact_duplicates_skipped": exact_skipped,
            "near_duplicates_skipped": near_skipped,
            "short_chunks_skipped": short_skipped,
            "parents_file": str(out_parents_file),
            "chunks_file": str(out_chunks_file),
        }
