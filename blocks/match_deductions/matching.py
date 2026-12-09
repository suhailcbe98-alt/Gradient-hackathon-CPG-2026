"""Matching messy reference text to agreements: pure functions, no I/O.

    names = exact_names(text, index)     tokens equal to an agreement id or promo code
    names = fuzzy_names(text, index)     ids in any spelling (A-017, a17, #A017),
                                         codes with any separators, case or one typo
    match = decide(deduction, names, index)

decide() applies the binding rule. A deduction matches every agreement its
text names. If it names some, only those of its own retailer count; if none of
them is its retailer's, or it names only ids or codes no agreement has, it has
no agreement. If it names nothing, it matches the agreement of its retailer
whose stores include every cited store and whose dates contain the period.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

_TOKEN = re.compile(r"[A-Za-z0-9]+(?:[-_/][A-Za-z0-9]+)*")
_ID = re.compile(
    r"(?<![A-Za-z0-9])([A-Za-z]{1,4})[\s#:\-]{0,2}0*(\d{1,4})(?![A-Za-z0-9])"
)
_ID_SHAPE = re.compile(r"^([A-Za-z]+)[-_ ]?0*(\d+)$")
_WORD = re.compile(r"[A-Za-z0-9]+")


def norm(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def shape(code: str) -> str:
    return "".join("L" if c.isalpha() else "D" for c in norm(code))


@dataclass(frozen=True)
class Agr:
    agreement_id: str
    retailer_id: str
    promo_code: str
    stores: frozenset[str]
    start: dt.date | None
    end: dt.date | None


@dataclass
class Ded:
    deduction_id: str
    retailer_id: str
    period_start: dt.date
    period_end: dt.date
    stores: list[str]
    text: str


@dataclass
class Names:
    """What a reference text names: agreement ids found, and how sure."""

    found: dict[str, float] = field(default_factory=dict)  # agreement_id -> score
    unknown: list[str] = field(
        default_factory=list
    )  # look like ids or codes, match none
    skipped: list[str] = field(
        default_factory=list
    )  # look like ids, but in context are not

    def add(self, agreement_id: str, score: float) -> None:
        self.found[agreement_id] = max(score, self.found.get(agreement_id, 0.0))


@dataclass
class Match:
    agreement_ids: list[str]
    how: str  # named | stores_dates | none
    confidence: float
    doubts: list[str]
    named_elsewhere: list[str]  # named agreements of another retailer


class Index:
    def __init__(self, agreements: list[Agr]) -> None:
        self.agreements = {a.agreement_id: a for a in agreements}
        self.ids: dict[tuple[str, int], str] = {}
        for a in agreements:
            m = _ID_SHAPE.match(a.agreement_id)
            if m:
                self.ids[(m[1].upper(), int(m[2]))] = a.agreement_id
        self.id_prefixes = {k[0] for k in self.ids}
        self.codes = {
            norm(a.promo_code): a.agreement_id for a in agreements if a.promo_code
        }
        self.code_shapes = {shape(c) for c in self.codes}
        lengths = [len(c) for c in self.codes] or [0]
        self.min_len, self.max_len = min(lengths), max(lengths)
        self.by_retailer: dict[str, list[Agr]] = {}
        for a in agreements:
            self.by_retailer.setdefault(a.retailer_id, []).append(a)


def exact_names(text: str, index: Index) -> Names:
    names = Names()
    by_code = {
        a.promo_code: a.agreement_id for a in index.agreements.values() if a.promo_code
    }
    for token in _TOKEN.findall(text):
        if token in index.agreements:
            names.add(token, 1.0)
        elif token in by_code:
            names.add(by_code[token], 1.0)
    return names


def fuzzy_names(
    text: str,
    index: Index,
    *,
    threshold: float = 0.85,
    context_words: tuple[str, ...] = (),
) -> Names:
    names = Names()
    # Agreement ids in any spelling.
    for m in _ID.finditer(text):
        prefix, number = m[1].upper(), int(m[2])
        if prefix not in index.id_prefixes:
            continue
        before = _WORD.findall(text[max(0, m.start() - 20) : m.start()].lower())
        if before and before[-1] in context_words:
            names.skipped.append(m.group(0))
            continue
        hit = index.ids.get((prefix, number))
        if hit:
            names.add(hit, 1.0)
        else:
            names.unknown.append(m.group(0).strip())
    # Promo codes with any separators or case, or one typo.
    words = _WORD.findall(text)
    seen: set[str] = set()
    for size in (1, 2, 3):
        for i in range(len(words) - size + 1):
            cand = norm("".join(words[i : i + size]))
            if cand in seen or not (
                index.min_len - 2 <= len(cand) <= index.max_len + 1
            ):
                continue
            seen.add(cand)
            if not (re.search(r"[A-Z]", cand) and re.search(r"\d", cand)):
                continue
            if cand in index.codes:
                names.add(index.codes[cand], 1.0)
                continue
            best, best_code = 0.0, ""
            for code in index.codes:
                if abs(len(code) - len(cand)) > 2 or code[:2] != cand[:2]:
                    continue
                matcher = SequenceMatcher(None, cand, code)
                if (
                    matcher.real_quick_ratio() < threshold
                    or matcher.quick_ratio() < threshold
                ):
                    continue
                ratio = matcher.ratio()
                if ratio > best:
                    best, best_code = ratio, code
            if best >= threshold:
                names.add(index.codes[best_code], round(best, 3))
            elif shape(cand) in index.code_shapes:
                names.unknown.append(" ".join(words[i : i + size]))
    # A code found by a longer window also matches its own pieces: keep unknowns
    # only when nothing was found.
    if names.found:
        names.unknown = [u for u in names.unknown if not _ID.fullmatch(u)]
    return names


def fits(d: Ded, index: Index) -> list[str]:
    """Agreements of the retailer whose stores and dates hold the deduction."""
    out = []
    for a in index.by_retailer.get(d.retailer_id, []):
        if a.start is None or a.end is None:
            continue
        if (
            set(d.stores) <= a.stores
            and a.start <= d.period_start
            and d.period_end <= a.end
        ):
            out.append(a.agreement_id)
    return sorted(out)


def _holds(d: Ded, a: Agr) -> bool:
    return (
        a.start is not None
        and a.end is not None
        and set(d.stores) <= a.stores
        and a.start <= d.period_start
        and d.period_end <= a.end
    )


def decide(d: Ded, names: Names, index: Index) -> Match:
    """Apply the binding rule. A doubt the data confirms is dropped: an
    approximate code whose agreement holds the deduction's stores and period, or
    an id-like word read as not an id when one agreement holds the deduction."""
    doubts: list[str] = []
    found_fit = fits(d, index)
    if names.skipped and not (not names.found and len(found_fit) == 1):
        doubts.append(f"read {names.skipped} as not an agreement id")
    if names.found:
        own = sorted(
            x for x in names.found if index.agreements[x].retailer_id == d.retailer_id
        )
        elsewhere = sorted(x for x in names.found if x not in own)
        score = min(names.found[x] for x in own) if own else 1.0
        approx = [x for x in own if names.found[x] < 0.97]
        if approx and not all(_holds(d, index.agreements[x]) for x in approx):
            doubts.append(f"a promo code matched only approximately ({score:.2f})")
        if own and elsewhere:
            doubts.append(f"also names {elsewhere} of another retailer")
        if own and names.unknown:
            doubts.append(f"also names {names.unknown}, found in no agreement")
        if own:
            return Match(own, "named", score, doubts, elsewhere)
        return Match(
            [],
            "none",
            0.9,
            [*doubts, "names only another retailer's agreements"],
            elsewhere,
        )
    if names.unknown:
        return Match(
            [],
            "none",
            0.85,
            [*doubts, f"names {names.unknown}, found in no agreement"],
            [],
        )
    found = found_fit
    if len(found) == 1:
        return Match(found, "stores_dates", 0.95, doubts, [])
    if len(found) > 1:
        return Match(
            found[:1],
            "stores_dates",
            0.5,
            [*doubts, f"several agreements fit: {found}"],
            [],
        )
    return Match([], "none", 0.9, doubts, [])
