from __future__ import annotations

import json

from contract.block import make_context
from contract.model import FakeModel
from contract.store import Store

from .block import ClassifyNotesInput, ClassifyVisitNotes

FLAGS = {
    "display_absent": {
        "patterns": [
            r"\bno (?:end[- ]?cap|display)\b",
            r"display\b[^.]{0,20}\bnot (?:there|set up)",
        ],
        "topic_words": ["display", "end-cap", "end cap"],
    }
}
SAFE = [r"\bno (?:issues?|problems?)\b"]


def _store() -> Store:
    store = Store()
    store.load_rows(
        "raw.visits",
        [
            {"visit_id": "V1", "rep_notes": "No end-cap set up in this store."},
            {"visit_id": "V2", "rep_notes": "No issues, end-cap fully set up."},
            {
                "visit_id": "V3",
                "rep_notes": "Manager says the end cap went to a rival, none of ours.",
            },
            {"visit_id": "V4", "rep_notes": "Display looks good."},
            {"visit_id": "V5", "rep_notes": ""},
        ],
    )
    return store


def _settings(**extra: object) -> dict[str, object]:
    return {"table": "raw.visits", "flags": FLAGS, "safe_patterns": SAFE, **extra}


def test_keyword_rules_flag_clear_notes_and_leave_unclear_ones_uncertain() -> None:
    store = _store()
    out = (
        ClassifyVisitNotes()
        .run(ClassifyNotesInput(), make_context(store=store, settings=_settings()))
        .output
    )
    assert out.notes_read == 4
    by_id = {f.visit_id: f for f in out.flagged}
    assert by_id["V1"].flags["display_absent"] is True
    assert "V2" not in by_id and "V4" not in by_id  # safe note, positive note
    assert by_id["V3"].uncertain == ["display_absent"]
    assert out.uncertain_left == 1
    rows = {r["visit_id"]: r for r in store.query("SELECT * FROM clean.visit_notes")}
    assert (
        rows["V1"]["display_absent"] is True and rows["V2"]["display_absent"] is False
    )


def test_hybrid_sends_only_uncertain_notes_to_the_model() -> None:
    reply = {"notes": [{"visit_id": "V3", "flags": {"display_absent": True}}]}
    model = FakeModel([json.dumps(reply)])
    ctx = make_context(store=_store(), model=model, settings=_settings())
    out = ClassifyVisitNotes().run(ClassifyNotesInput(), ctx).output
    assert out.model_notes == 1 and out.uncertain_left == 0
    assert "V3:" in model.seen[0][-1].content and "V1:" not in model.seen[0][-1].content
    assert {f.visit_id for f in out.flagged if f.flags["display_absent"]} == {
        "V1",
        "V3",
    }


def test_model_failure_keeps_the_rules() -> None:
    ctx = make_context(store=_store(), model=FakeModel([]), settings=_settings())
    out = ClassifyVisitNotes().run(ClassifyNotesInput(), ctx).output
    assert out.uncertain_left == 1 and out.counts == {"display_absent": 1}
