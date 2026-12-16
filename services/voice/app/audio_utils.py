"""Audio validation before handing files to the speech model."""

from dataclasses import dataclass
from pathlib import Path


class AudioValidationError(ValueError):
    """The uploaded file is missing, unreadable, or outside configured limits."""


@dataclass(frozen=True)
class AudioInfo:
    duration_ms: int


def inspect_audio(path: Path, max_duration_seconds: float) -> AudioInfo:
    """Decode the audio and return its duration, rejecting invalid input."""
    try:
        import av

        container = av.open(str(path))
    except (ImportError, OSError, ValueError) as error:
        raise AudioValidationError("The audio file could not be decoded") from error

    try:
        streams = [stream for stream in container.streams if stream.type == "audio"]
        if not streams:
            raise AudioValidationError("The file does not contain an audio stream")

        frame_count = 0
        for _ in container.decode(audio=0):
            frame_count += 1

        duration_seconds = _duration_seconds(container, streams[0])
        if duration_seconds <= 0 and frame_count == 0:
            raise AudioValidationError("The audio file is empty")
        if duration_seconds <= 0:
            raise AudioValidationError("The audio duration could not be determined")
        if duration_seconds > max_duration_seconds:
            raise AudioValidationError(
                f"The audio exceeds the {max_duration_seconds:g}-second limit"
            )
        return AudioInfo(duration_ms=round(duration_seconds * 1000))
    except AudioValidationError:
        raise
    except (OSError, ValueError, av.error.FFmpegError) as error:
        raise AudioValidationError("The audio file could not be decoded") from error
    finally:
        container.close()


def _duration_seconds(container: object, stream: object) -> float:
    """Read duration from the container, then the first audio stream."""
    import av

    container_duration = getattr(container, "duration", None)
    if container_duration:
        return float(container_duration) / av.time_base

    stream_duration = getattr(stream, "duration", None)
    time_base = getattr(stream, "time_base", None)
    if stream_duration is not None and time_base is not None:
        return float(stream_duration * time_base)
    return 0.0
