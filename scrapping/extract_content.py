import os
import re
import json
import sqlite3
from pathlib import Path

# Packages required for extraction (pypdf, python-docx, beautifulsoup4)
try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

try:
    import docx
except ImportError:
    docx = None

from bs4 import BeautifulSoup


# Configuration des chemins
BASE_DATA_DIR = Path("data")
EXTRACTED_DIR = BASE_DATA_DIR / "extracted"
DB_PATH = BASE_DATA_DIR / "crawler_state.db"


def clean_text(text: str) -> str:
    """Nettoie les sauts de lignes excessifs et les espaces inutiles."""
    if not text:
        return ""
    text = re.sub(r'\r\n|\r', '\n', text)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def extract_text_from_pdf(pdf_path: Path) -> str:
    """Extrait le texte brut de chaque page d'un fichier PDF."""
    if PdfReader is None:
        return "[ERREUR] pypdf n'est pas installé. Lancez: pip install pypdf"
    
    text_parts = []
    try:
        reader = PdfReader(str(pdf_path))
        for page_idx, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text()
            if page_text and page_text.strip():
                text_parts.append(f"--- Page {page_idx} ---\n{page_text.strip()}")
    except Exception as e:
        return f"[ERREUR lors de l'extraction PDF: {e}]"
    
    return clean_text("\n\n".join(text_parts))


def extract_text_from_docx(docx_path: Path) -> str:
    """Extrait le texte des paragraphes et tableaux d'un fichier Word (.docx)."""
    if docx is None:
        return "[ERREUR] python-docx n'est pas installé. Lancez: pip install python-docx"
    
    text_parts = []
    try:
        doc = docx.Document(str(docx_path))
        for p in doc.paragraphs:
            if p.text and p.text.strip():
                text_parts.append(p.text.strip())
        
        # Extraction du contenu des tableaux s'il y en a
        for table in doc.tables:
            for row in table.rows:
                row_text = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if row_text:
                    text_parts.append(" | ".join(row_text))
    except Exception as e:
        return f"[ERREUR lors de l'extraction DOCX: {e}]"
    
    return clean_text("\n\n".join(text_parts))


def extract_text_from_html(html_path: Path) -> str:
    """Nettoie le HTML et récupère le contenu textuel principal sans scripts ni menus."""
    try:
        html_content = html_path.read_text(encoding="utf-8", errors="ignore")
        soup = BeautifulSoup(html_content, "lxml")

        # Supprimer les balises indésirables (menus, footer, javascript, css, etc.)
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "aside"]):
            tag.decompose()

        # Extraire le texte propre
        text = soup.get_text(separator="\n")
        return clean_text(text)
    except Exception as e:
        return f"[ERREUR lors de l'extraction HTML: {e}]"


def get_metadata_from_db():
    """Récupère les URLs sources et noms de fichiers depuis la base SQLite."""
    metadata_map = {}
    if not DB_PATH.exists():
        return metadata_map

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    try:
        cur.execute("SELECT local_path, url, filename, size_bytes FROM downloaded_files")
        for row in cur.fetchall():
            local_path, url, filename, size = row
            metadata_map[Path(local_path).name] = {
                "source_url": url,
                "original_filename": filename,
                "size_bytes": size
            }
    except Exception:
        pass
    finally:
        conn.close()

    return metadata_map


def save_extracted_result(site: str, category: str, base_name: str, extracted_text: str, meta: dict):
    """Sauvegarde à la fois en fichier .txt lisible et en .json structuré avec métadonnées."""
    target_dir = EXTRACTED_DIR / site / category
    target_dir.mkdir(parents=True, exist_ok=True)

    # 1. Sauvegarde en fichier TXT (lecture directe)
    txt_path = target_dir / f"{base_name}.txt"
    txt_path.write_text(extracted_text, encoding="utf-8")

    # 2. Sauvegarde en fichier JSON (données structurées avec contexte)
    json_path = target_dir / f"{base_name}.json"
    payload = {
        "site": site,
        "category": category,
        "file_name": base_name,
        "metadata": meta,
        "text_length": len(extracted_text),
        "content": extracted_text
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def process_all():
    """Parcourt tous les documents et pages sans faire d'embedding ni de chunking."""
    metadata_map = get_metadata_from_db()
    sites = ["iit", "isb"]

    print("==================================================")
    print("DÉMARRAGE DE L'EXTRACTION DE CONTENU (DOCS & HTML)")
    print("==================================================")

    for site in sites:
        # --- 1. Traitement des Documents (PDF, DOCX) ---
        docs_dir = BASE_DATA_DIR / site / "documents"
        if docs_dir.exists():
            for doc_file in docs_dir.iterdir():
                if not doc_file.is_file():
                    continue

                ext = doc_file.suffix.lower()
                meta = metadata_map.get(doc_file.name, {"original_filename": doc_file.name})

                if ext == ".pdf":
                    print(f"[{site.upper()}] Extraction PDF : {doc_file.name}")
                    extracted = extract_text_from_pdf(doc_file)
                    save_extracted_result(site, "documents", doc_file.stem, extracted, meta)

                elif ext in [".docx", ".doc"]:
                    print(f"[{site.upper()}] Extraction Word : {doc_file.name}")
                    extracted = extract_text_from_docx(doc_file)
                    save_extracted_result(site, "documents", doc_file.stem, extracted, meta)

        # --- 2. Traitement des Pages HTML ---
        pages_dir = BASE_DATA_DIR / site / "pages"
        if pages_dir.exists():
            for page_file in pages_dir.iterdir():
                if not page_file.is_file() or page_file.suffix.lower() != ".html":
                    continue

                print(f"[{site.upper()}] Nettoyage Page HTML : {page_file.name}")
                extracted = extract_text_from_html(page_file)
                meta = {"source_file": page_file.name}
                save_extracted_result(site, "pages", page_file.stem, extracted, meta)

    print("\n[SUCCÈS] Toute l'extraction est sauvegardée dans : data/extracted/")


if __name__ == "__main__":
    # Ce script extrait le contenu et sauvegarde les fichiers propres sans chunking ni embedding.
    process_all()
