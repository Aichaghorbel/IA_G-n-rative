import os
import re
import json
import unicodedata
from pathlib import Path

EXTRACTED_DIR = Path("data/extracted")
NORMALIZED_DIR = Path("data/normalized")
DB_STATE_PATH = Path("data/crawler_state.db")

def detect_language(text: str) -> str:
    """Détecte la langue principale (fr, en, ar) basée sur les caractères et fréquences de mots."""
    if not text:
        return "unknown"
    
    # Présence de caractères arabes
    arabic_chars = re.findall(r'[\u0600-\u06FF]', text)
    if len(arabic_chars) > len(text) * 0.15:
        return "ar"
    
    # Mots-clés fréquents français vs anglais
    text_lower = text.lower()
    fr_words = [" le ", " la ", " les ", " des ", " pour ", " avec ", " dans ", " et ", " est ", " une ", " un ", " formation ", " université ", " licence ", " master ", " etudiant "]
    en_words = [" the ", " and ", " for ", " with ", " in ", " is ", " a ", " an ", " student ", " degree ", " business ", " university ", " course "]
    
    fr_score = sum(text_lower.count(w) for w in fr_words)
    en_score = sum(text_lower.count(w) for w in en_words)
    
    if fr_score > en_score:
        return "fr"
    elif en_score > fr_score:
        return "en"
    return "fr"  # Langue par défaut pour IIT / ISB

def classify_document(title: str, text: str, category: str) -> str:
    """Catégorise le document selon son contenu et son titre."""
    combined = f"{title} {text[:1500]}".lower()
    
    if any(k in combined for k in ["plan d'étude", "plan_etude", "programme d'études", "semestre", "matière", "crédit", "volume horaire"]):
        return "Plan d'études / Syllabus"
    elif any(k in combined for k in ["règlement intérieur", "reglement interieur", "discipline", "assiduité"]):
        return "Règlement intérieur / Administratif"
    elif any(k in combined for k in ["admission", "inscription", "candidature", "critères d'admission", "application form", "dossier"]):
        return "Admission & Inscription"
    elif any(k in combined for k in ["licence", "master", "mba", "cycle ingénieur", "msc", "diplôme", "filière", "génie"]):
        return "Formation & Programmes"
    elif any(k in combined for k in ["qualité", "politique qualité", "accréditation", "iacbe", "certification"]):
        return "Qualité & Accréditations"
    elif any(k in combined for k in ["appel à manifestation", "projet", "partenariat", "erasmus", "international"]):
        return "Projets & International"
    elif category == "pages":
        return "Page Web Institutionnelle"
    return "Autre / Général"

def clean_and_normalize_text(raw_text: str) -> str:
    """Supprime les artefacts, en-têtes répétitifs, sauts de lignes et normalise Unicode."""
    if not raw_text:
        return ""
    
    # 1. Normalisation Unicode NFKC (accents, ligatures comme 'œ', 'fi')
    text = unicodedata.normalize('NFKC', raw_text)
    
    # 2. Supprimer les balises de pagination du scraper "--- Page X ---"
    text = re.sub(r'---\s*Page\s+\d+\s*---', '', text, flags=re.IGNORECASE)
    
    # 3. Supprimer les lignes récurrentes "Page X/Y" ou "Page X sur Y"
    text = re.sub(r'(?i)\bpage\s*:\s*\d+\s*/\s*\d+\b', '', text)
    text = re.sub(r'(?i)\bpage\s+\d+\s+(?:sur|of|\/)\s+\d+\b', '', text)
    
    # 4. Rétablir les mots coupés par un tiret en fin de ligne (ex: infor- matique -> informatique)
    text = re.sub(r'(\b\w+)-\s*\n\s*(\w+\b)', r'\1\2', text)
    
    # 5. Normalisation des sauts de ligne et espaces
    text = re.sub(r'\r\n|\r', '\n', text)
    text = re.sub(r'[ \t]+', ' ', text)
    
    # 6. Éliminer les lignes vides excessives (conserver au max 2 retours à la ligne)
    lines = [line.strip() for line in text.split('\n')]
    cleaned_lines = []
    prev_empty = False
    for line in lines:
        if line:
            cleaned_lines.append(line)
            prev_empty = False
        elif not prev_empty:
            cleaned_lines.append("")
            prev_empty = True
            
    return "\n".join(cleaned_lines).strip()

def run_normalization():
    NORMALIZED_DIR.mkdir(parents=True, exist_ok=True)
    all_normalized_items = []
    
    json_files = list(EXTRACTED_DIR.rglob("*.json"))
    print(f"[*] Traitement et normalisation de {len(json_files)} fichiers extraits...")
    
    for fpath in json_files:
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"[!] Erreur lecture {fpath.name}: {e}")
            continue

        site = data.get("site", "unknown").upper()
        category = data.get("category", "documents")
        meta = data.get("metadata", {}) or {}
        raw_content = data.get("content", "")
        
        # Nettoyage
        cleaned_content = clean_and_normalize_text(raw_content)
        
        # Titre représentatif
        orig_filename = meta.get("original_filename", fpath.stem)
        title = orig_filename.replace("_", " ").replace("-", " ")
        if title.lower().endswith(".pdf") or title.lower().endswith(".docx"):
            title = Path(title).stem

        # Métadonnées normalisées
        lang = detect_language(cleaned_content)
        doc_type = classify_document(title, cleaned_content, category)
        
        normalized_record = {
            "id": f"{site.lower()}_{fpath.stem}",
            "institution": site,
            "category": category,
            "document_type": doc_type,
            "title": title,
            "language": lang,
            "original_filename": orig_filename,
            "source_url": meta.get("source_url", ""),
            "original_size_bytes": meta.get("size_bytes", 0),
            "clean_char_count": len(cleaned_content),
            "content": cleaned_content
        }
        
        # Sauvegarde individuelle par document sous format JSON
        site_out_dir = NORMALIZED_DIR / site.lower() / category
        site_out_dir.mkdir(parents=True, exist_ok=True)
        out_json_path = site_out_dir / f"{fpath.stem}.json"
        
        with open(out_json_path, "w", encoding="utf-8") as out_f:
            json.dump(normalized_record, out_f, ensure_ascii=False, indent=2)
            
        all_normalized_items.append(normalized_record)

    # Sauvegarde consolidée (un seul fichier JSON pour tout le corpus)
    consolidated_file = NORMALIZED_DIR / "smartcampus_corpus.json"
    with open(consolidated_file, "w", encoding="utf-8") as cf:
        json.dump(all_normalized_items, cf, ensure_ascii=False, indent=2)
        
    print(f"\n[SUCCÈS] Normalisation terminée !")
    print(f" -> {len(all_normalized_items)} fichiers JSON nettoyés dans : {NORMALIZED_DIR}")
    print(f" -> Fichier corpus global généré : {consolidated_file}")

if __name__ == "__main__":
    run_normalization()
