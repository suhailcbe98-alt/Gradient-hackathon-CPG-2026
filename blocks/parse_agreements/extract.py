"""Rule-based extraction of promotion terms from agreement and amendment text.

Pure functions, no I/O. Each finder looks for a value by its pattern and decides
between candidates by the words around it ("monthly fee", "compliance",
"shelf share"), so the same code reads prose, tables, lists and emails.
"""

from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass, field

_MONTH_NUM = {
    name: i
    for i in range(1, 13)
    for name in (calendar.month_name[i].lower(), calendar.month_abbr[i].lower())
}
_MONTH_NUM["sept"] = 9
_MONTH_RE = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DATE_RES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), "ymd"),
    (
        re.compile(
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/]+({_MONTH_RE})\.?[\s\-/,]+(\d{{4}})\b",
            re.I,
        ),
        "d_name_y",
    ),
    (
        re.compile(
            rf"\b({_MONTH_RE})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I
        ),
        "name_d_y",
    ),
    (re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b"), "d_m_y"),
]
_AMOUNT_RE = re.compile(
    r"(?:(?:INR|Rs\.?|₹)\s*(?P<a>\d[\d,]*(?:\.\d+)?)\s*(?P<au>lakhs?|lacs?|crores?)?"
    r"|(?P<b>\d[\d,]*(?:\.\d+)?)\s*(?P<bu>lakhs?|lacs?|crores?)\b"
    r"|(?P<c>\d[\d,]*(?:\.\d+)?)\s*(?:rupees|INR)\b)",
    re.I,
)
_PCT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b|per\s*cent\b)", re.I)
_CODE_LABEL_RE = re.compile(r"promo(?:tion(?:al)?)?\s*code|\bcode\b", re.I)
_CODE_TOKEN_RE = re.compile(
    r"\b([A-Z0-9]{2,}(?:[-/][A-Z0-9]+)+|[A-Z]{2,}\d{2,}[A-Z0-9]*)\b"
)
_UNIT = {"lakh": 100_000, "lac": 100_000, "crore": 10_000_000}

MECHANIC_WORDS = {
    "display": ("display", "end-cap", "end cap", "endcap", "gondola", "floor stand"),
    "shelf_placement": (
        "shelf placement",
        "shelf space",
        "planogram",
        "eye-level",
        "eye level",
        "shelf share",
        "category shelf",
    ),
    "price_cut": (
        "price reduction",
        "price cut",
        "promotional price",
        "price offer",
        "price discount",
        "discount",
        "offer price",
        "promo price",
        "tpr",
    ),
}
FEE_BAD_WORDS = ("handling", "interest", "penalty", "per claim", "late payment")
_START_CUES = ("start", "begin", "commenc", "from", "effective")
_END_CUES = ("end", "until", "till", "through", "expir", "extend", "conclud", " to ")


@dataclass
class Found:
    """A value and the line it was read from (the quote for evidence)."""

    value: object
    quote: str


@dataclass
class BaseTerms:
    retailer_id: str | None = None
    stores: list[str] = field(default_factory=list)
    cluster: str | None = None
    products: list[str] = field(default_factory=list)
    mechanic: str | None = None
    start: dt.date | None = None
    end: dt.date | None = None
    fee: float | None = None
    threshold: float | None = None
    share: float | None = None
    code: str | None = None
    quotes: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


@dataclass
class AmendTerms:
    start: dt.date | None = None
    end: dt.date | None = None
    stores_replace: list[str] | None = None
    stores_add: list[str] = field(default_factory=list)
    stores_remove: list[str] = field(default_factory=list)
    cluster: str | None = None
    fee: float | None = None
    threshold: float | None = None
    share: float | None = None
    quotes: dict[str, str] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return (
            self.start is None
            and self.end is None
            and self.stores_replace is None
            and not self.stores_add
            and not self.stores_remove
            and self.cluster is None
            and self.fee is None
            and self.threshold is None
            and self.share is None
        )


