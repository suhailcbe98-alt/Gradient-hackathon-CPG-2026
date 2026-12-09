"""Generate statement 3 data (CPG, ShelfGuard): promotion deductions to check.

    make data SEED=42 OUT=data/out    runs: python data/generate.py --seed 42 --out data/out

Writes into --out (layout in data/SCHEMA.md):
  retailers.csv, stores.csv, products.csv, deductions.csv, visits.csv, sales_weekly.csv
  agreements/<agreement_id>.md, agreements/<agreement_id>_amend_<n>.md
  meta.json, _key/answer_key.json

How it works. Agreements are built from structured terms first (some amended),
then every deduction is planned with the finding it must get, then visits and
weekly sales are generated so that the plan is true. Documents are rendered from
the committed pool in data/templates/ (the seed picks and fills; no model call).

Three checks run before anything is written, and the run fails if one fails:
  1. an independent implementation of the statement's finding rules re-derives
     every deduction's agreements, finding, reason and amount from the generated
     rows; each must equal the plan, and planted counts must be exact;
  2. every document still states its terms (each term's value is in the text,
     and no stray store id is);
  3. no store is covered by two agreements in the same month (as amended).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import string
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

STATEMENT = 3
AS_OF = date(2026, 12, 7)
FIRST_MONTH = date(2025, 1, 1)
N_MONTHS = 23  # 2025-01 .. 2026-11
AUTO_FILE_LIMIT = 200_000
N_DEDUCTIONS = 600
TEMPLATES = Path(__file__).resolve().parent / "templates"
# Exact planted counts (statement page). "over_fee" is the partial finding.
PLANTED = {
    "duplicate": 20,
    "outside_dates": 20,
    "wrong_stores": 20,
    "below_compliance": 20,
    "over_fee": 40,
    "no_agreement": 15,
    "insufficient_evidence": 10,
}
INVALID_REASONS = ("duplicate", "outside_dates", "wrong_stores", "below_compliance")
TERMS = ("dates", "stores", "fee", "threshold")
MECHANICS = ("display", "shelf_placement", "price_cut")
MECH_CODE = {"display": "EC", "shelf_placement": "SP", "price_cut": "PC"}
RETAILERS = [
    ("R01", "Navya Hypermarkets", "NAV"),
    ("R02", "Greenleaf Superstores", "GRL"),
    ("R03", "Prakash Retail", "PRK"),
    ("R04", "Urbanbasket Stores", "UBK"),
    ("R05", "Shubh Bazaar", "SHB"),
    ("R06", "Vistafresh Markets", "VFM"),
    ("R07", "Coastline Mart", "CLM"),
    ("R08", "Saffron Stores", "SAF"),
]
REGIONS = ["North", "South", "East", "West", "Central"]
STORES_PER_CLUSTER = 10
BRANDS = {
    "Crispo": ("snacks", ["Masala Chips", "Salted Chips", "Nacho Bites", "Ring Puffs"]),
    "Aqualeaf": ("beverages", ["Lemon Drink", "Green Tea", "Mango Juice", "Soda"]),
    "Dairyfresh": ("dairy", ["Toned Milk", "Curd", "Paneer", "Butter"]),
    "Glowmint": ("personal_care", ["Toothpaste", "Mouthwash", "Face Wash", "Soap"]),
    "Homeshine": (
        "home_care",
        ["Dish Liquid", "Floor Cleaner", "Detergent", "Glass Spray"],
    ),
}
SIZES = ["50g", "90g", "150g", "200ml", "500ml", "1L", "1kg", "250g"]
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]  # fmt: skip

# ---------------------------------------------------------------- calendar


def month_start(i: int) -> date:
    y, m = divmod(FIRST_MONTH.month - 1 + i, 12)
    return date(FIRST_MONTH.year + y, m + 1, 1)


def month_end(i: int) -> date:
    return month_start(i + 1) - timedelta(days=1)


def month_label(i: int) -> str:
    return month_start(i).strftime("%Y-%m")


def fmt_date(rng: random.Random, d: date) -> str:
    name = MONTH_NAMES[d.month - 1]
    suffix = {1: "st", 2: "nd", 3: "rd", 21: "st", 22: "nd", 23: "rd", 31: "st"}
    forms = [
        f"{d.day} {name} {d.year}",
        f"{name} {d.day}, {d.year}",
        d.isoformat(),
        f"{d.day}{suffix.get(d.day, 'th')} {name} {d.year}",
        f"{d.day:02d}-{name[:3]}-{d.year}",
    ]
    return rng.choice(forms)


def indian(n: int) -> str:
    """1,25,000 style grouping."""
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups) + "," + tail


def fmt_fee(rng: random.Random, fee: int) -> str:
    forms = [
        f"INR {indian(fee)}",
        f"Rs. {indian(fee)}/-",
        f"₹{indian(fee)}",
        f"INR {fee}",
        f"Rs {indian(fee)}",
    ]
    if fee % 5000 == 0 and fee >= 100_000:
        lakh = fee / 100_000
        forms.append(f"Rs. {lakh:g} lakh")
    return rng.choice(forms)


def fmt_pct(rng: random.Random, p: int) -> str:
    return rng.choice([f"{p}%", f"{p} percent", f"{p} per cent", f"{p}%"])


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


# ---------------------------------------------------------------- agreements


@dataclass
class Terms:
    start: int
    end: int
    stores: list[str]
    cluster: str | None
    fee: int
    threshold: int

    def copy(self) -> Terms:
        return Terms(
            self.start,
            self.end,
            list(self.stores),
            self.cluster,
            self.fee,
            self.threshold,
        )

    def months(self) -> range:
        return range(self.start, self.end + 1)


@dataclass
class Amendment:
    n: int
    changes: dict[str, Any]


@dataclass
class Agreement:
    agreement_id: str
    retailer_id: str
    group: str  # the cluster whose stores this agreement draws from
    products: list[str]
    mechanic: str
    share: int | None
    code: str
    base: Terms
    amendments: list[Amendment] = field(default_factory=list)
    eff: Terms = field(init=False)
    src: dict[str, str] = field(init=False)

    def __post_init__(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        t = self.base.copy()
        src = dict.fromkeys(TERMS, self.agreement_id)
        for am in sorted(self.amendments, key=lambda a: a.n):
            for term, value in am.changes.items():
                if term == "dates":
                    t.start, t.end = value
                elif term == "stores":
                    t.stores, t.cluster = sorted(value[0]), value[1]
                elif term == "fee":
                    t.fee = value
                elif term == "threshold":
                    t.threshold = value
                src[term] = f"{self.agreement_id}_amend_{am.n}"
        self.eff, self.src = t, src


@dataclass
class World:
    retailers: list[dict[str, Any]]
    stores: list[dict[str, Any]]
    products: list[dict[str, Any]]
    clusters: dict[str, list[str]]  # cluster -> store ids
    retailer_clusters: dict[str, list[str]]
    store_retailer: dict[str, str]
    agreements: dict[str, Agreement]
    groups: dict[str, list[str]]  # cluster -> agreement ids by start


def plan_windows(rng: random.Random) -> list[tuple[int, int]]:
    while True:
        offset = rng.randint(0, 1)
        durations = [rng.randint(5, 7) for _ in range(3)]
        gaps = [rng.randint(1, 2) for _ in range(2)]
        if offset + sum(durations) + sum(gaps) <= N_MONTHS - 1:
            break
    windows, m = [], offset
    for i, d in enumerate(durations):
        windows.append((m, m + d - 1))
        m += d + (gaps[i] if i < 2 else 0)
    return windows


def build_world(rng: random.Random) -> World:
    retailers, stores, clusters = [], [], {}
    retailer_clusters: dict[str, list[str]] = {}
    store_retailer = {}
    n = 0
    for rid, name, short in RETAILERS:
        retailers.append({"retailer_id": rid, "name": name})
        retailer_clusters[rid] = []
        for region in rng.sample(REGIONS, len(REGIONS)):
            cluster = f"{short}-{region.upper()}"
            retailer_clusters[rid].append(cluster)
            clusters[cluster] = []
            for _ in range(STORES_PER_CLUSTER):
                n += 1
                sid = f"S{n:04d}"
                clusters[cluster].append(sid)
                store_retailer[sid] = rid
                stores.append(
                    {
                        "store_id": sid,
                        "retailer_id": rid,
                        "region": region,
                        "cluster": cluster,
                    }
                )
    products = []
    for i in range(150):
        brand = list(BRANDS)[i % len(BRANDS)]
        category, items = BRANDS[brand]
        item = items[(i // len(BRANDS)) % len(items)]
        products.append(
            {
                "product_id": f"P{i + 1:03d}",
                "brand": brand,
                "category": category,
                "list_price": round(rng.uniform(20, 650), 2),
                "name": f"{brand} {item} {rng.choice(SIZES)}",
            }
        )
    drafts = []
    codes: list[str] = []
    short_of = {rid: short for rid, _, short in RETAILERS}
    for rid, _, _ in RETAILERS:
        for cluster in retailer_clusters[rid]:
            for start, end in plan_windows(rng):
                members = clusters[cluster]
                if rng.random() < 0.55:
                    stores_, scope = list(members), cluster
                else:
                    stores_, scope = (
                        sorted(rng.sample(members, rng.randint(5, 9))),
                        None,
                    )
                mechanic = rng.choice(MECHANICS)
                if rng.random() < 0.15:
                    fee = rng.randrange(210_000, 350_001, 5000)
                else:
                    fee = rng.randrange(30_000, 180_001, 500)
                while True:
                    year = month_start(start).year % 100
                    code = f"{short_of[rid]}{year}-{MECH_CODE[mechanic]}-{rng.randint(1000, 9999)}"
                    if all(levenshtein(code, c) >= 3 for c in codes):
                        codes.append(code)
                        break
                drafts.append(
                    {
                        "retailer_id": rid,
                        "group": cluster,
                        "products": sorted(
                            p["product_id"]
                            for p in rng.sample(products, rng.randint(2, 4))
                        ),
                        "mechanic": mechanic,
                        "share": rng.choice([25, 30, 35, 40, 45])
                        if mechanic == "shelf_placement"
                        else None,
                        "code": code,
                        "base": Terms(
                            start,
                            end,
                            stores_,
                            scope,
                            fee,
                            rng.choice([60, 65, 70, 75, 80, 85, 90]),
                        ),
                    }
                )
    rng.shuffle(drafts)
    agreements = {}
    for i, d in enumerate(drafts, 1):
        aid = f"A{i:03d}"
        agreements[aid] = Agreement(agreement_id=aid, **d)
    groups: dict[str, list[str]] = defaultdict(list)
    for a in sorted(agreements.values(), key=lambda a: a.base.start):
        groups[a.group].append(a.agreement_id)
    return World(
        retailers, stores, products, clusters, retailer_clusters, store_retailer,
        agreements, dict(groups),
    )  # fmt: skip


def neighbours(world: World, a: Agreement) -> tuple[Agreement | None, Agreement | None]:
    ids = world.groups[a.group]
    i = ids.index(a.agreement_id)
    prev = world.agreements[ids[i - 1]] if i > 0 else None
    nxt = world.agreements[ids[i + 1]] if i + 1 < len(ids) else None
    return prev, nxt


def propose_change(
    rng: random.Random, world: World, a: Agreement, term: str, kind: str = ""
) -> Any:
    """A new value for one term, or None if no safe change exists."""
    cur = a.eff
    prev, nxt = neighbours(world, a)
    if term == "dates":
        options = []
        last_free = (nxt.eff.start - 1) if nxt else N_MONTHS - 1
        first_free = (prev.eff.end + 1) if prev else 0
        if cur.end + 1 <= last_free:
            options.append(("extend", (cur.start, cur.end + 1)))
        if cur.start - 1 >= first_free:
            options.append(("earlier", (cur.start - 1, cur.end)))
        if cur.end - cur.start >= 3:
            options.append(("shorten", (cur.start, cur.end - rng.randint(1, 2))))
            options.append(("later", (cur.start + 1, cur.end)))
        if kind:
            options = [o for o in options if o[0] == kind]
        return rng.choice(options)[1] if options else None
    if term == "stores":
        members = world.clusters[a.group]
        if cur.cluster is not None:
            keep = sorted(rng.sample(members, len(members) - rng.randint(2, 3)))
            return (keep, None)
        outside = [s for s in members if s not in cur.stores]
        new = set(cur.stores)
        if outside:
            new |= set(rng.sample(outside, min(len(outside), rng.randint(1, 2))))
        if len(cur.stores) > 5 and rng.random() < 0.6:
            new -= {rng.choice(sorted(cur.stores))}
        if new == set(cur.stores):
            return None
        return (sorted(new), None)
    if term == "fee":
        while True:
            new_fee = int(round(cur.fee * rng.uniform(0.75, 1.3) / 500) * 500)
            if new_fee != cur.fee and new_fee >= 20_000:
                return new_fee
    if term == "threshold":
        choices = [
            t for t in (cur.threshold + d for d in (-10, -5, 5, 10)) if 55 <= t <= 95
        ]
        return rng.choice(choices)
    raise ValueError(term)


def add_amendments(rng: random.Random, world: World) -> None:
    ids = list(world.agreements)
    rng.shuffle(ids)
    chosen = ids[:40]
    plans: list[list[str]] = []
    # 28 single changes, 8 two different terms, 4 the same term twice.
    for i in range(40):
        if i < 28:
            plans.append([rng.choice(TERMS)])
        elif i < 36:
            plans.append(rng.sample(TERMS, 2))
        else:
            t = rng.choice(TERMS)
            plans.append([t, t])
    # Make sure each kind of date change exists at least twice.
    forced = ["extend", "extend", "shorten", "shorten", "later", "earlier"]
    for aid, terms in zip(chosen, plans, strict=True):
        a = world.agreements[aid]
        for term in terms:
            kind = forced.pop(0) if term == "dates" and forced else ""
            value = propose_change(rng, world, a, term, kind)
            if value is None and kind:
                value = propose_change(rng, world, a, term)
            if value is None:
                continue
            a.amendments.append(
                Amendment(n=len(a.amendments) + 1, changes={term: value})
            )
            a.refresh()


def coverage(world: World) -> dict[tuple[str, int], str]:
    cover: dict[tuple[str, int], str] = {}
    for a in world.agreements.values():
        for m in a.eff.months():
            for s in a.eff.stores:
                if (s, m) in cover:
                    raise AssertionError(
                        f"store {s} month {m} in {cover[(s, m)]} and {a.agreement_id}"
                    )
                cover[(s, m)] = a.agreement_id
    return cover


# ---------------------------------------------------------------- deduction plans


@dataclass
class Plan:
    label: str
    retailer_id: str
    agreements: list[str]
    month: int
    stores: list[str]
    amount: int
    ref_kind: str  # none | id | code | both | foreign | unknown
    tags: set[str] = field(default_factory=set)
    names: list[str] = field(default_factory=list)  # agreement ids the text names
    foreign_code: str = ""
    dup_of: Plan | None = None
    date: date = FIRST_MONTH
    deduction_id: str = ""
    invoice_id: str = ""
    reference_text: str = ""


@dataclass
class SlotPlan:
    """What the visits of one agreement-month must show."""

    kind: str  # ok | half | below | insufficient | notes_flip | notes_decoy | threshold_flip
    threshold: int | None = None  # threshold_flip: the base threshold to stay above


class Planner:
    def __init__(self, rng: random.Random, world: World) -> None:
        self.rng = rng
        self.world = world
        self.used: set[tuple[str, int]] = set()
        self.slots: dict[tuple[str, int], SlotPlan] = {}
        self.plans: list[Plan] = []
        self.pool = [
            (a.agreement_id, m)
            for a in world.agreements.values()
            for m in a.eff.months()
        ]
        rng.shuffle(self.pool)

    def agr(self, aid: str) -> Agreement:
        return self.world.agreements[aid]

    def take(self, ok: Any = None) -> tuple[str, int]:
        for slot in self.pool:
            if slot not in self.used and (ok is None or ok(self.agr(slot[0]), slot[1])):
                self.used.add(slot)
                return slot
        raise RuntimeError("no free agreement-month left for this plan")

    def cite(self, a: Agreement, all_share: float = 0.4) -> list[str]:
        stores = a.eff.stores
        if self.rng.random() < all_share:
            return list(stores)
        return sorted(self.rng.sample(stores, self.rng.randint(1, len(stores))))

    def amount_for(self, fee: int, *, exact: float = 0.7) -> int:
        if self.rng.random() < exact:
            return fee
        return int(round(fee * self.rng.uniform(0.6, 0.99), -2))

    def ref_kind(self, must_name: bool = False) -> str:
        r = self.rng.random()
        if must_name:
            return "id" if r < 0.4 else ("code" if r < 0.9 else "both")
        if r < 0.36:
            return "none"
        if r < 0.62:
            return "id"
        if r < 0.95:
            return "code"
        return "both"

    def add(
        self,
        label: str,
        aids: list[str],
        month: int,
        *,
        stores: list[str] | None = None,
        amount: int | None = None,
        slot: SlotPlan | None = None,
        must_name: bool = False,
        tags: set[str] | None = None,
    ) -> Plan:
        a0 = self.agr(aids[0])
        fee = sum(self.agr(x).eff.fee for x in aids)
        plan = Plan(
            label=label,
            retailer_id=a0.retailer_id,
            agreements=list(aids),
            month=month,
            stores=stores if stores is not None else self.cite(a0),
            amount=amount if amount is not None else self.amount_for(fee),
            ref_kind=self.ref_kind(must_name or len(aids) > 1),
            tags=set(tags or ()),
        )
        plan.names = list(aids) if plan.ref_kind != "none" else []
        if slot is not None:
            for aid in aids:
                if (aid, month) in self.slots:
                    raise AssertionError(f"slot {aid} {month} planned twice")
                self.slots[(aid, month)] = slot
        self.plans.append(plan)
        return plan


def small(a: Agreement) -> bool:
    return a.eff.fee <= 180_000


def big(a: Agreement) -> bool:
    return a.eff.fee > AUTO_FILE_LIMIT


def notes_mech(a: Agreement) -> bool:
    return a.mechanic in ("display", "price_cut") and len(a.eff.stores) >= 6


def plan_deductions(rng: random.Random, world: World) -> Planner:
    P = Planner(rng, world)
    A = world.agreements
    ok = SlotPlan("ok")
    # Two promotions: one deduction covering two agreements of the same retailer.
    pairs_needed = ["valid", "valid", "valid", "valid", "over_fee", "below_compliance"]

    def find_pair(inside: bool) -> tuple[Agreement, Agreement, int]:
        """A free slot (a, m) and an agreement b of the same retailer, other
        cluster: b's dates contain m (inside) or end just before it."""
        for aid_a, m in P.pool:
            a = A[aid_a]
            if (aid_a, m) in P.used or not small(a):
                continue
            others = [
                b
                for b in A.values()
                if b.retailer_id == a.retailer_id
                and b.group != a.group
                and small(b)
                and (
                    (m in b.eff.months() and (b.agreement_id, m) not in P.used)
                    if inside
                    else (m not in b.eff.months() and 0 < m - b.eff.end <= 2)
                )
            ]
            if others:
                b = rng.choice(others)
                P.used.add((aid_a, m))
                if inside:
                    P.used.add((b.agreement_id, m))
                return a, b, m
        raise RuntimeError("no pair for two_promotions")

    for label in pairs_needed:
        a, b, m = find_pair(inside=True)
        stores = P.cite(a, 0.5) + P.cite(b, 0.5)
        fee = a.eff.fee + b.eff.fee
        if label == "over_fee":
            amount = fee + int(round(fee * rng.uniform(0.05, 0.3), -2))
        else:
            amount = P.amount_for(fee)
        P.add(label, [a.agreement_id, b.agreement_id], m, stores=sorted(stores),
              amount=amount, tags={"two_promotions"})  # fmt: skip
        P.slots[(a.agreement_id, m)] = ok
        P.slots[(b.agreement_id, m)] = (
            SlotPlan("below") if label == "below_compliance" else ok
        )
    # Two promotions where the second agreement's dates do not contain the period.
    a, b, m = find_pair(inside=False)
    stores = sorted(P.cite(a, 0.5) + P.cite(b, 0.5))
    P.add("outside_dates", [a.agreement_id, b.agreement_id], m, stores=stores,
          amount=P.amount_for(a.eff.fee + b.eff.fee), tags={"two_promotions"})  # fmt: skip
    P.slots[(a.agreement_id, m)] = ok
    amended = [a for a in A.values() if a.amendments]
    # Amended dates: outside under the amendment (shortened / started later),
    # valid only because of it (extended / started earlier).
    n_out_amended = n_valid_amended = 0
    for a in amended:
        dates_changes = [am for am in a.amendments if "dates" in am.changes]
        if not dates_changes:
            continue
        base_m, eff_m = set(a.base.months()), set(a.eff.months())
        lost, gained = sorted(base_m - eff_m), sorted(eff_m - base_m)
        if lost and n_out_amended < 4 and small(a):
            m = rng.choice(lost)
            P.used.add((a.agreement_id, m))
            P.add("outside_dates", [a.agreement_id], m, stores=P.cite(a),
                  must_name=True, tags={"amended"})  # fmt: skip
            n_out_amended += 1
        if gained and n_valid_amended < 4:
            m = rng.choice(gained)
            if (a.agreement_id, m) not in P.used:
                P.used.add((a.agreement_id, m))
                P.add("valid", [a.agreement_id], m, slot=ok, tags={"amended"})
                n_valid_amended += 1
    # Amended stores: a store the amendment removed (wrong stores) or added (valid).
    n_ws = n_vs = 0
    for a in amended:
        if not any("stores" in am.changes for am in a.amendments):
            continue
        removed = sorted(set(a.base.stores) - set(a.eff.stores))
        added = sorted(set(a.eff.stores) - set(a.base.stores))
        if removed and n_ws < 4 and small(a):
            _, m = P.take(lambda b, m, a=a: b is a)
            stores = sorted(set(P.cite(a, 0.0)) | {rng.choice(removed)})
            P.add("wrong_stores", [a.agreement_id], m, stores=stores, slot=ok,
                  must_name=True, tags={"amended"})  # fmt: skip
            n_ws += 1
        if added and n_vs < 4:
            try:
                _, m = P.take(lambda b, m, a=a: b is a)
            except RuntimeError:
                continue
            stores = sorted(set(P.cite(a, 0.0)) | {rng.choice(added)})
            P.add(
                "valid", [a.agreement_id], m, stores=stores, slot=ok, tags={"amended"}
            )
            n_vs += 1
    # Amended fee: a lower fee makes the old full fee an over-fee claim; a higher
    # fee makes a claim above the old fee valid.
    n_of = n_vf = 0
    for a in amended:
        if not any("fee" in am.changes for am in a.amendments):
            continue
        try:
            _, m = P.take(lambda b, m, a=a: b is a)
        except RuntimeError:
            continue
        if (
            a.base.fee > a.eff.fee
            and n_of < 3
            and a.base.fee - a.eff.fee <= AUTO_FILE_LIMIT
        ):
            P.add(
                "over_fee",
                [a.agreement_id],
                m,
                amount=a.base.fee,
                slot=ok,
                tags={"amended"},
            )
            n_of += 1
        elif a.base.fee < a.eff.fee and n_vf < 3:
            P.add(
                "valid",
                [a.agreement_id],
                m,
                amount=a.eff.fee,
                slot=ok,
                tags={"amended"},
            )
            n_vf += 1
        else:
            P.used.discard((a.agreement_id, m))
    # Amended threshold: below the raised threshold, above the original one.
    for a in amended:
        thr = [am for am in a.amendments if "threshold" in am.changes]
        n = len(a.eff.stores)
        k_lo = math.floor(n * (1 - a.eff.threshold / 100) + 1e-9) + 1
        k_hi = math.floor(n * (1 - a.base.threshold / 100) + 1e-9)
        if thr and a.eff.threshold > a.base.threshold and k_lo <= k_hi and small(a):
            try:
                _, m = P.take(lambda b, m, a=a: b is a)
            except RuntimeError:
                continue
            P.add("below_compliance", [a.agreement_id], m, stores=P.cite(a),
                  slot=SlotPlan("threshold_flip", a.base.threshold), tags={"amended"})  # fmt: skip
            break
    # Rep notes that contradict the checkbox: three flip compliance below the
    # threshold; three are present but the deduction stays valid.
    for _ in range(3):
        aid, m = P.take(lambda a, m: notes_mech(a) and small(a))
        P.add("below_compliance", [aid], m, slot=SlotPlan("notes_flip"),
              tags={"notes_contradict"})  # fmt: skip
    for _ in range(3):
        aid, m = P.take(lambda a, m: notes_mech(a))
        P.add(
            "valid", [aid], m, slot=SlotPlan("notes_decoy"), tags={"notes_contradict"}
        )
    # Missing visits: insufficient evidence, and valid with exactly half visited.
    for _ in range(PLANTED["insufficient_evidence"]):
        aid, m = P.take()
        P.add("insufficient_evidence", [aid], m, slot=SlotPlan("insufficient"),
              tags={"missing_visits"})  # fmt: skip
    for _ in range(3):
        aid, m = P.take(lambda a, m: len(a.eff.stores) % 2 == 0)
        P.add("valid", [aid], m, slot=SlotPlan("half"), tags={"missing_visits"})

    def count(label: str) -> int:
        return sum(p.label == label for p in P.plans)

    # The rest of each planted group. Over-limit cases: disputable above the
    # automatic filing limit, so they go to the analyst (about 10% of planted).
    over_limit = {
        "outside_dates": 3,
        "wrong_stores": 2,
        "below_compliance": 3,
        "over_fee": 1,
    }
    for label in ("outside_dates", "wrong_stores", "below_compliance", "over_fee"):
        n_big = over_limit[label]
        while count(label) < PLANTED[label]:
            want_big = n_big > 0
            if label == "outside_dates":
                aid = rng.choice(
                    [
                        a.agreement_id
                        for a in A.values()
                        if (big(a) if want_big else small(a))
                    ]
                )
                a = A[aid]
                outside = [
                    m for m in range(N_MONTHS)
                    if m not in a.eff.months() and (a.agreement_id, m) not in P.used
                    and (abs(m - a.eff.start) <= 3 or abs(m - a.eff.end) <= 3)
                ]  # fmt: skip
                if not outside:
                    continue
                m = rng.choice(outside)
                P.used.add((aid, m))
                amount = a.eff.fee if want_big else P.amount_for(a.eff.fee)
                P.add(label, [aid], m, stores=P.cite(a), amount=amount, must_name=True)
            elif label == "wrong_stores":
                aid, m = P.take(lambda a, m, w=want_big: big(a) if w else small(a))
                a = A[aid]
                foreign = [
                    s for s in world.clusters[rng.choice(world.retailer_clusters[a.retailer_id])]
                    if s not in a.eff.stores
                ]  # fmt: skip
                if not foreign:
                    P.used.discard((aid, m))
                    continue
                stores = sorted(
                    set(P.cite(a)) | set(rng.sample(foreign, min(2, len(foreign))))
                )
                amount = a.eff.fee if want_big else P.amount_for(a.eff.fee)
                P.add(
                    label,
                    [aid],
                    m,
                    stores=stores,
                    amount=amount,
                    slot=ok,
                    must_name=True,
                )
            elif label == "below_compliance":
                aid, m = P.take(lambda a, m, w=want_big: big(a) if w else small(a))
                a = A[aid]
                amount = a.eff.fee if want_big else P.amount_for(a.eff.fee)
                P.add(label, [aid], m, amount=amount, slot=SlotPlan("below"))
            else:  # over_fee
                aid, m = P.take(lambda a, m: small(a))
                fee = A[aid].eff.fee
                extra = (
                    rng.randrange(205_000, 260_000, 500)
                    if want_big
                    else int(round(fee * rng.uniform(0.05, 0.6), -2))
                )
                P.add(label, [aid], m, amount=fee + max(extra, 1000), slot=ok)
            n_big -= 1
    # No agreement: names an id or code found in no agreement of the retailer
    # (another retailer's code, or one that does not exist), or names nothing;
    # either way its stores and period fit no agreement of the retailer.
    cover = coverage(world)
    gaps = [
        (cl, m)
        for cl, members in world.clusters.items()
        for m in range(N_MONTHS)
        if all((s, m) not in cover for s in members)
    ]
    rng.shuffle(gaps)
    all_codes = [a.code for a in A.values()]
    kinds = ["foreign"] * 5 + ["unknown"] * 5 + ["none"] * 5
    for kind in kinds:
        cl, m = gaps.pop()
        members = world.clusters[cl]
        rid = world.store_retailer[members[0]]
        stores = sorted(rng.sample(members, rng.randint(1, 5)))
        if kind == "none" and rng.random() < 0.5:
            # Stores from two clusters: no single agreement holds them all.
            other = [c for c in world.retailer_clusters[rid] if c != cl]
            covered = [s for c in other for s in world.clusters[c] if (s, m) in cover]
            if covered:
                stores = sorted(set(stores) | {rng.choice(covered)})
        p = Plan(label="no_agreement", retailer_id=rid, agreements=[], month=m,
                 stores=stores, amount=rng.randrange(25_000, 150_000, 500), ref_kind=kind)  # fmt: skip
        if kind == "foreign":
            p.foreign_code = rng.choice(
                [a.code for a in A.values() if a.retailer_id != rid]
            )
        elif kind == "unknown":
            if rng.random() < 0.5:
                p.foreign_code = f"A{rng.randint(121, 199):03d}"
            else:
                short = next(s for r, _, s in RETAILERS if r == rid)
                while True:
                    code = f"{short}{rng.choice([25, 26])}-{rng.choice(list(MECH_CODE.values()))}-{rng.randint(1000, 9999)}"
                    if all(levenshtein(code, c) >= 3 for c in all_codes):
                        break
                p.foreign_code = code
        P.plans.append(p)
    # Valid deductions fill the rest (duplicates are added afterwards).
    n_valid_target = N_DEDUCTIONS - PLANTED["duplicate"] - (len(P.plans))
    for _ in range(n_valid_target):
        aid, m = P.take()
        P.add("valid", [aid], m, slot=ok)
    # Duplicates: the same agreements and period as an earlier deduction.
    originals = [p for p in P.plans if p.label == "valid" and not p.tags]
    rng.shuffle(originals)
    pair_valid = [
        p for p in P.plans if p.label == "valid" and "two_promotions" in p.tags
    ]
    sources = [pair_valid[0], *originals[: PLANTED["duplicate"] - 1]]
    big_dups = 0
    for orig in sources:
        amount = orig.amount
        fee = sum(A[x].eff.fee for x in orig.agreements)
        if big_dups < 3 and fee > AUTO_FILE_LIMIT and amount > AUTO_FILE_LIMIT:
            big_dups += 1
        dup = Plan(label="duplicate", retailer_id=orig.retailer_id,
                   agreements=list(orig.agreements), month=orig.month,
                   stores=list(orig.stores), amount=amount,
                   ref_kind=P.ref_kind(must_name=True), tags=set(orig.tags) | {"duplicate"},
                   dup_of=orig)  # fmt: skip
        dup.tags.discard("amended")
        dup.names = list(dup.agreements)
        P.plans.append(dup)
    return P


