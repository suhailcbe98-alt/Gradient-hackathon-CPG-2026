import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NavLink, useParams, useSearchParams } from "react-router";
import { api } from "../api/client";
import type { DocumentText } from "../api/types";
import { inr, sum } from "../lib/format";
import { useResults } from "../state/AppData";

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** The document text with the cited sentence marked (whitespace and case may differ). */
function highlight(text: string, quote: string): ReactNode {
  if (!quote.trim()) return text;
  const re = new RegExp(quote.trim().split(/\s+/).map(escapeRe).join("\\s+"), "i");
  const m = re.exec(text);
  if (!m) return text;
  return (
    <>
      {text.slice(0, m.index)}
      <mark id="hit">{m[0]}</mark>
      {text.slice(m.index + m[0].length)}
    </>
  );
}

export function AgreementsPage() {
  const { docId } = useParams();
  const [params] = useSearchParams();
  const quote = params.get("q") ?? "";
  const { rows } = useResults();
  const [docs, setDocs] = useState<string[] | null>(null);
  const [doc, setDoc] = useState<DocumentText | null>(null);
  const [error, setError] = useState<string | null>(null);
  const textRef = useRef<HTMLPreElement>(null);
  const current = docId ?? docs?.[0];

  useEffect(() => {
    api.documents().then(setDocs, (e: Error) => setError(e.message));
  }, []);
  useEffect(() => {
    if (!current) return;
    setDoc(null);
    api.document(current).then(setDoc, (e: Error) => setError(e.message));
  }, [current]);
  useEffect(() => {
    textRef.current?.querySelector("#hit")?.scrollIntoView({ block: "center" });
  }, [doc, quote]);

  const base = current?.split("_amend_")[0] ?? "";
  const citing = useMemo(() => rows.filter((r) => r.agreements.includes(base)), [rows, base]);

  return (
    <>
      <p className="lead">The signed promotion agreements and their amendments, as the retailer sent them. Open one from a finding's evidence to see the cited sentence highlighted.</p>
      {error && <p className="error">Could not load: {error}</p>}
      <div className="docs">
        <nav className="card doclist" aria-label="Agreements">
          {docs === null && <span className="muted">Loading…</span>}
          {docs?.map((d) => (
            <NavLink key={d} to={`/agreements/${d}`} className={({ isActive }) => `${d.includes("_amend_") ? "amend" : ""} ${isActive || d === current ? "on" : ""}`}>
              {d.includes("_amend_") ? `↳ amendment ${d.split("_amend_")[1]}` : d}
            </NavLink>
          ))}
        </nav>
        <article className="card">
          {!doc ? (
            <span className="muted">{current ? "Loading…" : "Select a document."}</span>
          ) : (
            <>
              <h2>{doc.id}</h2>
              <p className="muted">
                {citing.length} deductions cite this agreement · {inr(sum(citing, (r) => r.disputable))} disputable
              </p>
              <pre className="doctext" ref={textRef}>
                {highlight(doc.text, quote)}
              </pre>
            </>
          )}
        </article>
      </div>
    </>
  );
}
