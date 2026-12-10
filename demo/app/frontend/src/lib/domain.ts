import type { Action, Decision, Deduction, Finding, Status } from "../api/types";

export const REASON: Record<string, string> = {
  duplicate: "Duplicate claim",
  outside_dates: "Outside agreement dates",
  wrong_stores: "Stores not covered",
  below_compliance: "Below compliance",
  over_fee: "Above the monthly fee",
  no_agreement: "No agreement",
  insufficient_evidence: "Too few visits",
};

export const FINDING: Record<Finding, { label: string; tone: Tone; icon: string }> = {
  valid: { label: "Earned", tone: "good", icon: "✓" },
  invalid: { label: "Not earned", tone: "critical", icon: "✕" },
  partial: { label: "Partly earned", tone: "serious", icon: "◐" },
  no_agreement: { label: "No agreement", tone: "warning", icon: "?" },
  insufficient_evidence: { label: "Too few visits", tone: "warning", icon: "…" },
};

export const STATUS: Record<Status, { label: string; tone: Tone }> = {
  open: { label: "Open, with analyst", tone: "warning" },
  held: { label: "On hold", tone: "serious" },
  filed: { label: "Filed, awaiting retailer", tone: "info" },
  credited: { label: "Recovered", tone: "good" },
  declined: { label: "Declined by retailer", tone: "critical" },
  accepted: { label: "Accepted (written off)", tone: "neutral" },
  earned: { label: "Earned, nothing to do", tone: "neutral" },
};

export const ACTION_LABEL: Record<Action, string> = {
  file: "File dispute",
  accept: "Accept deduction",
  hold: "Put on hold",
  credited: "Retailer credited",
  declined: "Retailer declined",
  reopen: "Reopen",
};

export const SOURCE: Record<string, string> = {
  agreements: "Agreement",
  deductions: "Earlier deduction",
  visits: "Store visit",
};

export const STAGE: Record<string, string> = {
  clean: "Sense",
  agreements: "Sense",
  notes: "Sense",
  kpis: "Sense",
  graph: "Sense",
  match: "Decide",
  check: "Decide",
  file: "Act",
  track: "Track",
};

export type Tone = "good" | "critical" | "serious" | "warning" | "info" | "neutral";

const AFTER: Record<Exclude<Action, "reopen">, Status> = {
  file: "filed",
  accept: "accepted",
  hold: "held",
  credited: "credited",
  declined: "declined",
};

/** Same rules as app/backend/workflow.py (the API enforces them). */
export function statusOf(row: Deduction, history: Decision[] | undefined): Status {
  const last = history?.at(-1);
  if (last && last.action !== "reopen") return AFTER[last.action];
  if (row.route === "auto_filed") return "filed";
  if (row.route === "analyst") return "open";
  return "earned";
}

export function allowedActions(row: Deduction, history: Decision[] | undefined): Action[] {
  const status = statusOf(row, history);
  const last = history?.at(-1);
  const decided = !!last && last.action !== "reopen";
  const out: Action[] = [];
  if (status === "open" || status === "held") {
    if (row.disputable > 0 && row.pack) out.push("file");
    out.push("accept");
    if (status === "open") out.push("hold");
  }
  if (status === "filed") out.push("credited", "declined");
  if (decided && status !== "open" && status !== "earned") out.push("reopen");
  return out;
}

export function reasonLabel(row: Deduction): string {
  return row.reason ? (REASON[row.reason] ?? row.reason) : FINDING[row.finding].label;
}
