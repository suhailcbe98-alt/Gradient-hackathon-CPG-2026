import { useState } from "react";
import { api } from "../api/client";
import { ListLayout, SearchBox, Segmented, matches } from "../components/ListLayout";
import { Tiles } from "../components/ui";
import type { Status } from "../api/types";
import { STATUS } from "../lib/domain";
import { big, plural, sum } from "../lib/format";
import { useAppData, useResults } from "../state/AppData";
import { columns } from "./columns";

type View = "all" | "filed" | "credited" | "declined";
const SENT: Status[] = ["filed", "credited", "declined"];

export function DisputesPage() {
  const { rows } = useResults();
  const { status, history } = useAppData();
  const [view, setView] = useState<View>("all");
  const [q, setQ] = useState("");

  const all = rows.filter((r) => SENT.includes(status(r)));
  const of = (s: Status) => all.filter((r) => status(r) === s);
  const list = all
    .filter((r) => view === "all" || status(r) === view)
    .filter((r) => matches(r, q))
    .sort((a, b) => (a.days_left ?? 1e9) - (b.days_left ?? 1e9));
  const c = columns(status);

  return (
    <>
      <Tiles
        items={[
          { label: "Filed in total", value: big(sum(all, (r) => r.disputable)), sub: `${plural(all.length, "dispute")} · ${all.filter((r) => r.route === "auto_filed").length} filed automatically` },
          { label: "Awaiting the retailer", value: big(sum(of("filed"), (r) => r.disputable)), sub: plural(of("filed").length, "dispute") },
          { label: "Recovered", value: big(sum(of("credited"), (r) => r.disputable)), sub: `${of("credited").length} credited` },
          { label: "Declined", value: big(sum(of("declined"), (r) => r.disputable)), sub: `${of("declined").length} to review again` },
        ]}
      />
      <div className="spacer" />
      <ListLayout
        rows={list}
        label="Disputes"
        columns={[
          c.id,
          c.retailer,
          c.finding,
          c.disputable,
          c.status,
          {
            key: "by",
            header: "Filed by",
            render: (r) => (r.route === "auto_filed" ? "ShelfGuard" : (history(r.id).findLast((h) => h.action === "file")?.user ?? "analyst")),
          },
          c.deadline,
        ]}
        filters={
          <>
            <Segmented<View>
              label="Dispute status"
              value={view}
              onChange={setView}
              options={[
                ["all", "All"],
                ["filed", STATUS.filed.label],
                ["credited", STATUS.credited.label],
                ["declined", STATUS.declined.label],
              ]}
            />
            <SearchBox value={q} onChange={setQ} placeholder="Search…" />
            <a className="btn" href={api.exportUrl} download>
              ⤓ Export CSV
            </a>
          </>
        }
      />
    </>
  );
}
