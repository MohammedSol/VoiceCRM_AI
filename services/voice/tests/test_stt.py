"""Unit tests for Whisper decoding options."""

from pathlib import Path
from types import SimpleNamespace

from app.stt import WhisperTranscriber


class FakeModel:
    def __init__(self) -> None:
        self.kwargs: dict[str, object] = {}

    def transcribe(self, path: str, **kwargs: object):
        self.kwargs = kwargs
        return iter([SimpleNamespace(text="Find opportunities.")]), SimpleNamespace(
            language="en"
        )


def test_transcriber_avoids_long_audio_hallucination_settings() -> None:
    model = FakeModel()
    transcriber = WhisperTranscriber("base.en", "cpu", "int8")
    transcriber._model = model

    text, language = transcriber.transcribe(Path("command.wav"))

    assert text == "Find opportunities."
    assert language == "en"
    assert model.kwargs["condition_on_previous_text"] is False
    assert model.kwargs["temperature"] == 0.0
    assert model.kwargs["vad_filter"] is True
    assert model.kwargs["vad_parameters"] == {"min_silence_duration_ms": 500}
    assert model.kwargs["repetition_penalty"] == 1.5
    assert model.kwargs["no_repeat_ngram_size"] == 5
    assert model.kwargs["hallucination_silence_threshold"] == 0.8
