import { useMemo, useState } from "react";
import { ListLayout, SearchBox, Segmented, matches } from "../components/ListLayout";
import { Kbd } from "../components/ui";
import type { Deduction } from "../api/types";
import { useAppData, useResults } from "../state/AppData";
import { columns } from "./columns";

type View = "open" | "held" | "done" | "all";

export function QueuePage() {
  const { rows } = useResults();
  const { status } = useAppData();
  const [view, setView] = useState<View>("open");
  const [q, setQ] = useState("");

  const queue = useMemo(() => rows.filter((r) => r.route === "analyst"), [rows]);
  const test: Record<View, (r: Deduction) => boolean> = {
    open: (r) => status(r) === "open",
    held: (r) => status(r) === "held",
    done: (r) => !["open", "held"].includes(status(r)),
    all: () => true,
  };
  const list = queue
    .filter(test[view])
    .filter((r) => matches(r, q))
    .sort(
      (a, b) =>
        Number(status(a) === "held") - Number(status(b) === "held") ||
        Number(b.priority === "high") - Number(a.priority === "high") ||
        (a.days_left ?? 1e9) - (b.days_left ?? 1e9) ||
        b.disputable - a.disputable,
    );
  const c = columns(status);
  const n = (v: View) => queue.filter(test[v]).length;

  return (
    <>
      <p className="lead">
        Lines the system will not decide alone: no agreement, too few store visits, above the auto-file limit, or doubtful. Ordered by value and deadline. Every decision is
        recorded with your name.
      </p>
      <ListLayout
        rows={list}
        label="Analyst queue"
        columns={[c.id, c.retailer, c.finding, c.disputable, c.status, c.deadline]}
        filters={
          <>
            <Segmented<View>
              label="Queue view"
              value={view}
              onChange={setView}
              options={[
                ["open", `Open · ${n("open")}`],
                ["held", `On hold · ${n("held")}`],
                ["done", `Decided · ${n("done")}`],
                ["all", `All · ${n("all")}`],
              ]}
            />
            <SearchBox value={q} onChange={setQ} placeholder="Search id, retailer, reference…" />
            <span className="muted small keys">
              <Kbd>J</Kbd>/<Kbd>K</Kbd> move · <Kbd>F</Kbd> file · <Kbd>A</Kbd> accept · <Kbd>H</Kbd> hold
            </span>
          </>
        }
      />
    </>
  );
}
