"""track_outcomes: the dispute ledger and the recovery numbers.

One ledger row per deduction: what was deducted, what is disputable, where it
went (filed, analyst, nothing to do), the deadline to dispute it (the deduction
date plus the dispute window) and the days left on the as-of date, and a
priority for the analyst (high when the deadline is close or the amount is
large). When a table of retailer responses exists (deduction_id, outcome,
recovered_inr), the ledger shows each outcome and the recovery rate; without it
every filed dispute is open.

Writes kpi.dispute_ledger and outbox/dispute_ledger.csv.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
from collections import Counter, defaultdict
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from contract.block import Block, BlockContext, BlockResult


class DisputeIn(BaseModel):
    deduction_id: str
    retailer_id: str = ""
    agreement_ids: list[str] = Field(default_factory=list)
    finding: str
    reason: str = ""
    amount: float = 0.0
    disputable_amount: float = 0.0
    route: str


class TrackOutcomesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[DisputeIn]


class LedgerRow(BaseModel):
    deduction_id: str
    retailer_id: str
    agreement_ids: list[str]
    finding: str
    reason: str
    route: str
    amount: float
    disputable_amount: float
    deducted_on: dt.date | None
    deadline: dt.date | None
    days_left: int | None
    priority: Literal["high", "normal", "none"]
    status: str
    recovered_inr: float


class TrackOutcomesOutput(BaseModel):
    ledger: list[LedgerRow]
    deducted_inr: float
    disputable_inr: float
    auto_filed_inr: float
    analyst_inr: float
    recovered_inr: float
    at_risk: int
    overdue: int
    by_reason_inr: dict[str, float]
    by_retailer_inr: dict[str, float]
    summary: str


class TrackOutcomesSettings(BaseModel):
    dispute_window_days: int = Field(default=90, ge=1)
    warn_days: int = Field(default=14, ge=0)
    high_amount_inr: float = Field(default=200000, ge=0)
    as_of_date: dt.date | None = Field(
        default=None, description="None: meta.json as_of_date"
    )
    deductions_table: str = "clean.deductions"
    outcomes_table: str = "clean.dispute_outcomes"


def _date(v: Any) -> dt.date | None:
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    return dt.date.fromisoformat(str(v)[:10])


class TrackOutcomes(Block[TrackOutcomesInput, TrackOutcomesOutput]):
    name = "track_outcomes"
    input_model = TrackOutcomesInput
    output_model = TrackOutcomesOutput
    settings_model = TrackOutcomesSettings

    def run(
        self, inputs: TrackOutcomesInput, ctx: BlockContext
    ) -> BlockResult[TrackOutcomesOutput]:
        s = TrackOutcomesSettings.model_validate(ctx.settings)
        tables = {t.lower() for t in ctx.store.tables()}
        as_of = (
            s.as_of_date or _date(ctx.store.meta.get("as_of_date")) or dt.date.today()
        )
        dates: dict[str, dt.date | None] = {}
        if s.deductions_table.lower() in tables:
            dates = {
                str(q["deduction_id"]): _date(q["d"])
                for q in ctx.store.query(
                    f"SELECT deduction_id, TRY_CAST(date AS DATE) AS d FROM {s.deductions_table}"
                )
            }
        outcomes: dict[str, tuple[str, float]] = {}
        if s.outcomes_table.lower() in tables:
            for q in ctx.store.query(
                f"SELECT deduction_id, outcome, TRY_CAST(recovered_inr AS DOUBLE) AS rec "
                f"FROM {s.outcomes_table}"
            ):
                outcomes[str(q["deduction_id"])] = (
                    str(q["outcome"]),
                    float(q["rec"] or 0.0),
                )
        else:
            ctx.decide(
                s.outcomes_table,
                "missing",
                "no retailer responses yet: filed disputes stay open",
            )

        ledger: list[LedgerRow] = []
        for r in sorted(inputs.results, key=lambda r: r.deduction_id):
            on = dates.get(r.deduction_id)
            deadline = on + dt.timedelta(days=s.dispute_window_days) if on else None
            left = (deadline - as_of).days if deadline else None
            outcome, recovered = outcomes.get(r.deduction_id, ("", 0.0))
            if r.route == "none":
                status, priority = "closed: earned", "none"
            elif outcome:
                status, priority = f"closed: {outcome}", "none"
            else:
                status = (
                    "filed, awaiting the retailer"
                    if r.route == "auto_filed"
                    else "with the analyst"
                )
                late = left is not None and 0 <= left <= s.warn_days
                if left is not None and left < 0 and r.route == "analyst":
                    status = "with the analyst, past the dispute window"
                priority = (
                    "high"
                    if r.route == "analyst"
                    and (late or r.disputable_amount > s.high_amount_inr)
                    else "normal"
                )
            ledger.append(
                LedgerRow(
                    deduction_id=r.deduction_id,
                    retailer_id=r.retailer_id,
                    agreement_ids=r.agreement_ids,
                    finding=r.finding,
                    reason=r.reason,
                    route=r.route,
                    amount=r.amount,
                    disputable_amount=r.disputable_amount,
                    deducted_on=on,
                    deadline=deadline,
                    days_left=left,
                    priority=priority,
                    status=status,
                    recovered_inr=recovered,
                )
            )

        ctx.store.write(
            "kpi.dispute_ledger",
            [
                {**row.model_dump(), "agreement_ids": "|".join(row.agreement_ids),
                 "deducted_on": str(row.deducted_on or ""), "deadline": str(row.deadline or ""),
                 "days_left": float(row.days_left) if row.days_left is not None else None}
                for row in ledger
            ],
        )  # fmt: skip
        if ctx.outbox is not None:
            ctx.outbox.write("dispute_ledger.csv", self._csv(ledger))

        def total(rows: list[LedgerRow], field: str = "disputable_amount") -> float:
            return round(sum(float(getattr(x, field)) for x in rows), 2)

        by_reason: dict[str, float] = defaultdict(float)
        by_retailer: dict[str, float] = defaultdict(float)
        for row in ledger:
            if row.disputable_amount:
                by_reason[row.reason or row.finding] += row.disputable_amount
                by_retailer[row.retailer_id] += row.disputable_amount
        at_risk = sum(
            1 for x in ledger if x.route == "analyst" and x.days_left is not None
            and 0 <= x.days_left <= s.warn_days and x.status == "with the analyst"
        )  # fmt: skip
        overdue = sum(
            1 for x in ledger if x.route == "analyst" and x.days_left is not None
            and x.days_left < 0 and x.status.startswith("with the analyst")
        )  # fmt: skip
        filed = [x for x in ledger if x.route == "auto_filed"]
        queue = [x for x in ledger if x.route == "analyst"]
        routes = Counter(x.route for x in ledger)
        recovered = total(ledger, "recovered_inr")
        summary = (
            f"Ledger of {len(ledger)} deductions ({total(ledger, 'amount'):,.0f} INR deducted): "
            f"{total(ledger):,.0f} INR disputable; {routes['auto_filed']} filed "
            f"({total(filed):,.0f} INR), {routes['analyst']} with the analyst "
            f"({total(queue):,.0f} INR, {at_risk} due within {s.warn_days} days, {overdue} past the window). "
            f"Recovered so far {recovered:,.0f} INR."
        )
        ctx.note(summary)
        return ctx.result(
            TrackOutcomesOutput(
                ledger=ledger,
                deducted_inr=total(ledger, "amount"),
                disputable_inr=total(ledger),
                auto_filed_inr=total(filed),
                analyst_inr=total(queue),
                recovered_inr=recovered,
                at_risk=at_risk,
                overdue=overdue,
                by_reason_inr={k: round(v, 2) for k, v in sorted(by_reason.items())},
                by_retailer_inr={
                    k: round(v, 2) for k, v in sorted(by_retailer.items())
                },
                summary=summary,
            )
        )

    @staticmethod
    def _csv(ledger: list[LedgerRow]) -> str:
        buf = io.StringIO()
        cols = list(LedgerRow.model_fields)
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(cols)
        for row in ledger:
            d = row.model_dump()
            d["agreement_ids"] = "|".join(row.agreement_ids)
            w.writerow(["" if d[c] is None else d[c] for c in cols])
        return buf.getvalue()
