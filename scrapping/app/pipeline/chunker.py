"""Module de découpage sémantique récursif et déduplication multi-niveaux."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from app.config import settings

SEPARATORS = ["\n\n", "\n", ". ", "! ", "? ", "; ", " "]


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


def recursive_split_text(text: str, max_size: int = 800, overlap: int = 120) -> List[str]:
    """Découpe récursivement le texte sans couper un mot au milieu."""

    def _split(sub_text: str, separator_idx: int) -> List[str]:
        if len(sub_text) <= max_size:
            return [sub_text.strip()] if sub_text.strip() else []

        if separator_idx >= len(SEPARATORS):
            last_space = sub_text[:max_size].rfind(" ")
            if last_space > 0:
                first_part = sub_text[:last_space].strip()
                remainder = sub_text[last_space:].strip()
                return [first_part] + _split(remainder, separator_idx)
            return [sub_text[:max_size].strip()]

        sep = SEPARATORS[separator_idx]
        splits = sub_text.split(sep)
        merged_chunks: List[str] = []
        current_chunk = ""

        for part in splits:
            part = part.strip()
            if not part:
                continue
            candidate = f"{current_chunk}{sep}{part}" if current_chunk else part
            if len(candidate) <= max_size:
                current_chunk = candidate
            else:
                if current_chunk:
                    merged_chunks.append(current_chunk.strip())
                if len(part) > max_size:
                    merged_chunks.extend(_split(part, separator_idx + 1))
                    current_chunk = ""
                else:
                    current_chunk = part

        if current_chunk:
            merged_chunks.append(current_chunk.strip())
        return merged_chunks

    initial_splits = _split(text, 0)
    if not initial_splits:
        return []

    final_chunks: List[str] = []
    prev_chunk = ""
    for chunk in initial_splits:
        if not chunk:
            continue
        if prev_chunk and overlap > 0:
            overlap_text = prev_chunk[-overlap:]
            first_space = overlap_text.find(" ")
            if first_space != -1 and first_space < len(overlap_text) - 1:
                prefix = overlap_text[first_space + 1 :].strip()
                if prefix and not chunk.startswith(prefix):
                    chunk = f"{prefix} {chunk}"
        final_chunks.append(chunk.strip())
        prev_chunk = chunk
    return final_chunks


class SemanticChunker:
    """Découpe et déduplique les passages d'un document unique ou du corpus complet."""

    def __init__(
        self,
        data_dir: Optional[Path] = None,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
        min_chunk_chars: Optional[int] = None,
    ):
        self.data_dir = Path(data_dir or settings.DATA_DIR)
        self.chunk_size = chunk_size or settings.CHUNK_SIZE
        self.chunk_overlap = chunk_overlap if chunk_overlap is not None else settings.CHUNK_OVERLAP
        self.min_chunk_chars = min_chunk_chars if min_chunk_chars is not None else settings.MIN_CHUNK_CHARS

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
        """Découpe un document unique en passages dédupliqués."""
        cleaned = (content or "").strip()
        if not cleaned:
            return []

        raw_chunks = recursive_split_text(
            cleaned, max_size=self.chunk_size, overlap=self.chunk_overlap
        )
        if not raw_chunks:
            return []

        seen_hashes: Set[str] = set()
        seen_word_sets: List[Set[str]] = []
        results: List[Dict[str, Any]] = []

        # Conserver au moins 1 passage si le document court contient du texte significatif (>= 15 car)
        effective_min = 15 if len(raw_chunks) == 1 and len(cleaned) >= 15 else self.min_chunk_chars

        idx = 0
        for chunk_text in raw_chunks:
            if len(chunk_text) < effective_min:
                continue
            c_hash = compute_content_hash(chunk_text)
            if c_hash in seen_hashes:
                continue
            words_set = get_words_set(chunk_text)
            if any(jaccard_similarity(words_set, prev) >= 0.88 for prev in seen_word_sets):
                continue

            seen_hashes.add(c_hash)
            seen_word_sets.append(words_set)
            idx += 1
            results.append(
                {
                    "chunk_id": f"{document_id}_c{idx:03d}",
                    "chunk_index": idx,
                    "document_id": document_id,
                    "institution": institution,
                    "document_type": document_type,
                    "document_title": document_title,
                    "language": language,
                    "source_url": source_url,
                    "chunk_hash": c_hash,
                    "char_count": len(chunk_text),
                    "word_count": len(chunk_text.split()),
                    "text": chunk_text,
                }
            )
        return results

    def run_corpus_chunking(self) -> Dict[str, Any]:
        corpus_file = self.data_dir / "normalized" / "smartcampus_corpus.json"
        if not corpus_file.exists():
            raise FileNotFoundError(f"Fichier introuvable : {corpus_file}")

        chunks_dir = self.data_dir / "chunks"
        chunks_dir.mkdir(parents=True, exist_ok=True)
        out_file = chunks_dir / "smartcampus_chunks.json"

        corpus = json.loads(corpus_file.read_text(encoding="utf-8"))
        official_docs = [d for d in corpus if d.get("category") == "documents"]
        web_pages = [d for d in corpus if d.get("category") == "pages"]

        unique_docs: List[Dict[str, Any]] = []
        seen_doc_hashes: Set[str] = set()
        for d in official_docs + web_pages:
            c = d.get("content", "").strip()
            if not c or len(c) < self.min_chunk_chars:
                continue
            h = compute_content_hash(c)
            if h not in seen_doc_hashes:
                seen_doc_hashes.add(h)
                unique_docs.append(d)

        all_chunks: List[Dict[str, Any]] = []
        seen_chunk_hashes: Set[str] = set()
        seen_chunk_word_sets: List[Set[str]] = []
        exact_skipped = 0
        near_skipped = 0
        short_skipped = 0

        for doc in unique_docs:
            raw_chunks = recursive_split_text(
                doc.get("content", ""), max_size=self.chunk_size, overlap=self.chunk_overlap
            )
            local_idx = 0
            for chunk_text in raw_chunks:
                if len(chunk_text) < self.min_chunk_chars:
                    short_skipped += 1
                    continue
                c_hash = compute_content_hash(chunk_text)
                if c_hash in seen_chunk_hashes:
                    exact_skipped += 1
                    continue
                words_set = get_words_set(chunk_text)
                if any(jaccard_similarity(words_set, prev) >= 0.88 for prev in seen_chunk_word_sets[-150:]):
                    near_skipped += 1
                    continue

                seen_chunk_hashes.add(c_hash)
                seen_chunk_word_sets.append(words_set)
                local_idx += 1
                all_chunks.append(
                    {
                        "chunk_id": f"{doc['id']}_c{local_idx:03d}",
                        "chunk_index": local_idx,
                        "document_id": doc["id"],
                        "institution": doc["institution"],
                        "document_type": doc["document_type"],
                        "document_title": doc["title"],
                        "language": doc.get("language", "fr"),
                        "source_url": doc.get("source_url", ""),
                        "chunk_hash": c_hash,
                        "char_count": len(chunk_text),
                        "word_count": len(chunk_text.split()),
                        "text": chunk_text,
                    }
                )

        out_file.write_text(json.dumps(all_chunks, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "initial_documents": len(corpus),
            "unique_documents": len(unique_docs),
            "chunks_generated": len(all_chunks),
            "exact_duplicates_skipped": exact_skipped,
            "near_duplicates_skipped": near_skipped,
            "short_chunks_skipped": short_skipped,
            "chunks_file": str(out_file),
        }
