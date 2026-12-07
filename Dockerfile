# syntax=docker/dockerfile:1
FROM node:20-alpine AS web-builder
WORKDIR /web
COPY code/web/package*.json ./
RUN npm install --no-audit --no-fund --ignore-scripts=false || npm install --no-audit --no-fund
COPY code/web/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/code/src APP_PORT=8080 DB_PATH=/app/var/riskweave.db HOME=/tmp
WORKDIR /app
COPY code/requirements.txt code/requirements.txt
RUN pip install --no-cache-dir -r code/requirements.txt
COPY pytest.ini .env.example ./
COPY code/ code/
COPY --from=web-builder /web/dist code/web/dist
RUN useradd --uid 10001 --create-home app && mkdir -p /app/var && chown -R app:app /app/var
USER app
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)"]
CMD ["sh", "-c", "exec uvicorn riskweave.main:app --host 0.0.0.0 --port ${APP_PORT:-8080}"]
