# Imagen única para api, servicio de visión y mantenimiento (cambia solo el comando).
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libglib2.0-0 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home /srv/vision vision
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY alembic.ini ./
COPY alembic ./alembic
RUN pip install .
# Los modelos ONNX se montan en /app/models (ver docs/despliegue.md).
ENV VISION_MODELS_DIR=/app/models VISION_DATA_DIR=/srv/vision/data
USER vision
EXPOSE 8000
CMD ["uvicorn", "vision.entrypoints.api:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
