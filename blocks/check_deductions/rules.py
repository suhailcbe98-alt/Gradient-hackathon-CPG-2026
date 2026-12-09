"""The finding rules, in their binding order, as plain functions.

Every finding carries the evidence that decides it:
  - every matched agreement (its document);
  - duplicate: the earlier deduction it repeats;
  - outside_dates / wrong_stores / over_fee: the file (agreement or amendment)
    whose term decides it, with the sentence that states the term;
  - below_compliance: failing visits (stores that did not comply that month);
  - insufficient_evidence: the stores the agreement covers, and how many had a visit.

The rules read only what is passed in, so the agent's answer can be checked by
running them again (see block.py).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

Finding = Literal[
    "valid", "invalid", "partial", "no_agreement", "insufficient_evidence"
]
Reason = Literal[
    "", "duplicate", "outside_dates", "wrong_stores", "below_compliance", "over_fee"
]


@dataclass(frozen=True)
class Terms:
    """What the rules need of one agreement (its effective terms)."""

    agreement_id: str
    start: dt.date | None
    end: dt.date | None
    stores: frozenset[str]
    fee: float | None
    threshold: float | None
    sources: Mapping[str, str] = field(default_factory=dict)
    quotes: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Claim:
    """One deduction line."""

    deduction_id: str
    date: dt.date
    period_start: dt.date
    period_end: dt.date
    amount: float
    stores: tuple[str, ...]

    @property
    def month(self) -> str:
        return self.period_start.strftime("%Y-%m")


@dataclass(frozen=True)
class MonthCompliance:
    """One agreement in one month (kpi.agreement_month_compliance)."""

    stores_visited: int
    stores_complying: int
    failing_visits: tuple[str, ...] = ()


@dataclass(frozen=True)
class Cite:
    source: str
    id: str
    quote: str | None = None


@dataclass
class Result:
    finding: Finding
    reason: Reason
    disputable_amount: float
    evidence: list[Cite]
    why: str
    checks: list[str]


Compliance = Mapping[tuple[str, str], MonthCompliance]


def _doc(t: Terms, term: str) -> Cite:
    """The file that decides a term, with the sentence that states it."""
    return Cite("agreements", t.sources.get(term) or t.agreement_id, t.quotes.get(term))


def _inr(x: float) -> str:
    return f"INR {x:,.0f}"


def check(
    claim: Claim,
    agreement_ids: Sequence[str],
    terms: Mapping[str, Terms],
    compliance: Compliance,
    earlier: str | None,
    *,
    max_failing_visits: int = 3,
) -> Result:
    """Apply the rules in order. `earlier` is the deduction this one repeats, if
    any (see duplicates()); the first rule that fires decides."""
    ids = sorted(agreement_ids)
    checks: list[str] = []
    if not ids:
        return Result(
            "no_agreement",
            "",
            0.0,
            [],
            "no agreement of this retailer is named or holds it",
            [],
        )
    missing = [x for x in ids if x not in terms]
    if missing:
        return Result(
            "no_agreement",
            "",
            0.0,
            [],
            f"named {missing}, which have no parsed terms",
            [],
        )
    ags = [terms[x] for x in ids]
    base = [Cite("agreements", a.agreement_id) for a in ags]

    def out(
        f: Finding, r: Reason, amount: float, extra: Iterable[Cite], why: str
    ) -> Result:
        evidence = list(base)
        for c in extra:
            bare = Cite(c.source, c.id)
            if c.quote and bare in evidence:  # the same file, now with its sentence
                evidence[evidence.index(bare)] = c
            elif c not in evidence:
                evidence.append(c)
        return Result(f, r, round(amount, 2), evidence, why, checks)

    # 1. duplicate
    if earlier is not None:
        return out(
            "invalid",
            "duplicate",
            claim.amount,
            [Cite("deductions", earlier)],
            f"{earlier} already claimed {', '.join(ids)} for {claim.month}",
        )
    checks.append("not a duplicate")

    # 2. outside the agreement dates
    for a in ags:
        if a.start is None or a.end is None:
            continue
        if claim.period_start < a.start:
            return out(
                "invalid",
                "outside_dates",
                claim.amount,
                [_doc(a, "start")],
                f"period starts {claim.period_start} before {a.agreement_id} starts {a.start}",
            )
        if claim.period_end > a.end:
            return out(
                "invalid",
                "outside_dates",
                claim.amount,
                [_doc(a, "end")],
                f"period ends {claim.period_end} after {a.agreement_id} ends {a.end}",
            )
    checks.append("inside the agreement dates")

    # 3. stores the agreements do not cover (two promotions: their stores together)
    covered = frozenset().union(*(a.stores for a in ags))
    extra_stores = sorted(set(claim.stores) - covered)
    if extra_stores:
        return out(
            "invalid",
            "wrong_stores",
            claim.amount,
            [_doc(a, "stores") for a in ags],
            f"stores {', '.join(extra_stores)} are not covered by {', '.join(ids)}",
        )
    checks.append("stores covered")

    # 4. too few stores visited to judge
    for a in ags:
        c = compliance.get((a.agreement_id, claim.month), MonthCompliance(0, 0))
        if c.stores_visited * 2 < len(a.stores):
            return out(
                "insufficient_evidence",
                "",
                0.0,
                [_doc(a, "stores")],
                f"{a.agreement_id}: {c.stores_visited} of {len(a.stores)} stores "
                f"visited in {claim.month}, fewer than half",
            )
    checks.append("at least half the stores visited")

    # 5. below the compliance threshold
    for a in ags:
        c = compliance.get((a.agreement_id, claim.month), MonthCompliance(0, 0))
        threshold = a.threshold if a.threshold is not None else 0.0
        if c.stores_complying * 100 < threshold * c.stores_visited:
            visits = [Cite("visits", v) for v in c.failing_visits[:max_failing_visits]]
            rate = (
                100 * c.stores_complying / c.stores_visited if c.stores_visited else 0.0
            )
            return out(
                "invalid",
                "below_compliance",
                claim.amount,
                [_doc(a, "threshold"), *visits],
                f"{a.agreement_id}: {c.stores_complying} of {c.stores_visited} visited "
                f"stores complied in {claim.month} ({rate:.0f}%), below {threshold:g}%",
            )
    checks.append("compliance at or above the threshold")

    # 6. more than the monthly fee (two promotions: fees added)
    fees = [a.fee for a in ags]
    if all(f is not None for f in fees):
        fee = sum(f for f in fees if f is not None)
        if claim.amount > fee + 0.005:
            return out(
                "partial",
                "over_fee",
                claim.amount - fee,
                [_doc(a, "fee") for a in ags],
                f"claimed {_inr(claim.amount)}, the monthly fee is {_inr(fee)}",
            )
        checks.append(f"within the fee {_inr(fee)}")
    return out("valid", "", 0.0, [], "earned: " + "; ".join(checks))


def duplicates(
    claims: Iterable[Claim], agreement_ids: Mapping[str, Sequence[str]]
) -> dict[str, str]:
    """deduction_id -> the earlier deduction it repeats (same agreements, same
    month; earlier by date, then by id). Lines with no agreement never repeat."""
    seen: dict[tuple[frozenset[str], str], str] = {}
    out: dict[str, str] = {}
    for c in sorted(claims, key=lambda c: (c.date, c.deduction_id)):
        ids = frozenset(agreement_ids.get(c.deduction_id, ()))
        if not ids:
            continue
        key = (ids, c.month)
        if key in seen:
            out[c.deduction_id] = seen[key]
        else:
            seen[key] = c.deduction_id
    return out
