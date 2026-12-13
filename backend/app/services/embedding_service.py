"""Client d'embeddings Ollama (endpoint natif /api/embeddings)."""

from typing import List

import httpx

from app.core.config import settings
from app.core.observability import log_event


class EmbeddingService:
    @staticmethod
    def embed(text: str) -> List[float]:
        """Retourne le vecteur dense du texte via Ollama/nomic-embed-text."""
        base_url = settings.LLM_API_BASE.replace("/v1", "").rstrip("/")
        response = httpx.post(
            f"{base_url}/api/embeddings",
            json={"model": settings.EMBEDDING_MODEL, "prompt": text},
            timeout=60.0,
        )
        response.raise_for_status()
        vector = response.json().get("embedding")
        if not vector:
            raise RuntimeError("Réponse d'embedding vide")
        return [float(value) for value in vector]

    @staticmethod
    def embed_many(texts: List[str]) -> List[List[float]]:
        vectors: List[List[float]] = []
        for text in texts:
            try:
                vectors.append(EmbeddingService.embed(text))
            except Exception as exc:
                log_event("WARNING", "rag", f"Embedding chunk indisponible: {type(exc).__name__}")
                vectors.append([])
        return vectors
        
embedding_service = EmbeddingService()
