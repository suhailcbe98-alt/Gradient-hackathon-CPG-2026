from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from contract.block import make_context
from contract.model import FakeModel
from contract.store import Store

from .block import ParseAgreements, ParseAgreementsInput

TABLES = {
    "retailers_table": "raw.retailers",
    "stores_table": "raw.stores",
    "products_table": "raw.products",
}

BASE = """# Promotion Agreement A001

**Between:** Sunvale and Navya Hypermarkets (R01)
**Signed:** 12 February 2026

The Retailer will run an end-cap display for P001 in stores S0001, S0002 and S0003.
The promotion starts on 1 March 2026 and ends on 31 May 2026.
The Brand pays a monthly fee of Rs. 1.25 lakh.
At least 70% of the stores visited in a month must show the display.
A handling charge of Rs. 2,500 applies per paper claim.
Promo code: NAV26-EC-1234.
"""
AMEND_1 = "Amendment No. 1 to A001 (Navya, 2 March 2026)\n\nThe end date is changed to 30 June 2026.\n"
AMEND_2 = "Amendment 2 to A001.\n\nThe store list is replaced with S0001, S0004.\nThe monthly fee is revised to INR 90,000.\n"
CLUSTER_DOC = """A002: shelf placement for Navya Hypermarkets in the NAV-WEST cluster,
P001, from 2026-04-01 to 2026-04-30. Monthly fee INR 50,000. Compliance threshold 80%.
Agreed shelf share 35% of the category shelf. Promotion code NAV26-SP-5555.
"""
HARD_DOC = (
    "A003. Navya will give us a nice end-cap sometime next spring. Fee as discussed."
)


def _store(tmp: Path, docs: dict[str, str]) -> Store:
    (tmp / "retailers.csv").write_text("retailer_id,name\nR01,Navya Hypermarkets\n")
    (tmp / "stores.csv").write_text(
        "store_id,retailer_id,region,cluster\n"
        "S0001,R01,North,NAV-NORTH\nS0002,R01,North,NAV-NORTH\n"
        "S0003,R01,North,NAV-NORTH\nS0004,R01,West,NAV-WEST\nS0005,R01,West,NAV-WEST\n"
    )
    (tmp / "products.csv").write_text(
        "product_id,brand,category,list_price\nP001,B,c,10\n"
    )
    (tmp / "agreements").mkdir()
    for name, text in docs.items():
        (tmp / "agreements" / f"{name}.md").write_text(text, encoding="utf-8")
    store = Store()
    store.load_dir(tmp)
    return store


def test_rules_read_terms_and_apply_amendments(tmp_path: Path) -> None:
    store = _store(
        tmp_path,
        {
            "A001": BASE,
            "A001_amend_1": AMEND_1,
            "A001_amend_2": AMEND_2,
            "A002": CLUSTER_DOC,
        },
    )
    ctx = make_context(store=store, settings={**TABLES, "method": "rules"})
    out = ParseAgreements().run(ParseAgreementsInput(), ctx).output
    a1, a2 = out.agreements
    assert a1.retailer_id == "R01" and a1.mechanic == "display"
    assert (a1.start_date, a1.end_date) == (dt.date(2026, 3, 1), dt.date(2026, 6, 30))
    assert a1.stores == ["S0001", "S0004"] and a1.monthly_fee == 90000.0
    assert a1.threshold_pct == 70.0 and a1.promo_code == "NAV26-EC-1234"
    assert a1.sources["end"] == "A001_amend_1" and a1.sources["fee"] == "A001_amend_2"
    assert a1.sources["start"] == "A001" and a1.sources["threshold"] == "A001"
    assert "30 June 2026" in a1.quotes["end"]
    assert a2.cluster == "NAV-WEST" and a2.stores == ["S0004", "S0005"]
    assert a2.agreed_share_pct == 35.0 and a2.threshold_pct == 80.0
    assert out.problem_documents == []
    rows = store.query(
        "SELECT agreement_id, monthly_fee, end_date FROM clean.agreements"
    )
    assert (
        rows[0]["monthly_fee"] == 90000.0 and str(rows[0]["end_date"]) == "2026-06-30"
    )
    assert len(store.query("SELECT * FROM clean.agreement_stores")) == 4


def test_hybrid_sends_only_unreadable_documents_to_the_model_and_repairs(
    tmp_path: Path,
) -> None:
    store = _store(tmp_path, {"A001": BASE, "A003": HARD_DOC})
    bad = {"retailer": "R01", "store_ids": ["S0002"], "mechanic": "display",
           "start_date": "2026-03-01", "end_date": "2026-03-15",
           "monthly_fee_inr": 40000, "compliance_threshold_pct": 75, "promo_code": "X-1"}  # fmt: skip
    good = {**bad, "end_date": "2026-03-31"}
    model = FakeModel([json.dumps(bad), json.dumps(good)])
    ctx = make_context(
        store=store, model=model, settings={**TABLES, "method": "hybrid"}
    )
    out = ParseAgreements().run(ParseAgreementsInput(), ctx).output
    a1, a3 = out.agreements
    assert a1.method == "rules"  # read cleanly: no model call
    assert a3.method == "model" and a3.end_date == dt.date(2026, 3, 31)
    assert len(model.seen) == 2  # first reply failed validation, one repair
    assert "fail validation" in model.seen[1][-1].content
    assert out.model_documents == 1


def test_offline_keeps_rules_and_reports_problems(tmp_path: Path) -> None:
    store = _store(tmp_path, {"A003": HARD_DOC})
    ctx = make_context(store=store, settings=TABLES)
    out = ParseAgreements().run(ParseAgreementsInput(), ctx).output
    assert out.problem_documents == ["A003"]
    assert any("fee" in p for p in out.agreements[0].problems)
