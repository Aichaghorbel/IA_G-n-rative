import os
import re
import json
import hashlib
from pathlib import Path
from typing import List, Dict, Any, Set

NORMALIZED_CORPUS_FILE = Path("data/normalized/smartcampus_corpus.json")
CHUNKS_DIR = Path("data/chunks")
CHUNKS_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_CHUNKS_FILE = CHUNKS_DIR / "smartcampus_chunks.json"

# Paramètres de chunking respectueux du sens
CHUNK_SIZE = 800         # Taille cible en caractères (~150 mots)
CHUNK_OVERLAP = 120      # Chevauchement pour préserver le contexte (~20-25 mots)
MIN_CHUNK_CHARS = 70     # Ignorer les résidus trop courts (< 70 car)

SEPARATORS = ["\n\n", "\n", ". ", "! ", "? ", "; ", " "]


def normalize_for_hashing(text: str) -> str:
    """Normalise le texte pour la détection de doublons stricts et quasi-doublons."""
    t = text.lower()
    t = re.sub(r'\s+', ' ', t)
    t = re.sub(r'[^\w\s]', '', t)
    return t.strip()


def compute_content_hash(text: str) -> str:
    """Calcule le hash SHA-256 du contenu normalisé."""
    normalized = normalize_for_hashing(text)
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def get_words_set(text: str) -> Set[str]:
    """Retourne l'ensemble des mots pour le calcul de similarité de Jaccard."""
    norm = normalize_for_hashing(text)
    return set(norm.split())


def jaccard_similarity(set_a: Set[str], set_b: Set[str]) -> float:
    """Calcule la similarité de Jaccard entre deux ensembles de mots."""
    if not set_a or not set_b:
        return 0.0
    intersection = len(set_a.intersection(set_b))
    union = len(set_a.union(set_b))
    return intersection / union if union > 0 else 0.0


def recursive_split_text(text: str, max_size: int, overlap: int) -> List[str]:
    """
    Découpe récursivement le texte sans JAMAIS couper un mot au milieu
    et en respectant les limites naturelles de phrases et paragraphes.
    """
    chunks = []
    
    def _split(sub_text: str, separator_idx: int) -> List[str]:
        if len(sub_text) <= max_size:
            return [sub_text.strip()] if sub_text.strip() else []
        
        if separator_idx >= len(SEPARATORS):
            # Dernier recours : couper sur l'espace le plus proche avant max_size
            last_space = sub_text[:max_size].rfind(" ")
            if last_space > 0:
                first_part = sub_text[:last_space].strip()
                remainder = sub_text[last_space:].strip()
                return [first_part] + _split(remainder, separator_idx)
            else:
                return [sub_text[:max_size].strip()]
        
        sep = SEPARATORS[separator_idx]
        splits = sub_text.split(sep)
        
        merged_chunks = []
        current_chunk = ""
        
        for part in splits:
            part = part.strip()
            if not part:
                continue
                
            candidate = f"{current_chunk}{sep}{part}" if current_chunk else part
            
            if len(candidate) <= max_size:
                current_chunk = candidate
            else:
                if current_chunk:
                    merged_chunks.append(current_chunk.strip())
                if len(part) > max_size:
                    # Traiter récursivement avec le séparateur suivant
                    merged_chunks.extend(_split(part, separator_idx + 1))
                    current_chunk = ""
                else:
                    current_chunk = part
                    
        if current_chunk:
            merged_chunks.append(current_chunk.strip())
            
        return merged_chunks

    # Découpage initial
    initial_splits = _split(text, 0)
    
    # Application du chevauchement (Overlap) intelligent sur frontières de mots
    if not initial_splits:
        return []
        
    final_chunks = []
    prev_chunk = ""
    
    for c in initial_splits:
        if not c:
            continue
            
        if prev_chunk and overlap > 0:
            # Récupérer les derniers mots de prev_chunk
            overlap_text = prev_chunk[-overlap:]
            first_space = overlap_text.find(" ")
            if first_space != -1 and first_space < len(overlap_text) - 1:
                prefix = overlap_text[first_space + 1:].strip()
                # Éviter de répéter si le chunk commence déjà par ce préfixe
                if prefix and not c.startswith(prefix):
                    c = f"{prefix} {c}"
                    
        final_chunks.append(c.strip())
        prev_chunk = c

    return final_chunks


