# One service: Django serves the API and, through WhiteNoise, the built React app.

# ---- 1. build the frontend --------------------------------------------------------
FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. python runtime ------------------------------------------------------------
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DEBUG=false \
    PORT=8000
WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/ backend/
COPY --from=frontend /app/frontend/dist frontend/dist
# Pre-compress the bundle so WhiteNoise serves .gz files (the MapLibre chunk is 1 MB raw).
RUN python -m whitenoise.compress frontend/dist

RUN useradd --create-home app
USER app
WORKDIR /app/backend
EXPOSE 8000

# One worker on purpose: the plan cache (plan_id -> routes for the corridor call) is
# in-process LocMem. Async views keep a single worker busy on I/O, not blocked.
# Set CACHE_BACKEND/CACHE_LOCATION to Redis to scale out.
CMD ["sh", "-c", "uvicorn config.asgi:application --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers --forwarded-allow-ips='*'"]
