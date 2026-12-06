# syntax=docker/dockerfile:1
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# warstwa zależności (cache'owana, dopóki nie zmieni się pyproject/uv.lock)
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra proxy --no-install-project

# kod rejestru (zmiana registry.py przebudowuje tylko tę warstwę)
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra proxy

RUN useradd -r -u 1000 app
USER app

EXPOSE 4000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:4000/health/liveliness', timeout=3)"

# w kontenerze proxy musi słuchać na 0.0.0.0 (dostęp ogranicza compose)
ENTRYPOINT ["llm-models-proxy", "--host", "0.0.0.0", "--port", "4000"]
