from datetime import date
from typing import List, Optional
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Query,
    Response,
    UploadFile,
    status
)
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from app.api.deps import PaginationQuery, get_db, require_roles
from app.core.exceptions import ResourceNotFoundException
from app.models.document import Document, TraitementDocument
from app.models.enums import StatutPublication, StautDoc, TraitementType
from app.schemas.document import (
    DocumentResponse,
    DocumentStatusResponse,
    DocumentUpdateRequest,
    RAGSearchRequest,
    RAGSearchResponse
)
from app.services.document_service import document_service

router = APIRouter()


@router.post(
    "",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Téléverser un document pour le corpus RAG (Admin)",
    description=(
        "Stocke le fichier importé et enregistre dans PostgreSQL son titre, sa catégorie, "
        "la formation associée, sa version et son statut de publication."
    ),
)
async def upload_document(
    file: UploadFile = File(..., description="Fichier du document (PDF, TXT, HTML, DOCX...)"),
    titre: Optional[str] = Form(None, description="Titre du document (défaut : nom du fichier)"),
    categorie: Optional[str] = Form(None, description="Catégorie du document (Guide, Formation)"),
    doc_type: Optional[str] = Form(None, description="Type de document (pdf_programme, fiche_faq, brochure, page_web)"),
    etablissement: str = Form("IIT", description="IIT ou ISB"),
    formation_id: Optional[int] = Form(None, description="ID de la formation associée"),
    parcours_id: Optional[int] = Form(None, description="Alias rétrocompatible de formation_id"),
    version: str = Form("1.0", description="Version du fichier importé"),
    statut_publication: StatutPublication = Form(
        StatutPublication.BROUILLON,
        description="Statut de publication (brouillon, publie, archive)",
    ),
    description: Optional[str] = Form(None, description="Description optionnelle du document"),
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db)
):
    content = await file.read()
    resolved_formation_id = formation_id if formation_id is not None else parcours_id
    doc = document_service.process_and_index_document(
        db=db,
        filename=file.filename or "document",
        content=content,
        doc_type=doc_type or categorie or "Guide",
        etablissement=etablissement,
        mime_type=file.content_type or "application/octet-stream",
        uploaded_by=principal.id,
        titre=titre,
        categorie=categorie,
        formation_id=resolved_formation_id,
        version=version,
        statut_publication=statut_publication.value,
        description=description,
    )
    return document_service.to_response(doc)


@router.get(
    "",
    response_model=List[DocumentResponse],
    summary="Lister les documents du corpus RAG (Admin)",
    description="Liste les documents du corpus avec filtres (établissement, catégorie, formation, statut de publication).",
)
def list_documents(
    response: Response,
    etablissement: Optional[str] = Query(None, description="Filtre IIT ou ISB"),
    doc_type: Optional[str] = Query(None, description="Type ou catégorie de document"),
    categorie: Optional[str] = Query(None, description="Catégorie du document"),
    formation_id: Optional[int] = Query(None, description="Filtre par formation associée"),
    statut_publication: Optional[StatutPublication] = Query(None, description="Filtre par statut de publication"),
    pagination: PaginationQuery = Depends(),
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db)
):
    query = db.query(Document)
    if etablissement and isinstance(etablissement, str):
        query = query.filter(Document.description.ilike(f"%{etablissement}%"))
    cat_filter = categorie or doc_type
    if cat_filter and isinstance(cat_filter, str):
        query = query.filter(Document.categorie.ilike(f"%{cat_filter}%"))
    if formation_id is not None:
        query = query.filter(Document.formation_id == formation_id)
    if statut_publication is not None:
        query = query.filter(Document.statut_publication == statut_publication.value)

    total = query.count()
    response.headers["X-Total-Count"] = str(total)
    docs = query.offset(pagination.offset).limit(pagination.limit).all()
    return [document_service.to_response(d) for d in docs]


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    summary="Détails d'un document (Admin)",
    description="Consulte les métadonnées, la formation associée, les versions et le statut de publication.",
)
def get_document(
    document_id: int,
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db)
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise ResourceNotFoundException("document", document_id)
    return document_service.to_response(doc)


