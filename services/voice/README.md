# Service voix — transcription STT

Le service expose une transcription locale avec Faster-Whisper. Le modèle est chargé
au premier appel puis réutilisé par le processus.

## Lancer localement

```powershell
uv sync
uv run python -m app
```

Le service écoute sur `http://localhost:8003`.

## Vérifier la disponibilité

```powershell
Invoke-WebRequest http://localhost:8003/health
```

## Transcrire un fichier

```powershell
curl.exe -F "file=@tests/fixtures/audio/command.wav" `
  http://localhost:8003/v1/voice/transcribe
```

Formats attendus : WAV, WebM/Opus ou MP3 décodables par FFmpeg. Les fichiers sont
limités à 10 Mo et 5 minutes par défaut. Ces limites et le modèle peuvent être
modifiés avec `VOICE_MAX_AUDIO_BYTES`, `VOICE_MAX_AUDIO_DURATION_SECONDS` et
`WHISPER_MODEL`.

## Tests

```powershell
uv run pytest -q
uv run ruff check .
```

Les tests automatisés utilisent un moteur simulé. Le premier appel réel télécharge
le modèle Whisper configuré (`base.en` par défaut) ; ce modèle ne doit pas être
versionné dans Git. Pour améliorer la précision sur des voix difficiles, tester
`WHISPER_MODEL=small.en` ; le modèle est plus lent et plus lourd que `base.en`.
La transcription désactive la réutilisation du contexte précédent et applique un
VAD renforcé afin de limiter les répétitions sur les silences et les longs audios.
