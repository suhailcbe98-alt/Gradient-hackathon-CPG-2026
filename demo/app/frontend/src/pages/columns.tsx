import type { Column } from "../components/DeductionTable";
import { FindingChip, StatusChip } from "../components/ui";
import type { Deduction, Status } from "../api/types";
import { daysLeft, inr } from "../lib/format";

export function columns(status: (r: Deduction) => Status) {
  const c = {
    id: { key: "id", header: "Deduction", render: (r) => <b>{r.id}</b> },
    retailer: { key: "retailer", header: "Retailer", render: (r) => r.retailer_name },
    agreement: { key: "agreement", header: "Agreement", render: (r) => r.agreements.join(" + ") || "–" },
    finding: { key: "finding", header: "Finding", render: (r) => <FindingChip row={r} /> },
    amount: { key: "amount", header: "Deducted", numeric: true, render: (r) => inr(r.amount) },
    disputable: { key: "disputable", header: "Disputable", numeric: true, render: (r) => (r.disputable ? inr(r.disputable) : "–") },
    status: { key: "status", header: "Status", render: (r) => <StatusChip status={status(r)} /> },
    deadline: {
      key: "deadline",
      header: "Deadline",
      numeric: true,
      render: (r) =>
        r.route === "none" ? (
          "–"
        ) : (
          <>
            {r.priority === "high" && (
              <span className="urgent" title="high value">
                ●{" "}
              </span>
            )}
            {daysLeft(r.days_left)}
          </>
        ),
    },
  } satisfies Record<string, Column>;
  return c;
}