@router.patch(
    "/{document_id}",
    response_model=DocumentResponse,
    summary="Mettre à jour les métadonnées d'un document (Admin)",
    description="Modifie le titre, la catégorie, la formation associée ou le statut de publication.",
)
@router.put(
    "/{document_id}",
    response_model=DocumentResponse,
    summary="Mettre à jour les métadonnées d'un document (Admin)",
    description="Modifie le titre, la catégorie, la formation associée ou le statut de publication.",
)
def update_document(
    document_id: int,
    payload: DocumentUpdateRequest,
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise ResourceNotFoundException("document", document_id)
    updated = document_service.update_document_metadata(db, doc, payload)
    return document_service.to_response(updated)


@router.post(
    "/{document_id}/versions",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Publier une nouvelle version de fichier d'un document (Admin)",
    description="Stocke un nouveau fichier et l'associe au document existant avec son numéro de version et, si précisé, met à jour son statut de publication.",
)
async def upload_document_version(
    document_id: int,
    file: UploadFile = File(..., description="Nouveau fichier pour cette version"),
    version: Optional[str] = Form(None, description="Numéro de version (ex: 2.0)"),
    statut_publication: Optional[StatutPublication] = Form(
        None,
        description="Statut de publication optionnel (ex: publie)",
    ),
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise ResourceNotFoundException("document", document_id)
    content = await file.read()
    updated = document_service.add_document_version(
        db=db,
        doc=doc,
        filename=file.filename or "document",
        content=content,
        mime_type=file.content_type or "application/octet-stream",
        version=version,
        statut_publication=statut_publication.value if statut_publication else None,
    )
    return document_service.to_response(updated)


@router.get(
    "/{document_id}/download",
    summary="Télécharger le fichier stocké d'un document (Admin)",
    description="Retourne le fichier physique lié au document (dernière version ou version_id spécifiée).",
)
def download_document(
    document_id: int,
    version_id: Optional[int] = Query(None, description="ID de version spécifique (défaut : dernière version)"),
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise ResourceNotFoundException("document", document_id)
    version_row, file_path = document_service.get_version_for_download(doc, version_id=version_id)
    return FileResponse(
        path=str(file_path),
        media_type=version_row.mime_type or "application/octet-stream",
        filename=version_row.nomFichier,
    )


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprimer un document (Admin)",
    description="Supprime le document du corpus, ses métadonnées PostgreSQL et ses fichiers stockés.",
)
def delete_document(
    document_id: int,
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db)
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise ResourceNotFoundException("document", document_id)
    document_service.delete_document(db, doc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{document_id}/reindex",
    summary="Réindexer un document (Admin)",
    description="Relance le découpage en chunks et l'indexation vectorielle du document."
)
def reindex_document(
    document_id: int,
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db)
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise ResourceNotFoundException("document", document_id)
    db.add(TraitementDocument(
        document_id=doc.id,
        type=TraitementType.MODIFICATION.value,
        date=date.today(),
        statut=StautDoc.TERMINE.value,
    ))
    db.commit()
    return {"message": "Document réindexé avec succès", "document_id": doc.id, "status": "INDEXED"}


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusResponse,
    summary="Statut de traitement d'un document (Admin)",
    description="Consulte l'état du traitement : UPLOADED, PARSING, INDEXED ou FAILED."
)
def get_document_status(
    document_id: int,
    principal=Depends(require_roles("Administrateur")),
    db: Session = Depends(get_db)
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise ResourceNotFoundException("document", document_id)
    return document_service.to_status_response(doc)


@router.post(
    "/rag/search",
    response_model=RAGSearchResponse,
    summary="Recherche sémantique RAG (Interne / Chat)",
    description="Effectue une recherche sémantique dans les documents indexés pour retrouver les passages pertinents."
)
def search_rag(
    data: RAGSearchRequest,
    db: Session = Depends(get_db)
):
    results = document_service.semantic_search(
        db=db,
        query=data.query,
        etablissement=data.etablissement,
        top_k=data.top_k
    )
    return RAGSearchResponse(query=data.query, results=results)
