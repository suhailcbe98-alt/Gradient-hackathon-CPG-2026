# ShelfGuard web app: React UI built with Node, served by FastAPI on Python 3.12.
#   docker build -t shelfguard .
#   docker run --rm -p 8000:8000 -v shelfguard-state:/srv/runs shelfguard
# Then open http://localhost:8000. The model is off; to turn it on, pass
#   --env-file .env -e SHELFGUARD_USE_MODEL=true
# (the image never contains .env: see .dockerignore).

# ---- 1. build the UI -------------------------------------------------------
FROM node:24-slim AS web
WORKDIR /web
COPY demo/app/frontend/package.json demo/app/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY demo/app/frontend/ ./
RUN npm run build

# ---- 2. runtime ------------------------------------------------------------
FROM python:3.12-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    SHELFGUARD_HOST=0.0.0.0 \
    SHELFGUARD_PORT=8000 \
    SHELFGUARD_USE_MODEL=false
WORKDIR /srv

# Dependencies first, so code changes do not reinstall them. All provider extras
# are included so the model can be switched on with environment variables alone.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --all-extras && rm -rf /root/.cache

COPY contract/ contract/
COPY blocks/ blocks/
COPY usecase/ usecase/
COPY research/ research/
COPY data/generate.py data/SCHEMA.md data/
COPY data/templates/ data/templates/
COPY demo/app/ demo/app/
COPY --from=web /web/dist/ demo/app/frontend/dist/

RUN useradd --create-home --uid 10001 shelfguard \
    && mkdir -p runs data outbox \
    && chown -R shelfguard:shelfguard runs data outbox
USER shelfguard

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status != 200)"

# First start: generate the seed-42 data set if none is mounted, then serve.
CMD ["sh", "-c", "[ -d data/out ] || python data/generate.py --seed 42 --out data/out; exec python -m demo.app.backend"]