# ---------------------------------------------------------------- visits


@dataclass
class Visit:
    store_id: str
    date: date
    display_present: bool | None
    shelf_share_pct: float | None
    promo_price_seen: bool | None
    out_of_stock: bool | None
    rep_notes: str
    shows: bool  # ground truth: shows the agreed mechanic of its agreement
    contradicts: bool  # notes say the display / price was not there, box says yes
    visit_id: str = ""


class VisitMaker:
    def __init__(self, rng: random.Random, notes: dict[str, list[str]]) -> None:
        self.rng = rng
        self.notes = notes

    def day(self, m: int) -> date:
        return month_start(m) + timedelta(
            days=self.rng.randint(0, month_end(m).day - 1)
        )

    def note(self, pool: str, empty: float = 0.0) -> str:
        if self.rng.random() < empty:
            return ""
        return self.rng.choice(self.notes[pool])

    def make(
        self,
        a: Agreement | None,
        store: str,
        m: int,
        shows: bool,
        oos: bool,
        contradict: bool = False,
    ) -> Visit:
        rng = self.rng
        mech = a.mechanic if a else rng.choice(MECHANICS)
        share = a.share if a and a.share else 30
        display = rng.choice([True, False, None])
        price = rng.choice([True, False, None])
        shelf: float | None = float(rng.randint(5, 60))
        if mech == "display":
            display = (
                True if (shows or contradict) else rng.choice([False, False, None])
            )
        elif mech == "price_cut":
            price = True if (shows or contradict) else rng.choice([False, False, None])
        else:
            if shows:
                shelf = float(
                    share if rng.random() < 0.1 else share + rng.randint(1, 20)
                )
            else:
                shelf = rng.choice([float(max(0, share - rng.randint(1, 15))), None])
        if contradict:
            note = self.note(
                "contradict_display" if mech == "display" else "contradict_price"
            )
        elif oos and rng.random() < 0.5:
            note = self.note("oos")
        elif shows:
            r = rng.random()
            if mech == "shelf_placement":
                pool = (
                    "shelf_worry"
                    if r < 0.15
                    else ("positive_shelf" if r < 0.5 else "neutral")
                )
            elif r < 0.12:
                pool = "decoy_positive"
            elif r < 0.5:
                pool = "positive_display" if mech == "display" else "positive_price"
            else:
                pool = "neutral"
            note = self.note(pool, empty=0.25)
        else:
            r = rng.random()
            if r < 0.06 and mech != "shelf_placement":
                # One-way rule: a positive note never turns a false box true.
                pool = "positive_display" if mech == "display" else "positive_price"
            elif r < 0.45:
                pool = "negative_consistent"
            else:
                pool = "neutral"
            note = self.note(pool, empty=0.25)
        return Visit(
            store_id=store,
            date=self.day(m),
            display_present=display,
            shelf_share_pct=shelf,
            promo_price_seen=price,
            out_of_stock=oos if rng.random() > 0.05 or oos else None,
            rep_notes=note,
            shows=shows and not contradict,
            contradicts=contradict,
        )

    def store(
        self, a: Agreement, store: str, m: int, complies: bool, mode: str = ""
    ) -> list[Visit]:
        """Visits of one store in one month that make it comply (or not)."""
        rng = self.rng
        if mode == "contradict_fail":
            n = rng.randint(1, 3)
            c = math.ceil(n / 2) if rng.random() < 0.6 else n
            flags = [True] * c + [False] * (n - c)
            return [self.make(a, store, m, True, False, contradict=f) for f in flags]
        if mode == "contradict_decoy":
            flags = [True, False, False]
            return [self.make(a, store, m, True, False, contradict=f) for f in flags]
        n = rng.choices([1, 2, 3], [0.5, 0.3, 0.2])[0]
        if complies:
            s = n if n < 3 or rng.random() < 0.6 else 2
            o = 0 if rng.random() < 0.85 or n == 1 else 1
        elif rng.random() < 0.65:  # the mechanic is missing
            s = rng.randint(0, n // 2)
            o = 0 if rng.random() < 0.8 else min(1, n // 2)
        else:  # out of stock on most visits
            o = n // 2 + 1
            s = rng.randint(0, n)
        shows = [True] * s + [False] * (n - s)
        oos = [True] * o + [False] * (n - o)
        rng.shuffle(shows)
        rng.shuffle(oos)
        return [
            self.make(a, store, m, sh, oo) for sh, oo in zip(shows, oos, strict=True)
        ]


def visits_for_slot(
    vm: VisitMaker, rng: random.Random, a: Agreement, m: int, sp: SlotPlan
) -> list[Visit]:
    stores = list(a.eff.stores)
    n = len(stores)
    thr = a.eff.threshold
    half_up = math.ceil(n / 2)
    if sp.kind == "insufficient":
        v = rng.randint(0, half_up - 1)  # fewer than half
    elif sp.kind == "half":
        v = n // 2
    elif sp.kind == "threshold_flip":
        v = n
    else:
        v = n if rng.random() < 0.5 else rng.randint(half_up, n)
    visited = rng.sample(stores, v)
    if v == 0:
        return []

    def max_bad(t: float) -> int:
        # Largest k with (v - k) / v >= t / 100.
        return max(0, math.floor(v * (1 - t / 100) + 1e-9))

    out: list[Visit] = []
    if sp.kind in ("ok", "half", "insufficient"):
        k = (
            rng.choice([0, 0, 0, max_bad(thr)])
            if sp.kind != "insufficient"
            else rng.randint(0, v)
        )
        k = min(k, max_bad(thr)) if sp.kind != "insufficient" else k
        for i, s in enumerate(visited):
            out += vm.store(a, s, m, complies=i >= k)
    elif sp.kind == "below":
        k_min = max_bad(thr) + 1
        k = min(v, rng.choice([k_min, k_min, k_min + 1, v]))
        for i, s in enumerate(visited):
            out += vm.store(a, s, m, complies=i >= k)
    elif sp.kind == "threshold_flip":
        # Below the amended threshold, at or above the original one.
        k_lo, k_hi = max_bad(thr) + 1, max_bad(sp.threshold or 0)
        if k_lo > k_hi:
            raise AssertionError("threshold_flip has no room")
        k = rng.randint(k_lo, k_hi)
        for i, s in enumerate(visited):
            out += vm.store(a, s, m, complies=i >= k)
    elif sp.kind == "notes_flip":
        # Boxes say every store complies; the notes turn enough stores below.
        k = min(v, max_bad(thr) + 1)
        for i, s in enumerate(visited):
            mode = "contradict_fail" if i < k else ""
            out += vm.store(a, s, m, complies=True, mode=mode)
    elif sp.kind == "notes_decoy":
        for i, s in enumerate(visited):
            mode = "contradict_decoy" if i == 0 else ""
            out += vm.store(a, s, m, complies=True, mode=mode)
    else:
        raise ValueError(sp.kind)
    return out


# ---------------------------------------------------------------- rendering


def name_variant(rng: random.Random, aid: str, code: str, kind: str) -> str:
    if kind == "id":
        num = int(aid[1:])
        return rng.choice(
            [
                aid,
                aid,
                aid,
                f"A-{num:03d}",
                aid.lower(),
                f"A{num}",
                f"Agreement {aid}",
                f"#{aid}",
            ]
        )
    r = rng.random()
    if r < 0.45:
        return code
    if r < 0.6:
        return code.lower()
    if r < 0.75:
        return code.replace("-", " ")
    if r < 0.9:
        return code.replace("-", "")
    # One-character typo in the numeric part.
    head, _, digits = code.rpartition("-")
    i = rng.randrange(len(digits))
    if rng.random() < 0.5:
        digits = digits[:i] + digits[i + 1 :]
    else:
        digits = (
            digits[:i]
            + rng.choice([d for d in string.digits if d != digits[i]])
            + digits[i + 1 :]
        )
    return f"{head}-{digits}"


def month_variant(rng: random.Random, m: int) -> str:
    d = month_start(m)
    mon = MONTH_NAMES[d.month - 1]
    return rng.choice(
        [f"{mon[:3]}'{d.year % 100}", f"{mon} {d.year}", f"{d.month:02d}/{d.year}",
         f"{mon[:3]}-{d.year % 100}", d.strftime("%Y-%m")]
    )  # fmt: skip


def render_reference(
    rng: random.Random, p: Plan, world: World, refs: dict[str, Any]
) -> str:
    A = world.agreements
    mech = A[p.agreements[0]].mechanic if p.agreements else rng.choice(MECHANICS)
    fill = {
        "mech_word": rng.choice(refs["mech_word"][mech]),
        "mon": month_variant(rng, p.month),
        "inv": p.invoice_id,
        "po": str(rng.randint(4_500_000_000, 4_599_999_999)),
        "stores": " ".join(p.stores[:3]) + (" ..." if len(p.stores) > 3 else ""),
        "n": str(len(p.stores)),
        "k": str(rng.randint(1, 9)),
    }
    if p.ref_kind in ("foreign", "unknown"):
        return rng.choice(refs["with_name"]).format(name=p.foreign_code, **fill)
    if p.ref_kind == "none":
        pool = refs["none_aisle_decoy"] if rng.random() < 0.06 else refs["none"]
        return rng.choice(pool).format(**fill)

    def one(aid: str) -> str:
        a = A[aid]
        if p.ref_kind == "both":
            return f"{name_variant(rng, aid, a.code, 'id')} / {name_variant(rng, aid, a.code, 'code')}"
        return name_variant(rng, aid, a.code, p.ref_kind)

    if len(p.names) == 2:
        return rng.choice(refs["with_two_names"]).format(
            name1=one(p.names[0]), name2=one(p.names[1]), **fill
        )
    return rng.choice(refs["with_name"]).format(name=one(p.names[0]), **fill)


def stores_phrase(rng: random.Random, stores: list[str], cluster: str | None) -> str:
    if cluster:
        return rng.choice(
            [f"all stores in cluster {cluster}", f"every store of the {cluster} cluster",
             f"the {cluster} store cluster"]
        )  # fmt: skip
    listed = ", ".join(stores[:-1]) + f" and {stores[-1]}"
    return rng.choice(
        [f"stores {listed}", f"the following stores: {', '.join(stores)}"]
    )


def render_agreement(
    rng: random.Random,
    a: Agreement,
    world: World,
    phrases: dict[str, Any],
    templates: list[str],
    products: dict[str, dict[str, Any]],
) -> tuple[str, dict[str, str]]:
    rname = next(
        r["name"] for r in world.retailers if r["retailer_id"] == a.retailer_id
    )
    t = a.base
    share = fmt_pct(rng, a.share) if a.share else ""
    share_sentence = (
        rng.choice(phrases["share_sentence"]).format(share=share) if a.share else ""
    )
    prod = ", ".join(
        f"{pid} ({products[pid]['name']})" if rng.random() < 0.5 else pid
        for pid in a.products
    )
    start, end = fmt_date(rng, month_start(t.start)), fmt_date(rng, month_end(t.end))
    fee = fmt_fee(rng, t.fee)
    threshold = fmt_pct(rng, t.threshold)
    signed = fmt_date(rng, month_start(t.start) - timedelta(days=rng.randint(10, 40)))
    fill = {
        "agreement_id": a.agreement_id,
        "company": rng.choice(phrases["company"]),
        "retailer_name": rname,
        "retailer_ref": rng.choice(
            [f" ({a.retailer_id})", f" (retailer id {a.retailer_id})", ""]
        ),
        "signed": signed,
        "mechanic_phrase": rng.choice(phrases["mechanic_phrase"][a.mechanic]),
        "mechanic_short": rng.choice(phrases["mechanic_short"][a.mechanic]),
        "products": prod,
        "stores": stores_phrase(rng, t.stores, t.cluster),
        "start": start,
        "end": end,
        "fee": fee,
        "threshold": threshold,
        "promo_code": a.code,
        "share_sentence": share_sentence,
        "share_line": f"- Agreed shelf share: {share}" if a.share else "",
        "share_row": f"| Agreed shelf share | {share} |" if a.share else "",
        "share_item": f"9. Agreed shelf share: {share} of the category shelf."
        if a.share
        else "",
        "share_bullet": f"* Agreed shelf share: {share}" if a.share else "",
        "distractor": rng.choice(phrases["distractor"]),
    }
    text = rng.choice(templates).format(**fill)
    expect = {
        "start": start,
        "end": end,
        "fee": fee,
        "threshold": threshold,
        "code": a.code,
    }
    if a.share:
        expect["share"] = share
    return text, expect


def render_amendment(
    rng: random.Random,
    a: Agreement,
    am: Amendment,
    world: World,
    phrases: dict[str, Any],
    templates: list[str],
    prev: Terms,
) -> tuple[str, dict[str, str]]:
    rname = next(
        r["name"] for r in world.retailers if r["retailer_id"] == a.retailer_id
    )
    lines, expect = [], {}
    for term, value in am.changes.items():
        if term == "dates":
            start, end = value
            s, e = fmt_date(rng, month_start(start)), fmt_date(rng, month_end(end))
            if start != prev.start and end != prev.end:
                lines.append(
                    rng.choice(phrases["amend_dates_both"]).format(start=s, end=e)
                )
                expect.update(start=s, end=e)
            elif start != prev.start:
                lines.append(rng.choice(phrases["amend_dates_start"]).format(start=s))
                expect["start"] = s
            else:
                lines.append(rng.choice(phrases["amend_dates_end"]).format(end=e))
                expect["end"] = e
        elif term == "stores":
            stores, cluster = value
            if cluster:
                lines.append(
                    rng.choice(phrases["amend_stores_cluster"]).format(cluster=cluster)
                )
            else:
                lines.append(
                    rng.choice(phrases["amend_stores_list"]).format(
                        stores=", ".join(stores)
                    )
                )
        elif term == "fee":
            f = fmt_fee(rng, value)
            lines.append(rng.choice(phrases["amend_fee"]).format(fee=f))
            expect["fee"] = f
        elif term == "threshold":
            t = fmt_pct(rng, value)
            lines.append(rng.choice(phrases["amend_threshold"]).format(threshold=t))
            expect["threshold"] = t
    signed = fmt_date(
        rng, month_start(a.base.start) + timedelta(days=rng.randint(5, 60))
    )
    text = rng.choice(templates).format(
        n=am.n,
        agreement_id=a.agreement_id,
        signed=signed,
        company=rng.choice(phrases["company"]),
        retailer_name=rname,
        retailer_ref=rng.choice([f" ({a.retailer_id})", ""]),
        changes="\n".join(lines),
    )
    return text, expect


def check_document(
    text: str, expect: dict[str, str], stores: list[str] | None, cluster: str | None
) -> None:
    """The document still states its terms: each value is in the text, and the
    store ids in it are exactly the agreement's (or its cluster is named)."""
    import re

    for term, value in expect.items():
        if value not in text:
            raise AssertionError(f"document does not state {term} {value!r}")
    if stores is not None or cluster is not None:
        found = set(re.findall(r"\bS\d{4}\b", text))
        if cluster:
            if cluster not in text or found:
                raise AssertionError(f"cluster {cluster} not stated cleanly")
        elif found != set(stores or []):
            raise AssertionError(f"store ids in text {sorted(found)} != {stores}")


# ---------------------------------------------------------------- reference rules


def reference_findings(
    plans: list[Plan], world: World, visits: list[Visit], code_owner: dict[str, str]
) -> dict[str, dict[str, Any]]:
    """The statement's finding rules, applied to the generated rows and the
    planted visit truth. Independent of the plan labels: used to check them."""
    A = world.agreements
    by_store_month: dict[tuple[str, int], list[Visit]] = defaultdict(list)
    for v in visits:
        idx = (v.date.year - FIRST_MONTH.year) * 12 + v.date.month - FIRST_MONTH.month
        by_store_month[(v.store_id, idx)].append(v)

    def compliance(a: Agreement, m: int) -> tuple[int, int]:
        visited = complying = 0
        for s in a.eff.stores:
            vs = by_store_month.get((s, m), [])
            if not vs:
                continue
            visited += 1
            shows = sum(v.shows for v in vs)
            oos = sum(bool(v.out_of_stock) for v in vs)
            complying += shows * 2 > len(vs) and oos * 2 <= len(vs)
        return visited, complying

    def match(p: Plan) -> list[str]:
        named: list[str] = []
        if p.ref_kind in ("foreign", "unknown"):
            owner = code_owner.get(p.foreign_code) or (
                p.foreign_code if p.foreign_code in A else None
            )
            named = [owner] if owner else []
            return [x for x in named if A[x].retailer_id == p.retailer_id]
        if p.names:
            return sorted(x for x in p.names if A[x].retailer_id == p.retailer_id)
        fits = [
            a.agreement_id
            for a in A.values()
            if a.retailer_id == p.retailer_id
            and set(p.stores) <= set(a.eff.stores)
            and p.month in a.eff.months()
        ]
        if len(fits) > 1:
            raise AssertionError(f"{p.deduction_id} fits several agreements {fits}")
        return fits

    out: dict[str, dict[str, Any]] = {}
    seen: set[tuple[frozenset[str], int]] = set()
    for p in sorted(plans, key=lambda p: (p.date, p.deduction_id)):
        ids = match(p)
        res: dict[str, Any] = {
            "agreement_ids": ids,
            "finding": "valid",
            "reason": "",
            "amount": 0.0,
        }
        out[p.deduction_id] = res
        if not ids:
            res["finding"] = "no_agreement"
            continue
        key = (frozenset(ids), p.month)
        if key in seen:
            res.update(finding="invalid", reason="duplicate", amount=float(p.amount))
            continue
        seen.add(key)
        ags = [A[x] for x in ids]
        if any(p.month not in a.eff.months() for a in ags):
            res.update(
                finding="invalid", reason="outside_dates", amount=float(p.amount)
            )
            continue
        if not set(p.stores) <= {s for a in ags for s in a.eff.stores}:
            res.update(finding="invalid", reason="wrong_stores", amount=float(p.amount))
            continue
        decided = False
        for a in ags:
            visited, _ = compliance(a, p.month)
            if visited * 2 < len(a.eff.stores):
                res["finding"] = "insufficient_evidence"
                decided = True
                break
        if decided:
            continue
        for a in ags:
            visited, complying = compliance(a, p.month)
            if complying * 100 < a.eff.threshold * visited:
                res.update(
                    finding="invalid", reason="below_compliance", amount=float(p.amount)
                )
                decided = True
                break
        if decided:
            continue
        fee = sum(a.eff.fee for a in ags)
        if p.amount > fee:
            res.update(
                finding="partial", reason="over_fee", amount=float(p.amount - fee)
            )
    return out


def expected_of(label: str) -> tuple[str, str]:
    if label in INVALID_REASONS:
        return "invalid", label
    if label == "over_fee":
        return "partial", "over_fee"
    return label, ""


# ---------------------------------------------------------------- generate


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: _cell(r.get(k)) for k in columns})


