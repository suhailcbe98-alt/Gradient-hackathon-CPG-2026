// Mirrors app/backend/schemas.py. Keep the two in step.

export type Finding = "valid" | "invalid" | "partial" | "no_agreement" | "insufficient_evidence";
export type Route = "auto_filed" | "analyst" | "none";
export type Action = "file" | "accept" | "hold" | "credited" | "declined" | "reopen";
export type Status = "open" | "held" | "filed" | "credited" | "declined" | "accepted" | "earned";
export type JobState = "idle" | "running" | "done" | "error";

export interface Evidence {
  source: string;
  id: string;
  quote: string | null;
}

export interface Deduction {
  id: string;
  retailer: string;
  retailer_name: string;
  ref: string;
  agreements: string[];
  finding: Finding;
  reason: string;
  amount: number;
  disputable: number;
  route: Route;
  route_reason: string;
  why: string;
  checks: string[];
  evidence: Evidence[];
  review: string[];
  method: string;
  tags: string[];
  deducted_on: string;
  deadline: string;
  days_left: number | null;
  priority: string;
  ledger_status: string;
  pack: string;
}

export interface Step {
  id: string;
  block: string;
  status: string;
  seconds: number;
  calls: number;
  cost: number;
  note: string;
}

export interface RunSettings {
  method: string;
  auto_file_limit_inr: number;
  permission_hook: boolean;
  dispute_window_days: number;
  injection_guard: boolean;
  model_enabled: boolean;
}

export interface Meta {
  dataset: string;
  seed: number | null;
  as_of: string | null;
  currency: string;
  company: string;
  model: string;
  model_calls: number;
  cost_usd: number;
  seconds: number;
  agreements: number;
  run_id: string;
  run_at: string;
  settings: RunSettings;
}

export interface Totals {
  deducted: number;
  disputable: number;
  auto_filed: number;
  auto_filed_inr: number;
  analyst: number;
  analyst_inr: number;
  at_risk: number;
  overdue: number;
  refused_by_hook: number;
  doubtful: number;
  agent_cases: number;
  agent_accepted: number;
}

export interface Results {
  meta: Meta;
  totals: Totals;
  by_reason: Record<string, number>;
  by_retailer: Record<string, number>;
  steps: Step[];
  rows: Deduction[];
}

export interface Decision {
  action: Action;
  label: string;
  note: string;
  user: string;
  at: string;
}

export type Decisions = Record<string, Decision[]>;

export interface RunOptions {
  dataset?: string | null;
  seed?: number | null;
  method?: "rules" | "agent" | null;
  auto_file_limit_inr?: number | null;
  dispute_window_days?: number | null;
  permission_hook?: boolean | null;
  injection_guard?: boolean | null;
}

export interface Job {
  state: JobState;
  steps_done: number;
  total: number;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  options: RunOptions | null;
  log_size: number;
}

export interface JobLog {
  lines: string[];
  next: number;
}

export interface Dataset {
  name: string;
  seed: number | null;
  as_of: string | null;
  deductions: number;
}

export interface DocumentText {
  id: string;
  text: string;
}

export interface Reports {
  scorecard: string;
  comparison: string;
  decision_note: string;
}

export interface AppConfig {
  company: string;
  model_enabled: boolean;
  version: string;
}
