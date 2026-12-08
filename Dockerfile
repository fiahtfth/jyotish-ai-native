# syntax=docker/dockerfile:1

FROM node:22-slim AS frontend
WORKDIR /app/frontend
ARG NEXT_PUBLIC_LEGAL_NAME=""
ARG NEXT_PUBLIC_GRIEVANCE_OFFICER=""
ARG NEXT_PUBLIC_HOSTING_REGION=""
ARG NEXT_PUBLIC_RETENTION_PERIOD=""
ENV NEXT_PUBLIC_LEGAL_NAME=$NEXT_PUBLIC_LEGAL_NAME \
    NEXT_PUBLIC_GRIEVANCE_OFFICER=$NEXT_PUBLIC_GRIEVANCE_OFFICER \
    NEXT_PUBLIC_HOSTING_REGION=$NEXT_PUBLIC_HOSTING_REGION \
    NEXT_PUBLIC_RETENTION_PERIOD=$NEXT_PUBLIC_RETENTION_PERIOD
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim AS wheels
WORKDIR /tmp
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt

FROM python:3.13-slim AS runtime
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000 \
    JYOTISH_FRONTEND_DIR=/app/frontend/out
COPY --from=wheels /wheels /wheels
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r /tmp/requirements.txt \
    && rm -rf /wheels /tmp/requirements.txt
COPY backend/app /app/backend/app
COPY backend/alembic /app/backend/alembic
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/data /app/backend/data
COPY --from=frontend /app/frontend/out /app/frontend/out
WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
