"""Turn one use-case run into the Results the API serves."""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from blocks.file_disputes.block import CheckIn, FileDisputes
from usecase.run import RunResult

from .schemas import Deduction, Evidence, Meta, Results, RunSettings, Step, Totals


def _names(data_dir: Path) -> dict[str, str]:
    with (data_dir / "retailers.csv").open(encoding="utf-8", newline="") as f:
        return {r["retailer_id"]: r["name"] for r in csv.DictReader(f)}


def build_results(
    run: RunResult,
    data_dir: Path,
    company: str,
    settings: RunSettings,
) -> Results:
    o: dict[str, Any] = run.outputs
    check, filed, track = o["check"], o["file"], o["track"]
    names = _names(data_dir)
    meta_file = json.loads((data_dir / "meta.json").read_text(encoding="utf-8"))

    routes = {r.deduction_id: r for r in filed.results}
    ledger = {r.deduction_id: r for r in track.ledger}
    refs = {m.deduction_id: m.reference_text for m in o["match"].matches}
    rows: list[Deduction] = []
    for c in sorted(check.checks, key=lambda c: c.deduction_id):
        d = c.deduction_id
        r, led = routes[d], ledger[d]
        pack = ""
        if c.disputable_amount > 0:
            pack = FileDisputes._pack(
                CheckIn.model_validate(c.model_dump(mode="json")), names, company
            )
        rows.append(
            Deduction(
                id=d,
                retailer=c.retailer_id,
                retailer_name=names.get(c.retailer_id, c.retailer_id),
                ref=refs.get(d, "") or "",
                agreements=list(c.agreement_ids),
                finding=c.finding,
                reason=c.reason,
                amount=c.amount,
                disputable=c.disputable_amount,
                route=r.route,
                route_reason=r.route_reason,
                why=c.why,
                checks=list(c.checks),
                evidence=[Evidence.model_validate(e.model_dump()) for e in c.evidence],
                review=list(c.review_reasons),
                method=c.method,
                tags=list(c.tags),
                deducted_on=str(led.deducted_on or ""),
                deadline=str(led.deadline or ""),
                days_left=led.days_left,
                priority=led.priority,
                ledger_status=led.status,
                pack=pack,
            )
        )

    steps = [
        Step(
            id=s.step_id,
            block=s.block or "",
            status=s.status,
            seconds=round(s.seconds, 2),
            calls=len(s.record.model_calls) if s.record else 0,
            cost=s.record.cost_usd if s.record else 0.0,
            note=(s.record.notes[-1] if s.record and s.record.notes else ""),
        )
        for s in run.record.steps
    ]
    settings = settings.model_copy(
        update={"auto_file_limit_inr": filed.limit_inr or 0.0}
    )
    meta = Meta(
        dataset=data_dir.name,
        seed=meta_file.get("seed"),
        as_of=meta_file.get("as_of_date"),
        currency=(meta_file.get("params") or {}).get("currency", "INR"),
        company=company,
        model=run.record.model,
        model_calls=run.record.total_model_calls,
        cost_usd=run.record.total_cost_usd,
        seconds=round(sum(s.seconds for s in steps), 1),
        agreements=len(o["agreements"].agreements),
        run_id=run.record.run_id,
        run_at=datetime.now().isoformat(timespec="seconds"),
        settings=settings,
    )
    totals = Totals(
        deducted=track.deducted_inr,
        disputable=track.disputable_inr,
        auto_filed=filed.auto_filed,
        auto_filed_inr=filed.auto_filed_inr,
        analyst=filed.analyst,
        analyst_inr=filed.analyst_inr,
        at_risk=track.at_risk,
        overdue=track.overdue,
        refused_by_hook=filed.refused_by_hook,
        doubtful=check.doubtful,
        agent_cases=check.agent_cases,
        agent_accepted=check.agent_accepted,
    )
    return Results(
        meta=meta,
        totals=totals,
        by_reason=dict(track.by_reason_inr),
        by_retailer={names.get(k, k): v for k, v in track.by_retailer_inr.items()},
        steps=steps,
        rows=rows,
    )
