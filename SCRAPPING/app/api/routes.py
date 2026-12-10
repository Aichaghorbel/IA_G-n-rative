"""Endpoints API REST pour le pipeline de scraping, la gestion documentaire CDC, la synchronisation et la recherche pgvector."""

import hashlib
import re
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Query, UploadFile, status

from app.config import settings
from app.db.repository import repository
from app.pipeline.embedder import embedder
from app.pipeline.orchestrator import orchestrator
from app.schemas.pipeline import (
    ChangeEventResponse,
    ChangeEventsSummaryResponse,
    DocumentCreateRequest,
    DocumentItemResponse,
    DocumentUpdateRequest,
    ExtractRequest,
    FullPipelineRequest,
    IngestRequest,
    PipelineJobResponse,
    ScrapeRequest,
    SearchRequest,
    SearchResponse,
)
from app.worker.sync_worker import sync_worker

router = APIRouter()


def _run_job_wrapper(job_id: str, fn: Callable[[], Dict[str, Any]]) -> None:
    repository.update_pipeline_job(job_id, status="en_cours")
    try:
        res = fn()
        repository.update_pipeline_job(job_id, status="termine", result=res)
        sync_worker.wake()
    except Exception as exc:
        repository.update_pipeline_job(job_id, status="echoue", error_message=str(exc))


def _dispatch_job(
    job_type: str,
    params: Dict[str, Any],
    fn: Callable[[], Dict[str, Any]],
    *,
    async_run: bool,
    background_tasks: BackgroundTasks,
) -> PipelineJobResponse:
    job_id = f"job_{uuid.uuid4().hex[:12]}"
    job = repository.create_pipeline_job(job_id, job_type, params)
    if async_run:
        background_tasks.add_task(_run_job_wrapper, job_id, fn)
        return PipelineJobResponse(**job)

    _run_job_wrapper(job_id, fn)
    updated = repository.get_pipeline_job(job_id) or job
    return PipelineJobResponse(**updated)


# ==============================================================================
# 1. Documents & Capture Automatique des Changements (CDC)
# ==============================================================================
@router.post(
    "/documents",
    response_model=DocumentItemResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Documents & CDC"],
    summary="Ajouter ou mettre à jour un document (déclenche la synchro vectorielle)",
)
def create_or_upsert_document(payload: DocumentCreateRequest):
    c_hash = hashlib.sha256(
        (payload.raw_content or payload.file_path or payload.document_title).encode("utf-8")
    ).hexdigest()
    doc = repository.upsert_document(
        document_id=payload.document_id,
        source_document_id=payload.source_document_id,
        institution=payload.institution,
        category=payload.category,
        document_type=payload.document_type,
        document_title=payload.document_title,
        language=payload.language,
        source_url=payload.source_url,
        file_path=payload.file_path,
        content_hash=c_hash,
        raw_content=payload.raw_content,
        is_published=payload.is_published,
        is_authorized=payload.is_authorized,
        is_test=payload.is_test,
    )
    sync_worker.wake()
    full_doc = repository.get_document(doc["document_id"]) or doc
    return DocumentItemResponse(**full_doc)


