"""file_disputes: file the disputes that need no one, queue the rest.

Routes, for each checked deduction:
  auto_filed  invalid or partial, at or below the auto-file limit, not marked
              for review, and allowed by the permission hook: an evidence pack
              goes to the outbox as dispute_<deduction_id>.md;
  analyst     invalid or partial that is over the limit, marked for review or
              refused by the hook; and every no_agreement or
              insufficient_evidence line (a person decides what to ask for);
  none        valid lines not marked for review: nothing to dispute.

The permission hook runs before every filing and does not trust the step that
decided the finding. It refuses a filing unless: the finding is invalid or
partial; the disputable amount is above zero, at most the deduction's amount and
at most the limit; there is evidence; every cited id exists (agreement and
amendment files, deductions, visits); and every quote is found in its
document. A refusal is recorded and the line goes to the analyst. The limit is
read from meta.json (params.auto_file_limit_inr) unless a setting overrides it.
"""

from __future__ import annotations

import csv
import io
import re
from collections import Counter
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from contract.block import Block, BlockContext, BlockResult

Route = Literal["auto_filed", "analyst", "none"]
DISPUTABLE = ("invalid", "partial")


class EvidenceIn(BaseModel):
    source: str
    id: str
    quote: str | None = None


class CheckIn(BaseModel):
    deduction_id: str
    retailer_id: str = ""
    agreement_ids: list[str]
    finding: str
    reason: str = ""
    amount: float = 0.0
    disputable_amount: float = 0.0
    evidence: list[EvidenceIn] = Field(default_factory=list)
    why: str = ""
    tags: list[str] = Field(default_factory=list)
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class FileDisputesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    checks: list[CheckIn]


class DisputeResult(BaseModel):
    deduction_id: str
    retailer_id: str
    agreement_ids: list[str]
    finding: str
    reason: str
    amount: float
    disputable_amount: float
    route: Route
    route_reason: str
    tags: list[str]
    evidence: list[EvidenceIn]


class FileDisputesOutput(BaseModel):
    results: list[DisputeResult]
    auto_filed: int
    auto_filed_inr: float
    analyst: int
    analyst_inr: float
    refused_by_hook: int
    limit_inr: float | None
    summary: str


class FileDisputesSettings(BaseModel):
    auto_file_limit_inr: float | None = Field(
        default=None, description="None: read params.auto_file_limit_inr from meta.json"
    )
    permission_hook: bool = True
    documents_folder: str = "agreements"
    deductions_table: str = "clean.deductions"
    visits_table: str = "clean.visits"
    retailers_table: str = "clean.retailers"
    company: str = "the supplier"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


class Hook:
    """The permission hook: may this line be filed with no one watching?"""

    def __init__(
        self, limit: float | None, known: dict[str, set[str]], texts: dict[str, str]
    ):
        self.limit = limit
        self.known = known
        self.texts = texts

    def refuse(self, c: CheckIn) -> str | None:
        """The reason to refuse, or None when filing is allowed."""
        if c.finding not in DISPUTABLE:
            return f"finding {c.finding} is not disputable"
        if self.limit is None:
            return "no auto-file limit is set"
        if not 0 < c.disputable_amount <= self.limit:
            return f"disputable {c.disputable_amount:,.2f} is not in (0, {self.limit:,.0f}]"
        if c.disputable_amount > c.amount + 0.005:
            return "disputable amount is more than the deduction"
        if not c.evidence:
            return "no evidence"
        for e in c.evidence:
            if e.source not in self.known:
                return f"unknown evidence source {e.source!r}"
            if e.id not in self.known[e.source]:
                return f"cited {e.source} {e.id} does not exist"
            if (
                e.source == "agreements"
                and e.quote
                and _norm(e.quote) not in self.texts[e.id]
            ):
                return f"the quote is not in {e.id}"
        cited = {e.id for e in c.evidence if e.source == "agreements"}
        if not set(c.agreement_ids) <= cited:
            return "a matched agreement is not cited"
        if c.reason == "duplicate" and not any(
            e.source == "deductions" for e in c.evidence
        ):
            return "a duplicate must cite the earlier deduction"
        if c.reason == "below_compliance" and not any(
            e.source == "visits" for e in c.evidence
        ):
            return "below compliance must cite a failing visit"
        return None


