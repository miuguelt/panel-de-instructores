# ==========================================
# Dockerfile — Panel de Instructores ADSO
# Multi-stage: builder deps → runner final
# ==========================================

# ── Stage 1: Instalar dependencias ────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ── Stage 2: Imagen final mínima ──────────────────────────
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev curl && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd -r adso && useradd -r -g adso -d /app -s /bin/false adso

# Copiar dependencias del stage builder.
# /usr/local/bin completo: gunicorn, flask y alembic son consola-scripts que el
# entrypoint necesita; copiar solo gunicorn rompe `flask db upgrade`.
COPY --from=builder /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

WORKDIR /app

COPY --chown=adso:adso . .

RUN chmod +x /app/docker-entrypoint.sh && \
    mkdir -p /app/uploads /app/instance/cache/formatos && \
    chown -R adso:adso /app/uploads /app/instance

# Defaults del runtime. Antes vivían en el `environment:` del compose; ahora que
# ese bloque es pass-through puro, la imagen aporta los valores por omisión.
# Las migraciones se ejecutan en el entrypoint, cuando Coolify ya inyectó
# DATABASE_URL. No deben ejecutarse durante `docker build`.
ENV FLASK_APP=wsgi.py \
    FLASK_ENV=production \
    RUN_MIGRATIONS=true \
    REDIS_URL=memory:// \
    IMPORTACIONES_ASINCRONAS=true \
    IMPORT_QUEUE_NAME=adso:importaciones \
    UPLOAD_FOLDER=/app/uploads \
    MAX_CONTENT_LENGTH=52428800 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

EXPOSE 8009

# Health check: Coolify lo usa para detectar estado del contenedor
HEALTHCHECK --interval=5m --timeout=10s --start-period=30s --start-interval=5s --retries=5 \
    CMD curl -f http://localhost:8009/health || exit 1

USER adso

ENTRYPOINT ["/app/docker-entrypoint.sh"]
