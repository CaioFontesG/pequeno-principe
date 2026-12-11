FROM python:3.14-slim AS builder
ENV POETRY_VIRTUALENVS_IN_PROJECT=true POETRY_NO_INTERACTION=1
WORKDIR /app
RUN pip install --no-cache-dir poetry==2.4.0
COPY pyproject.toml poetry.lock ./
RUN poetry check --lock && poetry install --only main --no-root --no-directory
RUN rm -f /app/.venv/lib/python*/site-packages/imageio_ffmpeg/binaries/ffmpeg-*

FROM python:3.14-slim
LABEL org.opencontainers.image.source="https://github.com/CaioFontesG/pequeno-principe"
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends libopus0 ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && find /usr/local -type d -name __pycache__ -prune -exec rm -rf {} + \
    && useradd --system --uid 10001 --create-home prince \
    && mkdir -p /data && chown prince:prince /data
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --chmod=755 main.py ./
COPY --chmod=755 pequeno_principe ./pequeno_principe
USER prince
CMD ["python", "main.py"]
