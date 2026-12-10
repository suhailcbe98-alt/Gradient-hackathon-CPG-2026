import { useMemo, useState } from "react";
import { ListLayout, SearchBox, matches } from "../components/ListLayout";
import type { Finding, Status } from "../api/types";
import { FINDING, STATUS } from "../lib/domain";
import { useAppData, useResults } from "../state/AppData";
import { columns } from "./columns";

export function DeductionsPage() {
  const { rows } = useResults();
  const { status } = useAppData();
  const [q, setQ] = useState("");
  const [finding, setFinding] = useState<Finding | "">("");
  const [retailer, setRetailer] = useState("");
  const [st, setSt] = useState<Status | "">("");
  const retailers = useMemo(() => [...new Set(rows.map((r) => r.retailer_name))].sort(), [rows]);

  const list = rows.filter(
    (r) => (!finding || r.finding === finding) && (!retailer || r.retailer_name === retailer) && (!st || status(r) === st) && matches(r, q),
  );
  const c = columns(status);
  return (
    <ListLayout
      rows={list}
      label="All deductions"
      columns={[c.id, c.retailer, c.agreement, c.finding, c.amount, c.disputable, c.status, c.deadline]}
      filters={
        <>
          <SearchBox value={q} onChange={setQ} placeholder="Search id, agreement, reference, retailer…" />
          <select value={finding} onChange={(e) => setFinding(e.target.value as Finding | "")} aria-label="Finding">
            <option value="">Any finding</option>
            {(Object.keys(FINDING) as Finding[]).map((f) => (
              <option key={f} value={f}>
                {FINDING[f].label}
              </option>
            ))}
          </select>
          <select value={retailer} onChange={(e) => setRetailer(e.target.value)} aria-label="Retailer">
            <option value="">Any retailer</option>
            {retailers.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
          <select value={st} onChange={(e) => setSt(e.target.value as Status | "")} aria-label="Status">
            <option value="">Any status</option>
            {(Object.keys(STATUS) as Status[]).map((s) => (
              <option key={s} value={s}>
                {STATUS[s].label}
              </option>
            ))}
          </select>
        </>
      }
    />
  );
}
