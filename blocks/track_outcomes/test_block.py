from __future__ import annotations

import datetime as dt
from pathlib import Path

from contract.block import make_context
from contract.store import Store

from .block import DisputeIn, TrackOutcomes, TrackOutcomesInput

RESULTS = [
    DisputeIn(deduction_id="D1", retailer_id="R1", finding="partial", reason="over_fee",
              amount=150000, disputable_amount=50000, route="auto_filed"),
    DisputeIn(deduction_id="D2", retailer_id="R1", finding="invalid", reason="wrong_stores",
              amount=250000, disputable_amount=250000, route="analyst"),
    DisputeIn(deduction_id="D3", retailer_id="R2", finding="valid", amount=90000, route="none"),
    DisputeIn(deduction_id="D4", retailer_id="R2", finding="invalid", reason="duplicate",
              amount=80000, disputable_amount=80000, route="analyst"),
]  # fmt: skip


def _store(outcomes: bool = False) -> Store:
    store = Store()
    store.meta = {"as_of_date": "2026-12-07"}
    store.write(
        "clean.deductions",
        [
            {"deduction_id": "D1", "date": dt.date(2026, 11, 1)},
            {
                "deduction_id": "D2",
                "date": dt.date(2026, 9, 20),
            },  # deadline 19 Dec: 12 days
            {"deduction_id": "D3", "date": dt.date(2026, 11, 1)},
            {"deduction_id": "D4", "date": dt.date(2026, 11, 20)},
        ],
    )
    if outcomes:
        store.write(
            "clean.dispute_outcomes",
            [{"deduction_id": "D1", "outcome": "credited", "recovered_inr": 50000.0}],
        )
    return store


def test_ledger_deadlines_priorities_and_totals(tmp_path: Path) -> None:
    ctx = make_context(store=_store(), outbox_dir=tmp_path)
    res = TrackOutcomes().run(TrackOutcomesInput(results=RESULTS), ctx)
    out = res.output
    by = {r.deduction_id: r for r in out.ledger}
    assert by["D2"].days_left == 12 and by["D2"].priority == "high"
    assert by["D4"].priority == "normal" and by["D3"].status == "closed: earned"
    assert by["D1"].status == "filed, awaiting the retailer"
    assert out.disputable_inr == 380000 and out.auto_filed_inr == 50000
    assert out.analyst_inr == 330000 and out.at_risk == 1 and out.recovered_inr == 0
    assert out.by_retailer_inr == {"R1": 300000, "R2": 80000}
    assert any(e.target.endswith("dispute_ledger.csv") for e in res.record.writes)


def test_outcomes_close_disputes_and_count_recovery() -> None:
    ctx = make_context(store=_store(outcomes=True))
    out = TrackOutcomes().run(TrackOutcomesInput(results=RESULTS), ctx).output
    by = {r.deduction_id: r for r in out.ledger}
    assert by["D1"].status == "closed: credited" and out.recovered_inr == 50000
