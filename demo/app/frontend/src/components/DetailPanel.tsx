import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { Action, Deduction } from "../api/types";
import { ACTION_LABEL, SOURCE, allowedActions } from "../lib/domain";
import { daysLeft, inr, when } from "../lib/format";
import { useAppData } from "../state/AppData";
import { Markdown } from "./Markdown";
import { Chip, FindingChip, Kbd, StatusChip } from "./ui";

const KEY: Partial<Record<Action, string>> = { file: "F", accept: "A", hold: "H" };
const STYLE: Partial<Record<Action, string>> = { file: "primary", credited: "good", declined: "bad", reopen: "ghost" };

export function DetailPanel({ row }: { row: Deduction | undefined }) {
  const { status, history, decide } = useAppData();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => setNote(""), [row?.id]);

  if (!row) return <aside className="card detail muted">Select a line to see the finding, its evidence and what to do next.</aside>;

  const st = status(row);
  const hist = history(row.id);
  const actions = allowedActions(row, hist);
  const sent = st === "filed" || st === "credited" || st === "declined";

  const act = async (a: Action) => {
    setBusy(true);
    if (await decide(row.id, a, note)) setNote("");
    setBusy(false);
  };

  return (
    <aside className="card detail" aria-label={`Deduction ${row.id}`} data-actions={actions.join(" ")}>
      <h3>
        {row.id} · {row.retailer_name}
      </h3>
      <p className="muted ref">Reference on the invoice: “{row.ref || "none"}”</p>
      <div className="chips">
        <FindingChip row={row} full />
        <StatusChip status={st} />
        {row.method === "agent" && <Chip tone="info">reviewed by the agent</Chip>}
        {row.tags.map((t) => (
          <Chip key={t}>{t.replace(/_/g, " ")}</Chip>
        ))}
      </div>

      {actions.length > 0 && (
        <div className="decide">
          <label htmlFor="note" className="decide-title">
            Decision
          </label>
          <textarea id="note" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} placeholder="Note for the record (optional)" />
          <div className="actions">
            {actions.map((a) => (
              <button key={a} className={`btn ${STYLE[a] ?? ""}`} disabled={busy} data-action={a} onClick={() => void act(a)}>
                {ACTION_LABEL[a]} {KEY[a] && <Kbd>{KEY[a]}</Kbd>}
              </button>
            ))}
          </div>
        </div>
      )}

      <h4>Why</h4>
      <p>{row.why}</p>
      {row.checks.length > 0 && (
        <ul className="checks">
          {row.checks.map((c) => (
            <li key={c} className="ok">
              ✓ {c}
            </li>
          ))}
        </ul>
      )}
      {row.review.length > 0 && (
        <>
          <h4>Why a person should look</h4>
          <ul>
            {row.review.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </>
      )}

      <h4>Amounts and deadline</h4>
      <dl className="facts">
        <dt>Deducted</dt>
        <dd>{inr(row.amount)}</dd>
        <dt>Disputable</dt>
        <dd>
          <b>{inr(row.disputable)}</b>
        </dd>
        <dt>Deducted on</dt>
        <dd>{row.deducted_on}</dd>
        <dt>Dispute deadline</dt>
        <dd>
          {row.deadline}
          {row.route !== "none" && row.days_left != null ? ` (${daysLeft(row.days_left)})` : ""}
        </dd>
        <dt>Routing</dt>
        <dd>{row.route_reason}</dd>
      </dl>

      <h4>Evidence</h4>
      {row.evidence.length === 0 && <p className="muted">No agreement to cite.</p>}
      {row.evidence.map((e) => (
        <blockquote className="evidence" key={`${e.source}:${e.id}`}>
          <b>{SOURCE[e.source] ?? e.source}</b>{" "}
          {e.source === "agreements" ? (
            <Link to={`/agreements/${encodeURIComponent(e.id)}${e.quote ? `?q=${encodeURIComponent(e.quote)}` : ""}`}>{e.id} ↗</Link>
          ) : (
            e.id
          )}
          {e.quote && <q>{e.quote}</q>}
        </blockquote>
      ))}

      {hist.length > 0 && (
        <>
          <h4>History</h4>
          <ol className="history">
            {hist.map((h, i) => (
              <li key={i}>
                <b>{h.label}</b> · {h.user} · {when(h.at)}
                {h.note && <div>“{h.note}”</div>}
              </li>
            ))}
          </ol>
        </>
      )}

      {row.pack && (
        <>
          <div className="pack-head">
            <h4>{sent ? "Evidence pack sent to the retailer" : "Draft evidence pack"}</h4>
            <a className="btn small" href={api.packUrl(row.id)} download>
              ⤓ Download
            </a>
          </div>
          <div className="pack">
            <Markdown text={row.pack} />
          </div>
        </>
      )}
    </aside>
  );
}