@dataclass
class Vocabulary:
    """The ids the data knows, so text is matched against real ids only."""

    retailers: dict[str, str]  # id -> name
    store_retailer: dict[str, str]  # store id -> retailer id
    clusters: dict[str, list[str]]  # cluster -> store ids
    products: list[str]
    _store_re: re.Pattern[str] | None = None
    _cluster_re: re.Pattern[str] | None = None
    _product_re: re.Pattern[str] | None = None

    def _alternation(self, words: list[str]) -> re.Pattern[str] | None:
        if not words:
            return None
        ordered = sorted(words, key=len, reverse=True)
        body = "|".join(re.escape(w) for w in ordered)
        return re.compile(rf"(?<![A-Za-z0-9_-])(?:{body})(?![A-Za-z0-9_-])")

    def stores_in(self, text: str) -> list[str]:
        if self._store_re is None:
            self._store_re = self._alternation(list(self.store_retailer))
        return _unique(self._store_re.findall(text)) if self._store_re else []

    def clusters_in(self, text: str) -> list[str]:
        if self._cluster_re is None:
            self._cluster_re = self._alternation(list(self.clusters))
        return _unique(self._cluster_re.findall(text)) if self._cluster_re else []

    def products_in(self, text: str) -> list[str]:
        if self._product_re is None:
            self._product_re = self._alternation(self.products)
        return _unique(self._product_re.findall(text)) if self._product_re else []


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


_BOUNDARY = re.compile(r"[.!?](?=\s+[A-Z*#|\-])|\n")


def sentence_of(text: str, pos: int) -> str:
    """The sentence (or line, whichever is shorter) around a position."""
    start = 0
    for m in _BOUNDARY.finditer(text, 0, pos):
        start = m.end()
    nxt = _BOUNDARY.search(text, pos)
    end = len(text) if nxt is None else nxt.start() + (nxt.group() != "\n")
    return text[start:end].strip()


def line_of(text: str, pos: int) -> str:
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start : end if end != -1 else len(text)].strip()


def find_dates(text: str) -> list[tuple[dt.date, int, int]]:
    """Every date in the text, in order, as (date, start, end). Day-first for numbers."""
    found: list[tuple[dt.date, int, int]] = []
    taken: list[tuple[int, int]] = []
    for pattern, kind in _DATE_RES:
        for m in pattern.finditer(text):
            if any(m.start() < e and s < m.end() for s, e in taken):
                continue
            try:
                if kind == "ymd":
                    d = dt.date(int(m[1]), int(m[2]), int(m[3]))
                elif kind == "d_name_y":
                    d = dt.date(int(m[3]), _MONTH_NUM[m[2].lower()[:3]], int(m[1]))
                elif kind == "name_d_y":
                    d = dt.date(int(m[3]), _MONTH_NUM[m[1].lower()[:3]], int(m[2]))
                else:
                    d = dt.date(int(m[3]), int(m[2]), int(m[1]))
            except (ValueError, KeyError):
                continue
            found.append((d, m.start(), m.end()))
            taken.append((m.start(), m.end()))
    return sorted(found, key=lambda f: f[1])


def is_month_start(d: dt.date) -> bool:
    return d.day == 1


