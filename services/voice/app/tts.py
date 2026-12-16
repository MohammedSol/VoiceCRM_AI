"""Piper text-to-speech synthesis with one engine instance per process."""

import logging
import wave
from pathlib import Path
from threading import Lock
from typing import Any, Protocol


class SynthesisError(RuntimeError):
    """A synthesis failed after the text was validated."""


class SynthesisUnavailableError(SynthesisError):
    """The local Piper voice model cannot be loaded."""


class Synthesizer(Protocol):
    def synthesize(self, text: str) -> bytes:
        """Return WAV audio bytes."""


logger = logging.getLogger("uvicorn.error")


class PiperSynthesizer:
    """Lazy Piper wrapper; loading happens once on first use."""

    def __init__(
        self,
        voice: str,
        model_dir: Path,
    ) -> None:
        self._voice = voice
        self._model_dir = model_dir
        self._engine: Any | None = None
        self._engine_lock = Lock()

    def synthesize(self, text: str) -> bytes:
        engine = self._get_engine()
        try:
            import io

            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav_file:
                engine.synthesize(text, wav_file)
            return buffer.getvalue()
        except Exception as error:
            logger.exception("Piper synthesis failed")
            raise SynthesisError("Piper could not synthesize the text") from error

    def _get_engine(self) -> Any:
        if self._engine is not None:
            return self._engine
        with self._engine_lock:
            if self._engine is None:
                try:
                    from piper import PiperVoice

                    model_path = self._model_dir / f"{self._voice}.onnx"
                    config_path = self._model_dir / f"{self._voice}.onnx.json"
                    if not model_path.exists() or not config_path.exists():
                        raise SynthesisUnavailableError(
                            f"Piper voice '{self._voice}' not found in "
                            f"{self._model_dir}"
                        )
                    self._engine = PiperVoice.load(
                        model_path=model_path,
                        config_path=config_path,
                    )
                except SynthesisUnavailableError:
                    raise
                except Exception as error:
                    logger.exception("Piper model loading failed")
                    raise SynthesisUnavailableError(
                        "The Piper voice model is unavailable"
                    ) from error
        return self._engine
