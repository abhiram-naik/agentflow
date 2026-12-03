# ---- 1. build the React UI ----
FROM node:22-alpine AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. Python API + workflow engine ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STATIC_DIR=/app/static AGENTFLOW_DB=/app/data/agentflow.db
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agentflow/ agentflow/
COPY --from=ui /ui/dist /app/static

# Run as an unprivileged user; only the data directory (SQLite) is writable.
RUN useradd --create-home --uid 10001 app && mkdir -p /app/data && chown app /app/data
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT:-8000}/api/health')"
# One worker on purpose: in-flight runs and their live event streams live in this process.
CMD ["sh", "-c", "uvicorn agentflow.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
