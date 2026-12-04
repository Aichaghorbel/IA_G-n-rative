import json
from pathlib import Path
import numpy as np
from sentence_transformers import SentenceTransformer

# Configuration des chemins
CHUNKS_FILE = Path("data/chunks/smartcampus_chunks.json")
EMBEDDINGS_DIR = Path("data/embeddings")
OUTPUT_JSON_FILE = EMBEDDINGS_DIR / "smartcampus_embeddings.json"
OUTPUT_NPY_FILE = EMBEDDINGS_DIR / "embeddings_matrix.npy"

# Modèle multilingue très performant en français et en anglais (léger et local)
MODEL_NAME = "intfloat/multilingual-e5-small"
BATCH_SIZE = 32


def generate_embeddings():
    if not CHUNKS_FILE.exists():
        print(f"[!] Fichier introuvable : {CHUNKS_FILE}")
        return

    EMBEDDINGS_DIR.mkdir(parents=True, exist_ok=True)

    print(f"[*] Chargement des chunks depuis {CHUNKS_FILE}...")
    with open(CHUNKS_FILE, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    if not chunks:
        print("[!] Aucun chunk trouvé.")
        return

    print(f"[+] {len(chunks)} chunks chargés.")
    print(f"[*] Chargement du modèle d'embedding : {MODEL_NAME}...")
    model = SentenceTransformer(MODEL_NAME)

    # Les modèles E5 utilisent le préfixe "passage: " pour les documents
    # (et "query: " plus tard pour les questions utilisateurs)
    texts_to_encode = [f"passage: {chunk['text']}" for chunk in chunks]

    print("[*] Génération des embeddings en cours...")
    embeddings = model.encode(
        texts_to_encode,
        batch_size=BATCH_SIZE,
        show_progress_bar=True,
        normalize_embeddings=True,  # Normalisation L2 pour la similarité cosinus
    )

    # Sauvegarde de la matrice NumPy (rapide pour FAISS ou recherche vectorielle)
    np.save(OUTPUT_NPY_FILE, embeddings)

    # Association de chaque embedding avec son passage et ses métadonnées de source
    enriched_chunks = []
    for chunk, vector in zip(chunks, embeddings):
        record = dict(chunk)
        record["embedding_model"] = MODEL_NAME
        record["embedding_dim"] = len(vector)
        record["embedding"] = vector.tolist()
        enriched_chunks.append(record)

    with open(OUTPUT_JSON_FILE, "w", encoding="utf-8") as f:
        json.dump(enriched_chunks, f, ensure_ascii=False)

    print("\n==================================================")
    print("GÉNÉRATION DES EMBEDDINGS TERMINÉE")
    print("==================================================")
    print(f"-> Modèle utilisé       : {MODEL_NAME}")
    print(f"-> Nombre de passages   : {len(enriched_chunks)}")
    print(f"-> Dimension vecteur    : {embeddings.shape[1]}")
    print(f"-> Fichier JSON complet : {OUTPUT_JSON_FILE}")
    print(f"-> Matrice NumPy        : {OUTPUT_NPY_FILE}")


if __name__ == "__main__":
    generate_embeddings()
