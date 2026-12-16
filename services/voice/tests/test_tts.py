"""Contract tests for the text-to-speech endpoint."""

from __future__ import annotations

import io
import wave

from fastapi.testclient import TestClient

from app.main import create_app


def _valid_wav_bytes() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(22050)
        wav.writeframes(b"\x00\x00" * 22050)
    return buffer.getvalue()


class FakeSynthesizer:
    def __init__(self, audio_bytes: bytes | None = None) -> None:
        self.audio_bytes = audio_bytes or _valid_wav_bytes()
        self.texts: list[str] = []

    def synthesize(self, text: str) -> bytes:
        self.texts.append(text)
        return self.audio_bytes


def test_synthesize_returns_wav_audio() -> None:
    synthesizer = FakeSynthesizer()
    client = TestClient(create_app(synthesizer=synthesizer))

    response = client.post(
        "/v1/voice/synthesize",
        json={"text": "The opportunity has been created."},
    )

    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/wav"
    assert "X-Audio-Duration-Ms" in response.headers
    assert "X-Processing-Time-Ms" in response.headers
    assert len(synthesizer.texts) == 1
    assert synthesizer.texts[0] == "The opportunity has been created."


def test_synthesize_rejects_empty_text() -> None:
    client = TestClient(create_app(synthesizer=FakeSynthesizer()))

    response = client.post(
        "/v1/voice/synthesize",
        json={"text": ""},
    )

    assert response.status_code == 422


def test_synthesize_rejects_text_too_long() -> None:
    client = TestClient(create_app(synthesizer=FakeSynthesizer()))

    response = client.post(
        "/v1/voice/synthesize",
        json={"text": "x" * 5001},
    )

    assert response.status_code == 413
    assert "exceeds" in response.json()["detail"]
