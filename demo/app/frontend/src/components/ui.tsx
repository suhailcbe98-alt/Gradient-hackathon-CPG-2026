import { Component, useState, type ErrorInfo, type ReactNode } from "react";
import type { Deduction, Step } from "../api/types";
import { FINDING, STAGE, STATUS, reasonLabel, type Tone } from "../lib/domain";
import type { Status } from "../api/types";
import { big, inr } from "../lib/format";

export function Chip({ tone = "neutral", icon, children, title }: { tone?: Tone; icon?: string; children: ReactNode; title?: string }) {
  return (
    <span className={`chip tone-${tone}`} title={title}>
      <span className="dot" aria-hidden />
      {icon && <span aria-hidden>{icon}</span>}
      {children}
    </span>
  );
}

export function FindingChip({ row, full = false }: { row: Deduction; full?: boolean }) {
  const f = FINDING[row.finding];
  const text = full && row.reason ? `${f.label}: ${reasonLabel(row).toLowerCase()}` : reasonLabel(row);
  return (
    <Chip tone={f.tone} icon={f.icon}>
      {text}
    </Chip>
  );
}

export function StatusChip({ status }: { status: Status }) {
  const s = STATUS[status];
  return <Chip tone={s.tone}>{s.label}</Chip>;
}

export interface TileProps {
  label: string;
  value: string;
  sub?: string;
}
export function Tiles({ items }: { items: TileProps[] }) {
  return (
    <div className="tiles">
      {items.map((t) => (
        <div className="tile" key={t.label}>
          <div className="tile-k">{t.label}</div>
          <div className="tile-v">{t.value}</div>
          {t.sub && <div className="tile-s">{t.sub}</div>}
        </div>
      ))}
    </div>
  );
}

/** Horizontal bars, one hue, value labels at the end, a tooltip per bar. */
export function BarList({ entries, detail }: { entries: [string, number][]; detail?: (key: string) => string }) {
  const [tip, setTip] = useState<{ x: number; y: number; text: ReactNode } | null>(null);
  const max = Math.max(1, ...entries.map(([, v]) => v));
  return (
    <div className="bars" onMouseLeave={() => setTip(null)}>
      {entries.map(([k, v]) => (
        <div
          className="bar-row"
          key={k}
          onMouseMove={(e) =>
            setTip({ x: e.clientX, y: e.clientY, text: <><b>{k}</b><br />{inr(v)}{detail ? <><br />{detail(k)}</> : null}</> })
          }
        >
          <span className="bar-lab">{k}</span>
          <span className="bar-track">
            <span className="bar-fill" style={{ width: `${(100 * v) / max}%` }} />
          </span>
          <span className="bar-val">{big(v)}</span>
        </div>
      ))}
      {tip && (
        <div className="tooltip" style={{ left: Math.min(tip.x + 14, innerWidth - 240), top: tip.y + 14 }}>
          {tip.text}
        </div>
      )}
    </div>
  );
}

/** A stacked bar of where the money is, by status (status colours, labelled legend). */
export function StatusBar({ parts }: { parts: [Status, number][] }) {
  const total = parts.reduce((s, [, v]) => s + v, 0) || 1;
  return (
    <>
      <div className="stack" role="img" aria-label={parts.map(([s, v]) => `${STATUS[s].label} ${big(v)}`).join(", ")}>
        {parts.map(([s, v]) => (
          <span key={s} className={`stack-seg tone-${STATUS[s].tone}`} style={{ width: `${(100 * v) / total}%` }} title={`${STATUS[s].label}: ${inr(v)}`} />
        ))}
      </div>
      <div className="legend">
        {parts.map(([s, v]) => (
          <span key={s} className={`tone-${STATUS[s].tone}`}>
            <span className="dot" aria-hidden /> {STATUS[s].label} <b>{big(v)}</b>
          </span>
        ))}
      </div>
    </>
  );
}

const STEP_IDS = ["clean", "agreements", "notes", "kpis", "graph", "match", "check", "file", "track"];

export function Pipeline({ steps, live }: { steps?: Step[]; live?: { done: number } }) {
  const list: Step[] = steps?.length
    ? steps
    : STEP_IDS.map((id) => ({ id, block: "", status: "", seconds: 0, calls: 0, cost: 0, note: "" }));
  return (
    <ol className="pipeline">
      {list.map((s, i) => {
        const state = live ? (i < live.done ? "done" : i === live.done ? "run" : "wait") : "done";
        return (
          <li key={s.id} className={`step step-${state}`} title={s.note}>
            <div className="step-stage">{STAGE[s.id] ?? ""}</div>
            <div className="step-n">
              {i + 1}. {s.id}
            </div>
            <div className="step-b">{s.block ? s.block.replace(/_/g, "_\u200b") : "\u00a0"}</div>
            <div className="step-m">
              {state === "run" ? (
                <><span className="spinner" aria-hidden /> running</>
              ) : state === "wait" ? (
                "waiting"
              ) : s.status === "ok" ? (
                <><span className="ok">✓ ok</span> · {s.seconds}s{s.calls ? ` · ${s.calls} calls` : ""}</>
              ) : live ? (
                <span className="ok">✓ done</span>
              ) : (
                s.status
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty-state">
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd>{children}</kbd>;
}

interface EBState {
  error: Error | null;
}
export class ErrorBoundary extends Component<{ children: ReactNode }, EBState> {
  state: EBState = { error: null };
  static getDerivedStateFromError(error: Error): EBState {
    return { error };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("ShelfGuard view crashed", error, info.componentStack);
  }
  render() {
    if (this.state.error)
      return (
        <EmptyState
          title="Something went wrong on this page"
          action={
            <button className="btn primary" onClick={() => this.setState({ error: null })}>
              Try again
            </button>
          }
        >
          {this.state.error.message}
        </EmptyState>
      );
    return this.props.children;
  }
}