def is_month_end(d: dt.date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _cue(before: str, cues: tuple[str, ...]) -> bool:
    return any(c in before for c in cues)


def find_period(text: str) -> tuple[Found | None, Found | None, list[str]]:
    """Start and end of the promotion. Dates on signature lines are ignored."""
    notes: list[str] = []
    dates = [
        (d, s, e)
        for d, s, e in find_dates(text)
        if not re.search(r"\b(sign|dated|date:)", line_of(text, s).lower())
    ]
    if not dates:
        return None, None, ["no dates found"]
    starts, ends = [], []
    for d, s, _ in dates:
        before = text[max(0, s - 40) : s].lower()
        if _cue(before, _START_CUES) and not _cue(
            before[-12:], (" to ", "until", "till")
        ):
            starts.append((d, s))
        elif _cue(before, _END_CUES):
            ends.append((d, s))
    start = next((x for x in starts if is_month_start(x[0])), None)
    end = next(
        (x for x in ends if is_month_end(x[0]) and (not start or x[0] > start[0])), None
    )
    if start is None or end is None:
        # Fall back to the one pair of a month start and a later month end.
        firsts = [(d, s) for d, s, _ in dates if is_month_start(d)]
        lasts = [(d, s) for d, s, _ in dates if is_month_end(d)]
        pairs = [(a, b) for a in firsts for b in lasts if b[0] > a[0]]
        if pairs:
            if len({(a[0], b[0]) for a, b in pairs}) > 1:
                notes.append("several possible periods; took the first")
            start, end = start or pairs[0][0], end or pairs[0][1]
    out_start = Found(start[0], line_of(text, start[1])) if start else None
    out_end = Found(end[0], line_of(text, end[1])) if end else None
    if out_start is None or out_end is None:
        notes.append("could not tell start and end dates apart")
    return out_start, out_end, notes


def _amount(m: re.Match[str]) -> float:
    num = m["a"] or m["b"] or m["c"] or "0"
    unit = (m["au"] or m["bu"] or "").lower().rstrip("s")
    value = float(num.replace(",", ""))
    return round(value * _UNIT.get(unit, 1), 2)


def find_fee(text: str) -> tuple[Found | None, list[str]]:
    best: list[tuple[int, float, str]] = []
    for m in _AMOUNT_RE.finditer(text):
        line = line_of(text, m.start()).lower()
        if any(w in sentence_of(text, m.start()).lower() for w in FEE_BAD_WORDS):
            continue
        before = text[max(0, m.start() - 60) : m.start()].lower()
        around = before + text[m.end() : m.end() + 40].lower()
        score = 0
        if "fee" in before or "fee" in line:
            score += 3
        if re.search(
            r"per (calendar )?month|monthly|every month|a month|/month|month", around
        ):
            score += 2
        if score:
            best.append((score, _amount(m), sentence_of(text, m.start())))
    if not best:
        return None, ["no monthly fee found"]
    top = max(b[0] for b in best)
    values = {b[1] for b in best if b[0] == top}
    notes = ["several fee amounts score the same"] if len(values) > 1 else []
    winner = next(b for b in best if b[0] == top)
    return Found(winner[1], winner[2]), notes


def find_percentages(text: str) -> tuple[Found | None, Found | None, list[str]]:
    """(compliance threshold, agreed shelf share)."""
    thr: list[tuple[int, float, str]] = []
    share: list[tuple[int, float, str]] = []
    for m in _PCT_RE.finditer(text):
        line = sentence_of(text, m.start())
        low = line.lower()
        if "interest" in low or "late" in low:
            continue
        window = low
        value = float(m[1])
        if not 0 <= value <= 100:
            continue
        share_score = 3 if ("share" in low or "category shelf" in low) else 0
        thr_score = (
            3
            if any(
                w in window
                for w in ("complian", "threshold", "comply", "visited", "audit")
            )
            else 0
        )
        if share_score:
            thr_score -= 2
        if thr_score > share_score and thr_score > 0:
            thr.append((thr_score, value, line))
        elif share_score > 0:
            share.append((share_score, value, line))
    notes: list[str] = []

    def pick(cands: list[tuple[int, float, str]], what: str) -> Found | None:
        if not cands:
            return None
        top = max(c[0] for c in cands)
        tops = [c for c in cands if c[0] == top]
        if len({c[1] for c in tops}) > 1:
            notes.append(f"several {what} values")
        return Found(tops[0][1], tops[0][2])

    return pick(thr, "threshold"), pick(share, "shelf share"), notes


def find_code(text: str, exclude: set[str]) -> Found | None:
    for label in _CODE_LABEL_RE.finditer(text):
        window = text[label.end() : label.end() + 60]
        for m in _CODE_TOKEN_RE.finditer(window):
            token = m[1]
            if token in exclude:
                continue
            if re.search(r"[A-Z]", token) and re.search(r"\d", token):
                return Found(token, line_of(text, label.start()))
    return None


def find_mechanic(text: str) -> tuple[str | None, list[str]]:
    low = text.lower()
    scores = {
        k: sum(low.count(w) for w in words) for k, words in MECHANIC_WORDS.items()
    }
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if ranked[0][1] == 0:
        return None, ["no mechanic words found"]
    if ranked[0][1] == ranked[1][1]:
        return None, [f"mechanic unclear: {dict(ranked)}"]
    return ranked[0][0], []


def find_retailer(text: str, vocab: Vocabulary) -> str | None:
    for rid in vocab.retailers:
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(rid)}(?![A-Za-z0-9])", text):
            return rid
    low = text.lower()
    named = [
        (low.find(n.lower()), rid)
        for rid, n in vocab.retailers.items()
        if n.lower() in low
    ]
    return min(named)[1] if named else None


