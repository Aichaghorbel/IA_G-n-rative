"""
Indexation idempotente des fiches officielles de `backend/data/sample_corpus/`
dans les tables PostgreSQL `rag_documents`, `parent_chunks` et `document_chunks`.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.database import SessionLocal

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "data" / "sample_corpus"

DOC_META: Dict[str, Tuple[str, str, str]] = {
    "faq_orientations_smartcampus.txt": (
        "COMMUN",
        "FAQ",
        "FAQ Orientations SmartCampus AI (IIT & ISB)",
    ),
    "iit_brochure_2026_2027.txt": (
        "IIT",
        "Brochure",
        "IIT Guide Académique 2026-2027",
    ),
    "iit_conditions_admission.txt": (
        "IIT",
        "Admission",
        "IIT Conditions d'admission et procédures 2026-2027",
    ),
    "isb_programmes_analytics.txt": (
        "ISB",
        "Formation",
        "ISB Programmes Business Analytics et Finance 2026-2027",
    ),
}


def _split_sections(raw_text: str, default_title: str) -> List[Tuple[str, str]]:
    """Découpe un texte structuré par sections logiques (numérotées ou Q/R)."""
    lines = raw_text.splitlines()
    sections: List[Tuple[str, List[str]]] = []
    current_title = default_title
    current_buf: List[str] = []

    sec_re = re.compile(r"^(?:\d+\.\s+.+|Q\d+\s*:\s*.+)$")
    for line in lines:
        stripped = line.strip()
        if sec_re.match(stripped):
            if current_buf:
                body = "\n".join(current_buf).strip()
                if len(body) >= 40:
                    sections.append((current_title, body))
            current_title = stripped[:120]
            current_buf = [stripped]
        else:
            if stripped or current_buf:
                current_buf.append(line.rstrip())

    if current_buf:
        body = "\n".join(current_buf).strip()
        if body:
            sections.append((current_title, body))

    return sections or [(default_title, raw_text.strip())]


def ingest_sample_corpus() -> int:
    if not SAMPLE_DIR.exists():
        print(f"Dossier introuvable: {SAMPLE_DIR}")
        return 0

    zero_vec = "[" + ",".join(["0"] * 384) + "]"
    db = SessionLocal()
    indexed_docs = 0
    try:
        for path in sorted(SAMPLE_DIR.glob("*.txt")):
            meta = DOC_META.get(path.name)
            if not meta:
                continue
            institution, doc_type, doc_title = meta
            raw_content = path.read_text(encoding="utf-8").strip()
            if not raw_content:
                continue

            doc_id = f"sample_{path.stem}"
            content_hash = hashlib.sha256(raw_content.encode("utf-8")).hexdigest()

            db.execute(
                text(
                    """
                    INSERT INTO rag_documents (
                        document_id, institution, category, document_type, document_title,
                        language, source_url, file_path, content_hash, raw_content,
                        is_published, is_authorized, is_test
                    )
                    VALUES (
                        :doc_id, :inst, 'documents', :dtype, :title,
                        'fr', '', :fpath, :chash, :raw,
                        TRUE, TRUE, FALSE
                    )
                    ON CONFLICT (document_id) DO UPDATE SET
                        institution = EXCLUDED.institution,
                        document_type = EXCLUDED.document_type,
                        document_title = EXCLUDED.document_title,
                        content_hash = EXCLUDED.content_hash,
                        raw_content = EXCLUDED.raw_content,
                        is_published = TRUE,
                        is_authorized = TRUE,
                        is_test = FALSE,
                        updated_at = NOW()
                    """
                ),
                {
                    "doc_id": doc_id,
                    "inst": institution,
                    "dtype": doc_type,
                    "title": doc_title,
                    "fpath": str(path),
                    "chash": content_hash,
                    "raw": raw_content,
                },
            )

            db.execute(text("DELETE FROM document_chunks WHERE document_id = :doc_id"), {"doc_id": doc_id})
            db.execute(text("DELETE FROM parent_chunks WHERE document_id = :doc_id"), {"doc_id": doc_id})

            sections = _split_sections(raw_content, doc_title)
            for idx, (sec_title, sec_text) in enumerate(sections, start=1):
                parent_id = f"{doc_id}_p{idx:03d}"
                chunk_id = f"{doc_id}_c{idx:03d}"
                char_count = len(sec_text)
                word_count = len(sec_text.split())
                chunk_hash = hashlib.sha256(sec_text.encode("utf-8")).hexdigest()

                db.execute(
                    text(
                        """
                        INSERT INTO parent_chunks (
                            parent_id, document_id, section_title, parent_text, char_count, word_count
                        )
                        VALUES (:pid, :doc_id, :stitle, :ptext, :cc, :wc)
                        """
                    ),
                    {
                        "pid": parent_id,
                        "doc_id": doc_id,
                        "stitle": sec_title,
                        "ptext": sec_text,
                        "cc": char_count,
                        "wc": word_count,
                    },
                )
                db.execute(
                    text(
                        """
                        INSERT INTO document_chunks (
                            chunk_id, parent_id, document_id, chunk_index, chunk_text,
                            chunk_hash, char_count, word_count, embedding_model,
                            is_published, is_authorized, embedding
                        )
                        VALUES (
                            :cid, :pid, :doc_id, :cidx, :ctext,
                            :chash, :cc, :wc, 'sample-corpus-section',
                            TRUE, TRUE, CAST(:emb AS vector)
                        )
                        """
                    ),
                    {
                        "cid": chunk_id,
                        "pid": parent_id,
                        "doc_id": doc_id,
                        "cidx": idx,
                        "ctext": sec_text,
                        "chash": chunk_hash,
                        "cc": char_count,
                        "wc": word_count,
                        "emb": zero_vec,
                    },
                )
            indexed_docs += 1

        db.commit()
        print(f"Indexed {indexed_docs} sample_corpus documents into rag_documents/parent_chunks/document_chunks.")
        return indexed_docs
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    ingest_sample_corpus()
