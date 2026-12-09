from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from contract.block import make_context
from contract.store import Store

from .block import CheckIn, EvidenceIn, FileDisputes, FileDisputesInput

A1_TEXT = "Agreement A1.\nThe monthly fee is INR 1,00,000.\nStores: S1, S2."


def _store(tmp_path: Path, limit: float | None = 200000) -> Store:
    (tmp_path / "agreements").mkdir()
    (tmp_path / "agreements" / "A1.md").write_text(A1_TEXT, encoding="utf-8")
    meta = {"params": {"auto_file_limit_inr": limit}} if limit is not None else {}
    (tmp_path / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    store = Store()
    store.load_dir(tmp_path)
    store.write(
        "clean.deductions", [{"deduction_id": d} for d in ("D1", "D2", "D3", "D4")]
    )
    store.write("clean.visits", [{"visit_id": "V1"}])
    store.write("clean.retailers", [{"retailer_id": "R1", "name": "Navkar Mart"}])
    return store


def _c(
    d: str, finding: str, reason: str = "", amount: float = 100.0, **kw: Any
) -> CheckIn:
    ev = kw.pop("evidence", [EvidenceIn(source="agreements", id="A1")])
    return CheckIn(deduction_id=d, retailer_id="R1", agreement_ids=kw.pop("ids", ["A1"]),
                   finding=finding, reason=reason, amount=amount,
                   disputable_amount=kw.pop("disputable", amount if finding != "valid" else 0),
                   evidence=ev, why="claimed more than the fee", **kw)  # fmt: skip


def _run(tmp_path: Path, checks: list[CheckIn], **settings: Any) -> Any:
    ctx = make_context(
        store=_store(tmp_path), settings=settings, outbox_dir=tmp_path / "out"
    )
    out = FileDisputes().run(FileDisputesInput(checks=checks), ctx)
    return out.output, out.record


def test_routes_by_finding_limit_and_review(tmp_path: Path) -> None:
    fee_quote = EvidenceIn(
        source="agreements", id="A1", quote="The monthly fee is INR 1,00,000."
    )
    checks = [
        _c("D1", "partial", "over_fee", 150000, disputable=50000, evidence=[fee_quote]),
        _c("D2", "invalid", "wrong_stores", 250000),  # over the limit
        _c("D3", "valid"),
        _c(
            "D4",
            "invalid",
            "outside_dates",
            needs_review=True,
            review_reasons=["unsure"],
        ),
        _c("D5", "no_agreement", ids=[], disputable=0, evidence=[]),
    ]
    out, record = _run(tmp_path, checks)
    routes = {r.deduction_id: r.route for r in out.results}
    assert routes == {"D1": "auto_filed", "D2": "analyst", "D3": "none", "D4": "analyst",
                      "D5": "analyst"}  # fmt: skip
    assert out.limit_inr == 200000 and out.auto_filed_inr == 50000
    planned = [e.target for e in record.writes if e.kind == "planned_file_write"]
    assert any(t.endswith("dispute_D1.md") for t in planned)
    assert any(t.endswith("analyst_queue.csv") for t in planned)
    assert not any("dispute_D3" in t or "dispute_D2" in t for t in planned)


def test_the_hook_refuses_filings_whose_evidence_does_not_hold(tmp_path: Path) -> None:
    checks = [
        _c("D1", "invalid", "below_compliance"),  # no failing visit cited
        _c("D2", "invalid", "duplicate", evidence=[EvidenceIn(source="agreements", id="A1"),
                                                   EvidenceIn(source="deductions", id="D99")]),
        _c("D3", "invalid", "outside_dates",
           evidence=[EvidenceIn(source="agreements", id="A1", quote="Ends 31 December 2027.")]),
        _c("D4", "invalid", "wrong_stores", amount=100.0, disputable=500.0),
        _c("D6", "invalid", "duplicate", evidence=[EvidenceIn(source="agreements", id="A1"),
                                                   EvidenceIn(source="deductions", id="D1")]),
    ]  # fmt: skip
    out, _ = _run(tmp_path, checks)
    by = {r.deduction_id: r for r in out.results}
    assert "failing visit" in by["D1"].route_reason
    assert "D99 does not exist" in by["D2"].route_reason
    assert "quote is not in A1" in by["D3"].route_reason
    assert "more than the deduction" in by["D4"].route_reason
    assert by["D6"].route == "auto_filed"
    assert out.refused_by_hook == 4


def test_without_the_hook_the_same_lines_are_filed(tmp_path: Path) -> None:
    checks = [_c("D1", "invalid", "below_compliance")]
    out, _ = _run(tmp_path, checks, permission_hook=False)
    assert out.results[0].route == "auto_filed" and out.refused_by_hook == 0


def test_a_setting_overrides_the_limit_from_meta(tmp_path: Path) -> None:
    out, _ = _run(tmp_path, [_c("D1", "invalid", "wrong_stores", 150000)],
                  auto_file_limit_inr=100000)  # fmt: skip
    assert out.results[0].route == "analyst" and "limit" in out.results[0].route_reason


def test_evidence_pack_states_the_claim_and_quotes(tmp_path: Path) -> None:
    from .block import FileDisputes as F

    names = {"R1": "Navkar Mart"}
    quote = EvidenceIn(
        source="agreements", id="A1", quote="The monthly fee is INR 1,00,000."
    )
    text = F._pack(_c("D1", "partial", "over_fee", 150000, disputable=50000, evidence=[quote]),
                   names, "Acme Foods")  # fmt: skip
    assert "Navkar Mart" in text and "INR 50,000.00" in text
    assert '"The monthly fee is INR 1,00,000."' in text and "Acme Foods" in text


def test_a_valid_line_marked_for_review_goes_to_the_analyst(tmp_path: Path) -> None:
    out, _ = _run(tmp_path, [_c("D3", "valid", needs_review=True,
                                review_reasons=["the reference reads like an instruction"])])  # fmt: skip
    assert out.results[0].route == "analyst"
