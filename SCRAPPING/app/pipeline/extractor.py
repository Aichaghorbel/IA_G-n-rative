"""Module d'extraction de contenu (PDF, DOCX, HTML, TXT) avec fallback OCR (RapidOCR)."""

import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from bs4 import BeautifulSoup

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

try:
    import docx
except ImportError:
    docx = None

try:
    import pypdfium2 as pdfium
    from rapidocr_onnxruntime import RapidOCR
except ImportError:
    pdfium = None
    RapidOCR = None

from app.config import settings


def clean_raw_text(text: str) -> str:
    """Nettoie les sauts de ligne excessifs et les espaces inutiles."""
    if not text:
        return ""
    text = re.sub(r"\r\n|\r", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class ContentExtractor:
    """Extracteur unifié avec OCR automatique sur les PDF scannés."""

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = Path(data_dir or settings.DATA_DIR)
        self.extracted_dir = self.data_dir / "extracted"
        self.db_path = self.data_dir / "crawler_state.db"
        self._ocr_engine: Optional[Any] = None

    def _get_ocr_engine(self) -> Optional[Any]:
        if self._ocr_engine is None and RapidOCR is not None:
            self._ocr_engine = RapidOCR()
        return self._ocr_engine

    def extract_text_from_pdf(self, pdf_path: Path, *, use_ocr_fallback: bool = True) -> str:
        if PdfReader is None:
            raise RuntimeError("pypdf n'est pas installé")

        reader = PdfReader(str(pdf_path))
        text_parts: List[str] = []
        for page_idx, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text()
            if page_text and page_text.strip():
                text_parts.append(f"--- Page {page_idx} ---\n{page_text.strip()}")

        extracted = clean_raw_text("\n\n".join(text_parts))
        if not extracted and use_ocr_fallback:
            extracted = self.ocr_pdf_file(pdf_path)
        return extracted

    def ocr_pdf_file(self, pdf_path: Path) -> str:
        if pdfium is None or RapidOCR is None:
            return ""
        ocr_engine = self._get_ocr_engine()
        if ocr_engine is None:
            return ""

        text_parts: List[str] = []
        pdf = pdfium.PdfDocument(str(pdf_path))
        for idx in range(len(pdf)):
            page = pdf[idx]
            image = page.render(scale=2.0).to_pil()
            img_np = np.array(image)
            result, _ = ocr_engine(img_np)
            if result:
                page_text = " ".join([line[1] for line in result if line[1]])
                if page_text.strip():
                    text_parts.append(f"--- Page {idx + 1} ---\n{page_text.strip()}")
        return clean_raw_text("\n\n".join(text_parts))

    @staticmethod
    def extract_text_from_docx(docx_path: Path) -> str:
        if docx is None:
            raise RuntimeError("python-docx n'est pas installé")
        doc = docx.Document(str(docx_path))
        text_parts: List[str] = []
        for p in doc.paragraphs:
            if p.text and p.text.strip():
                text_parts.append(p.text.strip())
        for table in doc.tables:
            for row in table.rows:
                row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_text:
                    text_parts.append(" | ".join(row_text))
        return clean_raw_text("\n\n".join(text_parts))

    @staticmethod
    def extract_text_from_html(html_path: Path) -> str:
        html_content = html_path.read_text(encoding="utf-8", errors="ignore")
        soup = BeautifulSoup(html_content, "lxml")
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "aside"]):
            tag.decompose()
        return clean_raw_text(soup.get_text(separator="\n"))

    def extract_from_file(self, file_path: Path, *, use_ocr_fallback: bool = True) -> str:
        if not file_path.exists():
            raise FileNotFoundError(f"Fichier introuvable : {file_path}")
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            return self.extract_text_from_pdf(file_path, use_ocr_fallback=use_ocr_fallback)
        if ext in (".docx", ".doc"):
            return self.extract_text_from_docx(file_path)
        if ext in (".html", ".htm"):
            return self.extract_text_from_html(file_path)
        return clean_raw_text(file_path.read_text(encoding="utf-8", errors="ignore"))

    def _get_metadata_map(self) -> Dict[str, Dict[str, Any]]:
        metadata_map: Dict[str, Dict[str, Any]] = {}
        if not self.db_path.exists():
            return metadata_map
        with sqlite3.connect(self.db_path) as conn:
            try:
                for local_path, url, filename, size in conn.execute(
                    "SELECT local_path, url, filename, size_bytes FROM downloaded_files"
                ):
                    metadata_map[Path(local_path).name] = {
                        "source_url": url,
                        "original_filename": filename,
                        "size_bytes": size,
                    }
            except Exception:
                pass
        return metadata_map

    def _save_extracted_result(
        self, site: str, category: str, base_name: str, extracted_text: str, meta: Dict[str, Any]
    ) -> None:
        target_dir = self.extracted_dir / site / category
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / f"{base_name}.txt").write_text(extracted_text, encoding="utf-8")
        payload = {
            "site": site,
            "category": category,
            "file_name": base_name,
            "metadata": meta,
            "text_length": len(extracted_text),
            "content": extracted_text,
        }
        (target_dir / f"{base_name}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def extract_all(
        self, *, sites: Optional[List[str]] = None, enable_ocr: bool = True
    ) -> Dict[str, Any]:
        metadata_map = self._get_metadata_map()
        target_sites = [s.lower() for s in sites] if sites else ["iit", "isb"]
        docs_count = 0
        pages_count = 0
        ocr_count = 0
        errors: List[str] = []

        for site in target_sites:
            docs_dir = self.data_dir / site / "documents"
            if docs_dir.exists():
                for doc_file in sorted(docs_dir.iterdir()):
                    if not doc_file.is_file():
                        continue
                    ext = doc_file.suffix.lower()
                    if ext not in (".pdf", ".docx", ".doc", ".txt"):
                        continue
                    meta = metadata_map.get(doc_file.name, {"original_filename": doc_file.name})
                    try:
                        text = self.extract_from_file(doc_file, use_ocr_fallback=False)
                        if not text and ext == ".pdf" and enable_ocr:
                            text = self.ocr_pdf_file(doc_file)
                            if text:
                                ocr_count += 1
                        self._save_extracted_result(site, "documents", doc_file.stem, text, meta)
                        docs_count += 1
                    except Exception as exc:
                        errors.append(f"{doc_file.name}: {exc}")

            pages_dir = self.data_dir / site / "pages"
            if pages_dir.exists():
                for page_file in sorted(pages_dir.iterdir()):
                    if not page_file.is_file() or page_file.suffix.lower() != ".html":
                        continue
                    try:
                        text = self.extract_text_from_html(page_file)
                        self._save_extracted_result(
                            site, "pages", page_file.stem, text, {"source_file": page_file.name}
                        )
                        pages_count += 1
                    except Exception as exc:
                        errors.append(f"{page_file.name}: {exc}")

        return {
            "documents_extracted": docs_count,
            "pages_extracted": pages_count,
            "ocr_processed": ocr_count,
            "errors": errors,
        }
