# CVSyncAI API image.
# Build from the repository root (the build context):
#   docker build -f api/Dockerfile -t cvsyncai-api .
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    HF_HOME=/opt/hf-cache \
    MPLCONFIGDIR=/tmp/matplotlib \
    CVSYNC_LLM_CACHE=/tmp/cvsync/llm-cache \
    PORT=7860

WORKDIR /app

# CPU-only torch: the default wheel pulls in CUDA libraries and roughly triples the image size.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch

COPY requirements.txt ./
RUN pip install -r requirements.txt

# Bake the embedding model into the image so the first request does not download it,
# and fail the build if the spaCy model does not import.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')" \
    && python -c "import en_core_web_sm; en_core_web_sm.load()"

COPY src/ src/
COPY api/ api/

# Run as a non-root user. Model files in /opt/hf-cache are root-owned and read-only for this user.
RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import os, urllib.request as u; u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '7860'), timeout=5)"

# Shell form so ${PORT} expands (Hugging Face Spaces: 7860; Render injects its own PORT).
# exec replaces the shell so uvicorn receives SIGTERM directly.
CMD exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT}
