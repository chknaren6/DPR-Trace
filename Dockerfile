FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
COPY schemas ./schemas
COPY data/manifest.json ./data/manifest.json

RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 dprtrace \
    && mkdir -p /app/.dpr_trace \
    && chown -R dprtrace:dprtrace /app

USER dprtrace
EXPOSE 8000

CMD ["uvicorn", "dpr_trace.server:app", "--host", "0.0.0.0", "--port", "8000"]
