"""Unit tests for the voice orchestrator."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.voice_orchestrator import VoiceOrchestrator, VoiceSession


class FakeTranscriber:
    def __init__(self, text: str = "Find opportunities for Acme") -> None:
        self.text = text
        self.paths: list[str] = []

    def transcribe(self, path: str) -> tuple[str, str]:
        self.paths.append(path)
        return self.text, "en"


class FakeSynthesizer:
    def __init__(self) -> None:
        self.texts: list[str] = []

    def synthesize(self, text: str) -> bytes:
        self.texts.append(text)
        return b"RIFF\x24\x00\x00\x00WAVEfmt "


class FakeClient:
    def __init__(self) -> None:
        self.posts: list[tuple[str, dict]] = []
        self.gets: list[str] = []
        self.session_created = False

    async def post(self, url: str, json=None, headers=None):
        self.posts.append((url, json or {}))
        if url == "/v1/sessions":
            self.session_created = True
            return SimpleNamespace(
                status_code=201,
                json=lambda: {"session_id": "00000000-0000-0000-0000-000000000001"},
                raise_for_status=lambda: None,
            )
        if "/actions/prepare" in url:
            return SimpleNamespace(
                status_code=201,
                json=lambda: {
                    "action_id": "00000000-0000-0000-0000-000000000002",
                    "confirmation_summary": {"amount": "10000"},
                },
                raise_for_status=lambda: None,
            )
        if "/actions/" in url and "/confirm" in url:
            return SimpleNamespace(
                status_code=200,
                json=lambda: {"crm_record_id": "fake-1"},
                raise_for_status=lambda: None,
            )
        if "/actions/" in url and "/cancel" in url:
            return SimpleNamespace(
                status_code=204,
                raise_for_status=lambda: None,
            )
        if url == "/v1/client-requests":
            return SimpleNamespace(
                status_code=201,
                json=lambda: {"request_id": "00000000-0000-0000-0000-000000000003"},
                raise_for_status=lambda: None,
            )
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"analysis": {"crm_opportunities": []}},
            raise_for_status=lambda: None,
        )

    async def get(self, url: str):
        self.gets.append(url)
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"analysis": {"crm_opportunities": []}},
            raise_for_status=lambda: None,
        )

    async def aclose(self):
        pass


@pytest.fixture
def orchestrator():
    return VoiceOrchestrator(
        backend_url="http://localhost:8000",
        transcriber=FakeTranscriber(),
        synthesizer=FakeSynthesizer(),
    )


def test_orchestrator_creates_session_and_transcribes(orchestrator):
    import asyncio

    async def run():
        orchestrator._client = FakeClient()
        audio = await orchestrator.process_audio("test.wav", "session-1")
        assert len(audio) > 0

    asyncio.run(run())


def test_voice_session_tracks_pending_action():
    session = VoiceSession()
    session.pending_action_id = UUID("00000000-0000-0000-0000-000000000001")
    session.pending_action_type = "amount_update"
    session.pending_amount = Decimal("25000")
    session.previous_amount = Decimal("10000")

    assert session.pending_action_id is not None
    assert session.pending_amount == Decimal("25000")


def test_confirmation_detection():
    orchestrator = VoiceOrchestrator("http://localhost:8000")
    assert orchestrator._is_confirmation("yes please") is True
    assert orchestrator._is_confirmation("confirm that") is True
    assert orchestrator._is_confirmation("ok go ahead") is True
    assert orchestrator._is_confirmation("no thanks") is False


def test_cancellation_detection():
    orchestrator = VoiceOrchestrator("http://localhost:8000")
    assert orchestrator._is_cancellation("no") is True
    assert orchestrator._is_cancellation("cancel it") is True
    assert orchestrator._is_cancellation("stop") is True
    assert orchestrator._is_cancellation("yes please") is False


def test_amount_extraction():
    orchestrator = VoiceOrchestrator("http://localhost:8000")
    assert orchestrator._extract_amount("set amount to 25000") == Decimal("25000")
    assert orchestrator._extract_amount("change to 15,000 dollars") == Decimal("15000")
    assert orchestrator._extract_amount("twenty five thousand") is None
