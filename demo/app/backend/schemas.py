"""The API's request and response models (the frontend's types mirror these)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Finding = Literal[
    "valid", "invalid", "partial", "no_agreement", "insufficient_evidence"
]
Route = Literal["auto_filed", "analyst", "none"]
Action = Literal["file", "accept", "hold", "credited", "declined", "reopen"]
Status = Literal["open", "held", "filed", "credited", "declined", "accepted", "earned"]
JobState = Literal["idle", "running", "done", "error"]

DATASET_PATTERN = r"^[A-Za-z0-9_\-]{1,64}$"


class Evidence(BaseModel):
    source: str
    id: str
    quote: str | None = None


class Deduction(BaseModel):
    id: str
    retailer: str
    retailer_name: str
    ref: str
    agreements: list[str]
    finding: Finding
    reason: str
    amount: float
    disputable: float
    route: Route
    route_reason: str
    why: str
    checks: list[str]
    evidence: list[Evidence]
    review: list[str]
    method: str
    tags: list[str]
    deducted_on: str
    deadline: str
    days_left: int | None
    priority: str
    ledger_status: str
    pack: str


class Step(BaseModel):
    id: str
    block: str
    status: str
    seconds: float
    calls: int
    cost: float
    note: str


class RunSettings(BaseModel):
    method: str
    auto_file_limit_inr: float
    permission_hook: bool
    dispute_window_days: int
    injection_guard: bool
    model_enabled: bool


class Meta(BaseModel):
    dataset: str
    seed: int | None
    as_of: str | None
    currency: str
    company: str
    model: str
    model_calls: int
    cost_usd: float
    seconds: float
    agreements: int
    run_id: str
    run_at: str
    settings: RunSettings


class Totals(BaseModel):
    deducted: float
    disputable: float
    auto_filed: int
    auto_filed_inr: float
    analyst: int
    analyst_inr: float
    at_risk: int
    overdue: int
    refused_by_hook: int
    doubtful: int
    agent_cases: int
    agent_accepted: int


class Results(BaseModel):
    meta: Meta
    totals: Totals
    by_reason: dict[str, float]
    by_retailer: dict[str, float]
    steps: list[Step]
    rows: list[Deduction]


class Decision(BaseModel):
    action: Action
    label: str
    note: str
    user: str
    at: str


class DecisionIn(BaseModel):
    action: Action
    note: str = Field(default="", max_length=500)
    user: str = Field(default="", max_length=60)


class RunOptions(BaseModel):
    dataset: str | None = Field(default=None, pattern=DATASET_PATTERN)
    seed: int | None = Field(default=None, ge=0, le=1_000_000)
    method: Literal["rules", "agent"] | None = None
    auto_file_limit_inr: float | None = Field(default=None, ge=0, le=1e9)
    dispute_window_days: int | None = Field(default=None, ge=1, le=3650)
    permission_hook: bool | None = None
    injection_guard: bool | None = None


class Job(BaseModel):
    state: JobState
    steps_done: int = 0
    total: int = 9
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    options: RunOptions | None = None
    log_size: int = 0


class JobLog(BaseModel):
    lines: list[str]
    next: int


class Dataset(BaseModel):
    name: str
    seed: int | None
    as_of: str | None
    deductions: int


class Document(BaseModel):
    id: str
    text: str


class Reports(BaseModel):
    scorecard: str
    comparison: str
    decision_note: str


class AppConfig(BaseModel):
    company: str
    model_enabled: bool
    version: str


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    results: bool
    job: JobState


class ErrorBody(BaseModel):
    detail: str
