"""Module de génération d'embeddings E5 multilingues (singleton thread-safe)."""

import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from sentence_transformers import SentenceTransformer

from app.config import settings


def format_passage_text(text: str, section_title: Optional[str] = None) -> str:
    """Enrichit le passage enfant avec son titre de section si utile pour l'encodage E5."""
    section = (section_title or "").strip()
    if section and not text.lower().startswith(section.lower()):
        return f"passage: {section} — {text}"
    return f"passage: {text}"


class EmbeddingGenerator:
    """Charge paresseusement le modèle SentenceTransformer et encode requêtes / passages."""

    def __init__(self, model_name: Optional[str] = None, data_dir: Optional[Path] = None):
        self.model_name = model_name or settings.EMBEDDING_MODEL
        self.data_dir = Path(data_dir or settings.DATA_DIR)
        self._model: Optional[SentenceTransformer] = None
        self._lock = threading.Lock()

    def get_model(self) -> SentenceTransformer:
        if self._model is None:
            with self._lock:
                if self._model is None:
                    self._model = SentenceTransformer(self.model_name)
        return self._model

    def is_loaded(self) -> bool:
        return self._model is not None

    def encode_query(self, query_text: str) -> List[float]:
        model = self.get_model()
        vec = model.encode(f"query: {query_text}", normalize_embeddings=True)
        return vec.tolist()

    def encode_passages(
        self,
        texts: List[str],
        *,
        section_titles: Optional[List[Optional[str]]] = None,
        batch_size: Optional[int] = None,
    ) -> List[List[float]]:
        if not texts:
            return []
        model = self.get_model()
        if section_titles and len(section_titles) == len(texts):
            prefixed = [format_passage_text(t, s) for t, s in zip(texts, section_titles)]
        else:
            prefixed = [format_passage_text(t) for t in texts]
        vectors = model.encode(
            prefixed,
            batch_size=batch_size or settings.EMBEDDING_BATCH_SIZE,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        return [v.tolist() for v in vectors]

    def run_corpus_embeddings(self) -> Dict[str, Any]:
        chunks_file = self.data_dir / "chunks" / "smartcampus_chunks.json"
        if not chunks_file.exists():
            raise FileNotFoundError(f"Fichier introuvable : {chunks_file}")

        emb_dir = self.data_dir / "embeddings"
        emb_dir.mkdir(parents=True, exist_ok=True)
        out_json = emb_dir / "smartcampus_embeddings.json"
        out_npy = emb_dir / "embeddings_matrix.npy"

        chunks = json.loads(chunks_file.read_text(encoding="utf-8"))
        if not chunks:
            return {"passages_embedded": 0, "embedding_dim": 0, "embeddings_file": str(out_json)}

        model = self.get_model()
        texts = [format_passage_text(c["text"], c.get("section_title")) for c in chunks]
        embeddings = model.encode(
            texts,
            batch_size=settings.EMBEDDING_BATCH_SIZE,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
        np.save(out_npy, embeddings)

        enriched: List[Dict[str, Any]] = []
        for chunk, vec in zip(chunks, embeddings):
            rec = dict(chunk)
            rec["embedding_model"] = self.model_name
            rec["embedding_dim"] = int(len(vec))
            rec["embedding"] = vec.tolist()
            enriched.append(rec)

        out_json.write_text(json.dumps(enriched, ensure_ascii=False), encoding="utf-8")
        return {
            "model": self.model_name,
            "passages_embedded": len(enriched),
            "embedding_dim": int(embeddings.shape[1]),
            "embeddings_file": str(out_json),
            "matrix_file": str(out_npy),
        }


embedder = EmbeddingGenerator()
