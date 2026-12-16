# syntax=docker/dockerfile:1
# Voice service — local STT
# Build context: repository root
FROM python:3.12-slim

WORKDIR /app
RUN pip install --no-cache-dir uv==0.11.1
COPY services/voice/pyproject.toml services/voice/uv.lock ./
RUN uv sync --frozen --no-dev
COPY packages/ /packages/
COPY services/voice/app/ ./app/

# Download Piper voice models at build time
RUN mkdir -p /app/piper_models && \
    pip install --no-cache-dir piper-tts && \
    python -m piper.download_voices en_US-lessac-medium --output-dir /app/piper_models && \
    pip uninstall -y piper-tts

RUN adduser --disabled-password --gecos "" appuser && chown -R appuser /app
USER appuser

EXPOSE 8003
CMD ["python", "-m", "app"]
