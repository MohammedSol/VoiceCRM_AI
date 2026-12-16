"""Runtime settings for the voice service."""

import os
from pathlib import Path


class Settings:
    model_size: str = os.getenv("WHISPER_MODEL", "small.en")
    device: str = os.getenv("WHISPER_DEVICE", "cpu")
    compute_type: str = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
    max_audio_bytes: int = int(
        os.getenv("VOICE_MAX_AUDIO_BYTES", str(10 * 1024 * 1024))
    )
    max_audio_duration_seconds: float = float(
        os.getenv("VOICE_MAX_AUDIO_DURATION_SECONDS", "300")
    )
    transcription_timeout_seconds: float = float(
        os.getenv("VOICE_TRANSCRIPTION_TIMEOUT_SECONDS", "300")
    )
    piper_voice: str = os.getenv("PIPER_VOICE", "en_US-lessac-medium")
    piper_model_dir: Path = Path(os.getenv("PIPER_MODEL_DIR", "/app/piper_models"))
    max_text_length: int = int(os.getenv("PIPER_MAX_TEXT_LENGTH", "5000"))
    synthesis_timeout_seconds: float = float(
        os.getenv("PIPER_SYNTHESIS_TIMEOUT_SECONDS", "30")
    )


settings = Settings()
