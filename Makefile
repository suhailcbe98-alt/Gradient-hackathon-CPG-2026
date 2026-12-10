# make help    lists the targets. Every target runs inside the repo's .venv via uv.
# Settings in .env (copy .env.example) are passed to every target.
-include .env
export

SEED ?= 42
OUT ?= data/out
DATA_DIR ?= data/out
SAMPLE := examples/sample_reviews
SAMPLE_DATA_DIR ?= $(SAMPLE)/data/out

.PHONY: help setup check format data eval demo app app-build app-dev app-web app-check sample-data sample-eval sample-demo clean

help:
	@echo "make setup         create .venv and install everything (uv)"
	@echo "make check         format check, lint, types, tests (run before you push)"
	@echo "make format        apply ruff formatting and safe lint fixes"
	@echo "make data SEED=42 OUT=data/out   run data/generate.py (key goes to OUT/_key/)"
	@echo "make eval DATA_DIR=data/out      unattended run -> research/results.json + scorecard.md"
	@echo "make demo DATA_DIR=data/out      run usecase/usecase.yaml as a dry run"
	@echo "make app                          build the UI, serve ShelfGuard at http://localhost:8000"
	@echo "make app-dev | app-web            API with reload on :8000 | Vite dev UI on :5173"
	@echo "make app-check                    the app's lint, types, API tests and UI type check"
	@echo "make sample-data | sample-eval | sample-demo   the same for the worked sample"

setup:
	uv sync --all-extras

# Tests never call a real model: MODEL_PROVIDER is cleared for pytest.
check:
	uv run ruff format --check .
	uv run ruff check .
	uv run mypy
	MODEL_PROVIDER= uv run pytest
	uv run ruff format --check $(APP)
	uv run ruff check $(APP)
	uv run mypy $(APP_PY)

format:
	uv run ruff format .
	uv run ruff check --fix .

data:
	uv run python data/generate.py --seed $(SEED) --out $(OUT)

eval:
	uv run python -m research.eval --data-dir $(DATA_DIR)

demo:
	uv run python -m usecase.run usecase/usecase.yaml --dry-run --data-dir $(DATA_DIR)

# The web app (demo/app). The model stays off unless SHELFGUARD_USE_MODEL=true.
APP := demo/app
APP_PY = $(wildcard $(APP)/backend/*.py $(APP)/backend/tests/*.py)
WEB := $(APP)/frontend

$(WEB)/node_modules:
	cd $(WEB) && npm ci

app-build: $(WEB)/node_modules
	cd $(WEB) && npm run build

app: app-build
	uv run python -m demo.app.backend

app-dev:
	uv run python -m demo.app.backend --reload

app-web: $(WEB)/node_modules
	cd $(WEB) && npm run dev

app-check: $(WEB)/node_modules
	uv run ruff format --check $(APP)
	uv run ruff check $(APP)
	uv run mypy $(APP_PY)
	MODEL_PROVIDER= uv run pytest $(APP)
	cd $(WEB) && npm run typecheck

sample-data:
	uv run python $(SAMPLE)/data/generate.py --seed $(SEED) --out $(SAMPLE_DATA_DIR)

sample-eval:
	uv run python -m examples.sample_reviews.research.eval --data-dir $(SAMPLE_DATA_DIR)

sample-demo:
	uv run python -m usecase.run $(SAMPLE)/usecase.yaml --dry-run --data-dir $(SAMPLE_DATA_DIR)

clean:
	rm -rf runs outbox $(WEB)/dist $(SAMPLE)/outbox .mypy_cache .ruff_cache .pytest_cache
