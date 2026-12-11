# Stage 1: wheels for the pinned runtime dependencies and the app.
# The base image is pinned by digest; Dependabot refreshes it weekly.
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34 AS build
WORKDIR /build
COPY requirements.txt pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip wheel --no-cache-dir --wheel-dir /wheels -r requirements.txt \
    && pip wheel --no-cache-dir --no-deps --wheel-dir /wheels .

# Stage 2: the runtime image. No compilers; Tesseract with English for OCR; a non-root user.
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
# OMP_THREAD_LIMIT=1: Tesseract's threads only slow it down on a small shared CPU.
# OFFERSEAL_EMBED_MODEL: the ATS check's meaning model, downloaded below at a pinned revision. HF_HUB_OFFLINE=1:
# at run time it is read from disk only, never fetched.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 OMP_THREAD_LIMIT=1 \
    OFFERSEAL_EMBED_MODEL=/opt/models/potion-base-8M HF_HUB_DISABLE_TELEMETRY=1
COPY --from=build /wheels /wheels
COPY scripts/get_model.py /tmp/get_model.py
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-index /wheels/*.whl && rm -rf /wheels \
    && python /tmp/get_model.py "$OFFERSEAL_EMBED_MODEL" && rm -rf /tmp/get_model.py "$OFFERSEAL_EMBED_MODEL/.cache" \
    && useradd --create-home --uid 1000 app
ENV HF_HUB_OFFLINE=1
USER app
WORKDIR /home/app
EXPOSE 8000
# python, because slim images have no curl
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/health', timeout=4)"
# PORT is set by hosts such as Render. `exec` lets uvicorn receive SIGTERM directly.
# No access log: it would record every visitor's IP address, and the privacy page promises only check names
# and timing are logged.
CMD ["sh", "-c", "exec uvicorn offerseal.web.app:app --host 0.0.0.0 --port ${PORT:-8000} --no-server-header --no-access-log"]
