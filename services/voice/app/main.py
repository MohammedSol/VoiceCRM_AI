"""FastAPI application for local speech-to-text and text-to-speech."""

from __future__ import annotations

import asyncio
import tempfile
import threading
import time
from pathlib import Path
from typing import Annotated

import anyio
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app.audio_utils import AudioValidationError, inspect_audio
from app.config import settings
from app.stt import (
    Transcriber,
    TranscriberUnavailableError,
    TranscriptionError,
    WhisperTranscriber,
)
from app.tts import (
    PiperSynthesizer,
    SynthesisError,
    SynthesisUnavailableError,
    Synthesizer,
)

_INFERENCE_LOCK = threading.BoundedSemaphore(1)
_SYNTHESIS_LOCK = threading.BoundedSemaphore(1)


class HealthResponse(BaseModel):
    status: str
    version: str


class TranscriptionResponse(BaseModel):
    text: str
    language: str
    duration_ms: int
    processing_ms: int


class SynthesisRequest(BaseModel):
    text: str


class SynthesisResponse(BaseModel):
    audio_format: str = "wav"
    sample_rate_hz: int = 22050
    duration_ms: int
    processing_ms: int


def create_app(
    transcriber: Transcriber | None = None,
    synthesizer: Synthesizer | None = None,
) -> FastAPI:
    application = FastAPI(title="VoiceCRM Voice Service", version="0.1.0")
    application.state.transcriber = transcriber or WhisperTranscriber(
        settings.model_size, settings.device, settings.compute_type
    )
    application.state.synthesizer = synthesizer or PiperSynthesizer(
        settings.piper_voice, settings.piper_model_dir
    )

    @application.get("/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", version="0.1.0")

    @application.post("/v1/voice/transcribe", response_model=TranscriptionResponse)
    async def transcribe(
        request: Request, file: Annotated[UploadFile, File()]
    ) -> TranscriptionResponse:
        content = await file.read(settings.max_audio_bytes + 1)
        await file.close()
        if len(content) > settings.max_audio_bytes:
            raise HTTPException(status_code=413, detail="Audio file is too large")
        if not content:
            raise HTTPException(status_code=400, detail="Audio file is empty")

        suffix = Path(file.filename or "audio.bin").suffix or ".bin"
        started = time.perf_counter()
        with tempfile.TemporaryDirectory(prefix="voicecrm-") as temp_dir:
            audio_path = Path(temp_dir) / f"input{suffix}"
            audio_path.write_bytes(content)
            try:
                audio_info = await anyio.to_thread.run_sync(
                    inspect_audio,
                    audio_path,
                    settings.max_audio_duration_seconds,
                )
            except AudioValidationError as error:
                raise HTTPException(status_code=400, detail=str(error)) from error

            try:
                text, language = await asyncio.wait_for(
                    anyio.to_thread.run_sync(
                        _transcribe_serialized,
                        request.app.state.transcriber,
                        audio_path,
                    ),
                    timeout=settings.transcription_timeout_seconds,
                )
            except TranscriberUnavailableError as error:
                raise HTTPException(
                    status_code=503, detail="Whisper model is unavailable"
                ) from error
            except TimeoutError as error:
                raise HTTPException(
                    status_code=504, detail="Transcription timed out"
                ) from error
            except TranscriptionError as error:
                raise HTTPException(status_code=502, detail=str(error)) from error

        return TranscriptionResponse(
            text=text,
            language=language,
            duration_ms=audio_info.duration_ms,
            processing_ms=round((time.perf_counter() - started) * 1000),
        )

    @application.post("/v1/voice/synthesize", response_class=Response)
    async def synthesize(request: Request, body: SynthesisRequest) -> Response:
        text = body.text
        if not text.strip():
            raise HTTPException(status_code=422, detail="Text must not be empty")
        if len(text) > settings.max_text_length:
            raise HTTPException(
                status_code=413,
                detail=f"Text exceeds {settings.max_text_length} character limit",
            )

        started = time.perf_counter()
        try:
            audio_bytes = await asyncio.wait_for(
                anyio.to_thread.run_sync(
                    _synthesize_serialized,
                    request.app.state.synthesizer,
                    text,
                ),
                timeout=settings.synthesis_timeout_seconds,
            )
        except SynthesisUnavailableError as error:
            raise HTTPException(
                status_code=503, detail="Piper voice model is unavailable"
            ) from error
        except TimeoutError as error:
            raise HTTPException(
                status_code=504, detail="Synthesis timed out"
            ) from error
        except SynthesisError as error:
            raise HTTPException(status_code=502, detail=str(error)) from error

        import io
        import wave

        with wave.open(io.BytesIO(audio_bytes), "rb") as wav:
            duration_ms = round(wav.getnframes() / wav.getframerate() * 1000)

        return Response(
            content=audio_bytes,
            media_type="audio/wav",
            headers={
                "X-Processing-Time-Ms": str(
                    round((time.perf_counter() - started) * 1000)
                ),
                "X-Audio-Duration-Ms": str(duration_ms),
                "X-Audio-Format": "wav",
                "X-Audio-Sample-Rate": "22050",
            },
        )

    return application


def _transcribe_serialized(transcriber: Transcriber, path: Path) -> tuple[str, str]:
    with _INFERENCE_LOCK:
        return transcriber.transcribe(path)


def _synthesize_serialized(synthesizer: Synthesizer, text: str) -> bytes:
    with _SYNTHESIS_LOCK:
        return synthesizer.synthesize(text)


app = create_app()
