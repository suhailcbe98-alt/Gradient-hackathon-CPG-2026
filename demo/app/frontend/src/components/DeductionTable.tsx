import { useEffect, useRef, type ReactNode } from "react";
import type { Deduction } from "../api/types";

export interface Column {
  key: string;
  header: string;
  numeric?: boolean;
  render: (row: Deduction) => ReactNode;
}

export function DeductionTable({
  rows,
  columns,
  selected,
  onSelect,
  label,
}: {
  rows: Deduction[];
  columns: Column[];
  selected: string | null;
  onSelect: (id: string) => void;
  label: string;
}) {
  const body = useRef<HTMLTableSectionElement>(null);
  useEffect(() => {
    body.current?.querySelector<HTMLElement>("tr[aria-selected='true']")?.scrollIntoView({ block: "nearest" });
  }, [selected]);
  return (
    <div className="tw table-scroll">
      <table aria-label={label}>
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={c.numeric ? "num" : undefined} scope="col">
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody ref={body}>
          {rows.length === 0 && (
            <tr>
              <td colSpan={columns.length} className="muted center">
                Nothing here.
              </td>
            </tr>
          )}
          {rows.map((r) => (
            <tr
              key={r.id}
              className="click"
              aria-selected={r.id === selected}
              tabIndex={r.id === selected ? 0 : -1}
              onClick={() => onSelect(r.id)}
              onKeyDown={(e) => e.key === "Enter" && onSelect(r.id)}
            >
              {columns.map((c) => (
                <td key={c.key} className={c.numeric ? "num" : undefined}>
                  {c.render(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
