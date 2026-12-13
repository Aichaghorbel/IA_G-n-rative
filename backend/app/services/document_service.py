import hashlib
import re
import time
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.exceptions import (
    DocumentAlreadyIndexedException,
    DocumentCorruptedException,
    ResourceNotFoundException,
)
from app.models.document import Document, TraitementDocument, VersionDocument
from app.models.enums import CategorieDoc, StatutPublication, StautDoc, TraitementType
from app.models.formation import Formation
from app.schemas.document import (
    DocumentResponse,
    DocumentStatusResponse,
    DocumentUpdateRequest,
    RAGSearchResultItem,
    VersionDocumentResponse,
)

_BACKEND_ROOT = Path(__file__).resolve().parent.parent.parent
# Cache en mémoire des textes extraits : (chemin, mtime_ns, taille) -> texte normalisé
_EXTRACTED_TEXT_CACHE: Dict[Tuple[str, int, int], str] = {}
# Disjoncteur (cooldown) si le microservice scraper n'est pas joignable
_SCRAPER_UNAVAILABLE_UNTIL: float = 0.0


class DocumentService:
    @staticmethod
    def calculate_sha256(content: bytes) -> str:
        """Calcule le hash SHA-256 du contenu binaire."""
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    def _map_categorie(doc_type: str) -> str:
        t = (doc_type or "").strip().lower()
        if "formation" in t or "programme" in t:
            return CategorieDoc.FORMATION.value
        return CategorieDoc.GUIDE.value

    @staticmethod
    def _storage_root() -> Path:
        storage_dir = getattr(settings, "DOCUMENTS_STORAGE_DIR", "storage/documents")
        root = Path(storage_dir)
        return root if root.is_absolute() else (_BACKEND_ROOT / root)

    @staticmethod
    def _safe_filename(filename: str) -> str:
        name = Path(filename or "document").name
        cleaned = re.sub(r"[^a-zA-Z0-9._-]", "_", name).strip("._")
        return (cleaned or "document")[:120]

    @staticmethod
    def _write_version_file(
        doc_id: int,
        version: str,
        sha256_hash: str,
        filename: str,
        content: bytes,
    ) -> Tuple[str, Path]:
        safe_ver = re.sub(r"[^a-zA-Z0-9._-]", "_", version or "1.0")[:30]
        safe_name = DocumentService._safe_filename(filename)
        stored_name = f"v{safe_ver}_{sha256_hash[:8]}_{safe_name}"
        rel_path = f"{doc_id}/{stored_name}"
        target = DocumentService._storage_root() / doc_id.__str__() / stored_name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return rel_path, target

    @staticmethod
    def resolve_file_path(chemin_fichier: str) -> Optional[Path]:
        """Résout un chemin relatif ou absolu de fichier stocké vers un Path existant."""
        if not chemin_fichier or chemin_fichier.startswith("sha256:"):
            return None
        candidate = Path(chemin_fichier)
        if candidate.is_absolute() and candidate.is_file():
            return candidate
        rel_candidate = DocumentService._storage_root() / chemin_fichier
        if rel_candidate.is_file():
            return rel_candidate
        backend_candidate = _BACKEND_ROOT / chemin_fichier.lstrip("/")
        if backend_candidate.is_file():
            return backend_candidate
        return None

    @staticmethod
    def _resolve_file_path(chemin_fichier: str) -> Optional[Path]:
        return DocumentService.resolve_file_path(chemin_fichier)

    @staticmethod
    def _sync_to_rag_table(
        db: Session,
        *,
        doc: Document,
        filename: str,
        content: Optional[bytes],
        sha256_hash: str,
        doc_type: str,
        etablissement: str,
        mime_type: str,
        file_path: str = "",
    ) -> None:
        """Enregistre ou met à jour le document dans rag_documents (si présente) pour déclencher le CDC vectoriel."""
        if db.bind is None or db.bind.dialect.name != "postgresql":
            return
        try:
            exists = db.execute(
                text("SELECT to_regclass('public.rag_documents') IS NOT NULL")
            ).scalar()
            if not exists:
                return

            raw_text = ""
            if content is not None and (
                mime_type.startswith("text/")
                or filename.lower().endswith((".txt", ".md", ".csv"))
            ):
                raw_text = content.decode("utf-8", errors="replace")

            is_pub = (doc.statut_publication or StatutPublication.BROUILLON.value) == StatutPublication.PUBLIE.value
            rag_doc_id = f"backend_doc_{doc.id}"
            db.execute(
                text("""
                    INSERT INTO public.rag_documents (
                        document_id, source_document_id, institution, category,
                        document_type, document_title, language, source_url,
                        file_path, content_hash, raw_content, is_published, is_authorized, updated_at
                    )
                    VALUES (
                        :doc_id, :src_id, :inst, 'upload',
                        :doc_type, :title, 'fr', '',
                        :file_path, :chash, :raw_content, :is_pub, TRUE, NOW()
                    )
                    ON CONFLICT (document_id) DO UPDATE SET
                        institution    = EXCLUDED.institution,
                        document_type  = EXCLUDED.document_type,
                        document_title = EXCLUDED.document_title,
                        file_path      = CASE WHEN EXCLUDED.file_path <> '' THEN EXCLUDED.file_path ELSE public.rag_documents.file_path END,
                        content_hash   = CASE WHEN EXCLUDED.content_hash <> '' THEN EXCLUDED.content_hash ELSE public.rag_documents.content_hash END,
                        raw_content    = CASE WHEN EXCLUDED.raw_content <> '' THEN EXCLUDED.raw_content ELSE public.rag_documents.raw_content END,
                        is_published   = EXCLUDED.is_published,
                        updated_at     = NOW();
                """),
                {
                    "doc_id": rag_doc_id,
                    "src_id": doc.id,
                    "inst": etablissement.upper(),
                    "doc_type": doc_type,
                    "title": (doc.nom or filename)[:255],
                    "file_path": file_path,
                    "chash": sha256_hash,
                    "raw_content": raw_text,
                    "is_pub": is_pub,
                },
            )
            db.commit()
        except Exception:
            db.rollback()

    @staticmethod
    def _delete_from_rag_table(db: Session, document_id: int) -> None:
        """Supprime le document correspondant dans rag_documents pour déclencher le CDC SUPPRESSION."""
        if db.bind is None or db.bind.dialect.name != "postgresql":
            return
        try:
            exists = db.execute(
                text("SELECT to_regclass('public.rag_documents') IS NOT NULL")
            ).scalar()
            if not exists:
                return
            db.execute(
                text("DELETE FROM public.rag_documents WHERE document_id = :doc_id"),
                {"doc_id": f"backend_doc_{document_id}"},
            )
            db.commit()
        except Exception:
            db.rollback()

    @staticmethod
    def _infer_etablissement(doc: Document) -> str:
        desc = (doc.description or "").upper()
        return "ISB" if "ISB" in desc else "IIT"

    @staticmethod
    def to_response(doc: Document) -> DocumentResponse:
        ordered_versions = sorted(doc.versions, key=lambda v: v.id or 0) if doc.versions else []
        ordered_traitements = sorted(doc.traitements, key=lambda t: t.id or 0) if doc.traitements else []
        latest_v = ordered_versions[-1] if ordered_versions else None
        latest_t = ordered_traitements[-1] if ordered_traitements else None

        etab = DocumentService._infer_etablissement(doc)
        status_map = {
            StautDoc.TERMINE.value: "INDEXED",
            StautDoc.EN_COURS.value: "PARSING",
            StautDoc.ERREUR.value: "FAILED",
        }
        status_val = status_map.get(latest_t.statut if latest_t else "", "INDEXED")

        hash_val = ""
        if latest_v:
            if latest_v.hash_sha256:
                hash_val = latest_v.hash_sha256
            elif latest_v.cheminFichier and latest_v.cheminFichier.startswith("sha256:"):
                hash_val = latest_v.cheminFichier.split("sha256:", 1)[1]

        size_bytes = 0
        if latest_v and latest_v.cheminFichier:
            resolved = DocumentService.resolve_file_path(latest_v.cheminFichier)
            if resolved:
                size_bytes = resolved.stat().st_size
            elif latest_v.taille:
                size_bytes = int(round(latest_v.taille * 1024))

        dt = (
            datetime.combine(latest_v.dateAjout, datetime.min.time(), tzinfo=timezone.utc)
            if latest_v and latest_v.dateAjout else datetime.now(timezone.utc)
        )

        version_items = [
            VersionDocumentResponse(
                id=v.id,
                version=v.version or "1.0",
                nom_fichier=v.nomFichier,
                chemin_fichier=v.cheminFichier,
                taille=v.taille or 0.0,
                mime_type=v.mime_type or "application/octet-stream",
                hash_sha256=v.hash_sha256,
                date_ajout=v.dateAjout,
            )
            for v in ordered_versions
        ]

        return DocumentResponse(
            id=doc.id,
            titre=doc.nom,
            filename=latest_v.nomFichier if latest_v else doc.nom,
            categorie=doc.categorie,
            type=doc.categorie,
            description=doc.description,
            etablissement=etab,
            formation_id=doc.formation_id,
            formation_nom=doc.formation.nom if doc.formation else None,
            parcours_id=doc.formation_id,
            version=latest_v.version if latest_v and latest_v.version else "1.0",
            statut_publication=doc.statut_publication or StatutPublication.BROUILLON.value,
            chemin_fichier=latest_v.cheminFichier if latest_v else None,
            versions=version_items,
            size_bytes=size_bytes,
            mime_type=(latest_v.mime_type if latest_v and latest_v.mime_type else "application/octet-stream"),
            status=status_val,
            chunks_count=max(1, size_bytes // 500),
            hash_content=hash_val,
            uploaded_by=doc.responsable_id,
            created_at=dt,
            indexed_at=dt if status_val == "INDEXED" else None,
        )

    @staticmethod
    def to_status_response(doc: Document) -> DocumentStatusResponse:
        resp = DocumentService.to_response(doc)
        return DocumentStatusResponse(
            id=doc.id,
            status=resp.status,
            chunks_count=resp.chunks_count,
            indexed_at=resp.indexed_at,
        )

    @staticmethod
    def _ensure_formation_exists(db: Session, formation_id: Optional[int]) -> None:
        if formation_id is None:
            return
        exists = db.query(Formation.id).filter(Formation.id == formation_id).first()
        if not exists:
            raise ResourceNotFoundException("formation", formation_id)

    @staticmethod
    def _ensure_unique_sha256(db: Session, sha256_hash: str) -> None:
        marker = f"sha256:{sha256_hash}"
        existing = (
            db.query(VersionDocument)
            .filter(
                (VersionDocument.hash_sha256 == sha256_hash)
                | (VersionDocument.cheminFichier == marker)
            )
            .first()
        )
        if existing:
            raise DocumentAlreadyIndexedException(sha256_hash=sha256_hash)

    @staticmethod
    def process_and_index_document(
        db: Session,
        filename: str,
        content: bytes,
        doc_type: str = "Guide",
        etablissement: str = "IIT",
        mime_type: str = "application/octet-stream",
        uploaded_by: Optional[int] = None,
        *,
        titre: Optional[str] = None,
        categorie: Optional[str] = None,
        formation_id: Optional[int] = None,
        version: str = "1.0",
        statut_publication: str = StatutPublication.BROUILLON.value,
        description: Optional[str] = None,
    ) -> Document:
        """
        Validation, stockage physique, enregistrement PostgreSQL et indexation RAG.
        Détection doublon SHA-256 -> 409 DOC_002.
        """
        if not content:
            raise DocumentCorruptedException(filename)

        DocumentService._ensure_formation_exists(db, formation_id)

        sha256_hash = DocumentService.calculate_sha256(content)
        DocumentService._ensure_unique_sha256(db, sha256_hash)

        etab_upper = (etablissement or "IIT").strip().upper()
        desc_val = (description or "").strip()
        if not desc_val:
            desc_val = f"{doc_type} ({etab_upper})"
        elif etab_upper not in desc_val.upper():
            desc_val = f"{desc_val} ({etab_upper})"

        resolved_cat = (categorie.strip() if categorie and categorie.strip() else DocumentService._map_categorie(doc_type))
        resolved_title = (titre.strip() if titre and titre.strip() else Path(filename or "document").name)

        doc = Document(
            nom=resolved_title[:255],
            description=desc_val[:1000],
            categorie=resolved_cat[:50],
            statut_publication=(statut_publication or StatutPublication.BROUILLON.value),
            responsable_id=uploaded_by,
            formation_id=formation_id,
        )
        db.add(doc)
        db.flush()

        rel_path, target_path = DocumentService._write_version_file(
            doc_id=doc.id,
            version=version,
            sha256_hash=sha256_hash,
            filename=filename,
            content=content,
        )

        version_row = VersionDocument(
            document_id=doc.id,
            nomFichier=Path(filename or "document").name[:255],
            cheminFichier=rel_path,
            version=(version or "1.0")[:50],
            hash_sha256=sha256_hash,
            mime_type=(mime_type or "application/octet-stream")[:150],
            taille=round(len(content) / 1024.0, 2),
            dateAjout=date.today(),
        )
        traitement = TraitementDocument(
            document_id=doc.id,
            type=TraitementType.AJOUT.value,
            date=date.today(),
            statut=StautDoc.TERMINE.value,
        )
        db.add_all([version_row, traitement])
        db.commit()
        db.refresh(doc)

        DocumentService._sync_to_rag_table(
            db=db,
            doc=doc,
            filename=filename,
            content=content,
            sha256_hash=sha256_hash,
            doc_type=doc_type,
            etablissement=etab_upper,
            mime_type=mime_type,
            file_path=str(target_path),
        )
        return doc

    @staticmethod
    def update_document_metadata(
        db: Session,
        doc: Document,
        payload: DocumentUpdateRequest,
    ) -> Document:
        """Met à jour les métadonnées d'un document et synchronise le statut avec le RAG."""
        if payload.formation_id is not None:
            DocumentService._ensure_formation_exists(db, payload.formation_id)
            doc.formation_id = payload.formation_id
        if payload.titre is not None:
            doc.nom = payload.titre.strip()[:255]
        if payload.description is not None:
            doc.description = payload.description.strip()[:1000]
        if payload.categorie is not None:
            doc.categorie = payload.categorie.strip()[:50]
        if payload.statut_publication is not None:
            doc.statut_publication = payload.statut_publication.value

        db.add(
            TraitementDocument(
                document_id=doc.id,
                type=TraitementType.MODIFICATION.value,
                date=date.today(),
                statut=StautDoc.TERMINE.value,
            )
        )
        db.commit()
        db.refresh(doc)

        latest_v = sorted(doc.versions, key=lambda v: v.id or 0)[-1] if doc.versions else None
        DocumentService._sync_to_rag_table(
            db=db,
            doc=doc,
            filename=latest_v.nomFichier if latest_v else doc.nom,
            content=None,
            sha256_hash=(latest_v.hash_sha256 or "") if latest_v else "",
            doc_type=doc.categorie,
            etablissement=DocumentService._infer_etablissement(doc),
            mime_type=(latest_v.mime_type or "application/octet-stream") if latest_v else "application/octet-stream",
        )
        return doc

    @staticmethod
    def add_document_version(
        db: Session,
        doc: Document,
        filename: str,
        content: bytes,
        mime_type: str = "application/octet-stream",
        version: Optional[str] = None,
        statut_publication: Optional[str] = None,
    ) -> Document:
        """Ajoute une nouvelle version physique d'un document existant."""
        if not content:
            raise DocumentCorruptedException(filename)

        sha256_hash = DocumentService.calculate_sha256(content)
        DocumentService._ensure_unique_sha256(db, sha256_hash)

        if not version:
            version = f"{len(doc.versions) + 1}.0"

        rel_path, target_path = DocumentService._write_version_file(
            doc_id=doc.id,
            version=version,
            sha256_hash=sha256_hash,
            filename=filename,
            content=content,
        )

        if statut_publication:
            doc.statut_publication = statut_publication

        version_row = VersionDocument(
            document_id=doc.id,
            nomFichier=Path(filename or "document").name[:255],
            cheminFichier=rel_path,
            version=version[:50],
            hash_sha256=sha256_hash,
            mime_type=(mime_type or "application/octet-stream")[:150],
            taille=round(len(content) / 1024.0, 2),
            dateAjout=date.today(),
        )
        traitement = TraitementDocument(
            document_id=doc.id,
            type=TraitementType.MODIFICATION.value,
            date=date.today(),
            statut=StautDoc.TERMINE.value,
        )
        db.add_all([version_row, traitement])
        db.commit()
        db.refresh(doc)

        DocumentService._sync_to_rag_table(
            db=db,
            doc=doc,
            filename=filename,
            content=content,
            sha256_hash=sha256_hash,
            doc_type=doc.categorie,
            etablissement=DocumentService._infer_etablissement(doc),
            mime_type=mime_type,
            file_path=str(target_path),
        )
        return doc

    @staticmethod
    def get_version_for_download(
        doc: Document,
        version_id: Optional[int] = None,
    ) -> Tuple[VersionDocument, Path]:
        """Retourne la version demandée (ou la plus récente) et son chemin physique."""
        ordered = sorted(doc.versions, key=lambda v: v.id or 0) if doc.versions else []
        if not ordered:
            raise ResourceNotFoundException("version_document", doc.id)

        if version_id is not None:
            target_v = next((v for v in ordered if v.id == version_id), None)
            if not target_v:
                raise ResourceNotFoundException("version_document", version_id)
        else:
            target_v = ordered[-1]

        resolved = DocumentService.resolve_file_path(target_v.cheminFichier)
        if not resolved:
            raise ResourceNotFoundException("fichier_document", target_v.id)
        return target_v, resolved

    @staticmethod
    def delete_document(db: Session, doc: Document) -> None:
        """Supprime le document en base, ses entrées RAG et ses fichiers physiques."""
        doc_id = doc.id
        files_to_remove: List[Path] = []
        for v in list(doc.versions or []):
            resolved = DocumentService.resolve_file_path(v.cheminFichier)
            if resolved:
                files_to_remove.append(resolved)

        db.delete(doc)
        db.commit()

        DocumentService._delete_from_rag_table(db, doc_id)

        for path in files_to_remove:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        doc_dir = DocumentService._storage_root() / str(doc_id)
        try:
            if doc_dir.is_dir() and not any(doc_dir.iterdir()):
                doc_dir.rmdir()
        except OSError:
            pass

    @staticmethod
    def _extract_text_from_file(path: Path) -> str:
        """Extrait le texte lisible d'un fichier stocké (avec cache en mémoire par mtime/taille)."""
        try:
            st = path.stat()
            cache_key = (str(path), st.st_mtime_ns, st.st_size)
            cached = _EXTRACTED_TEXT_CACHE.get(cache_key)
            if cached is not None:
                return cached
        except OSError:
            cache_key = None

        suffix = path.suffix.lower()
        extracted = ""
        if suffix == ".pdf":
            try:
                import pypdf  # type: ignore
                reader = pypdf.PdfReader(str(path))
                extracted = "\n".join((p.extract_text() or "") for p in reader.pages).strip()
            except Exception:
                extracted = ""
        else:
            try:
                raw = path.read_bytes()
                text_val = raw.decode("utf-8", errors="ignore")
                if suffix in (".html", ".htm"):
                    text_val = re.sub(r"<[^>]+>", " ", text_val)
                extracted = re.sub(r"\s+", " ", text_val).strip()
            except Exception:
                extracted = ""

        if cache_key is not None:
            if len(_EXTRACTED_TEXT_CACHE) > 256:
                _EXTRACTED_TEXT_CACHE.clear()
            _EXTRACTED_TEXT_CACHE[cache_key] = extracted
        return extracted

    @staticmethod
    def _chunk_text(text_val: str, chunk_size: int = 1000, overlap: int = 180) -> List[str]:
        """Découpe le texte en respectant les limites de phrases/paragraphes avec chevauchement."""
        if not text_val:
            return []
        clean = re.sub(r"[ \t]+", " ", text_val)
        clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
        if len(clean) <= chunk_size:
            return [clean]
        chunks: List[str] = []
        n = len(clean)
        start = 0
        min_step = max(120, chunk_size // 3)
        while start < n:
            end = min(n, start + chunk_size)
            if end < n:
                # Cherche une frontière naturelle dans le dernier tiers du bloc
                window_start = start + int(chunk_size * 0.65)
                best_break = -1
                for sep in ("\n\n", "\n", ". ", "! ", "? ", "; "):
                    pos = clean.rfind(sep, window_start, end)
                    if pos > best_break:
                        best_break = pos + (len(sep) if sep.endswith(" ") else 0)
                if best_break > start + min_step:
                    end = best_break
            piece = clean[start:end].strip()
            if piece:
                chunks.append(piece)
            if end >= n:
                break
            next_start = max(end - overlap, start + min_step)
            start = next_start
        return chunks

    @staticmethod
    def _strip_accents(val: str) -> str:
        return "".join(
            ch for ch in unicodedata.normalize("NFKD", val or "")
            if not unicodedata.combining(ch)
        )

    _FRENCH_STOPWORDS = {
        "au", "aux", "ce", "ces", "cet", "cette", "chez", "comment", "combien",
        "dans", "de", "des", "dont", "du", "en", "entre", "est", "et", "etre",
        "être", "avoir", "existe", "faut", "integrer", "intégrer", "la", "le",
        "les", "ma", "moins", "ne", "ni", "nous", "ou", "où", "par", "pas",
        "permettent", "peut", "plus", "pour", "propose", "proposes", "proposee",
        "proposees", "proposées", "que", "quel", "quelle", "quelles", "quels",
        "qui", "quoi", "sa", "se", "selon", "ses", "si", "son", "sont", "sur",
        "ta", "un", "une", "vous", "affiche", "affichee", "affichees", "affichées",
        "exige", "exiges", "exigee", "exigees", "exigés", "exigées", "demande", "demandes",
        "permet", "peuvent", "suivre", "dispense", "dispensee", "dispensée",
    }

    _ACADEMIC_SYNONYMS: Dict[str, Tuple[str, ...]] = {
        "tarif": ("frais", "scolarite", "montant"),
        "tarifs": ("frais", "scolarite", "montant"),
        "cout": ("frais", "scolarite"),
        "coute": ("frais", "scolarite"),
        "prerequis": ("conditions", "admission", "bac", "diplome"),
        "linguistique": ("anglais", "francais", "langue"),
        "linguistiques": ("anglais", "francais", "langue"),
        "specialite": ("parcours", "glid", "arsi", "sdia"),
        "specialites": ("parcours", "glid", "arsi", "sdia"),
        "accreditation": ("accredite", "asiin", "iacbe", "agreee"),
        "date": ("limite", "calendrier", "delai"),
        "dates": ("limite", "limites", "calendrier"),
        "passerelle": ("acces", "parallele", "mention", "priorite"),
        "concours": ("parallele", "directe", "dossier"),
        "bachelier": ("bac", "baccalaureat", "economie"),
        "reglement": ("criteres", "admission", "dc-sc-17", "reglement"),
    }

    @staticmethod
    def _extract_meaningful_tokens(query: str) -> List[str]:
        raw_tokens = re.findall(
            r"[a-zA-Z0-9\u0600-\u06FFàâäéèêëîïôöùûüç]{2,}", (query or "").lower()
        )
        return list(dict.fromkeys(t for t in raw_tokens if t not in DocumentService._FRENCH_STOPWORDS)) or list(dict.fromkeys(raw_tokens))

    @staticmethod
    def _expand_query_tokens(tokens: List[str]) -> List[str]:
        """Ajoute des variantes académiques utiles (synonymes FR + singulier) pour éviter les faux négatifs."""
        expanded: List[str] = []
        seen = set()
        for t in tokens:
            norm = DocumentService._strip_accents(t)
            for cand in (t, norm):
                if cand and cand not in seen:
                    seen.add(cand)
                    expanded.append(cand)
            if len(norm) > 4 and norm.endswith(("s", "x")):
                singular = norm[:-1]
                if singular not in seen:
                    seen.add(singular)
                    expanded.append(singular)
            for syn in DocumentService._ACADEMIC_SYNONYMS.get(norm, ()):
                if syn not in seen:
                    seen.add(syn)
                    expanded.append(syn)
        return expanded

    @staticmethod
    def _coalesce_parent_context(
        db: Session,
        parent_cache: Dict[str, List[Tuple[str, str, str]]],
        document_id: str,
        parent_id: Optional[str],
        base_text: str,
        max_chars: int = 1850,
    ) -> str:
        """
        Fusionne les `parent_chunks` adjacents du même document lorsque le bloc initial est court,
        afin de préserver les listes et critères répartis sur plusieurs sous-sections consécutives.
        """
        clean_base = (base_text or "").strip()
        if not parent_id or len(clean_base) >= 1200:
            return clean_base[:max_chars]

        if document_id not in parent_cache:
            rows = db.execute(
                text(
                    """
                    SELECT parent_id, coalesce(section_title, ''), parent_text
                    FROM public.parent_chunks
                    WHERE document_id = :doc_id
                    ORDER BY parent_id ASC
                    """
                ),
                {"doc_id": document_id},
            ).fetchall()
            filtered: List[Tuple[str, str, str]] = []
            for pid, sec_t, ptext in rows:
                low = (ptext or "").lower()
                if "johnsmith@example.com" in low or ("close this module" in low and "last name" in low):
                    continue
                filtered.append((pid, sec_t, (ptext or "").strip()))
            parent_cache[document_id] = filtered

        siblings = parent_cache[document_id]
        idx_match = next((i for i, row in enumerate(siblings) if row[0] == parent_id), -1)
        if idx_match == -1:
            return clean_base[:max_chars]

        parts = [siblings[idx_match][2]]
        total_len = len(parts[0])
        left = idx_match - 1
        right = idx_match + 1

        # Étend vers l'avant puis vers l'arrière pour conserver titres amont et suites aval
        while total_len < max_chars and (left >= 0 or right < len(siblings)):
            progressed = False
            if right < len(siblings):
                nxt = siblings[right][2]
                if nxt:
                    parts.append(nxt)
                    total_len += len(nxt) + 2
                    right += 1
                    progressed = True
            if left >= 0 and total_len < max_chars:
                prv = siblings[left][2]
                if prv and len(prv) <= 950:
                    parts.insert(0, prv)
                    total_len += len(prv) + 2
                    left -= 1
                    progressed = True
            if not progressed:
                break

        merged = "\n\n".join(p for p in parts if p)
        return merged[:max_chars]

    @staticmethod
    def _search_published_chunks_pg(
        db: Session,
        query: str,
        etablissement: Optional[str],
        top_k: int,
    ) -> List[RAGSearchResultItem]:
        """Recherche textuelle pondérée PostgreSQL dans `published_authorized_chunks` avec coalescence et diversité."""
        if db.bind is None or db.bind.dialect.name != "postgresql":
            return []
        try:
            exists = db.execute(
                text("SELECT to_regclass('public.published_authorized_chunks') IS NOT NULL")
            ).scalar()
            if not exists:
                return []

            generic_domain_words = {
                "iit", "isb", "sfax", "tunisie", "formation", "formations", "programme",
                "programmes", "etude", "etudes", "étude", "études", "universite", "université",
                "ecole", "école", "licence", "licences", "master", "mastere", "mastère",
                "masteres", "mastères", "cycle", "ingenieur", "ingénieur", "filiere", "filière",
            }
            meaningful = DocumentService._extract_meaningful_tokens(query)
            if not meaningful:
                return []

            non_generic = [t for t in meaningful if DocumentService._strip_accents(t) not in generic_domain_words]
            ordered_terms = non_generic + [t for t in meaningful if t not in non_generic]
            expanded_terms = DocumentService._expand_query_tokens(ordered_terms)
            ts_or = " OR ".join(expanded_terms[:24])
            inst_filter = "AND institution IN (:inst, 'COMMUN')" if etablissement else ""
            params: Dict[str, object] = {
                "tsq": ts_or,
                "limit": max(top_k * 20, 80),
            }
            if etablissement:
                params["inst"] = etablissement.upper()

            rows = db.execute(
                text(f"""
                    SELECT
                        parent_id,
                        document_id,
                        institution,
                        document_title,
                        section_title,
                        chunk_index,
                        matched_child_text,
                        chunk_text,
                        ts_rank_cd(
                            setweight(to_tsvector('french', coalesce(document_title, '')), 'A')
                            || setweight(to_tsvector('french', coalesce(section_title, '')), 'A')
                            || setweight(to_tsvector('french', coalesce(matched_child_text, '')), 'B')
                            || setweight(to_tsvector('french', coalesce(chunk_text, '')), 'C'),
                            websearch_to_tsquery('french', :tsq)
                        ) AS ft_rank
                    FROM public.published_authorized_chunks
                    WHERE is_test = FALSE
                      {inst_filter}
                      AND (
                          setweight(to_tsvector('french', coalesce(document_title, '')), 'A')
                          || setweight(to_tsvector('french', coalesce(section_title, '')), 'A')
                          || setweight(to_tsvector('french', coalesce(matched_child_text, '')), 'B')
                          || setweight(to_tsvector('french', coalesce(chunk_text, '')), 'C')
                      ) @@ websearch_to_tsquery('french', :tsq)
                    ORDER BY ft_rank DESC
                    LIMIT :limit
                """),
                params,
            ).mappings().all()

            seen_parents = set()
            seen_snippets = set()
            parent_cache: Dict[str, List[Tuple[str, str, str]]] = {}
            scored: List[Tuple[float, str, RAGSearchResultItem]] = []
            q_norm = [DocumentService._strip_accents(t) for t in meaningful]
            non_gen_norm = [DocumentService._strip_accents(t) for t in non_generic]
            exp_norm = [DocumentService._strip_accents(t) for t in expanded_terms]

            for idx, r in enumerate(rows):
                p_key = r["parent_id"] or f"{r['document_id']}_{r['chunk_index']}"
                if p_key in seen_parents:
                    continue
                seen_parents.add(p_key)

                coalesced_text = DocumentService._coalesce_parent_context(
                    db=db,
                    parent_cache=parent_cache,
                    document_id=r["document_id"],
                    parent_id=r["parent_id"],
                    base_text=(r["chunk_text"] or r["matched_child_text"] or ""),
                    max_chars=1850,
                )
                snip_sig = coalesced_text[:140]
                if snip_sig in seen_snippets:
                    continue
                seen_snippets.add(snip_sig)

                title_norm = DocumentService._strip_accents(
                    f"{r['document_title'] or ''} {r['section_title'] or ''}".lower()
                )
                child_norm = DocumentService._strip_accents((r["matched_child_text"] or "").lower())
                body_norm = DocumentService._strip_accents(coalesced_text.lower())
                full_norm = f"{title_norm} {body_norm}"

                body_hits = sum(1 for tok in q_norm if tok in full_norm)
                syn_hits = sum(1 for tok in exp_norm if tok in full_norm)
                if body_hits == 0 and syn_hits == 0:
                    continue

                if non_gen_norm:
                    specific_hits = sum(
                        1 for tok in non_gen_norm
                        if tok in full_norm or any(s in full_norm for s in DocumentService._ACADEMIC_SYNONYMS.get(tok, ()))
                    )
                    if specific_hits == 0:
                        continue
                    specific_cov = specific_hits / len(non_gen_norm)
                else:
                    specific_cov = body_hits / len(q_norm)

                title_hits = sum(1 for tok in q_norm if tok in title_norm)
                child_hits = sum(1 for tok in q_norm if tok in child_norm)
                body_cov = body_hits / len(q_norm)
                title_cov = title_hits / len(q_norm)
                child_cov = child_hits / len(q_norm)
                syn_bonus = min(0.08, (syn_hits / max(1, len(exp_norm))) * 0.08)
                ft_bonus = min(0.16, float(r["ft_rank"] or 0.0) * 0.12)

                score = round(
                    min(
                        0.99,
                        0.18 + 0.30 * specific_cov + 0.22 * body_cov + 0.16 * title_cov + 0.10 * child_cov + syn_bonus + ft_bonus,
                    ),
                    4,
                )

                sec = (r["section_title"] or "").strip()
                inst_label = r["institution"] or "IIT/ISB"
                title = f"{r['document_title']} ({inst_label})"
                if sec and sec.lower() not in title.lower():
                    title = f"{r['document_title']} — {sec} ({inst_label})"

                scored.append((
                    score,
                    r["document_id"],
                    RAGSearchResultItem(
                        document_id=idx + 1,
                        title=title[:255],
                        page=r["chunk_index"] or 1,
                        score=score,
                        snippet=coalesced_text[:1850],
                    ),
                ))

            scored.sort(key=lambda x: x[0], reverse=True)
            if not scored:
                return []

            top_score = scored[0][0]
            min_score = top_score - (0.18 if top_k <= 3 else 0.28)

            # Diversité : 1 passage par doc uniquement pour les requêtes très multi-critères (top_k >= 5), sinon max 2
            distinct_docs = len({doc_id for _, doc_id, _ in scored})
            max_per_doc = 1 if (top_k >= 5 and distinct_docs >= top_k) else 2
            per_doc_counts: Dict[str, int] = {}
            selected: List[RAGSearchResultItem] = []
            overflow: List[RAGSearchResultItem] = []

            for sc, doc_id, item in scored:
                if len(selected) >= 2 and sc < min_score:
                    continue
                cnt = per_doc_counts.get(doc_id, 0)
                if cnt < max_per_doc:
                    per_doc_counts[doc_id] = cnt + 1
                    selected.append(item)
                    if len(selected) >= top_k:
                        break
                else:
                    overflow.append(item)

            if len(selected) < top_k and overflow:
                for item in overflow:
                    if len(selected) >= 2 and item.score < min_score:
                        continue
                    selected.append(item)
                    if len(selected) >= top_k:
                        break

            return selected[:top_k]
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
            return []

    @staticmethod
    def semantic_search(
        db: Session,
        query: str,
        etablissement: str = None,
        top_k: int = 3
    ) -> List[RAGSearchResultItem]:
        """
        Recherche sémantique RAG hybride :
        1. Interroge le microservice pgvector (SCRAPER_SERVICE_URL) s'il est joignable ;
        2. Sinon interroge PostgreSQL `published_authorized_chunks` (corpus scrapé ingéré) ;
        3. Complète avec les documents publiés de la table PostgreSQL `documents` ;
        4. Fusionne et classe les passages pertinents (sans bruit si aucun mot-clé ne correspond).
        """
        global _SCRAPER_UNAVAILABLE_UNTIL
        vector_items: List[RAGSearchResultItem] = []
        scraper_url = getattr(settings, "SCRAPER_SERVICE_URL", None)
        if scraper_url and time.monotonic() >= _SCRAPER_UNAVAILABLE_UNTIL:
            try:
                resp = httpx.post(
                    f"{scraper_url.rstrip('/')}/api/v1/search",
                    json={"query": query, "institution": etablissement, "top_k": top_k},
                    timeout=1.5,
                )
                if resp.status_code == 200:
                    payload = resp.json()
                    hits = payload.get("results") or []
                    for idx, h in enumerate(hits):
                        if h.get("is_test"):
                            continue
                        vector_items.append(
                            RAGSearchResultItem(
                                document_id=idx + 1,
                                title=f"{h.get('document_title', '')} ({h.get('institution', 'IIT')})",
                                page=h.get("chunk_index", 1),
                                score=round(float(h.get("similarity", 0.0)), 4),
                                snippet=h.get("chunk_text", "")[:1200],
                            )
                        )
            except Exception:
                _SCRAPER_UNAVAILABLE_UNTIL = time.monotonic() + 60.0

        if not vector_items:
            vector_items = DocumentService._search_published_chunks_pg(
                db=db,
                query=query,
                etablissement=etablissement,
                top_k=top_k,
            )

        query_db = db.query(Document).filter(
            Document.statut_publication == StatutPublication.PUBLIE.value
        )
        if etablissement:
            query_db = query_db.filter(Document.description.ilike(f"%{etablissement}%"))

        docs = query_db.all()
        query_tokens = DocumentService._extract_meaningful_tokens(query)

        local_scored: List[Tuple[float, int, RAGSearchResultItem]] = []
        for d in docs:
            etab = DocumentService._infer_etablissement(d)
            ordered_versions = sorted(d.versions, key=lambda v: v.id or 0) if d.versions else []
            latest_v = ordered_versions[-1] if ordered_versions else None

            extracted = ""
            if latest_v and latest_v.cheminFichier:
                resolved = DocumentService.resolve_file_path(latest_v.cheminFichier)
                if resolved:
                    extracted = DocumentService._extract_text_from_file(resolved)

            passages = DocumentService._chunk_text(extracted, chunk_size=1000, overlap=180)
            if not passages:
                fallback_text = (d.description or "").strip()
                if not fallback_text:
                    fallback_text = f"Document officiel {d.nom} ({d.categorie}, {etab})."
                passages = [fallback_text]

            title_text = DocumentService._strip_accents(f"{d.nom} {d.description or ''} {d.categorie}".lower())
            for idx, passage in enumerate(passages):
                p_lower = DocumentService._strip_accents(passage.lower())
                if query_tokens:
                    matches = sum(
                        1 for t in query_tokens
                        if DocumentService._strip_accents(t) in p_lower or DocumentService._strip_accents(t) in title_text
                    )
                    if matches == 0:
                        continue
                    ratio = matches / len(query_tokens)
                    score = round(min(0.99, 0.35 + 0.6 * ratio), 2)
                else:
                    matches = 1
                    score = 0.75

                local_scored.append((
                    score,
                    matches,
                    RAGSearchResultItem(
                        document_id=d.id,
                        title=f"{d.nom} ({etab})",
                        page=idx + 1,
                        score=score,
                        snippet=passage[:1650],
                    ),
                ))

        local_scored.sort(key=lambda item: item[0], reverse=True)

        if vector_items:
            strong_local = [
                item for score, matches, item in local_scored
                if matches >= 2 and score >= 0.70
            ]
            combined = strong_local + vector_items
            combined.sort(key=lambda x: x.score, reverse=True)
            seen = set()
            deduped: List[RAGSearchResultItem] = []
            for item in combined:
                key = item.snippet[:140]
                if key in seen:
                    continue
                seen.add(key)
                deduped.append(item)
                if len(deduped) >= top_k:
                    break
            return deduped

        return [item for _, _, item in local_scored[:top_k]]


document_service = DocumentService()
