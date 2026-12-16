"""Whisper transcription with one model instance per process."""

import logging
from pathlib import Path
from threading import Lock
from typing import Any, Protocol

logger = logging.getLogger("uvicorn.error")


class TranscriptionError(RuntimeError):
    """A transcription failed after the audio was validated."""


class Transcriber(Protocol):
    def transcribe(self, path: Path) -> tuple[str, str]:
        """Return the text and detected language."""


class TranscriberUnavailableError(TranscriptionError):
    """The local speech model cannot be loaded."""


class WhisperTranscriber:
    """Lazy Faster-Whisper wrapper; loading happens once on first use."""

    def __init__(self, model_size: str, device: str, compute_type: str) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._model: Any | None = None
        self._model_lock = Lock()

    def transcribe(self, path: Path) -> tuple[str, str]:
        model = self._get_model()
        try:
            segments, info = model.transcribe(
                str(path),
                language="en",
                beam_size=5,
                temperature=0.0,
                condition_on_previous_text=False,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                repetition_penalty=1.5,
                no_repeat_ngram_size=5,
                hallucination_silence_threshold=0.8,
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
            return text, str(info.language or "en")
        except Exception as error:
            logger.exception("Whisper transcription failed")
            raise TranscriptionError(
                "Whisper could not transcribe the audio"
            ) from error

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._model_lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel

                    self._model = WhisperModel(
                        self._model_size,
                        device=self._device,
                        compute_type=self._compute_type,
                    )
                except Exception as error:
                    logger.exception("Whisper model loading failed")
                    raise TranscriberUnavailableError(
                        "The Whisper model is unavailable"
                    ) from error
        return self._model