@router.post(
    "/documents/upload",
    response_model=DocumentItemResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Documents & CDC"],
    summary="Téléverser un fichier document (PDF, DOCX, HTML, TXT) et lancer l'extraction + vectorisation",
)
async def upload_document_file(
    file: UploadFile = File(...),
    document_id: Optional[str] = Form(None),
    institution: str = Form("IIT"),
    document_type: str = Form("Formation & Programmes"),
    document_title: Optional[str] = Form(None),
    language: str = Form("fr"),
    source_url: str = Form(""),
    is_published: bool = Form(True),
    is_authorized: bool = Form(True),
):
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Le fichier téléversé est vide.")

    c_hash = hashlib.sha256(content).hexdigest()
    orig_name = file.filename or f"upload_{c_hash[:8]}.txt"
    safe_name = re.sub(r'[\\/*?:"<>|]', "_", orig_name)[:120]

    existing = repository.get_document_by_hash(c_hash)
    existing_raw_content = ""
    if existing:
        doc_id = existing["document_id"]
        stored_file_path = existing.get("file_path") or ""
        existing_raw_content = existing.get("raw_content") or ""
        resolved_title = document_title or existing.get("document_title") or Path(orig_name).stem.replace("_", " ")
    else:
        doc_id = document_id or f"{institution.lower()}_{c_hash[:10]}_{Path(safe_name).stem}"
        uploads_dir = Path(settings.DATA_DIR) / "uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        target_path = uploads_dir / f"{c_hash[:8]}_{safe_name}"
        target_path.write_bytes(content)
        stored_file_path = str(target_path)
        resolved_title = document_title or Path(orig_name).stem.replace("_", " ")

    doc = repository.upsert_document(
        document_id=doc_id,
        institution=institution,
        category="upload",
        document_type=document_type,
        document_title=resolved_title,
        language=language,
        source_url=source_url,
        file_path=stored_file_path,
        content_hash=c_hash,
        raw_content=existing_raw_content,
        is_published=is_published,
        is_authorized=is_authorized,
    )
    sync_worker.wake()
    full_doc = repository.get_document(doc["document_id"]) or doc
    return DocumentItemResponse(**full_doc)


