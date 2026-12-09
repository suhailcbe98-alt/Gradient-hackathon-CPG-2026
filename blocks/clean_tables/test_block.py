from __future__ import annotations

import pytest

from contract.block import make_context
from contract.store import Store

from .block import CleanTables, CleanTablesInput

SPEC = {
    "source": "raw.visits",
    "target": "clean.visits",
    "columns": {
        "visit_id": "text",
        "store_id": "text",
        "date": "date",
        "display_present": "boolean",
        "shelf_share_pct": "number",
        "stores": "list",
        "rep_notes": "text",
    },
    "key": ["visit_id"],
    "required": ["visit_id", "store_id"],
}


def _store() -> Store:
    store = Store()
    store.load_rows(
        "raw.visits",
        [
            {"visit_id": "V1", "store_id": "S1", "date": "2026-03-04",
             "display_present": "TRUE", "shelf_share_pct": "35", "stores": " S1 | S2 |"},
            {"visit_id": "V2", "store_id": "S2", "date": "2026-03-05",
             "display_present": "no", "shelf_share_pct": "", "stores": ""},
            {"visit_id": "V2", "store_id": "S2", "date": "2026-03-06",
             "display_present": "yes", "shelf_share_pct": "1,200", "stores": "S9"},
            {"visit_id": "V3", "store_id": "", "date": "bad",
             "display_present": "", "shelf_share_pct": "x", "stores": ""},
        ],
    )  # fmt: skip
    return store


def test_casts_types_and_drops_bad_rows() -> None:
    store = _store()
    ctx = make_context(store=store, settings={"tables": [SPEC]})
    out = CleanTables().run(CleanTablesInput(), ctx).output
    report = out.tables[0]
    assert (report.raw_rows, report.clean_rows) == (4, 2)
    assert (report.dropped_missing, report.dropped_duplicate) == (1, 1)
    assert report.missing_columns == ["rep_notes"]
    rows = {r["visit_id"]: r for r in store.query("SELECT * FROM clean.visits")}
    assert rows["V1"]["display_present"] is True
    assert rows["V1"]["shelf_share_pct"] == 35.0
    assert rows["V1"]["stores"] == "S1|S2"
    assert str(rows["V1"]["date"]) == "2026-03-04"
    assert rows["V2"]["display_present"] in (False, True)
    assert rows["V1"]["rep_notes"] is None


def test_unknown_table_fails_or_is_skipped() -> None:
    spec = {**SPEC, "source": "raw.nothing"}
    with pytest.raises(ValueError):
        CleanTables().run(CleanTablesInput(), make_context(settings={"tables": [spec]}))
    ctx = make_context(settings={"tables": [spec], "skip_missing_tables": True})
    assert CleanTables().run(CleanTablesInput(), ctx).output.tables == []


def test_rejects_writing_outside_clean() -> None:
    spec = {**SPEC, "target": "kpi.visits"}
    with pytest.raises(ValueError):
        CleanTables().run(
            CleanTablesInput(),
            make_context(store=_store(), settings={"tables": [spec]}),
        )
