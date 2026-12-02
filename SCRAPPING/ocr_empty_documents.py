import os
import re
import json
from pathlib import Path
import pypdfium2 as pdfium
import numpy as np
from rapidocr_onnxruntime import RapidOCR

NORMALIZED_DIR = Path("data/normalized")
DOCS_DIR = Path("data/isb/documents")
CORPUS_FILE = NORMALIZED_DIR / "smartcampus_corpus.json"

def ocr_pdf_file(pdf_path: Path, ocr_engine: RapidOCR) -> str:
    """Convertit chaque page du PDF en image haute résolution et extrait le texte avec OCR."""
    print(f"[*] Traitement OCR de : {pdf_path.name}")
    text_parts = []
    
    try:
        pdf = pdfium.PdfDocument(str(pdf_path))
        num_pages = len(pdf)
        
        for idx in range(num_pages):
            page = pdf[idx]
            # Rendu image à 150 DPI (qualité optimale pour OCR rapide et précis)
            image = page.render(scale=2.0).to_pil()
            img_np = np.array(image)
            
            # Application de l'OCR
            result, elapse = ocr_engine(img_np)
            if result:
                # result est une liste de tuples : (box, text, confidence)
                page_text = " ".join([line[1] for line in result if line[1]])
                if page_text.strip():
                    text_parts.append(f"--- Page {idx + 1} ---\n{page_text.strip()}")
            print(f"    Page {idx + 1}/{num_pages} traitée...")
            
    except Exception as e:
        print(f"[!] Erreur sur {pdf_path.name}: {e}")
        
    full_text = "\n\n".join(text_parts).strip()
    return full_text

def run_ocr_pipeline():
    ocr_engine = RapidOCR()
    
    # 1. Charger le corpus existant
    if not CORPUS_FILE.exists():
        print(f"[!] {CORPUS_FILE} introuvable.")
        return
        
    with open(CORPUS_FILE, "r", encoding="utf-8") as f:
        corpus = json.load(f)
        
    # Identifier les documents sans texte
    empty_records = [d for d in corpus if d.get("clean_char_count", 0) == 0 and d.get("category") == "documents"]
    print(f"[*] Nombre de documents à traiter par OCR : {len(empty_records)}")
    
    from normalize_data import detect_language, classify_document, clean_and_normalize_text
    
    updated_count = 0
    
    for rec in empty_records:
        orig_filename = rec.get("original_filename")
        site = rec.get("institution", "").lower()
        
        # Trouver le fichier dans data/{site}/documents
        matching_files = list(Path(f"data/{site}/documents").glob(f"*{orig_filename}"))
        if not matching_files:
            continue
            
        pdf_path = matching_files[0]
        raw_ocr_text = ocr_pdf_file(pdf_path, ocr_engine)
        
        if not raw_ocr_text:
            print(f"[-] Aucun texte détecté par l'OCR pour {orig_filename}")
            continue
            
        cleaned_text = clean_and_normalize_text(raw_ocr_text)
        lang = detect_language(cleaned_text)
        doc_type = classify_document(rec["title"], cleaned_text, "documents")
        
        # Mettre à jour l'enregistrement dans le corpus
        rec["content"] = cleaned_text
        rec["clean_char_count"] = len(cleaned_text)
        rec["language"] = lang
        rec["document_type"] = doc_type
        
        # Mettre à jour le fichier JSON individuel dans data/normalized/{site}/documents/
        item_id = rec.get("id", "")
        # Extraire le stem
        stem = item_id.replace(f"{site}_", "")
        individual_json = NORMALIZED_DIR / site / "documents" / f"{stem}.json"
        
        if individual_json.exists():
            with open(individual_json, "w", encoding="utf-8") as f_ind:
                json.dump(rec, f_ind, ensure_ascii=False, indent=2)
                
        # Également mettre à jour data/extracted/{site}/documents/{stem}.txt et .json
        extracted_txt = Path(f"data/extracted/{site}/documents/{stem}.txt")
        if extracted_txt.parent.exists():
            extracted_txt.write_text(cleaned_text, encoding="utf-8")
            
        updated_count += 1
        print(f"[+] Succès: {orig_filename} | {len(cleaned_text)} caractères | Langue: {lang} | Type: {doc_type}")
        
    # Sauvegarder le corpus global actualisé
    with open(CORPUS_FILE, "w", encoding="utf-8") as cf:
        json.dump(corpus, cf, ensure_ascii=False, indent=2)
        
    print(f"\n[SUCCÈS] OCR terminé pour {updated_count} documents !")

if __name__ == "__main__":
    run_ocr_pipeline()
