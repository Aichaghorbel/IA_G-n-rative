from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.enums import StatutPublication


class VersionDocumentResponse(BaseModel):
    id: int
    version: str = "1.0"
    nom_fichier: str
    chemin_fichier: str
    taille: float = 0.0
    mime_type: str = "application/octet-stream"
    hash_sha256: Optional[str] = None
    date_ajout: Optional[date] = None

    model_config = ConfigDict(from_attributes=True)


class DocumentResponse(BaseModel):
    id: int
    titre: str
    filename: str
    categorie: str
    type: str
    description: Optional[str] = None
    etablissement: str = "IIT"
    formation_id: Optional[int] = None
    formation_nom: Optional[str] = None
    parcours_id: Optional[int] = None
    version: str = "1.0"
    statut_publication: str = StatutPublication.BROUILLON.value
    chemin_fichier: Optional[str] = None
    versions: List[VersionDocumentResponse] = Field(default_factory=list)
    size_bytes: int = 0
    mime_type: str = "application/octet-stream"
    status: str = "INDEXED"
    chunks_count: int = 1
    hash_content: str = ""
    uploaded_by: Optional[int] = None
    created_at: Optional[datetime] = None
    indexed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class DocumentUpdateRequest(BaseModel):
    titre: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=1000)
    categorie: Optional[str] = Field(None, min_length=1, max_length=50)
    formation_id: Optional[int] = None
    statut_publication: Optional[StatutPublication] = None


class DocumentStatusResponse(BaseModel):
    id: int
    status: str
    chunks_count: int = 1
    indexed_at: Optional[datetime] = None


class RAGSearchRequest(BaseModel):
    query: str = Field(..., description="Question ou terme de recherche sémantique")
    etablissement: Optional[str] = Field(None, description="Filtre IIT ou ISB")
    top_k: int = Field(3, ge=1, le=10)


class RAGSearchResultItem(BaseModel):
    document_id: int
    title: str
    page: Optional[int] = None
    score: float
    snippet: str


class RAGSearchResponse(BaseModel):
    query: str
    results: List[RAGSearchResultItem]
