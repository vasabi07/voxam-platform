FROM python:3.12-slim

# System deps for pdf2image (poppler), OCR (tesseract), and python-magic
RUN apt-get update && apt-get install -y --no-install-recommends \
    poppler-utils tesseract-ocr libmagic1 \
    build-essential python3-dev libssl-dev libffi-dev \
    libxml2-dev libxslt1-dev \
    pkg-config cython3 libavformat-dev libavcodec-dev libavdevice-dev \
    libavutil-dev libswscale-dev libswresample-dev libavfilter-dev && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install uv and sync from lockfile (exact versions)
COPY pyproject.toml uv.lock ./
RUN pip install uv && uv sync --frozen --no-dev

# Install Playwright browsers for Crawl4AI
RUN /app/.venv/bin/playwright install --with-deps chromium

# Copy application code
COPY . .

# Default: run API server
CMD ["/app/.venv/bin/uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8000"]
