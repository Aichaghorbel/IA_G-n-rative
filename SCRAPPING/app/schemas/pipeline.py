"""Modèles Pydantic pour les API du pipeline, des documents, de la synchronisation et de la recherche."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class DocumentCreateRequest(BaseModel):
    document_id: str = Field(..., min_length=1, max_length=200)
    institution: str = Field("IIT", description="IIT ou ISB")
    category: str = Field("documents", description="documents, pages ou upload")
    document_type: str = Field("Autre / Général")
    document_title: str = Field(..., min_length=1)
    language: str = Field("fr")
    source_url: str = Field("")
    file_path: str = Field("")
    raw_content: str = Field("")
    is_published: bool = True
    is_authorized: bool = True
    is_test: bool = False
    source_document_id: Optional[int] = None


class DocumentUpdateRequest(BaseModel):
    institution: Optional[str] = None
    category: Optional[str] = None
    document_type: Optional[str] = None
    document_title: Optional[str] = None
    language: Optional[str] = None
    source_url: Optional[str] = None
    file_path: Optional[str] = None
    raw_content: Optional[str] = None
    content_hash: Optional[str] = None
    is_published: Optional[bool] = None
    is_authorized: Optional[bool] = None


class DocumentItemResponse(BaseModel):
    document_id: str
    source_document_id: Optional[int] = None
    institution: str
    category: str
    document_type: str
    document_title: str
    language: str
    source_url: str
    file_path: str
    content_hash: str
    is_published: bool
    is_authorized: bool
    is_test: bool
    chunks_count: int = 0
    latest_sync_status: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ChangeEventResponse(BaseModel):
    id: int
    document_id: str
    operation: str
    status: str
    content_hash: str
    document_snapshot: Dict[str, Any]
    chunks_processed: int
    error_message: Optional[str] = None
    retry_count: int
    created_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ChangeEventsSummaryResponse(BaseModel):
    counts: Dict[str, int]
    events: List[ChangeEventResponse]


class ScrapeRequest(BaseModel):
    sites: Optional[List[str]] = Field(None, description="Ex: ['iit', 'isb']")
    max_pages_per_site: int = Field(50, ge=1, le=2000)
    force_rescan: bool = False
    register_in_db: bool = True
    async_run: bool = True


class ExtractRequest(BaseModel):
    sites: Optional[List[str]] = None
    enable_ocr: bool = True
    async_run: bool = False


class IngestRequest(BaseModel):
    include_test_docs: bool = True
    async_run: bool = False


class FullPipelineRequest(BaseModel):
    run_scrape: bool = False
    sites: Optional[List[str]] = None
    max_pages_per_site: int = Field(30, ge=1, le=2000)
    enable_ocr: bool = True
    include_test_docs: bool = True
    async_run: bool = True


class PipelineJobResponse(BaseModel):
    job_id: str
    job_type: str
    status: str
    params: Dict[str, Any] = {}
    result: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    created_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(5, ge=1, le=20)
    institution: Optional[str] = None


class SearchResultItem(BaseModel):
    chunk_id: str
    parent_id: Optional[str] = None
    document_id: str
    chunk_index: int
    institution: str
    document_type: str
    document_title: str
    section_title: Optional[str] = None
    language: str
    source_url: str
    is_published: bool
    is_authorized: bool
    is_test: bool
    similarity: float
    matched_child_text: Optional[str] = None
    chunk_text: str


class SearchResponse(BaseModel):
    query: str
    total: int
    results: List[SearchResultItem]
