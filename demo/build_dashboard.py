"""ShelfGuard demo: run the use case, then write one self-contained dashboard.

    uv run python demo/build_dashboard.py --data-dir data/out
    # opens nothing; writes demo/out/shelfguard.html (works offline, no server)

It calls the use case the way the runner does (a dry run: nothing is filed, the
outbox is only planned), so every number on the page comes from the real blocks.
With MODEL_PROVIDER set in the environment the agent and model steps run too.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from blocks.file_disputes.block import CheckIn, FileDisputes  # noqa: E402
from usecase.run import run_usecase  # noqa: E402

USECASE = ROOT / "usecase" / "usecase.yaml"
TEMPLATE = Path(__file__).with_name("dashboard_template.html")


def md_tables(path: Path) -> str:
    """Markdown headings, paragraphs and tables as HTML (enough for our reports)."""
    if not path.exists():
        return ""
    out: list[str] = []
    rows: list[list[str]] = []

    def flush() -> None:
        if not rows:
            return
        head, body = rows[0], [r for r in rows[2:]]
        out.append("<div class='tw'><table><thead><tr>")
        out.extend(f"<th>{_inline(c)}</th>" for c in head)
        out.append("</tr></thead><tbody>")
        for r in body:
            out.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>")
        out.append("</tbody></table></div>")
        rows.clear()

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("|"):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
            continue
        flush()
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            out.append(f"<h3>{_inline(line[3:])}</h3>")
        elif line.startswith("- "):
            out.append(f"<li>{_inline(line[2:])}</li>")
        elif line.strip():
            out.append(f"<p>{_inline(line)}</p>")
    flush()
    return "\n".join(out)


def _inline(text: str) -> str:
    t = html.escape(text)
    parts = t.split("**")
    t = "".join(f"<b>{p}</b>" if i % 2 else p for i, p in enumerate(parts))
    parts = t.split("`")
    return "".join(f"<code>{p}</code>" if i % 2 else p for i, p in enumerate(parts))


def build_payload(run: Any, data_dir: Path, company: str) -> dict[str, Any]:
    """Everything the dashboard and the app show, from one use-case run."""
    o = run.outputs
    check, filed, track = o["check"], o["file"], o["track"]

    names: dict[str, str] = {}
    with (data_dir / "retailers.csv").open(encoding="utf-8", newline="") as f:
        names = {r["retailer_id"]: r["name"] for r in csv.DictReader(f)}
    meta = json.loads((data_dir / "meta.json").read_text(encoding="utf-8"))

    checks = {c.deduction_id: c for c in check.checks}
    routes = {r.deduction_id: r for r in filed.results}
    ledger = {r.deduction_id: r for r in track.ledger}
    refs = {m.deduction_id: m.reference_text for m in o["match"].matches}
    rows: list[dict[str, Any]] = []
    for d, c in sorted(checks.items()):
        r, led = routes[d], ledger[d]
        pack = ""
        if c.disputable_amount > 0:
            pack = FileDisputes._pack(
                CheckIn.model_validate(c.model_dump(mode="json")), names, company
            )
        rows.append(
            {
                "id": d,
                "retailer": c.retailer_id,
                "retailer_name": names.get(c.retailer_id, c.retailer_id),
                "ref": refs.get(d, ""),
                "agreements": c.agreement_ids,
                "finding": c.finding,
                "reason": c.reason,
                "amount": c.amount,
                "disputable": c.disputable_amount,
                "route": r.route,
                "route_reason": r.route_reason,
                "why": c.why,
                "checks": c.checks,
                "evidence": [e.model_dump() for e in c.evidence],
                "review": c.review_reasons,
                "method": c.method,
                "tags": c.tags,
                "deducted_on": str(led.deducted_on or ""),
                "deadline": str(led.deadline or ""),
                "days_left": led.days_left,
                "priority": led.priority,
                "status": led.status,
                "pack": pack,
            }
        )

    steps = []
    for s in run.record.steps:
        rec = s.record
        steps.append(
            {
                "id": s.step_id,
                "block": s.block,
                "status": s.status,
                "seconds": round(s.seconds, 2),
                "calls": len(rec.model_calls) if rec else 0,
                "cost": rec.cost_usd if rec else 0.0,
                "note": (rec.notes[-1] if rec and rec.notes else ""),
            }
        )

    payload = {
        "meta": {
            "as_of": meta.get("as_of_date"),
            "limit": filed.limit_inr,
            "currency": (meta.get("params") or {}).get("currency", "INR"),
            "model": run.record.model,
            "cost": run.record.total_cost_usd,
            "calls": run.record.total_model_calls,
            "seconds": round(sum(s["seconds"] for s in steps), 1),
            "data_dir": data_dir.name,
            "agreements": len(o["agreements"].agreements),
            "company": company,
        },
        "totals": {
            "deducted": track.deducted_inr,
            "disputable": track.disputable_inr,
            "auto_filed": filed.auto_filed,
            "auto_filed_inr": filed.auto_filed_inr,
            "analyst": filed.analyst,
            "analyst_inr": filed.analyst_inr,
            "at_risk": track.at_risk,
            "overdue": track.overdue,
            "refused": filed.refused_by_hook,
            "doubtful": check.doubtful,
            "agent_cases": check.agent_cases,
            "agent_accepted": check.agent_accepted,
        },
        "by_reason": track.by_reason_inr,
        "by_retailer": {names.get(k, k): v for k, v in track.by_retailer_inr.items()},
        "steps": steps,
        "rows": rows,
    }
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data" / "out")
    parser.add_argument("--out", type=Path, default=ROOT / "demo" / "out" / "shelfguard.html")
    parser.add_argument("--company", default="Sunvale Consumer Products")
    args = parser.parse_args()
    data_dir = args.data_dir.resolve()

    run = run_usecase(USECASE, data_dir=data_dir, unattended=True, write_record=False)
    if run.record.status != "ok":
        raise SystemExit(f"run failed: {run.record.error}")
    payload = build_payload(run, data_dir, args.company)
    rows = payload["rows"]
    page = TEMPLATE.read_text(encoding="utf-8")
    page = page.replace("/*DATA*/null", json.dumps(payload, default=str))
    page = page.replace("<!--SCORECARD-->", md_tables(ROOT / "research" / "scorecard.md"))
    page = page.replace("<!--COMPARISON-->", md_tables(ROOT / "research" / "comparison.md"))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(page, encoding="utf-8")
    print(f"wrote {args.out} ({len(rows)} deductions)")


if __name__ == "__main__":
    main()
