"""Contract tests for the speech-to-text endpoint."""

from __future__ import annotations

import io
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import settings
from app.main import create_app


class FakeTranscriber:
    def __init__(self, text: str = "Find opportunities for this customer.") -> None:
        self.text = text
        self.paths: list[Path] = []

    def transcribe(self, path: Path) -> tuple[str, str]:
        self.paths.append(path)
        assert path.exists()
        return self.text, "en"


def wav_bytes(duration_seconds: float = 1.0) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\x00\x00" * int(16000 * duration_seconds))
    return buffer.getvalue()


def test_transcribe_returns_text_and_audio_metadata() -> None:
    transcriber = FakeTranscriber()
    client = TestClient(create_app(transcriber=transcriber))

    response = client.post(
        "/v1/voice/transcribe",
        files={"file": ("command.wav", wav_bytes(), "audio/wav")},
    )

    assert response.status_code == 200
    assert response.json()["text"] == "Find opportunities for this customer."
    assert response.json()["language"] == "en"
    assert 900 <= response.json()["duration_ms"] <= 1100
    assert response.json()["processing_ms"] >= 0
    assert len(transcriber.paths) == 1


def test_transcribe_rejects_corrupt_audio() -> None:
    client = TestClient(create_app(transcriber=FakeTranscriber()))

    response = client.post(
        "/v1/voice/transcribe",
        files={"file": ("broken.wav", b"not audio", "audio/wav")},
    )

    assert response.status_code == 400
    assert "could not be decoded" in response.json()["detail"]


def test_transcribe_returns_empty_text_for_silence() -> None:
    transcriber = FakeTranscriber(text="")
    client = TestClient(create_app(transcriber=transcriber))

    response = client.post(
        "/v1/voice/transcribe",
        files={"file": ("silence.wav", wav_bytes(), "audio/wav")},
    )

    assert response.status_code == 200
    assert response.json()["text"] == ""


def test_transcribe_enforces_configured_duration_limit(monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_audio_duration_seconds", 0.5)
    client = TestClient(create_app(transcriber=FakeTranscriber()))

    response = client.post(
        "/v1/voice/transcribe",
        files={"file": ("long.wav", wav_bytes(), "audio/wav")},
    )

    assert response.status_code == 400
    assert "exceeds the" in response.json()["detail"]