class FileDisputes(Block[FileDisputesInput, FileDisputesOutput]):
    name = "file_disputes"
    input_model = FileDisputesInput
    output_model = FileDisputesOutput
    settings_model = FileDisputesSettings

    def run(
        self, inputs: FileDisputesInput, ctx: BlockContext
    ) -> BlockResult[FileDisputesOutput]:
        s = FileDisputesSettings.model_validate(ctx.settings)
        limit = s.auto_file_limit_inr
        if limit is None:
            raw = (ctx.store.meta.get("params") or {}).get("auto_file_limit_inr")
            limit = float(raw) if raw is not None else None
        if limit is None:
            ctx.decide(
                "auto_file_limit_inr", "missing", "nothing is filed automatically"
            )
        hook = self._hook(ctx, s, limit) if s.permission_hook else None
        names = self._retailer_names(ctx, s)

        results: list[DisputeResult] = []
        refused = 0
        for c in sorted(inputs.checks, key=lambda c: c.deduction_id):
            route, why = self._route(c, limit)
            if route == "auto_filed" and hook is not None:
                no = hook.refuse(c)
                if no:
                    refused += 1
                    route, why = "analyst", f"permission hook refused: {no}"
                    ctx.decide(c.deduction_id, "not filed", no)
            if route == "auto_filed" and ctx.outbox is not None:
                ctx.outbox.write(
                    f"dispute_{c.deduction_id}.md", self._pack(c, names, s.company)
                )
            results.append(
                DisputeResult(
                    deduction_id=c.deduction_id,
                    retailer_id=c.retailer_id,
                    agreement_ids=c.agreement_ids,
                    finding=c.finding,
                    reason=c.reason,
                    amount=c.amount,
                    disputable_amount=c.disputable_amount,
                    route=route,
                    route_reason=why,
                    tags=c.tags,
                    evidence=c.evidence,
                )
            )

        queue = [r for r in results if r.route == "analyst"]
        if ctx.outbox is not None and queue:
            ctx.outbox.write("analyst_queue.csv", self._queue_csv(queue, inputs.checks))
        filed = [r for r in results if r.route == "auto_filed"]
        filed_inr = round(sum(r.disputable_amount for r in filed), 2)
        analyst_inr = round(sum(r.disputable_amount for r in queue), 2)
        routes = Counter(r.route for r in results)
        summary = (
            f"{routes['auto_filed']} disputes filed automatically ({filed_inr:,.0f} INR), "
            f"{routes['analyst']} to the analyst ({analyst_inr:,.0f} INR disputable), "
            f"{routes['none']} valid. Limit {limit:,.0f} INR"
            if limit is not None
            else f"{routes['analyst']} to the analyst; no auto-file limit"
        )
        summary += (
            f"; the permission hook refused {refused}."
            if hook
            else "; no permission hook."
        )
        ctx.note(summary)
        return ctx.result(
            FileDisputesOutput(
                results=results,
                auto_filed=routes["auto_filed"],
                auto_filed_inr=filed_inr,
                analyst=routes["analyst"],
                analyst_inr=analyst_inr,
                refused_by_hook=refused,
                limit_inr=limit,
                summary=summary,
            )
        )

    @staticmethod
    def _route(c: CheckIn, limit: float | None) -> tuple[Route, str]:
        if c.needs_review:  # whatever the finding: a person looks at it
            return "analyst", "marked for review: " + "; ".join(c.review_reasons)[:300]
        if c.finding == "valid":
            return "none", "earned"
        if c.finding not in DISPUTABLE:
            return (
                "analyst",
                f"{c.finding}: a person decides what to ask the retailer for",
            )
        if limit is None:
            return "analyst", "no auto-file limit"
        if c.disputable_amount > limit:
            return "analyst", f"over the auto-file limit of {limit:,.0f} INR"
        return "auto_filed", f"{c.reason}, within the limit"

    def _hook(
        self, ctx: BlockContext, s: FileDisputesSettings, limit: float | None
    ) -> Hook:
        tables = {t.lower() for t in ctx.store.tables()}
        known: dict[str, set[str]] = {}
        texts: dict[str, str] = {}
        try:
            docs = ctx.store.documents(s.documents_folder)
        except Exception:  # no documents folder: nothing from it can be cited
            docs = []
        texts = {d["id"]: _norm(d["text"]) for d in docs}
        known["agreements"] = set(texts)
        for source, table, col in (
            ("deductions", s.deductions_table, "deduction_id"),
            ("visits", s.visits_table, "visit_id"),
        ):
            known[source] = (
                {str(r[col]) for r in ctx.store.query(f"SELECT {col} FROM {table}")}
                if table.lower() in tables
                else set()
            )
        return Hook(limit, known, texts)

    @staticmethod
    def _retailer_names(ctx: BlockContext, s: FileDisputesSettings) -> dict[str, str]:
        if s.retailers_table.lower() not in {t.lower() for t in ctx.store.tables()}:
            return {}
        rows = ctx.store.query(f"SELECT retailer_id, name FROM {s.retailers_table}")
        return {str(r["retailer_id"]): str(r["name"]) for r in rows}

    @staticmethod
    def _pack(c: CheckIn, names: dict[str, str], company: str) -> str:
        retailer = names.get(c.retailer_id, c.retailer_id)
        reason = {
            "duplicate": "Duplicate claim",
            "outside_dates": "Claim period outside the agreement dates",
            "wrong_stores": "Stores not covered by the agreement",
            "below_compliance": "Promotion not executed to the agreed compliance",
            "over_fee": "Claim above the agreed monthly fee",
        }.get(c.reason, c.reason)
        lines = [
            f"# Deduction dispute {c.deduction_id}",
            "",
            f"To: {retailer} ({c.retailer_id})  ",
            f"From: {company}",
            "",
            f"**{reason}.** We dispute INR {c.disputable_amount:,.2f} of the INR "
            f"{c.amount:,.2f} deducted under deduction {c.deduction_id}"
            + (
                f", against agreement {', '.join(c.agreement_ids)}"
                if c.agreement_ids
                else ""
            )
            + ".",
            "",
            c.why[:1].upper() + c.why[1:] + "." if c.why else "",
            "",
            "## Evidence",
            "",
        ]
        for e in c.evidence:
            label = {"agreements": "Document", "deductions": "Earlier deduction",
                     "visits": "Store visit"}.get(e.source, e.source)  # fmt: skip
            lines.append(
                f"- {label} **{e.id}**" + (f': "{e.quote}"' if e.quote else "")
            )
        lines += [
            "",
            "Please credit the disputed amount or send proof that it was earned.",
            "",
        ]
        return "\n".join(lines)

    @staticmethod
    def _queue_csv(queue: list[DisputeResult], checks: list[CheckIn]) -> str:
        why = {c.deduction_id: c.why for c in checks}
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(
            ["deduction_id", "retailer_id", "agreement_ids", "finding", "reason",
             "amount", "disputable_amount", "route_reason", "why"]
        )  # fmt: skip
        for r in sorted(queue, key=lambda r: -r.disputable_amount):
            w.writerow(
                [r.deduction_id, r.retailer_id, "|".join(r.agreement_ids), r.finding, r.reason,
                 f"{r.amount:.2f}", f"{r.disputable_amount:.2f}", r.route_reason,
                 why.get(r.deduction_id, "")]
            )  # fmt: skip
        return buf.getvalue()
