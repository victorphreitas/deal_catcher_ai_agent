# ── Deal Catcher AI Agent — FastAPI Backend Dockerfile ──────────────────────
# Base: Python 3.11 slim (Debian bookworm) — same base as the legacy image.
#
# LLM providers: Gemini (primary) → OpenAI (fallback) → Mock.
# No local model weights — cloud inference only.
#
# Workers: 1 (intentional). The EventBus stores asyncio.Queue objects in
# process memory. More than 1 uvicorn worker would shard the queues across
# processes and break SSE delivery. Scale horizontally (multiple containers)
# behind a sticky-session load balancer when needed, not with --workers.
FROM python:3.11-slim

# Unbuffered stdout is critical — uvicorn and scan_runner.py log to stdout.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# OS-level deps (bcrypt native bindings, curl for health-checks)
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
    && rm -rf /var/lib/apt/lists/*

# ── Layer-cache optimisation: install deps before copying source ─────────────
# COPY with a single destination dir flattens basenames, so copy each manifest
# to its intended path explicitly to preserve the backend/ directory structure.
COPY requirements.txt ./requirements.txt
RUN mkdir -p backend
COPY backend/requirements.txt ./backend/requirements.txt

# Install root deps first (src/ modules: langchain, sqlalchemy, bcrypt, resend…)
# then the backend-specific deps (fastapi, uvicorn, pydantic-settings, jose…).
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir -r backend/requirements.txt

# Copy project source (respects .dockerignore)
COPY . .

# Ensure runtime directories exist for volume mounts
RUN mkdir -p data

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Single worker — see note at top of file.
CMD ["uvicorn", "backend.main:app", \
     "--host", "0.0.0.0", \
     "--port", "8000", \
     "--workers", "1", \
     "--timeout-keep-alive", "120"]
