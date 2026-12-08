"""Your synthetic data generator. Write it from your statement's data spec.

    make data SEED=42 OUT=data/out    runs: python data/generate.py --seed 42 --out data/out

It must write, into --out (layout agreed in data/SCHEMA.md):
  <table>.csv              raw tables; each becomes raw.<table> in the store
  <folder>/*.md            text documents, filled from data/templates/ (optional)
  meta.json                {"statement", "seed", "as_of_date", "params"}
  graph.json               the knowledge graph (optional, see graph/README.md)
  _key/answer_key.json     {"statement", "seed", "records": {"<record_type>": [...]}}
                           the truth; the system never reads it, only eval does

The same seed must give the same files. Never call a model here during eval:
model-written documents are generated once and committed to data/templates/.
See examples/sample_reviews/data/generate.py for a complete one.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def generate(seed: int, out: Path) -> None:
    raise NotImplementedError(
        "data/generate.py is a stub: write your generator "
        "(see examples/sample_reviews/data/generate.py)"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    args = parser.parse_args()
    try:
        generate(args.seed, args.out)
    except NotImplementedError as exc:
        raise SystemExit(str(exc)) from exc
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
