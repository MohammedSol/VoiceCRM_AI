# docs/sprints/sprint-4.md — Passation Sprint 4 (Voix locale)

**Responsable :** Ahmed Masbah
**Date :** 2026-12-16
**Durée effective :** ~3 journées

---

## Ce qui est fait

### 1. Service Voice — STT (Speech-to-Text) avec Faster-Whisper

**Fichiers :**
- `services/voice/app/stt.py` — `WhisperTranscriber` avec chargement paresseux
- `services/voice/app/config.py` — configuration `WHISPER_MODEL`, `WHISPER_DEVICE`, `WHISPER_COMPUTE_TYPE`
- Modèle par défaut : `small.en` (meilleure qualité que `base.en`, toujours CPU int8)

**Anti-hallucination configuré :**
```python
condition_on_previous_text=False
temperature=0.0
repetition_penalty=1.5
no_repeat_ngram_size=5
hallucination_silence_threshold=0.8
```

**Testé avec audio réel (5 min)** : élimine les répétitions "the the the" observées avec `base.en`.

### 2. Service Voice — TTS (Text-to-Speech) avec Piper

**Fichiers :**
- `services/voice/app/tts.py` — `PiperSynthesizer` avec chargement paresseux
- Voix par défaut : `en_US-lessac-medium` (téléchargée au build Docker)

**Sortie :** WAV 22050 Hz, mono, 16-bit.

### 3. API Voice FastAPI

**Fichiers :**
- `services/voice/app/main.py` — endpoints :
  - `GET /health`
  - `POST /v1/voice/transcribe` → `{text, language, duration_ms, processing_ms}`
  - `POST /v1/voice/synthesize` → audio WAV + headers metadata

**Limites configurables via env :**
- `VOICE_MAX_AUDIO_BYTES=10485760` (10 MB)
- `VOICE_MAX_AUDIO_DURATION_SECONDS=600` (10 min)
- `VOICE_TRANSCRIPTION_TIMEOUT_SECONDS=300` (5 min)
- `PIPER_MAX_TEXT_LENGTH=5000`
- `PIPER_SYNTHESIS_TIMEOUT_SECONDS=30`

### 4. Orchestrateur Vocal

**Fichier :** `services/voice/app/voice_orchestrator.py`

**Pipeline complet :** Audio → STT → Intent → Backend workflow → TTS → Audio

**Gestion de session :** `VoiceSession` avec état (opportunité sélectionnée, action en attente)

**Intents supportés :**
- Recherche (`find`, `search`, `look for`)
- Sélection (`select`, `choose`, `pick`, numéro)
- Modification montant (`amount`, `change`, `update`)
- Création (`create`, `new opportunity`)
- Confirmation (`yes`, `confirm`, `ok`, `proceed`)
- Annulation (`no`, `cancel`, `stop`)

**Intégration backend :** Appelle `/v1/sessions`, `/v1/sessions/{id}/actions/prepare`, `/v1/actions/{id}/confirm`, `/v1/actions/{id}/cancel`

### 5. Endpoint unifié Backend `/v1/voice/turn`

**Fichier :** `services/backend/app/api/v1/router.py`

**Flux :**
1. Reçoit fichier audio (`multipart/form-data`)
2. Proxy vers `voice:8003/v1/voice/transcribe`
3. Traite l'intention (version simplifiée pour Sprint 4)
4. Proxy vers `voice:8003/v1/voice/synthesize`
5. Retourne WAV + headers metadata (`X-Transcription-Text`, `X-Business-Status`, etc.)

### 6. Docker Compose — Service Voice

**Ajout dans `docker-compose.yml` :**
```yaml
voice:
  build:
    context: .
    dockerfile: services/voice/Dockerfile
  environment:
    WHISPER_MODEL: ${WHISPER_MODEL:-small.en}
    WHISPER_DEVICE: ${WHISPER_DEVICE:-cpu}
    WHISPER_COMPUTE_TYPE: ${WHISPER_COMPUTE_TYPE:-int8}
    VOICE_MAX_AUDIO_DURATION_SECONDS: ${VOICE_MAX_AUDIO_DURATION_SECONDS:-600}
    VOICE_TRANSCRIPTION_TIMEOUT_SECONDS: ${VOICE_TRANSCRIPTION_TIMEOUT_SECONDS:-300}
    PIPER_VOICE: ${PIPER_VOICE:-en_US-lessac-medium}
    PIPER_MODEL_DIR: /app/piper_models
  depends_on:
    backend:
      condition: service_healthy
  healthcheck:
    test: ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://localhost:8003/health')\""]
    interval: 15s
    timeout: 10s
    retries: 5
    start_period: 60s
  # Port 8003 INTERNE uniquement — backend proxy /v1/voice/turn
```

### 7. Dockerfile Voice — Multi-stage avec modèles Piper

