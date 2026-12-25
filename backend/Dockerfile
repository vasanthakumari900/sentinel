FROM python:3.11-slim

ARG INSTALL_EASYOCR=true

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    EASYOCR_MODULE_PATH=/app/models/easyocr \
    TORCH_HOME=/app/models/torch \
    EASYOCR_MODEL_DIR=/app/models/easyocr \
    EASYOCR_DOWNLOAD_ENABLED=false

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libgl1 \
    libglib2.0-0 \
    tesseract-ocr \
    tesseract-ocr-eng \
    curl \
    && rm -rf /var/lib/apt/lists/*

RUN addgroup --system --gid 1001 sentinel && \
    adduser --system --uid 1001 --ingroup sentinel sentinel

# Install CPU-only PyTorch wheels only when EasyOCR is enabled (INSTALL_EASYOCR=true).
# Set --build-arg INSTALL_EASYOCR=false for memory-constrained free tiers (Tesseract-only OCR).
RUN if [ "$INSTALL_EASYOCR" = "true" ]; then \
        pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu; \
    fi

COPY requirements.txt .
RUN if [ "$INSTALL_EASYOCR" = "true" ]; then \
        pip install --no-cache-dir -r requirements.txt; \
    else \
        grep -v -E '^easyocr([>=<~!\[[:space:]]|$)' requirements.txt > /tmp/requirements-lite.txt && \
        pip install --no-cache-dir -r /tmp/requirements-lite.txt && \
        rm -f /tmp/requirements-lite.txt; \
    fi

COPY --chown=sentinel:sentinel . .
RUN mkdir -p /app/storage/evidence /app/storage/derived /app/storage/reports /app/models/easyocr /app/models/torch && \
    chown -R sentinel:sentinel /app/storage /app/models

USER sentinel

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT:-8000}/health/ready" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
