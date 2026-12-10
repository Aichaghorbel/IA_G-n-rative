"""Orchestrateur unifié du pipeline (batch corpus + traitement unitaire CDC)."""

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import settings
from app.db.repository import DocumentSyncRepository, repository
from app.pipeline.chunker import SemanticChunker, compute_content_hash
from app.pipeline.crawler import WebScraper
from app.pipeline.embedder import EmbeddingGenerator, embedder
from app.pipeline.extractor import ContentExtractor
from app.pipeline.preprocessor import TextPreprocessor

TEST_DOCUMENTS: List[Dict[str, Any]] = [
    {
        "document_id": "test_pub_auth_01",
        "institution": "IIT",
        "document_type": "Test / Bourses",
        "document_title": "[TEST] Règlement officiel Bourse Excellence Orion 2027",
        "language": "fr",
        "source_url": "https://iit.tn/tests/bourse-excellence-orion-2027",
        "is_published": True,
        "is_authorized": True,
        "text": (
            "La bourse d'excellence Orion 2027 de l'IIT couvre 50% des frais de scolarité "
            "pour les étudiants inscrits en génie informatique ayant obtenu une moyenne supérieure à 16/20. "
            "Le dossier de candidature Orion doit être déposé avant le 15 septembre au service scolarité. "
            "Code de référence public : ORION-PUB-AUTH-2027."
        ),
        "section_title": "Article 1 - Conditions et avantages Bourse Orion 2027",
        "children": [
            (
                "La bourse d'excellence Orion 2027 de l'IIT couvre 50% des frais de scolarité "
                "pour les étudiants inscrits en génie informatique ayant obtenu une moyenne supérieure à 16/20."
            ),
            (
                "Le dossier de candidature Orion doit être déposé avant le 15 septembre au service scolarité. "
                "Code de référence public : ORION-PUB-AUTH-2027."
            ),
        ],
    },
    {
        "document_id": "test_unpub_auth_02",
        "institution": "IIT",
        "document_type": "Test / Brouillon",
        "document_title": "[TEST BROUILLON] Projet calendrier examens Jupiter 2027",
        "language": "fr",
        "source_url": "https://iit.tn/drafts/calendrier-jupiter-2027",
        "is_published": False,
        "is_authorized": True,
        "text": (
            "Brouillon non publié du calendrier Jupiter 2027 : les examens de rattrapage sont "
            "provisoirement envisagés pour le 14 juillet 2027. Ne pas diffuser avant validation. "
            "Code de référence brouillon : JUPITER-DRAFT-UNPUB-2027."
        ),
    },
    {
        "document_id": "test_pub_unauth_03",
        "institution": "ISB",
        "document_type": "Test / Restreint",
        "document_title": "[TEST RESTREINT] Grille confidentielle primes direction Saturne",
        "language": "fr",
        "source_url": "https://isb.tn/internal/grille-primes-saturne",
        "is_published": True,
        "is_authorized": False,
        "text": (
            "Document publié en intranet restreint uniquement à la direction financière : "
            "la prime annuelle Saturne des cadres dirigeants est fixée à 25000 TND. "
            "Code de référence confidentiel : SATURNE-UNAUTH-RESTRICTED."
        ),
    },
    {
        "document_id": "test_unpub_unauth_04",
        "institution": "ISB",
        "document_type": "Test / Brouillon Confidentiel",
        "document_title": "[TEST CONFIDENTIEL] Brouillon audit interne Neptune",
        "language": "fr",
        "source_url": "https://isb.tn/private/audit-neptune-draft",
        "is_published": False,
        "is_authorized": False,
        "text": (
            "Brouillon confidentiel strictement interdit d'accès public concernant l'audit interne Neptune "
            "sur les comptes bancaires et incidents disciplinaires. "
            "Code de référence secret : NEPTUNE-UNPUB-UNAUTH-SECRET."
        ),
    },
]


