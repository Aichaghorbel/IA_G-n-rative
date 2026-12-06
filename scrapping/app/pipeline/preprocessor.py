"""Module de normalisation, nettoyage, détection de langue et classification documentaire."""

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import settings


def detect_language(text: str) -> str:
    """Détecte la langue principale (fr, en, ar)."""
    if not text:
        return "fr"
    arabic_chars = re.findall(r"[\u0600-\u06FF]", text)
    if len(arabic_chars) > len(text) * 0.15:
        return "ar"

    text_lower = f" {text.lower()} "
    fr_words = [
        " le ", " la ", " les ", " des ", " pour ", " avec ", " dans ", " et ",
        " est ", " une ", " un ", " formation ", " université ", " licence ", " master ", " etudiant ",
    ]
    en_words = [
        " the ", " and ", " for ", " with ", " in ", " is ", " a ", " an ",
        " student ", " degree ", " business ", " university ", " course ",
    ]
    fr_score = sum(text_lower.count(w) for w in fr_words)
    en_score = sum(text_lower.count(w) for w in en_words)
    if en_score > fr_score:
        return "en"
    return "fr"


def classify_document(title: str, text: str, category: str = "documents") -> str:
    """Catégorise le document selon son contenu et son titre."""
    combined = f"{title} {text[:1500]}".lower()
    if any(k in combined for k in ["plan d'étude", "plan_etude", "programme d'études", "semestre", "matière", "crédit", "volume horaire"]):
        return "Plan d'études / Syllabus"
    if any(k in combined for k in ["règlement intérieur", "reglement interieur", "discipline", "assiduité"]):
        return "Règlement intérieur / Administratif"
    if any(k in combined for k in ["admission", "inscription", "candidature", "critères d'admission", "application form", "dossier"]):
        return "Admission & Inscription"
    if any(k in combined for k in ["licence", "master", "mba", "cycle ingénieur", "msc", "diplôme", "filière", "génie"]):
        return "Formation & Programmes"
    if any(k in combined for k in ["qualité", "politique qualité", "accréditation", "iacbe", "certification"]):
        return "Qualité & Accréditations"
    if any(k in combined for k in ["appel à manifestation", "projet", "partenariat", "erasmus", "international"]):
        return "Projets & International"
    if category == "pages":
        return "Page Web Institutionnelle"
    return "Autre / Général"


def clean_and_normalize_text(raw_text: str) -> str:
    """Supprime les artefacts de pagination, rétablit les mots coupés et normalise Unicode (NFKC)."""
    if not raw_text:
        return ""

    text = unicodedata.normalize("NFKC", raw_text)
    text = re.sub(r"---\s*Page\s+\d+\s*---", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?i)\bpage\s*:\s*\d+\s*/\s*\d+\b", "", text)
    text = re.sub(r"(?i)\bpage\s+\d+\s+(?:sur|of|/)\s+\d+\b", "", text)
    text = re.sub(r"(\b\w+)-\s*\n\s*(\w+\b)", r"\1\2", text)
    text = re.sub(r"\r\n|\r", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)

    lines = [line.strip() for line in text.split("\n")]
    cleaned_lines: List[str] = []
    prev_empty = False
    for line in lines:
        if line:
            cleaned_lines.append(line)
            prev_empty = False
        elif not prev_empty:
            cleaned_lines.append("")
            prev_empty = True

    return "\n".join(cleaned_lines).strip()


class TextPreprocessor:
    """Prétraitement sur le corpus extrait ou sur un document unitaire."""

    def __init__(self, data_dir: Optional[Path] = None):
        self.data_dir = Path(data_dir or settings.DATA_DIR)
        self.extracted_dir = self.data_dir / "extracted"
        self.normalized_dir = self.data_dir / "normalized"

    def normalize_single(
        self,
        *,
        raw_text: str,
        title: str,
        category: str = "documents",
        language: Optional[str] = None,
        document_type: Optional[str] = None,
    ) -> Dict[str, Any]:
        cleaned = clean_and_normalize_text(raw_text)
        lang = language or detect_language(cleaned)
        doc_type = document_type or classify_document(title, cleaned, category)
        return {
            "content": cleaned,
            "clean_char_count": len(cleaned),
            "language": lang,
            "document_type": doc_type,
        }

    def run_corpus_normalization(self) -> Dict[str, Any]:
        self.normalized_dir.mkdir(parents=True, exist_ok=True)
        all_items: List[Dict[str, Any]] = []
        json_files = sorted(self.extracted_dir.rglob("*.json"))

        for fpath in json_files:
            try:
                data = json.loads(fpath.read_text(encoding="utf-8"))
            except Exception:
                continue

            site = data.get("site", "unknown").upper()
            category = data.get("category", "documents")
            meta = data.get("metadata", {}) or {}
            raw_content = data.get("content", "")

            orig_filename = meta.get("original_filename", fpath.stem)
            title = orig_filename.replace("_", " ").replace("-", " ")
            if title.lower().endswith((".pdf", ".docx", ".doc")):
                title = Path(title).stem

            norm = self.normalize_single(raw_text=raw_content, title=title, category=category)
            record = {
                "id": f"{site.lower()}_{fpath.stem}",
                "institution": site,
                "category": category,
                "document_type": norm["document_type"],
                "title": title,
                "language": norm["language"],
                "original_filename": orig_filename,
                "source_url": meta.get("source_url", ""),
                "original_size_bytes": meta.get("size_bytes", 0),
                "clean_char_count": norm["clean_char_count"],
                "content": norm["content"],
            }

            site_out_dir = self.normalized_dir / site.lower() / category
            site_out_dir.mkdir(parents=True, exist_ok=True)
            (site_out_dir / f"{fpath.stem}.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            all_items.append(record)

        consolidated = self.normalized_dir / "smartcampus_corpus.json"
        consolidated.write_text(json.dumps(all_items, ensure_ascii=False, indent=2), encoding="utf-8")
        return {
            "documents_normalized": len(all_items),
            "corpus_file": str(consolidated),
        }
