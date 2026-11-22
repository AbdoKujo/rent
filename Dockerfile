# rent: one image for the API (+ built dashboard) and the worker.
#   docker compose up -d        (see docker-compose.yml and .env.example)

# ---- 1. dashboard ------------------------------------------------------------
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2. API + worker ---------------------------------------------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    RENT_HOST=0.0.0.0 RENT_PORT=8000 RENT_DATA_DIR=/data
WORKDIR /app/backend

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
# a real Chromium, only for crawling (Lokaviz's anti-bot proof-of-work). Applying happens in users' browsers.
# (playwright's bundled node needs libatomic, missing from the slim image)
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
 && uv run --no-sync playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

COPY backend/ ./
RUN uv sync --frozen --no-dev
COPY --from=web /web/dist /app/frontend/dist

RUN useradd --create-home --uid 10001 rent && mkdir -p /data && chown -R rent /data /ms-playwright
USER rent
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"
CMD ["uv", "run", "--no-sync", "rent", "serve", "--no-worker"]
