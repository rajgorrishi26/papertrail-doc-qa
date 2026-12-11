# ============================================================================
# PaperTrail backend + worker image
#
# One image serves BOTH containers: docker-compose picks the command
# (uvicorn for backend, celery for worker). Building once = faster workflow.
#
# Note: Docling (installed below) pulls in PyTorch — the first build is slow
# (~10-30 min). Every rebuild after is fast; models download at runtime into
# the model-cache volume, so they survive restarts.
# ============================================================================

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# System libraries Docling needs for PDF/image processing
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libgl1 \
        libglib2.0-0 \
        curl \
    && rm -rf /var/lib/apt/lists/*

# Dependencies first (this layer is cached — code changes don't re-install)
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Application code: backend/ becomes the "app" package, worker/ rides along
COPY backend/ ./
COPY worker/ ./worker/

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