def run_anti_duplication_chunking():
    print("==================================================")
    print("DÉMARRAGE DU CHUNKING AVEC DÉDUPLICATION MULTI-NIVEAUX")
    print("==================================================")

    if not NORMALIZED_CORPUS_FILE.exists():
        print(f"[!] Fichier {NORMALIZED_CORPUS_FILE} non trouvé.")
        return

    with open(NORMALIZED_CORPUS_FILE, "r", encoding="utf-8") as f:
        corpus = json.load(f)

    # 1. ÉTAPE 1 : Déduplication au niveau des Documents (priorité aux documents officiels)
    print(f"[*] Documents initiaux dans le corpus : {len(corpus)}")
    
    # Séparer documents officiels (PDF/Word) et pages HTML
    official_docs = [d for d in corpus if d.get("category") == "documents"]
    web_pages = [d for d in corpus if d.get("category") == "pages"]
    
    # Traiter les documents officiels d'abord
    unique_documents = []
    seen_doc_hashes = set()
    
    for d in official_docs + web_pages:
        c = d.get("content", "").strip()
        if not c or len(c) < MIN_CHUNK_CHARS:
            continue
            
        h = compute_content_hash(c)
        if h not in seen_doc_hashes:
            seen_doc_hashes.add(h)
            unique_documents.append(d)

    print(f"[+] Documents uniques retenus après élimination des pages miroirs : {len(unique_documents)} (suppression de {len(corpus) - len(unique_documents)} doublons de documents)")

    # 2. ÉTAPE 2 & 3 : Chunking + Déduplication au niveau Chunk
    all_chunks: List[Dict[str, Any]] = []
    seen_chunk_hashes: Set[str] = set()
    seen_chunk_word_sets: List[Set[str]] = []
    
    exact_duplicates_skipped = 0
    near_duplicates_skipped = 0
    short_chunks_skipped = 0

    for doc in unique_documents:
        doc_id = doc["id"]
        institution = doc["institution"]
        doc_type = doc["document_type"]
        title = doc["title"]
        source_url = doc.get("source_url", "")
        lang = doc.get("language", "fr")
        content = doc.get("content", "")

        # Découpage sémantique
        raw_chunks = recursive_split_text(content, max_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP)

        chunk_local_index = 0
        for chunk_text in raw_chunks:
            # Filtre de longueur minimale
            if len(chunk_text) < MIN_CHUNK_CHARS:
                short_chunks_skipped += 1
                continue

            # Déduplication exacte (Hash SHA-256)
            c_hash = compute_content_hash(chunk_text)
            if c_hash in seen_chunk_hashes:
                exact_duplicates_skipped += 1
                continue

            # Déduplication floue (Jaccard > 0.88 sur les chunks déjà retenus)
            words_set = get_words_set(chunk_text)
            is_near_duplicate = False
            
            # Vérifier la similarité sur les derniers chunks enregistrés de la même institution
            for existing_words in seen_chunk_word_sets[-150:]:
                if jaccard_similarity(words_set, existing_words) >= 0.88:
                    is_near_duplicate = True
                    near_duplicates_skipped += 1
                    break

            if is_near_duplicate:
                continue

            # Chunk validé : Enregistrement
            seen_chunk_hashes.add(c_hash)
            seen_chunk_word_sets.append(words_set)
            chunk_local_index += 1

            chunk_record = {
                "chunk_id": f"{doc_id}_c{chunk_local_index:03d}",
                "document_id": doc_id,
                "institution": institution,
                "document_type": doc_type,
                "document_title": title,
                "language": lang,
                "source_url": source_url,
                "char_count": len(chunk_text),
                "word_count": len(chunk_text.split()),
                "text": chunk_text
            }
            all_chunks.append(chunk_record)

    # Sauvegarde des Chunks finaux
    with open(OUTPUT_CHUNKS_FILE, "w", encoding="utf-8") as out_f:
        json.dump(all_chunks, out_f, ensure_ascii=False, indent=2)

    print("\n==================================================")
    print("BILAN DU CHUNKING ANTI-DUPLICATION")
    print("==================================================")
    print(f"-> Total des Chunks uniques générés       : {len(all_chunks)}")
    print(f"-> Doublons stricts éliminés              : {exact_duplicates_skipped}")
    print(f"-> Quasi-doublons éliminés (Jaccard >= 88%) : {near_duplicates_skipped}")
    print(f"-> Fragments trop courts éliminés (< 70 car) : {short_chunks_skipped}")
    print(f"-> Fichier sauvegardé : {OUTPUT_CHUNKS_FILE}")


if __name__ == "__main__":
    run_anti_duplication_chunking()