class PipelineOrchestrator:
    """Coordonne l'ensemble du pipeline RAG : scrap -> extract -> preprocess -> chunk -> embed -> pgvector."""

    def __init__(
        self,
        *,
        data_dir: Optional[Path] = None,
        repo: Optional[DocumentSyncRepository] = None,
        embedding_gen: Optional[EmbeddingGenerator] = None,
    ):
        self.data_dir = Path(data_dir or settings.DATA_DIR)
        self.repo = repo or repository
        self.embedder = embedding_gen or embedder
        self.extractor = ContentExtractor(self.data_dir)
        self.preprocessor = TextPreprocessor(self.data_dir)
        self.chunker = SemanticChunker(self.data_dir)

    # ------------------------------------------------------------------
    # Traitement d'un document unique pour le worker CDC
    # ------------------------------------------------------------------
    def sync_single_document(self, doc: Dict[str, Any]) -> int:
        """
        Extrait le contenu d'un document, le normalise, le découpe, génère ses embeddings
        et remplace atomiquement ses passages dans document_chunks.
        """
        document_id = doc["document_id"]
        raw_text = (doc.get("raw_content") or "").strip()
        file_path_str = (doc.get("file_path") or "").strip()

        if not raw_text:
            if file_path_str:
                raw_text = self.extractor.extract_from_file(Path(file_path_str), use_ocr_fallback=True)
            else:
                raise ValueError(
                    f"Aucun contenu (raw_content ou file_path) disponible pour le document '{document_id}'"
                )

        norm = self.preprocessor.normalize_single(
            raw_text=raw_text,
            title=doc.get("document_title") or document_id,
            category=doc.get("category") or "documents",
            language=doc.get("language") or None,
            document_type=doc.get("document_type") or None,
        )
        cleaned_text = norm["content"]
        if not cleaned_text:
            # Document vide après extraction/nettoyage -> supprimer d'éventuels anciens chunks
            self.repo.delete_document_chunks(document_id)
            return 0

        chunks = self.chunker.chunk_document(
            document_id=document_id,
            content=cleaned_text,
            institution=doc.get("institution", "IIT"),
            document_type=norm["document_type"],
            document_title=doc.get("document_title") or document_id,
            language=norm["language"],
            source_url=doc.get("source_url") or "",
        )
        if not chunks:
            self.repo.delete_document_chunks(document_id)
            return 0

        # Extraire les parents uniques puis encoder les enfants avec leur titre de section
        unique_parents: Dict[str, tuple] = {}
        for c in chunks:
            p_id = c["parent_id"]
            if p_id not in unique_parents:
                unique_parents[p_id] = (
                    p_id,
                    document_id,
                    c.get("section_title", ""),
                    c["parent_text"],
                    c["parent_char_count"],
                    c["parent_word_count"],
                )

        vectors = self.embedder.encode_passages(
            [c["text"] for c in chunks],
            section_titles=[c.get("section_title") for c in chunks],
        )
        is_pub = bool(doc.get("is_published", True))
        is_auth = bool(doc.get("is_authorized", True))

        chunk_rows = [
            (
                c["chunk_id"],
                c["parent_id"],
                document_id,
                c["chunk_index"],
                c["text"],
                c["chunk_hash"],
                c["char_count"],
                c["word_count"],
                self.embedder.model_name,
                is_pub,
                is_auth,
                vec,
            )
            for c, vec in zip(chunks, vectors)
        ]
        return self.repo.replace_document_chunks(
            document_id, chunk_rows, parent_rows=list(unique_parents.values())
        )

    # ------------------------------------------------------------------
    # Étapes individuelles invocables via API
    # ------------------------------------------------------------------
    def run_scrape(
        self,
        *,
        sites: Optional[List[str]] = None,
        custom_urls: Optional[List[Dict[str, Any]]] = None,
        max_pages_per_site: int = 50,
        force_rescan: bool = False,
        register_in_db: bool = True,
    ) -> Dict[str, Any]:
        scraper = WebScraper(output_dir=self.data_dir)
        res = scraper.run(
            sites=sites,
            custom_urls=custom_urls,
            max_pages_per_site=max_pages_per_site,
            force_rescan=force_rescan,
        )
        discovered = res.pop("discovered_items", [])
        registered = 0
        if register_in_db:
            for item in discovered:
                self.repo.upsert_document(
                    document_id=item["document_id"],
                    institution=item["site"].upper(),
                    category=item["category"],
                    document_title=item["title"],
                    source_url=item["source_url"],
                    file_path=item["file_path"],
                    content_hash=item["content_hash"],
                    is_published=True,
                    is_authorized=True,
                )
                registered += 1
        res["registered_in_db"] = registered
        return res

    def run_extract(self, *, sites: Optional[List[str]] = None, enable_ocr: bool = True) -> Dict[str, Any]:
        return self.extractor.extract_all(sites=sites, enable_ocr=enable_ocr)

    def run_preprocess(self) -> Dict[str, Any]:
        return self.preprocessor.run_corpus_normalization()

    def run_chunk(self) -> Dict[str, Any]:
        return self.chunker.run_corpus_chunking()

    def run_embed(self) -> Dict[str, Any]:
        return self.embedder.run_corpus_embeddings()

    def run_ingest(self, *, include_test_docs: bool = True) -> Dict[str, Any]:
        """
        Ingère de manière idempotente les parents + enfants sémantiques (+ documents de test 2x2)
        dans rag_documents, parent_chunks et document_chunks, en supprimant les anciens chunks plats.
        """
        parents_file = self.data_dir / "chunks" / "smartcampus_parents.json"
        emb_file = self.data_dir / "embeddings" / "smartcampus_embeddings.json"
        if not parents_file.exists():
            raise FileNotFoundError(f"Fichier introuvable : {parents_file}")
        if not emb_file.exists():
            raise FileNotFoundError(f"Fichier introuvable : {emb_file}")

        parents = json.loads(parents_file.read_text(encoding="utf-8"))
        chunks = json.loads(emb_file.read_text(encoding="utf-8"))
        if not chunks or "parent_id" not in chunks[0]:
            raise ValueError("Les embeddings ne sont pas au format hiérarchique (parent_id manquant).")

        legacy_removed = self.repo.delete_legacy_flat_chunks()

        docs_by_id: Dict[str, Dict[str, Any]] = {}
        parents_by_doc: Dict[str, List[tuple]] = {}
        chunks_by_doc: Dict[str, List[tuple]] = {}

        for p in parents:
            doc_id = p["document_id"]
            if doc_id not in docs_by_id:
                docs_by_id[doc_id] = {
                    "document_id": doc_id,
                    "institution": p["institution"],
                    "category": "documents",
                    "document_type": p["document_type"],
                    "document_title": p["document_title"],
                    "language": p.get("language", "fr"),
                    "source_url": p.get("source_url", ""),
                    "is_published": True,
                    "is_authorized": True,
                    "is_test": False,
                    "raw_content": "",
                }
                parents_by_doc[doc_id] = []
                chunks_by_doc[doc_id] = []

            parents_by_doc[doc_id].append(
                (
                    p["parent_id"],
                    doc_id,
                    p.get("section_title", p["document_title"]),
                    p["text"],
                    p["char_count"],
                    p["word_count"],
                )
            )

        for item in chunks:
            doc_id = item["document_id"]
            doc_chunks = chunks_by_doc.setdefault(doc_id, [])
            doc_chunks.append(
                (
                    item["chunk_id"],
                    item["parent_id"],
                    doc_id,
                    item.get("chunk_index", len(doc_chunks) + 1),
                    item["text"],
                    item.get("chunk_hash") or compute_content_hash(item["text"]),
                    item["char_count"],
                    item["word_count"],
                    item.get("embedding_model", self.embedder.model_name),
                    True,
                    True,
                    item["embedding"],
                )
            )

        if include_test_docs:
            for td in TEST_DOCUMENTS:
                doc_id = td["document_id"]
                parent_id = f"{doc_id}_p001"
                section_title = td.get("section_title", td["document_title"])
                children_texts = td.get("children") or [td["text"]]
                parent_text = td["text"]

                docs_by_id[doc_id] = {
                    "document_id": doc_id,
                    "institution": td["institution"],
                    "category": "documents",
                    "document_type": td["document_type"],
                    "document_title": td["document_title"],
                    "language": td["language"],
                    "source_url": td["source_url"],
                    "is_published": td["is_published"],
                    "is_authorized": td["is_authorized"],
                    "is_test": True,
                    "raw_content": parent_text,
                    "content_hash": hashlib.sha256(parent_text.encode("utf-8")).hexdigest(),
                }
                parents_by_doc[doc_id] = [
                    (
                        parent_id,
                        doc_id,
                        section_title,
                        parent_text,
                        len(parent_text),
                        len(parent_text.split()),
                    )
                ]
                vectors = self.embedder.encode_passages(
                    children_texts,
                    section_titles=[section_title] * len(children_texts),
                )
                chunks_by_doc[doc_id] = [
                    (
                        f"{doc_id}_c{idx:03d}",
                        parent_id,
                        doc_id,
                        idx,
                        c_text,
                        compute_content_hash(c_text),
                        len(c_text),
                        len(c_text.split()),
                        self.embedder.model_name,
                        td["is_published"],
                        td["is_authorized"],
                        vec,
                    )
                    for idx, (c_text, vec) in enumerate(zip(children_texts, vectors), start=1)
                ]

        # Transaction atomique par document : upsert rag_documents + parents + enfants + clôture événement CDC
        ingested_chunks = 0
        ingested_parents = 0
        for doc_id, doc_meta in docs_by_id.items():
            p_rows = parents_by_doc.get(doc_id, [])
            c_rows = chunks_by_doc.get(doc_id, [])
            c_hash = doc_meta.get("content_hash") or hashlib.sha256(
                "".join(row[4] for row in c_rows).encode("utf-8")
            ).hexdigest()
            doc_payload = {**doc_meta, "content_hash": c_hash}
            written = self.repo.ingest_precomputed_document(
                doc_meta=doc_payload,
                chunk_rows=c_rows,
                parent_rows=p_rows,
            )
            ingested_parents += len(p_rows)
            ingested_chunks += written

        return {
            "documents_ingested": len(docs_by_id),
            "parents_ingested": ingested_parents,
            "chunks_ingested": ingested_chunks,
            "legacy_flat_chunks_removed": legacy_removed,
            "include_test_docs": include_test_docs,
        }

    def run_full_pipeline(
        self,
        *,
        run_scrape: bool = False,
        sites: Optional[List[str]] = None,
        max_pages_per_site: int = 30,
        enable_ocr: bool = True,
        include_test_docs: bool = True,
    ) -> Dict[str, Any]:
        report: Dict[str, Any] = {}
        if run_scrape:
            report["scrape"] = self.run_scrape(
                sites=sites, max_pages_per_site=max_pages_per_site, register_in_db=False
            )
        report["extract"] = self.run_extract(sites=sites, enable_ocr=enable_ocr)
        report["preprocess"] = self.run_preprocess()
        report["chunk"] = self.run_chunk()
        report["embed"] = self.run_embed()
        report["ingest"] = self.run_ingest(include_test_docs=include_test_docs)
        return report


orchestrator = PipelineOrchestrator()
