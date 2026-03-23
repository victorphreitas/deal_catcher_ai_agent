# ── Deal Catcher AI Agent — Production Dockerfile ──────────────────────────
# Base: Python 3.11 slim (Debian bookworm)
#
# This image uses requirements.txt ONLY — torch, transformers, accelerate and
# safetensors are intentionally excluded (see requirements-local.txt).
# LLM providers in production: Gemini (primary) → OpenAI (fallback).
# USE_OPEN_SOURCE_LLM=True in .env activates the Qwen route via the
# HuggingFace Inference API endpoint — no local model weights needed.
FROM python:3.11-slim

# Prevent .pyc files and enable unbuffered stdout (critical for log streaming)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install OS-level deps needed by some Python packages (e.g. bcrypt, psutil)
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency manifest first (layer cache optimization)
COPY requirements.txt .

# Install Python dependencies (streamlit included in requirements.txt)
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# Copy project source (respects .dockerignore)
COPY . .

# Ensure the data directory exists for volume mount
RUN mkdir -p data

# Expose the Streamlit default port
EXPOSE 8501

# Health-check so DigitalOcean / Docker knows the container is ready
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8501/_stcore/health || exit 1

# Launch Streamlit in headless (server) mode
CMD ["streamlit", "run", "app.py", \
     "--server.port=8501", \
     "--server.address=0.0.0.0", \
     "--server.headless=true", \
     "--server.enableCORS=false", \
     "--server.enableXsrfProtection=true"]