@router.get(
    "/documents",
    response_model=List[DocumentItemResponse],
    tags=["Documents & CDC"],
    summary="Lister les documents enregistrés",
)
def list_documents(
    institution: Optional[str] = Query(None),
    is_published: Optional[bool] = Query(None),
    is_authorized: Optional[bool] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    rows = repository.list_documents(
        institution=institution,
        is_published=is_published,
        is_authorized=is_authorized,
        limit=limit,
        offset=offset,
    )
    return [DocumentItemResponse(**r) for r in rows]


@router.get(
    "/documents/{document_id}",
    response_model=DocumentItemResponse,
    tags=["Documents & CDC"],
    summary="Consulter un document et son état de synchronisation",
)
def get_document(document_id: str):
    doc = repository.get_document(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' introuvable.")
    return DocumentItemResponse(**doc)


@router.patch(
    "/documents/{document_id}",
    response_model=DocumentItemResponse,
    tags=["Documents & CDC"],
    summary="Modifier un document (met à jour automatiquement les passages vectoriels)",
)
@router.put(
    "/documents/{document_id}",
    response_model=DocumentItemResponse,
    tags=["Documents & CDC"],
    summary="Modifier un document (met à jour automatiquement les passages vectoriels)",
)
def update_document(document_id: str, payload: DocumentUpdateRequest):
    fields = payload.model_dump(exclude_unset=True)
    if "raw_content" in fields and fields["raw_content"] is not None and "content_hash" not in fields:
        fields["content_hash"] = hashlib.sha256(fields["raw_content"].encode("utf-8")).hexdigest()

    updated = repository.update_document(document_id, fields)
    if not updated:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' introuvable.")
    content_fields = {"raw_content", "file_path", "content_hash"}
    if content_fields.intersection(fields):
        full_doc = sync_worker.wait_for_document_sync(document_id, timeout_seconds=30.0)
    else:
        sync_worker.wake()
        full_doc = repository.get_document(document_id) or updated
    if not full_doc:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' introuvable.")
    return DocumentItemResponse(**full_doc)


@router.delete(
    "/documents/{document_id}",
    status_code=status.HTTP_200_OK,
    tags=["Documents & CDC"],
    summary="Supprimer un document (enregistre la suppression et retire ses passages)",
)
def delete_document(document_id: str):
    deleted = repository.delete_document(document_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' introuvable.")
    sync_worker.wake()
    return {"deleted": True, "document_id": document_id}


# ==============================================================================
# 2. Suivi des Changements, États de Traitement & Relance (Retry)
# ==============================================================================
@router.get(
    "/sync/events",
    response_model=ChangeEventsSummaryResponse,
    tags=["Synchronisation & Historique"],
    summary="Consulter l'historique des changements et le statut de chaque traitement",
)
def list_sync_events(
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        description="en_attente, en_cours, termine ou echoue",
    ),
    operation: Optional[str] = Query(
        None,
        description="AJOUT, MODIFICATION ou SUPPRESSION",
    ),
    document_id: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    counts = repository.get_event_status_counts()
    events = repository.list_change_events(
        status=status_filter,
        operation=operation,
        document_id=document_id,
        limit=limit,
        offset=offset,
    )
    return ChangeEventsSummaryResponse(
        counts=counts,
        events=[ChangeEventResponse(**ev) for ev in events],
    )


@router.get(
    "/sync/events/{event_id}",
    response_model=ChangeEventResponse,
    tags=["Synchronisation & Historique"],
    summary="Consulter les détails d'un événement de synchronisation",
)
def get_sync_event(event_id: int):
    ev = repository.get_change_event(event_id)
    if not ev:
        raise HTTPException(status_code=404, detail=f"Événement #{event_id} introuvable.")
    return ChangeEventResponse(**ev)


@router.post(
    "/sync/events/{event_id}/retry",
    response_model=ChangeEventResponse,
    tags=["Synchronisation & Historique"],
    summary="Relancer un traitement échoué sans créer de doublons",
)
def retry_sync_event(event_id: int):
    existing = repository.get_change_event(event_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"Événement #{event_id} introuvable.")
    if existing["status"] != "echoue":
        raise HTTPException(
            status_code=409,
            detail=f"Seuls les traitements en statut 'echoue' peuvent être relancés (statut actuel: '{existing['status']}').",
        )
    retried = repository.retry_failed_event(event_id)
    if not retried:
        raise HTTPException(status_code=409, detail="Conflit de statut lors de la relance.")
    sync_worker.wake()
    return ChangeEventResponse(**retried)


@router.post(
    "/sync/retry-failed",
    tags=["Synchronisation & Historique"],
    summary="Relancer tous les traitements échoués sans créer de doublons",
)
def retry_all_failed_events():
    retried = repository.retry_all_failed_events()
    if retried:
        sync_worker.wake()
    return {
        "requeued_count": len(retried),
        "event_ids": [ev["id"] for ev in retried],
    }


@router.post(
    "/sync/process-pending",
    tags=["Synchronisation & Historique"],
    summary="Déclencher immédiatement le traitement de la file en attente",
)
def process_pending_events(max_events: int = Query(100, ge=1, le=1000)):
    return sync_worker.process_all_pending(max_events=max_events)


# ==============================================================================
# 3. Invocation des Étapes du Pipeline Scraper -> Embed -> Save
# ==============================================================================
@router.post(
    "/pipeline/scrape",
    response_model=PipelineJobResponse,
    tags=["Pipeline Scraper"],
    summary="Lancer le scraping web (IIT / ISB)",
)
def invoke_scrape(payload: ScrapeRequest, background_tasks: BackgroundTasks):
    return _dispatch_job(
        "scrape",
        payload.model_dump(),
        lambda: orchestrator.run_scrape(
            sites=payload.sites,
            max_pages_per_site=payload.max_pages_per_site,
            force_rescan=payload.force_rescan,
            register_in_db=payload.register_in_db,
        ),
        async_run=payload.async_run,
        background_tasks=background_tasks,
    )


@router.post(
    "/pipeline/extract",
    response_model=PipelineJobResponse,
    tags=["Pipeline Scraper"],
    summary="Lancer l'extraction de contenu (+ fallback OCR sur PDF scannés)",
)
def invoke_extract(payload: ExtractRequest, background_tasks: BackgroundTasks):
    return _dispatch_job(
        "extract",
        payload.model_dump(),
        lambda: orchestrator.run_extract(sites=payload.sites, enable_ocr=payload.enable_ocr),
        async_run=payload.async_run,
        background_tasks=background_tasks,
    )


@router.post(
    "/pipeline/preprocess",
    response_model=PipelineJobResponse,
    tags=["Pipeline Scraper"],
    summary="Lancer la normalisation et la classification du corpus extrait",
)
def invoke_preprocess(background_tasks: BackgroundTasks, async_run: bool = Query(False)):
    return _dispatch_job(
        "preprocess",
        {},
        orchestrator.run_preprocess,
        async_run=async_run,
        background_tasks=background_tasks,
    )


@router.post(
    "/pipeline/chunk",
    response_model=PipelineJobResponse,
    tags=["Pipeline Scraper"],
    summary="Lancer le découpage sémantique avec déduplication multi-niveaux",
)
def invoke_chunk(background_tasks: BackgroundTasks, async_run: bool = Query(False)):
    return _dispatch_job(
        "chunk",
        {},
        orchestrator.run_chunk,
        async_run=async_run,
        background_tasks=background_tasks,
    )


@router.post(
    "/pipeline/embed",
    response_model=PipelineJobResponse,
    tags=["Pipeline Scraper"],
    summary="Générer les vecteurs d'embeddings (multilingual-e5-small)",
)
def invoke_embed(background_tasks: BackgroundTasks, async_run: bool = Query(True)):
    return _dispatch_job(
        "embed",
        {},
        orchestrator.run_embed,
        async_run=async_run,
        background_tasks=background_tasks,
    )


@router.post(
    "/pipeline/ingest",
    response_model=PipelineJobResponse,
    tags=["Pipeline Scraper"],
    summary="Synchroniser les embeddings générés dans PostgreSQL + pgvector",
)
def invoke_ingest(payload: IngestRequest, background_tasks: BackgroundTasks):
    return _dispatch_job(
        "ingest",
        payload.model_dump(),
        lambda: orchestrator.run_ingest(include_test_docs=payload.include_test_docs),
        async_run=payload.async_run,
        background_tasks=background_tasks,
    )


@router.post(
    "/pipeline/run",
    response_model=PipelineJobResponse,
    tags=["Pipeline Scraper"],
    summary="Exécuter le pipeline complet (scrap -> extract -> preprocess -> chunk -> embed -> save)",
)
def invoke_full_pipeline(payload: FullPipelineRequest, background_tasks: BackgroundTasks):
    return _dispatch_job(
        "full_pipeline",
        payload.model_dump(),
        lambda: orchestrator.run_full_pipeline(
            run_scrape=payload.run_scrape,
            sites=payload.sites,
            max_pages_per_site=payload.max_pages_per_site,
            enable_ocr=payload.enable_ocr,
            include_test_docs=payload.include_test_docs,
        ),
        async_run=payload.async_run,
        background_tasks=background_tasks,
    )


@router.get(
    "/pipeline/jobs",
    response_model=List[PipelineJobResponse],
    tags=["Pipeline Scraper"],
    summary="Lister les jobs de pipeline exécutés",
)
def list_pipeline_jobs(limit: int = Query(50, ge=1, le=200)):
    return [PipelineJobResponse(**j) for j in repository.list_pipeline_jobs(limit=limit)]


@router.get(
    "/pipeline/jobs/{job_id}",
    response_model=PipelineJobResponse,
    tags=["Pipeline Scraper"],
    summary="Consulter l'état d'un job de pipeline",
)
def get_pipeline_job(job_id: str):
    job = repository.get_pipeline_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' introuvable.")
    return PipelineJobResponse(**job)


# ==============================================================================
# 4. Recherche Sémantique pgvector (Publiés & Autorisés uniquement)
# ==============================================================================
@router.post(
    "/search",
    response_model=SearchResponse,
    tags=["Recherche Vectorielle"],
    summary="Recherche sémantique pgvector (filtrée sur les documents publiés et autorisés)",
)
def semantic_search(payload: SearchRequest):
    query_vec = embedder.encode_query(payload.query)
    rows = repository.search_authorized_chunks(
        query_vec, top_k=payload.top_k, institution=payload.institution
    )
    return SearchResponse(query=payload.query, total=len(rows), results=rows)