**Téléchargement au build :**
```dockerfile
RUN mkdir -p /app/piper_models && \
    pip install --no-cache-dir piper-tts && \
    python -m piper.download_voices en_US-lessac-medium --output-dir /app/piper_models && \
    pip uninstall -y piper-tts
```

### 8. Tests

**Voice (13 tests) :**
- `test_voice_api.py` : 4 tests contrat (transcription, rejet audio corrompu, silence, limite durée)
- `test_stt.py` : 1 test options anti-hallucination
- `test_tts.py` : 3 tests contrat (synthèse, rejet vide, rejet trop long)
- `test_orchestrator.py` : 5 tests unitaires (session, intent detection, extraction montant)

**Backend (10 tests existants + intégration voice) :** tous verts.

### 9. Qualité code

- **Ruff** : 0 erreur (backend + voice)
- **Mypy** : 0 erreur (backend + voice)
- **Pre-commit** : gitleaks, ruff, ruff-format, mypy

### 10. CI GitHub Actions mise à jour

**`.github/workflows/ci.yml` :**
- Job `lint-and-test-voice` ajouté
- Build image `voicecrm-voice:ci` ajouté
- Déclenché sur branches `main` et `sprint-4-*`

---

## Comment lancer les tests

```bash
# Voice service
cd services/voice
uv run pytest tests/ -v
uv run ruff check app/ tests/
uv run ruff format --check app/ tests/
uv run mypy app/

# Backend
cd services/backend
uv run pytest tests/ -v
uv run ruff check app/ tests/
uv run ruff format --check app/ tests/
uv run mypy app/

# Windows (PowerShell)
.\scripts\test.ps1
.\scripts\lint.ps1
```

---

## Démo voix complète (nécessite Docker Desktop)

```powershell
# 1. Démarrer Docker Desktop
# 2. Build et up
.\scripts\up.ps1

# 3. Vérifier healthchecks
curl http://localhost:8010/health        # backend (port 8010 mappé)
# voice n'est PAS exposé (interne) : test via backend proxy
curl -X POST -F "file=@test.wav" http://localhost:8010/v1/voice/turn?session_id=<uuid> --output response.wav

# 4. Écouter response.wav
```

---

## Décisions prises

| Décision | Raison |
|----------|--------|
| `small.en` au lieu de `base.en` | Qualité bien supérieure sur audio réel 5 min, élimine hallucinations |
| Piper `en_US-lessac-medium` | Voix naturelle, modèle ~50 MB, téléchargement build-time |
| Port voice 8003 interne seulement | Sécurité : seul le backend accède au STT/TTS, pas d'exposition externe |
| Timeout transcription 300s | Audio jusqu'à 10 min (600s) possible |
| Limite audio 600s (10 min) | Sprint 4 requirement : gérer appels longs |
| `av<19` dans pyproject.toml | PyAV 19.1.0 incompatible avec faster-whisper `metadata_errors` |

---

## Problèmes connus

1. **Docker Desktop requis** pour build/test complet. Le code compile et tests passent en local sans Docker.
2. **Modèles Piper** : téléchargés au build Docker (prend ~2 min). Pas de cache Docker Hub pour ce layer.
3. **Intent detection simplifiée** dans `_process_voice_intent` (backend) : version minimale pour Sprint 4. L'orchestrateur complet est dans `voice_orchestrator.py` et sera branché au Sprint 6+.
4. **Pas de HTTPS/Caddy** pour chiffrement flux (Sprint 5 requirement) — à faire Sprint 6+.
5. **Pas de chiffrement transcriptions en base** (`packages/security`) — à faire Sprint 6+.
6. **WER (Word Error Rate) non mesuré** — dataset `mlops/datasets/` à créer + script évaluation `jiwer`.

---

## Pour le Sprint 5/6 (prochain responsable)

1. **Lire ce fichier** et lancer `.\scripts\test.ps1` → doit afficher `33 passed` (20 backend + 13 voice)
2. **Démarrer Docker Desktop**, `.\scripts\up.ps1` → vérifier 5 services healthy (db, backend, mlflow, frontend, voice)
3. **Brancher l'orchestrateur complet** : remplacer `_process_voice_intent` simplifié par appel à `VoiceOrchestrator.process_audio()`
4. **Ajouter Caddy/Traefik** pour HTTPS local (certificat dev) — requirement Sprint 5 sécurité
5. **Implémenter `packages/security`** : chiffrement AES-256-GCM transcriptions, masquage PII logs (Presidio)
6. **Créer dataset évaluation WER** : 20+ enregistrements FR/EN avec noms entreprises, script `jiwer` + MLflow logging
7. **Écrire modèle de menace** dans `docs/` : ce qui est protégé, contre qui, périmètre
8. **Tag Git** : `sprint-4-ok` quand tout vert + démo 5 min faite