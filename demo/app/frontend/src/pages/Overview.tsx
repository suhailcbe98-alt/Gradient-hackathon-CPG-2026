import { Link } from "react-router";
import { BarList, Pipeline, StatusBar, Tiles } from "../components/ui";
import type { Status } from "../api/types";
import { REASON } from "../lib/domain";
import { big, inr, plural, sum } from "../lib/format";
import { useAppData, useResults } from "../state/AppData";

const CMP: [string, string, string][] = [
  ["Matching claims to promotions", "Exact id or code; free-text references, typos and missing references land in a manual queue.", "Ids in any spelling, promo codes with typos, and lines with no reference matched by stores and dates. Doubtful lines are flagged, never guessed."],
  ["Contract terms", "Keyed in by hand at set-up; amendments are often missed.", "Read from the agreement and every amendment, in order. Each term keeps the file and sentence that set it."],
  ["Proof of execution", "Field photos or audit files attached by hand, if at all.", "Every store visit and rep note is checked per store and month. A note that contradicts a ticked box overrides it."],
  ["Deciding valid or not", "A deductions analyst researches each claim.", "Seven binding rules decide every line with evidence. An agent reviews only doubtful lines, and its answer stands only if the rules reproduce it."],
  ["Acting on it", "Dispute letters written by hand, often after the dispute window.", "Disputes within the limit are filed with an evidence pack automatically; the rest are queued by deadline and value."],
  ["Control and safety", "Permissions per user.", "A permission hook re-checks every filing. Instructions hidden in retailer text never reach a model. Every run and every decision is recorded."],
];

export function OverviewPage() {
  const { meta, totals: t, rows, by_reason, by_retailer, steps } = useResults();
  const { status } = useAppData();
  const amount = (s: Status) => sum(rows.filter((r) => status(r) === s), (r) => r.disputable);
  const count = (s: Status) => rows.filter((r) => status(r) === s).length;
  const parts = (["credited", "filed", "open", "held", "declined", "accepted"] as Status[])
    .map((s) => [s, amount(s)] as [Status, number])
    .filter(([, v]) => v > 0);

  return (
    <>
      <section>
        <p className="lead strong">
          {meta.company} lost <b>{big(t.deducted)}</b> to retailer deductions. <b>{big(t.disputable)}</b> of it was not earned. {t.auto_filed} disputes worth{" "}
          {big(t.auto_filed_inr)} were filed with an evidence pack and no one watching (limit {inr(meta.settings.auto_file_limit_inr)} each); {t.analyst} lines went to the
          analyst.
        </p>
        <Tiles
          items={[
            { label: "Deducted by retailers", value: big(t.deducted), sub: `${rows.length} invoice lines` },
            { label: "Not earned (disputable)", value: big(t.disputable), sub: `${((100 * t.disputable) / (t.deducted || 1)).toFixed(1)}% of what was deducted` },
            { label: "Filed automatically", value: big(t.auto_filed_inr), sub: `${plural(t.auto_filed, "dispute")}, evidence attached` },
            { label: "With the analyst", value: big(amount("open") + amount("held")), sub: `${plural(count("open") + count("held"), "open line")} · ${t.overdue} past the window` },
            { label: "Recovered so far", value: big(amount("credited")), sub: `${plural(count("credited"), "dispute")} credited` },
          ]}
        />
      </section>

      <section className="card">
        <h3>Where the disputable money is now</h3>
        <StatusBar parts={parts} />
        <div className="actions mt">
          <Link className="btn primary" to="/queue">
            Work the analyst queue →
          </Link>
          <Link className="btn" to="/disputes">
            Record retailer responses
          </Link>
        </div>
      </section>

      <section className="grid2">
        <div className="card">
          <h3>Disputable amount by reason</h3>
          <BarList
            entries={Object.entries(by_reason)
              .sort((a, b) => b[1] - a[1])
              .map(([k, v]) => [REASON[k] ?? k, v])}
          />
        </div>
        <div className="card">
          <h3>Disputable amount by retailer</h3>
          <BarList
            entries={Object.entries(by_retailer).sort((a, b) => b[1] - a[1])}
            detail={(k) => plural(rows.filter((r) => r.retailer_name === k && r.disputable > 0).length, "line")}
          />
        </div>
      </section>

      <section>
        <h2>The pipeline behind these numbers</h2>
        <p className="lead">
          Nine reusable blocks run as one use case. Rules decide every finding; the agent looks only at doubtful lines; a permission hook re-checks every filing before it
          leaves. Last run {meta.seconds}s, {meta.model === "offline" ? "offline (no model calls)" : `${meta.model}, ${meta.model_calls} model calls`}.
        </p>
        <Pipeline steps={steps} />
      </section>

      <section>
        <h2>Why this beats a deduction module bolted onto a TPM suite</h2>
        <div className="tw">
          <table className="wrap">
            <thead>
              <tr>
                <th style={{ width: "18%" }} />
                <th>Typical TPM / deduction tooling</th>
                <th>ShelfGuard</th>
              </tr>
            </thead>
            <tbody>
              {CMP.map(([a, b, c]) => (
                <tr key={a}>
                  <td>
                    <b>{a}</b>
                  </td>
                  <td className="muted">{b}</td>
                  <td>{c}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}
