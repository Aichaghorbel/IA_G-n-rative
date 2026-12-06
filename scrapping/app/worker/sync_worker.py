"""Worker d'arrière-plan pour le traitement des événements CDC (AJOUT, MODIFICATION, SUPPRESSION)."""

import logging
import threading
import time
from typing import Any, Dict, Optional

from app.config import settings
from app.db.repository import DocumentSyncRepository, repository
from app.pipeline.orchestrator import PipelineOrchestrator, orchestrator

logger = logging.getLogger("smartcampus.scraper.worker")


class SyncWorker:
    """
    Surveille en continu la table `document_change_events` :
    - réclame les événements `en_attente` -> `en_cours` (FOR UPDATE SKIP LOCKED)
    - traite AJOUT / MODIFICATION (extraction, normalisation, chunking, embedding, remplacement atomique)
    - traite SUPPRESSION (suppression des passages dans `document_chunks`)
    - met à jour le statut (`termine` ou `echoue` avec `error_message`)
    """

    def __init__(
        self,
        *,
        repo: Optional[DocumentSyncRepository] = None,
        orch: Optional[PipelineOrchestrator] = None,
        poll_interval: Optional[float] = None,
    ):
        self.repo = repo or repository
        self.orchestrator = orch or orchestrator
        self.poll_interval = poll_interval if poll_interval is not None else settings.SYNC_POLL_INTERVAL_SECONDS
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._process_lock = threading.Lock()
        self.last_error: Optional[str] = None
        self.events_processed_total: int = 0

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.is_running():
            return
        if settings.RECOVER_STALE_JOBS_ON_START:
            try:
                recovered = self.repo.recover_stale_events()
                if recovered:
                    logger.info("Récupération de %d événement(s) en_cours -> en_attente", recovered)
            except Exception as exc:
                logger.warning("Impossible de récupérer les événements en cours au démarrage : %s", exc)

        self._stop_event.clear()
        self._wake_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="rag-sync-worker", daemon=True)
        self._thread.start()
        logger.info("Worker de synchronisation démarré (intervalle=%.1fs)", self.poll_interval)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
        logger.info("Worker de synchronisation arrêté")

    def wake(self) -> None:
        """Réveille immédiatement le worker pour traiter les événements en attente."""
        self._wake_event.set()

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                processed = self.process_next_event()
                self.last_error = None
                if processed is not None:
                    # Enchaîner tant qu'il y a des événements en attente
                    continue
            except Exception as exc:
                self.last_error = str(exc)
                logger.exception("Erreur dans la boucle du worker de synchronisation : %s", exc)

            self._wake_event.wait(timeout=self.poll_interval)
            self._wake_event.clear()

    def process_next_event(self) -> Optional[Dict[str, Any]]:
        """Réclame et traite un événement 'en_attente'. Retourne l'événement mis à jour ou None."""
        with self._process_lock:
            event = self.repo.claim_next_pending_event()
            if event is None:
                return None

            event_id = event["id"]
            doc_id = event["document_id"]
            op = event["operation"]

            try:
                if op == "SUPPRESSION":
                    deleted_count = self.repo.delete_document_chunks(doc_id)
                    updated = self.repo.mark_event_completed(event_id, chunks_processed=deleted_count)
                    self.events_processed_total += 1
                    logger.info(
                        "[Event #%d] SUPPRESSION '%s' -> %d passage(s) supprimé(s)",
                        event_id, doc_id, deleted_count,
                    )
                    return updated

                if op in ("AJOUT", "MODIFICATION"):
                    doc = self.repo.get_document(doc_id)
                    if doc is None:
                        # Le document a été supprimé avant le traitement de cet événement
                        deleted_count = self.repo.delete_document_chunks(doc_id)
                        updated = self.repo.mark_event_completed(event_id, chunks_processed=deleted_count)
                        self.events_processed_total += 1
                        logger.info(
                            "[Event #%d] %s '%s' ignoré (document déjà supprimé)",
                            event_id, op, doc_id,
                        )
                        return updated

                    written = self.orchestrator.sync_single_document(doc)
                    updated = self.repo.mark_event_completed(event_id, chunks_processed=written)
                    self.events_processed_total += 1
                    logger.info(
                        "[Event #%d] %s '%s' -> %d passage(s) synchronisé(s)",
                        event_id, op, doc_id, written,
                    )
                    return updated

                raise ValueError(f"Opération inconnue : {op}")

            except Exception as exc:
                logger.error("[Event #%d] Échec %s '%s' : %s", event_id, op, doc_id, exc)
                return self.repo.mark_event_failed(event_id, str(exc))

    def process_all_pending(self, max_events: int = 500) -> Dict[str, Any]:
        """Traite immédiatement tous les événements actuellement en file 'en_attente'."""
        processed = []
        for _ in range(max_events):
            res = self.process_next_event()
            if res is None:
                break
            processed.append({"id": res["id"], "document_id": res["document_id"], "status": res["status"]})
        return {
            "processed_count": len(processed),
            "events": processed,
        }

    def wait_for_document_sync(self, document_id: str, timeout_seconds: float = 30.0) -> Dict[str, Any]:
        """Traite la synchronisation du document puis attend son état terminal."""
        self.wake()
        deadline = time.monotonic() + timeout_seconds

        while time.monotonic() < deadline:
            self.process_all_pending(max_events=500)
            doc = self.repo.get_document(document_id)
            status = doc.get("latest_sync_status") if doc else None
            if status not in ("en_attente", "en_cours"):
                return doc or {}
            time.sleep(0.1)

        doc = self.repo.get_document(document_id)
        return doc or {}


sync_worker = SyncWorker()
