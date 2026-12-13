"""Transcription vocale réelle avec faster-whisper (chargement lazy)."""

import os
import tempfile
import threading
from typing import Tuple

from app.core.config import settings
from app.core.observability import log_event

_model = None
_model_lock = threading.Lock()


def _get_model():
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                from faster_whisper import WhisperModel

                log_event("INFO", "whisper", f"Chargement du modèle {settings.WHISPER_MODEL}")
                _model = WhisperModel(settings.WHISPER_MODEL, device="cpu", compute_type="int8")
    return _model


class TranscriptionService:
    @staticmethod
    def transcribe(content: bytes, filename: str = "audio.wav") -> Tuple[str, str]:
        """Transcrit un fichier audio et retourne (texte, langue_détectée)."""
        suffix = os.path.splitext(filename or "audio.wav")[1] or ".wav"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
            handle.write(content)
            temp_path = handle.name
        try:
            segments, info = _get_model().transcribe(temp_path, beam_size=5)
            text = " ".join(segment.text.strip() for segment in segments if segment.text.strip()).strip()
            if not text:
                raise RuntimeError("Aucun parole détectée dans le fichier audio")
            log_event("INFO", "whisper", f"Transcription réussie ({info.language})")
            return text, info.language or "fr"
        finally:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


transcription_service = TranscriptionService()