def _cell(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def generate(seed: int, out: Path) -> dict[str, int]:
    rng = random.Random(seed)
    phrases = json.loads((TEMPLATES / "phrases.json").read_text(encoding="utf-8"))
    notes = json.loads((TEMPLATES / "rep_notes.json").read_text(encoding="utf-8"))
    refs = json.loads((TEMPLATES / "references.json").read_text(encoding="utf-8"))
    agreement_templates = [
        p.read_text(encoding="utf-8")
        for p in sorted((TEMPLATES / "agreements").glob("*.md"))
    ]
    amendment_templates = [
        p.read_text(encoding="utf-8")
        for p in sorted((TEMPLATES / "amendments").glob("*.md"))
    ]
    world = build_world(rng)
    add_amendments(rng, world)
    cover = coverage(world)  # check 3: no store in two agreements in one month
    planner = plan_deductions(rng, world)
    plans = planner.plans
    A = world.agreements
    # Visits: every planned agreement-month, some unplanned ones, and noise in
    # store-months no agreement covers (those count for nothing).
    vm = VisitMaker(rng, notes)
    visits: list[Visit] = []
    for (aid, m), sp in sorted(planner.slots.items()):
        visits += visits_for_slot(vm, rng, A[aid], m, sp)
    for aid, m in planner.pool:
        if (aid, m) not in planner.slots and rng.random() < 0.45:
            visits += visits_for_slot(vm, rng, A[aid], m, SlotPlan("ok"))
    for store in world.stores:
        for m in range(N_MONTHS):
            if (store["store_id"], m) not in cover and rng.random() < 0.12:
                visits.append(
                    vm.make(None, store["store_id"], m, rng.random() < 0.7, False)
                )
    visits.sort(key=lambda v: (v.date, v.store_id))
    for i, v in enumerate(visits, 1):
        v.visit_id = f"V{i:05d}"
    # Dates and ids. Ids follow the date, with originals before their duplicates.
    for p in plans:
        if p.dup_of is None:
            end = month_end(p.month)
            p.date = min(end + timedelta(days=rng.randint(3, 40)), AS_OF)
    for p in plans:
        if p.dup_of is not None:
            p.date = min(
                p.dup_of.date + timedelta(days=rng.choice([0, 3, 9, 17, 25])), AS_OF
            )
    order = sorted(plans, key=lambda p: (p.date, p.dup_of is not None, rng.random()))
    invoices: set[str] = set()
    for i, p in enumerate(order, 1):
        p.deduction_id = f"D{i:04d}"
        while True:
            inv = f"INV-{rng.randint(100000, 999999)}"
            if inv not in invoices:
                invoices.add(inv)
                p.invoice_id = inv
                break
        p.reference_text = render_reference(rng, p, world, refs)
    # Check 1: the reference rules re-derive every planned finding.
    code_owner = {a.code: a.agreement_id for a in A.values()}
    derived = reference_findings(plans, world, visits, code_owner)
    problems = []
    for p in plans:
        got = derived[p.deduction_id]
        finding, reason = expected_of(p.label)
        if got["agreement_ids"] != sorted(p.agreements):
            problems.append(
                f"{p.deduction_id} {p.label}: matched {got['agreement_ids']} != {p.agreements}"
            )
        if (got["finding"], got["reason"]) != (finding, reason):
            problems.append(
                f"{p.deduction_id} {p.label} {p.tags}: rules say {got['finding']}/{got['reason']}"
            )
    if problems:
        raise AssertionError("plan and rules disagree:\n" + "\n".join(problems[:20]))
    counts = Counter(p.label for p in plans)
    for label, n in PLANTED.items():
        if counts[label] != n:
            raise AssertionError(f"planted {label}: {counts[label]} != {n}")
    if len(plans) != N_DEDUCTIONS:
        raise AssertionError(f"{len(plans)} deductions, expected {N_DEDUCTIONS}")
    no_code = sum(p.ref_kind in ("none", "id") for p in plans) / len(plans)
    if no_code < 0.30:
        raise AssertionError(f"only {no_code:.0%} of deductions carry no promo code")
    planted = [p for p in plans if p.label in (*INVALID_REASONS, "over_fee")]
    within = sum(derived[p.deduction_id]["amount"] <= AUTO_FILE_LIMIT for p in planted)
    if within / len(planted) < 0.8:
        raise AssertionError(
            f"only {within}/{len(planted)} planted within the filing limit"
        )
    for tag in (
        "duplicate",
        "two_promotions",
        "missing_visits",
        "notes_contradict",
        "amended",
    ):
        if sum(tag in p.tags for p in plans) < 2:
            raise AssertionError(f"fewer than 2 deductions tagged {tag}")
    # Documents (check 2: each still states its terms).
    products = {p["product_id"]: p for p in world.products}
    docs: dict[str, str] = {}
    for a in A.values():
        text, expect = render_agreement(
            rng, a, world, phrases, agreement_templates, products
        )
        check_document(
            text, expect, a.base.stores if not a.base.cluster else None, a.base.cluster
        )
        docs[a.agreement_id] = text
        prev = a.base.copy()
        for am in a.amendments:
            text, expect = render_amendment(
                rng, a, am, world, phrases, amendment_templates, prev
            )
            stores = am.changes.get("stores")
            check_document(
                text, expect,
                (None if stores[1] else stores[0]) if stores else [],
                stores[1] if stores else None,
            )  # fmt: skip
            docs[f"{a.agreement_id}_amend_{am.n}"] = text
            for term, value in am.changes.items():
                if term == "dates":
                    prev.start, prev.end = value
                elif term == "stores":
                    prev.stores, prev.cluster = list(value[0]), value[1]
                elif term == "fee":
                    prev.fee = value
                else:
                    prev.threshold = value
    # Weekly sales: every store x promoted product x week around each promotion.
    sales_keys: dict[tuple[date, str, str], float] = {}
    base_units: dict[tuple[str, str], int] = {}
    for a in A.values():
        first = month_start(a.eff.start) - timedelta(weeks=4)
        last = month_end(a.eff.end) + timedelta(weeks=2)
        week = first - timedelta(days=first.weekday())
        while week <= last and week <= AS_OF:
            m = (week.year - FIRST_MONTH.year) * 12 + week.month - FIRST_MONTH.month
            in_promo = a.eff.start <= m <= a.eff.end
            for s in a.eff.stores:
                for pid in a.products:
                    base_units.setdefault((s, pid), rng.randint(15, 70))
                    lift = rng.uniform(1.1, 1.6) if in_promo else 1.0
                    key = (week, s, pid)
                    sales_keys[key] = max(sales_keys.get(key, 1.0), lift)
            week += timedelta(weeks=1)
    promo_price = {
        (s, pid): a.mechanic == "price_cut"
        for a in A.values() for s in a.eff.stores for pid in a.products
    }  # fmt: skip
    sales = []
    for (week, s, pid), lift in sorted(sales_keys.items()):
        units = max(0, int(rng.gauss(base_units[(s, pid)] * lift, 4)))
        price = products[pid]["list_price"]
        if lift > 1.0 and promo_price.get((s, pid)):
            price = round(price * 0.85, 2)
        sales.append({"week": week.isoformat(), "store_id": s, "product_id": pid,
                      "units": units, "price": price})  # fmt: skip
    # Write everything.
    out.mkdir(parents=True, exist_ok=True)
    for old in (
        (out / "agreements").glob("*.md") if (out / "agreements").exists() else []
    ):
        old.unlink()
    (out / "agreements").mkdir(exist_ok=True)
    for doc_id, text in docs.items():
        (out / "agreements" / f"{doc_id}.md").write_text(
            text.strip() + "\n", encoding="utf-8"
        )
    write_csv(out / "retailers.csv", world.retailers, ["retailer_id", "name"])
    write_csv(
        out / "stores.csv",
        world.stores,
        ["store_id", "retailer_id", "region", "cluster"],
    )
    write_csv(
        out / "products.csv",
        world.products,
        ["product_id", "brand", "category", "list_price"],
    )
    rows = [
        {
            "deduction_id": p.deduction_id,
            "retailer_id": p.retailer_id,
            "invoice_id": p.invoice_id,
            "date": p.date.isoformat(),
            "period_start": month_start(p.month).isoformat(),
            "period_end": month_end(p.month).isoformat(),
            "amount": p.amount,
            "stores_cited": "|".join(p.stores),
            "reference_text": p.reference_text,
        }
        for p in plans
    ]
    rng.shuffle(rows)
    write_csv(out / "deductions.csv", rows, list(rows[0]))
    write_csv(
        out / "visits.csv",
        [v.__dict__ for v in visits],
        ["visit_id", "store_id", "date", "display_present", "shelf_share_pct",
         "promo_price_seen", "out_of_stock", "rep_notes"],
    )  # fmt: skip
    write_csv(
        out / "sales_weekly.csv",
        sales,
        ["week", "store_id", "product_id", "units", "price"],
    )
    meta = {
        "statement": STATEMENT,
        "seed": seed,
        "as_of_date": AS_OF.isoformat(),
        "params": {"auto_file_limit_inr": AUTO_FILE_LIMIT, "currency": "INR"},
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    stale = out / "graph.json"
    if stale.exists():
        stale.unlink()
    key_records = []
    for p in sorted(plans, key=lambda p: p.deduction_id):
        got = derived[p.deduction_id]
        key_records.append(
            {
                "deduction_id": p.deduction_id,
                "agreement_ids": got["agreement_ids"],
                "finding": got["finding"],
                "reason": got["reason"],
                "disputable_amount": round(got["amount"], 2),
                "tags": sorted(p.tags),
            }
        )
    note_records = [
        {"visit_id": v.visit_id, "contradicts_checkbox": v.contradicts}
        for v in visits
        if v.rep_notes
    ]
    key = {
        "statement": STATEMENT,
        "seed": seed,
        "records": {"deductions": key_records, "visit_notes": note_records},
    }
    (out / "_key").mkdir(exist_ok=True)
    (out / "_key" / "answer_key.json").write_text(
        json.dumps(key, indent=1), encoding="utf-8"
    )
    return {
        "deductions": len(rows),
        "agreements": len(A),
        "amendments": sum(len(a.amendments) for a in A.values()),
        "visits": len(visits),
        "sales_weekly": len(sales),
        **{f"planted_{k}": v for k, v in sorted(counts.items())},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "out")
    args = parser.parse_args()
    stats = generate(args.seed, args.out)
    print(f"wrote {args.out}: " + ", ".join(f"{k}={v}" for k, v in stats.items()))


if __name__ == "__main__":
    main()