def extract_base(doc_id: str, text: str, vocab: Vocabulary) -> BaseTerms:
    terms = BaseTerms()
    terms.retailer_id = find_retailer(text, vocab)
    stores = vocab.stores_in(text)
    clusters = vocab.clusters_in(text)
    if stores:
        terms.stores = stores
        terms.quotes["stores"] = line_of(text, text.find(stores[0]))
    elif clusters:
        terms.cluster = clusters[0]
        terms.stores = list(vocab.clusters.get(clusters[0], []))
        terms.quotes["stores"] = line_of(text, text.find(clusters[0]))
        if len(clusters) > 1:
            terms.notes.append(f"several clusters named {clusters}")
    if terms.retailer_id is None and terms.stores:
        owners = {vocab.store_retailer.get(s) for s in terms.stores}
        if len(owners) == 1:
            terms.retailer_id = owners.pop()
    terms.products = vocab.products_in(text)
    terms.mechanic, notes = find_mechanic(text)
    terms.notes += notes
    start, end, notes = find_period(text)
    terms.notes += notes
    if start:
        terms.start = start.value  # type: ignore[assignment]
        terms.quotes["start"] = start.quote
    if end:
        terms.end = end.value  # type: ignore[assignment]
        terms.quotes["end"] = end.quote
    fee, notes = find_fee(text)
    terms.notes += notes
    if fee:
        terms.fee = float(fee.value)  # type: ignore[arg-type]
        terms.quotes["fee"] = fee.quote
    thr, share, notes = find_percentages(text)
    terms.notes += notes
    if thr:
        terms.threshold = float(thr.value)  # type: ignore[arg-type]
        terms.quotes["threshold"] = thr.quote
    if share:
        terms.share = float(share.value)  # type: ignore[arg-type]
        terms.quotes["share"] = share.quote
    exclude = {doc_id, *vocab.retailers, *terms.stores, *terms.products}
    code = find_code(text, exclude)
    if code:
        terms.code = str(code.value)
        terms.quotes["code"] = code.quote
    return terms


def base_problems(t: BaseTerms, vocab: Vocabulary) -> list[str]:
    """What is missing or impossible in extracted base terms."""
    problems = list(t.notes)
    if t.retailer_id is None or t.retailer_id not in vocab.retailers:
        problems.append("retailer not found")
    if not t.stores:
        problems.append("no stores")
    elif t.retailer_id and any(
        vocab.store_retailer.get(s) != t.retailer_id for s in t.stores
    ):
        problems.append("stores of another retailer")
    if t.mechanic is None:
        problems.append("mechanic not found")
    if t.start is None or not is_month_start(t.start):
        problems.append("start date missing or not the 1st of a month")
    if t.end is None or not is_month_end(t.end):
        problems.append("end date missing or not a month end")
    if t.start and t.end and t.end < t.start:
        problems.append("end before start")
    if t.fee is None or t.fee <= 0:
        problems.append("monthly fee missing")
    if t.threshold is None:
        problems.append("compliance threshold missing")
    if t.mechanic == "shelf_placement" and t.share is None:
        problems.append("agreed shelf share missing")
    if not t.code:
        problems.append("promo code missing")
    return problems


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z*#])|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def extract_amendment(text: str, vocab: Vocabulary) -> AmendTerms:
    terms = AmendTerms()
    for sentence in _sentences(text):
        low = sentence.lower()
        if re.search(r"\b(dated|signed|subject:)", low) and not re.search(
            r"\b(start|end|fee|store|complian|threshold)", low
        ):
            continue
        stores = vocab.stores_in(sentence)
        clusters = vocab.clusters_in(sentence)
        if (stores or clusters) and "store" in low or (clusters and "cluster" in low):
            if re.search(r"\b(remov|drop|exclud|withdraw|no longer)", low):
                terms.stores_remove += stores
            elif re.search(
                r"\b(add|added|adding|include|included|join)", low
            ) and not re.search(r"replace|revised to|now covers|are now", low):
                terms.stores_add += stores
            elif stores:
                terms.stores_replace = stores
            else:
                terms.cluster = clusters[0]
                terms.stores_replace = list(vocab.clusters.get(clusters[0], []))
            terms.quotes["stores"] = sentence
            continue
        dates = [d for d, _, _ in find_dates(sentence)]
        has_cue = re.search(
            r"\b(start|begin|commenc|from|end|until|till|through|extend|expir|period|run)",
            low,
        )
        if dates and has_cue:
            if len(dates) >= 2:
                terms.start, terms.end = min(dates), max(dates)
                terms.quotes["start"] = terms.quotes["end"] = sentence
            elif re.search(r"\b(start|begin|commenc)", low):
                terms.start = dates[0]
                terms.quotes["start"] = sentence
            else:
                terms.end = dates[0]
                terms.quotes["end"] = sentence
            continue
        if "fee" in low:
            m = _AMOUNT_RE.search(sentence)
            if m:
                terms.fee = _amount(m)
                terms.quotes["fee"] = sentence
                continue
        pct = _PCT_RE.search(sentence)
        if pct and ("share" in low):
            terms.share = float(pct[1])
            terms.quotes["share"] = sentence
        elif pct and re.search(r"complian|threshold|comply|visited", low):
            terms.threshold = float(pct[1])
            terms.quotes["threshold"] = sentence
    if terms.is_empty():
        terms.notes.append("no change found in the amendment")
    return terms
