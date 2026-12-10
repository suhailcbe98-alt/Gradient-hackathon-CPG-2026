import { useEffect, useRef, type ReactNode } from "react";
import { useSearchParams } from "react-router";
import type { Deduction } from "../api/types";
import { allowedActions } from "../lib/domain";
import { inr, sum } from "../lib/format";
import { useAppData } from "../state/AppData";
import { DeductionTable, type Column } from "./DeductionTable";
import { DetailPanel } from "./DetailPanel";

/** Filters on top, the table on the left, the selected line on the right.
 *  The selected id lives in the URL (?id=D0123), so a line can be linked to.
 *  Keys: J/K or arrows move; F, A, H decide (when allowed). */
export function ListLayout({ rows, columns, filters, label }: { rows: Deduction[]; columns: Column[]; filters: ReactNode; label: string }) {
  const [params, setParams] = useSearchParams();
  const { decide, history } = useAppData();
  const wanted = params.get("id");
  // When the selected line leaves the view (it was just decided), move to the line
  // that took its place, like an inbox, instead of jumping back to the top.
  const lastIndex = useRef(0);
  const found = rows.findIndex((r) => r.id === wanted);
  const selected = found >= 0 ? rows[found] : (rows[Math.min(lastIndex.current, rows.length - 1)] ?? rows[0]);
  useEffect(() => {
    if (found >= 0) lastIndex.current = found;
  }, [found]);

  const select = (id: string) =>
    setParams(
      (p) => {
        p.set("id", id);
        return p;
      },
      { replace: true },
    );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [contenteditable]") || e.metaKey || e.ctrlKey || e.altKey) return;
      const i = selected ? rows.indexOf(selected) : -1;
      const move = (d: number) => {
        const next = rows[Math.max(0, Math.min(rows.length - 1, i + d))];
        if (next) select(next.id);
        e.preventDefault();
      };
      if (e.key === "j" || e.key === "ArrowDown") return move(1);
      if (e.key === "k" || e.key === "ArrowUp") return move(-1);
      const action = ({ f: "file", a: "accept", h: "hold" } as const)[e.key.toLowerCase() as "f" | "a" | "h"];
      if (action && selected && allowedActions(selected, history(selected.id)).includes(action)) {
        e.preventDefault();
        void decide(selected.id, action, "");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  return (
    <>
      <div className="filters">
        {filters}
        <span className="count">
          {rows.length} lines · {inr(sum(rows, (r) => r.disputable))} disputable
        </span>
      </div>
      <div className="split">
        <DeductionTable rows={rows} columns={columns} selected={selected?.id ?? null} onSelect={select} label={label} />
        <DetailPanel row={selected} />
      </div>
    </>
  );
}

export function SearchBox({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder: string }) {
  return <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label="Search" />;
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="segmented" role="radiogroup" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} role="radio" aria-checked={v === value} className={v === value ? "on" : ""} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export const matches = (r: Deduction, q: string) =>
  !q || [r.id, r.retailer_name, r.ref, r.agreements.join(" "), r.reason, r.finding].join(" ").toLowerCase().includes(q.toLowerCase());
