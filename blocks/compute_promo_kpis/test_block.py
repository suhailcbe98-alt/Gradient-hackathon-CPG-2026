from __future__ import annotations

import datetime as dt
from typing import Any

from contract.block import make_context
from contract.store import Store

from .block import ComputePromoKpis, PromoKpisInput


def _visit(vid: str, store: str, day: int, **kw: Any) -> dict[str, Any]:
    row: dict[str, Any] = {"visit_id": vid, "store_id": store, "date": dt.date(2026, 3, day),
                           "display_present": None, "shelf_share_pct": None,
                           "promo_price_seen": None, "out_of_stock": False}  # fmt: skip
    row.update(kw)
    return row


def _store() -> Store:
    store = Store()
    store.write(
        "clean.agreements",
        [
            {"agreement_id": "A1", "mechanic": "display", "agreed_share_pct": 0.0,
             "start_date": dt.date(2026, 3, 1), "end_date": dt.date(2026, 3, 31)},
            {"agreement_id": "A2", "mechanic": "shelf_placement", "agreed_share_pct": 30.0,
             "start_date": dt.date(2026, 3, 1), "end_date": dt.date(2026, 3, 31)},
        ],
    )  # fmt: skip
    store.write(
        "clean.agreement_stores",
        [{"agreement_id": "A1", "store_id": s} for s in ("S1", "S2", "S3", "S4")]
        + [{"agreement_id": "A2", "store_id": "S9"}],
    )
    store.write(
        "clean.visits",
        [
            _visit("V1", "S1", 2, display_present=True),
            _visit("V2", "S1", 9, display_present=True),  # 2/2 show: complies
            _visit("V3", "S2", 3, display_present=True),
            _visit("V4", "S2", 4, display_present=False),  # 1/2: exactly half, fails
            _visit("V5", "S3", 5, display_present=True),  # note says no display: fails
            _visit(
                "V6", "S4", 6, display_present=True, out_of_stock=True
            ),  # oos: fails
            _visit("V7", "S9", 6, shelf_share_pct=30.0),  # at the agreed share: shows
            _visit("V8", "S1", 7, display_present=None),
        ],
    )
    store.write(
        "clean.visit_notes",
        [{"visit_id": "V5", "display_absent": True, "price_absent": False},
         {"visit_id": "V7", "display_absent": True, "price_absent": False}],
    )  # fmt: skip
    return store


def test_compliance_follows_the_rules() -> None:
    store = _store()
    out = ComputePromoKpis().run(PromoKpisInput(), make_context(store=store)).output
    assert out.used_note_flags and out.sales_weeks == 0
    stores = {
        r["store_id"]: r
        for r in store.query(
            "SELECT * FROM kpi.store_month_compliance WHERE agreement_id = 'A1'"
        )
    }
    # S1 has 3 visits, 2 showing (V8 is empty): 2*2 > 3, complies.
    assert stores["S1"]["complies"] is True
    assert stores["S2"]["complies"] is False and stores["S3"]["complies"] is False
    assert stores["S4"]["complies"] is False
    month = store.query(
        "SELECT * FROM kpi.agreement_month_compliance WHERE agreement_id = 'A1'"
    )[0]
    assert (
        month["stores_total"],
        month["stores_visited"],
        month["stores_complying"],
    ) == (4, 4, 1)
    assert month["compliance_rate"] == 0.25
    assert month["failing_stores"] == "S2|S3|S4"
    shelf = store.query(
        "SELECT * FROM kpi.agreement_month_compliance WHERE agreement_id = 'A2'"
    )[0]
    assert shelf["stores_complying"] == 1  # shelf share is never overridden by notes
