#!/usr/bin/env bash
# Stand-in for the Makefile where `make` (and maybe `uv` on PATH) is missing, e.g. Git Bash on Windows.
# Same targets, same commands, same .env loading.  Run from the repo root:
#   bash .claude/skills/run-gradient-starter/make.sh <target> [KEY=value ...]
# Targets: setup check format data eval demo sample-data sample-eval sample-demo smoke
#   smoke = setup + sample-data + sample-demo + sample-eval + check, then restores the committed sample scorecard.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# The Makefile does `-include .env` + `export`: Python never reads .env itself, so load it here.
if [ -f .env ]; then set -a; . ./.env; set +a; fi

target="${1:-help}"; shift || true
for kv in "$@"; do export "$kv"; done   # SEED=7 OUT=data/other DATA_DIR=... like make's overrides

SEED="${SEED:-42}"; OUT="${OUT:-data/out}"; DATA_DIR="${DATA_DIR:-data/out}"
SAMPLE=examples/sample_reviews
SAMPLE_DATA_DIR="${SAMPLE_DATA_DIR:-$SAMPLE/data/out}"

if command -v uv >/dev/null 2>&1; then UV=(uv); else UV=(python -m uv); fi
run() { echo "+ ${UV[*]} $*" >&2; "${UV[@]}" "$@"; }

case "$target" in
  setup)       run sync --all-extras ;;
  check)       run run ruff format --check .
               run run ruff check .
               run run mypy
               MODEL_PROVIDER= run run pytest -q ;;
  format)      run run ruff format . && run run ruff check --fix . ;;
  data)        run run python data/generate.py --seed "$SEED" --out "$OUT" ;;
  eval)        run run python -m research.eval --data-dir "$DATA_DIR" ;;
  demo)        run run python -m usecase.run usecase/usecase.yaml --dry-run --data-dir "$DATA_DIR" ;;
  sample-data) run run python "$SAMPLE/data/generate.py" --seed "$SEED" --out "$SAMPLE_DATA_DIR" ;;
  sample-eval) run run python -m examples.sample_reviews.research.eval --data-dir "$SAMPLE_DATA_DIR" ;;
  sample-demo) run run python -m usecase.run "$SAMPLE/usecase.yaml" --dry-run --data-dir "$SAMPLE_DATA_DIR" ;;
  smoke)       self="$0"
               bash "$self" setup
               bash "$self" sample-data
               bash "$self" sample-demo | tail -25
               bash "$self" sample-eval
               bash "$self" check
               # sample-eval rewrites a committed file (timestamp, runtime, and \ paths on Windows)
               git checkout -- "$SAMPLE/research/scorecard.md"
               echo "SMOKE OK" ;;
  *)           sed -n '2,7p' "$0"; exit 2 ;;
esac
