"""The analyst workflow: a line's status, and which decisions are allowed next.

The frontend mirrors this; the API enforces it, so a stale browser tab cannot
file a dispute twice or file one for an earned deduction.
"""

from __future__ import annotations

from collections.abc import Sequence

from .schemas import Action, Decision, Deduction, Status

LABELS: dict[Action, str] = {
    "file": "Dispute filed by the analyst",
    "accept": "Deduction accepted (written off)",
    "hold": "On hold: more evidence needed",
    "credited": "Retailer credited the amount",
    "declined": "Retailer declined the dispute",
    "reopen": "Reopened",
}

_AFTER: dict[Action, Status] = {
    "file": "filed",
    "accept": "accepted",
    "hold": "held",
    "credited": "credited",
    "declined": "declined",
}


def status_of(row: Deduction, history: Sequence[Decision]) -> Status:
    last = history[-1] if history else None
    if last is not None and last.action != "reopen":
        return _AFTER[last.action]
    if row.route == "auto_filed":
        return "filed"
    if row.route == "analyst":
        return "open"
    return "earned"


def allowed(row: Deduction, history: Sequence[Decision]) -> set[Action]:
    status = status_of(row, history)
    decided = bool(history) and history[-1].action != "reopen"
    out: set[Action] = set()
    if status in ("open", "held"):
        out |= {"accept"}
        if row.disputable > 0 and row.pack:
            out.add("file")
        if status == "open":
            out.add("hold")
    if status == "filed":
        out |= {"credited", "declined"}
    if decided and status in ("filed", "accepted", "credited", "declined", "held"):
        out.add("reopen")
    return out
