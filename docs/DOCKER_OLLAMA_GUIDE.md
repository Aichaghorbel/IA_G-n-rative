# Guide Docker Ollama — Modèle `qwen2.5:7b`

Ce guide explique le fonctionnement de la conteneurisation d'**Ollama** avec le modèle **`qwen2.5:7b`** dans `SmartCampus/docker-compose.yml`.

---

## 1. Services Docker ajoutés

Dans `SmartCampus/docker-compose.yml`, deux services assurent le déploiement complet du LLM :

1. **`ollama` (`smartcampus-ollama`)**
   - Image officielle : `ollama/ollama:latest`
   - Port exposé : `11434:11434` (API compatible OpenAI sur `http://ollama:11434/v1` dans le réseau Docker et `http://localhost:11434/v1` depuis l'hôte)
   - Volume persistant : `ollama_data:/root/.ollama` (évite de re-télécharger les poids ~4.7 Go à chaque redémarrage)
   - Politique mémoire : `OLLAMA_KEEP_ALIVE=24h` pour garder le modèle chargé en mémoire entre les requêtes
   - `healthcheck` : `ollama list` toutes les 10s

2. **`ollama-init` (`smartcampus-ollama-init`)**
   - Conteneur d'initialisation (`restart: "no"`) qui attend que `ollama` soit `healthy`, puis exécute automatiquement :
     ```sh
     ollama pull "${LLM_MODEL:-qwen2.5:7b}"
     ```
   - Ainsi, le modèle `qwen2.5:7b` est téléchargé automatiquement dès le premier `docker compose up -d`.

3. **Connexion avec `backend` (`smartcampus-backend`)**
   - Le backend reçoit automatiquement les variables :
     - `LLM_PROVIDER=ollama`
     - `LLM_API_BASE=http://ollama:11434/v1`
     - `LLM_MODEL=qwen2.5:7b`
     - `LLM_TIMEOUT_SECONDS=30`
     - `LLM_CONNECT_TIMEOUT_SECONDS=5`
     - `LLM_TEMPERATURE=0.3`
     - `LLM_MAX_TOKENS=700`
     - `LLM_CONTEXT_WINDOW_MESSAGES=12`
   - Le backend démarre sans attendre la fin du téléchargement de 4.7 Go afin de garder l'API et Swagger UI immédiatement accessibles ; tant que `qwen2.5:7b` n'est pas encore prêt, `GET /api/v1/llm/health` indique `status: "degraded"` (`model_available: false`).

---

## 2. Commandes de démarrage et vérification

Depuis `SmartCampus/` :

```powershell
# Démarrer toute la stack (Postgres, Redis, Backend, pgAdmin, Ollama + téléchargement qwen2.5:7b)
docker compose up -d --build

# Suivre la progression du téléchargement du modèle qwen2.5:7b
docker compose logs -f ollama-init

# Vérifier les modèles installés dans le conteneur Ollama
docker compose exec ollama ollama list

# Tester directement l'API Ollama depuis le conteneur ou l'hôte
Invoke-RestMethod http://localhost:11434/api/tags
```

### Initialisation de la base (premier démarrage)
```powershell
docker compose exec backend python scripts/seed_demo_data.py
```

---

## 3. Activation GPU NVIDIA (optionnelle)

Si vous disposez d'un GPU NVIDIA avec `nvidia-container-toolkit`, vous pouvez ajouter sous le service `ollama` dans `docker-compose.yml` :

```yaml
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
```

> **Note CPU (sans GPU) :** `qwen2.5:7b` nécessite environ 6–8 Go de RAM disponible sur Docker Desktop. Si l'inférence CPU dépasse 30s sur les premières requêtes à froid, augmentez `LLM_TIMEOUT_SECONDS=90` dans `.env` puis redémarrez `backend` (`docker compose restart backend`).

---

## 4. Dépannage rapide

| Symptôme | Cause probable | Solution |
| :--- | :--- | :--- |
| `GET /api/v1/llm/health` renvoie `status: "degraded"` | `ollama-init` télécharge encore `qwen2.5:7b` | Suivre `docker compose logs -f ollama-init` ou lancer `docker compose exec ollama ollama pull qwen2.5:7b`. |
| `POST /api/v1/llm/chat` renvoie `503 LLM_003` | Conteneur `smartcampus-ollama` arrêté ou port 11434 bloqué | Vérifier `docker compose ps` et `docker compose up -d ollama`. |
| `POST /api/v1/llm/chat` renvoie `504 LLM_002` | Première inférence CPU lente (> 30s) | Augmenter `LLM_TIMEOUT_SECONDS=90` dans `.env` et redémarrer `backend`. |
