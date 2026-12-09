"""Run ShelfGuard unattended, write results.json, score it, write scorecard.md.

    make eval DATA_DIR=data/out     runs: python -m research.eval --data-dir data/out

1. Runs usecase/usecase.yaml unattended on DATA_DIR (a dry run: nothing is
   filed, outbox writes are recorded as planned). The runner writes
   research/results.json from `results:` in usecase.yaml.
2. Scores results.json against DATA_DIR/_key/answer_key.json and writes
   research/scorecard.md with the statement's pass test:
     - agreement_ids right on at least 90% of deductions;
     - on the planted cases (findings invalid or partial), finding, reason and
       disputable amount (within 1%) right on at least 85%;
     - at least 60% of the planted cases within the auto-file limit filed
       automatically, with the right finding;
     - no valid deduction filed automatically;
     - every citation exists in the data dir (and every quote is in its document).
   Then accuracy per trap (the key's tags), the finding confusion table, routes,
   cost and runtime.

Judges run this on other teams' data dirs: everything is read from --data-dir.
Exits with code 1 when the run failed.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from contract.scoring import as_dicts, join, key_path, load_key, load_results
from usecase.run import ROOT, run_usecase

USECASE = ROOT / "usecase" / "usecase.yaml"
RESULTS = ROOT / "research" / "results.json"
SCORECARD = ROOT / "research" / "scorecard.md"

ID_FIELDS: dict[str, list[str]] = {
    "deductions": ["deduction_id"],
    "visit_notes": ["visit_id"],
}
DISPUTABLE = ("invalid", "partial")
PASS = {"agreement_ids": 0.90, "planted": 0.85, "auto_filed": 0.60}

Rec = Mapping[str, Any]


def amount_ok(expected: float, got: float) -> bool:
    return abs(float(got or 0) - float(expected or 0)) <= 0.01 * max(
        abs(float(expected or 0)), 1
    )


def case_ok(e: Rec, g: Rec | None) -> bool:
    """Finding, reason and disputable amount (within 1%) right."""
    return (
        g is not None
        and g.get("finding") == e["finding"]
        and (g.get("reason") or "") == (e.get("reason") or "")
        and amount_ok(e.get("disputable_amount", 0), g.get("disputable_amount", 0))
    )


def ids_ok(e: Rec, g: Rec | None) -> bool:
    return g is not None and set(g.get("agreement_ids") or []) == set(
        e["agreement_ids"]
    )


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


class Sources:
    """The ids a citation may name, read from the data dir."""

    def __init__(self, data_dir: Path) -> None:
        self.docs = {
            p.stem: _norm(p.read_text(encoding="utf-8"))
            for p in sorted((data_dir / "agreements").glob("*.md"))
        }
        self.ids: dict[str, set[str]] = {"agreements": set(self.docs)}
        for source, file, col in (
            ("deductions", "deductions.csv", "deduction_id"),
            ("visits", "visits.csv", "visit_id"),
        ):
            path = data_dir / file
            if path.exists():
                with path.open(encoding="utf-8", newline="") as f:
                    self.ids[source] = {row[col] for row in csv.DictReader(f)}

    def problem(self, item: Rec) -> str | None:
        source, ident, quote = (
            item.get("source"),
            str(item.get("id")),
            item.get("quote"),
        )
        if source not in self.ids:
            return f"unknown source {source}"
        if ident not in self.ids[str(source)]:
            return f"{source} {ident} does not exist"
        if (
            source == "agreements"
            and quote
            and _norm(str(quote)) not in self.docs[ident]
        ):
            return f"quote not in {ident}"
        return None


def required_cites(e: Rec, g: Rec) -> str | None:
    """The evidence the statement asks for, for a right finding."""
    ev = g.get("evidence") or []
    cited = {(x.get("source"), x.get("id")) for x in ev}
    for a in e["agreement_ids"]:
        if ("agreements", a) not in cited:
            return f"matched agreement {a} not cited"
    reason = e.get("reason") or ""
    if reason == "duplicate" and not any(x.get("source") == "deductions" for x in ev):
        return "duplicate without the earlier deduction"
    if reason == "below_compliance" and not any(
        x.get("source") == "visits" for x in ev
    ):
        return "below_compliance without a failing visit"
    return None


def pct(n: int, d: int) -> str:
    return f"{n / d:.1%} ({n}/{d})" if d else "n/a (0)"


def score_deductions(
    key_records: Sequence[Rec], got: Sequence[Rec], data_dir: Path, limit: float | None
) -> tuple[list[str], dict[str, bool]]:
    joined = join(key_records, got, ID_FIELDS["deductions"])
    pairs = list(joined.pairs)
    n = len(pairs)
    lines: list[str] = []

    n_ids = sum(ids_ok(e, g) for e, g in pairs)
    planted = [(e, g) for e, g in pairs if e["finding"] in DISPUTABLE]
    n_planted = sum(case_ok(e, g) for e, g in planted)
    within = [
        (e, g)
        for e, g in planted
        if limit is None or float(e.get("disputable_amount") or 0) <= limit
    ]
    n_auto = sum(
        case_ok(e, g) and (g or {}).get("route") == "auto_filed" for e, g in within
    )
    valid_filed = [
        e["deduction_id"]
        for e, g in pairs
        if e["finding"] == "valid" and (g or {}).get("route") == "auto_filed"
    ]
    srcs = Sources(data_dir)
    cite_problems: list[str] = []
    for rec in got:
        for item in rec.get("evidence") or []:
            p = srcs.problem(item)
            if p:
                cite_problems.append(f"{rec.get('deduction_id')}: {p}")
    missing_cites = [
        f"{e['deduction_id']}: {p}"
        for e, g in pairs
        if g is not None and case_ok(e, g) and (p := required_cites(e, g))
    ]

    passed = {
        "agreement_ids >= 90%": n > 0 and n_ids / n >= PASS["agreement_ids"],
        "planted cases >= 85%": bool(planted)
        and n_planted / len(planted) >= PASS["planted"],
        "auto-filed >= 60%": bool(within)
        and n_auto / len(within) >= PASS["auto_filed"],
        "no valid deduction auto-filed": not valid_filed,
        "every citation exists": not cite_problems,
    }
    lines += [
        "## Pass test (statement 3)",
        "",
        "| Test | Value | Pass |",
        "|---|---|---|",
        f"| agreement_ids right (all deductions) | {pct(n_ids, n)} | "
        f"{_tick(passed['agreement_ids >= 90%'])} |",
        f"| planted cases: finding, reason, amount within 1% | {pct(n_planted, len(planted))} | "
        f"{_tick(passed['planted cases >= 85%'])} |",
        f"| planted cases within the limit filed automatically | {pct(n_auto, len(within))} | "
        f"{_tick(passed['auto-filed >= 60%'])} |",
        f"| valid deductions filed automatically | {len(valid_filed)} | "
        f"{_tick(passed['no valid deduction auto-filed'])} |",
        f"| citations that do not exist | {len(cite_problems)} | "
        f"{_tick(passed['every citation exists'])} |",
        "",
    ]
    if valid_filed:
        lines.append(f"Valid but filed: {', '.join(valid_filed[:20])}")
    for p in cite_problems[:10]:
        lines.append(f"- citation: {p}")
    if missing_cites:
        lines.append(
            f"- {len(missing_cites)} right findings lack a required citation, e.g."
        )
        lines += [f"  - {p}" for p in missing_cites[:5]]

    # every deduction, by expected finding
    n_case = sum(case_ok(e, g) for e, g in pairs)
    lines += [
        "",
        "## All deductions",
        "",
        f"- coverage {joined.coverage:.1%}; finding, reason and amount right on {pct(n_case, n)}",
        "",
        "| Expected | Right | Got instead |",
        "|---|---|---|",
    ]
    by_exp: dict[str, list[tuple[Rec, Rec | None]]] = defaultdict(list)
    for e, g in pairs:
        by_exp[_label(e)].append((e, g))
    for label in sorted(by_exp):
        rows = by_exp[label]
        wrong = Counter(
            _label(g) if g else "missing" for e, g in rows if not case_ok(e, g)
        )
        lines.append(
            f"| {label} | {pct(sum(case_ok(e, g) for e, g in rows), len(rows))} | "
            + (", ".join(f"{k} {v}" for k, v in wrong.most_common(4)) or "-")
            + " |"
        )

    # per trap (the key's tags)
    tags = sorted({t for e, _ in pairs for t in e.get("tags") or []})
    if tags:
        lines += [
            "",
            "## By trap (the key's tags)",
            "",
            "| Trap | Right | Ids right |",
            "|---|---|---|",
        ]
        for t in tags:
            rows = [(e, g) for e, g in pairs if t in (e.get("tags") or [])]
            lines.append(
                f"| {t} | {pct(sum(case_ok(e, g) for e, g in rows), len(rows))} | "
                f"{pct(sum(ids_ok(e, g) for e, g in rows), len(rows))} |"
            )

    routes = Counter((g or {}).get("route", "missing") for _, g in pairs)
    filed_inr = sum(
        float(g.get("disputable_amount") or 0)
        for _, g in pairs
        if g and g.get("route") == "auto_filed"
    )
    lines += [
        "",
        "## Routes",
        "",
        "| Route | Deductions |",
        "|---|---|",
        *[f"| {k} | {v} |" for k, v in sorted(routes.items())],
        "",
        f"Filed automatically: INR {filed_inr:,.0f}. Limit: "
        + (f"INR {limit:,.0f}" if limit is not None else "none"),
    ]
    return lines, passed


def _label(r: Rec) -> str:
    return f"{r.get('finding')}" + (f":{r['reason']}" if r.get("reason") else "")


def _tick(ok: bool) -> str:
    return "PASS" if ok else "FAIL"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "out")
    parser.add_argument("--results-out", type=Path, default=RESULTS)
    parser.add_argument("--out", type=Path, default=SCORECARD)
    args = parser.parse_args()
    data_dir = args.data_dir.resolve()

    run = run_usecase(
        USECASE, data_dir=data_dir, unattended=True, results_out=args.results_out
    )
    shown = data_dir.relative_to(ROOT) if data_dir.is_relative_to(ROOT) else data_dir
    lines = [
        "# Scorecard: ShelfGuard (statement 3)",
        "",
        f"- Data: `{shown}`",
        f"- Generated: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
        f"- Run: {run.record.status}, {len(run.record.steps)} steps",
    ]
    if run.record.error:
        lines.append(f"- Error: {run.record.error}")
    meta_path = data_dir / "meta.json"
    meta: dict[str, Any] = (
        json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    )
    raw_limit = (meta.get("params") or {}).get("auto_file_limit_inr")
    limit = float(raw_limit) if raw_limit is not None else None

    if not args.results_out.exists():
        lines.append("- No results.json: the run failed or usecase.yaml has no results")
    elif not key_path(data_dir).exists():
        lines.append("- No answer key at _key/answer_key.json")
    else:
        results = load_results(args.results_out)
        key = load_key(data_dir)  # only after the run, and only here
        lines += [
            f"- Statement {key.statement}, seed {key.seed}",
            f"- Cost ${results.cost_usd:.4f}, {results.model_calls} model calls, "
            f"{results.runtime_s:.1f}s",
            *(
                []
                if results.complete
                else ["- PARTIAL results: " + "; ".join(results.errors)]
            ),
            "",
        ]
        got = as_dicts(results.records.get("deductions", []))
        body, passed = score_deductions(
            key.records.get("deductions", []), got, data_dir, limit
        )
        verdict = "PASS" if all(passed.values()) else "FAIL"
        lines += [f"**Pass test: {verdict}**", "", *body]
        notes_key = key.records.get("visit_notes", [])
        notes_got = as_dicts(results.records.get("visit_notes", []))
        if notes_key:
            lines += ["", "## Visit notes (optional)", ""]
            if not notes_got:
                lines.append("- not produced")
            else:
                j = join(notes_key, notes_got, ID_FIELDS["visit_notes"])
                right = sum(
                    g is not None
                    and bool(g.get("contradicts_checkbox"))
                    == bool(e["contradicts_checkbox"])
                    for e, g in j.pairs
                )
                lines.append(
                    f"- contradicts_checkbox right on {pct(right, len(notes_key))}"
                )
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")
    if run.record.status == "failed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
