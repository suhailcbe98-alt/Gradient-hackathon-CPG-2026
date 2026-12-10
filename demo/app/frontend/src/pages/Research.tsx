import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Reports } from "../api/types";
import { Markdown } from "../components/Markdown";

export function ResearchPage() {
  const [r, setR] = useState<Reports | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.reports().then(setR, (e: Error) => setError(e.message));
  }, []);
  if (error) return <p className="error">Could not load the reports: {error}</p>;
  if (!r) return <p className="muted">Loading…</p>;
  const block = (title: string, text: string, how: string) => (
    <section className="card reports">
      <h2>{title}</h2>
      {text ? <Markdown text={text} skipTitle /> : <p className="muted">Not produced yet: run {how}.</p>}
    </section>
  );
  return (
    <>
      <p className="lead">
        Measured on made-up data with a planted answer key: the scorecard from <code>research/eval.py</code>, the experiments from <code>research/compare.py</code> and the
        decision note.
      </p>
      {block("Scorecard", r.scorecard, "make eval")}
      {block("Comparisons", r.comparison, "python -m research.compare")}
      {block("Decision note", r.decision_note, "—")}
    </>
  );
}
