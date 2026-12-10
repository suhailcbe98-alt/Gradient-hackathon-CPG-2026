import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { Dataset } from "../api/types";
import { Pipeline } from "../components/ui";
import { useAppData } from "../state/AppData";

export function RunPage() {
  const { results, job, log, startRun, config } = useAppData();
  const meta = results?.meta;
  const [datasets, setDatasets] = useState<Dataset[]>([]);
  const [dataset, setDataset] = useState(meta?.dataset ?? "out");
  const [seed, setSeed] = useState("");
  const [method, setMethod] = useState<"agent" | "rules">(meta?.settings.method === "rules" ? "rules" : "agent");
  const [limit, setLimit] = useState(String(meta?.settings.auto_file_limit_inr || 200000));
  const [windowDays, setWindowDays] = useState(String(meta?.settings.dispute_window_days ?? 90));
  const [hook, setHook] = useState(meta?.settings.permission_hook ?? true);
  const [guard, setGuard] = useState(meta?.settings.injection_guard ?? true);
  const logRef = useRef<HTMLPreElement>(null);
  const running = job?.state === "running";

  useEffect(() => {
    api.datasets().then(setDatasets, () => setDatasets([]));
  }, [job?.state]);
  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [log]);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const n = Number(seed);
    void startRun({
      ...(seed.trim() ? { seed: n } : { dataset }),
      method,
      auto_file_limit_inr: Number(limit),
      dispute_window_days: Number(windowDays),
      permission_hook: hook,
      injection_guard: guard,
    });
  };
  const seedBad = seed.trim() !== "" && !(Number.isInteger(Number(seed)) && Number(seed) >= 0);
  const pct = running ? (100 * (job?.steps_done ?? 0)) / (job?.total || 9) : results ? 100 : 0;

  return (
    <div className="grid2 start">
      <form className="card" onSubmit={submit}>
        <h3>Settings for this run</h3>
        <div className="form">
          <label htmlFor="ds">Data set</label>
          <select id="ds" value={dataset} onChange={(e) => setDataset(e.target.value)} disabled={!!seed.trim()}>
            {datasets.map((d) => (
              <option key={d.name} value={d.name}>
                {d.name} (seed {d.seed ?? "?"}, {d.deductions} deductions, as of {d.as_of})
              </option>
            ))}
          </select>
          <label htmlFor="seed">…or generate new data</label>
          <input id="seed" inputMode="numeric" value={seed} onChange={(e) => setSeed(e.target.value)} placeholder="seed, e.g. 7" aria-invalid={seedBad} />
          <p className="hint">Made-up data with the same shape and a fresh answer key, written to data/seed_N.</p>
          <label htmlFor="method">Checking method</label>
          <select id="method" value={method} onChange={(e) => setMethod(e.target.value as "agent" | "rules")}>
            <option value="agent">Rules + agent on doubtful lines</option>
            <option value="rules">Rules only</option>
          </select>
          <label htmlFor="limit">Auto-file limit (₹)</label>
          <input id="limit" type="number" min={0} step={10000} value={limit} onChange={(e) => setLimit(e.target.value)} />
          <p className="hint">Disputes above this always go to the analyst.</p>
          <label htmlFor="win">Dispute window (days)</label>
          <input id="win" type="number" min={1} max={3650} value={windowDays} onChange={(e) => setWindowDays(e.target.value)} />
          <label htmlFor="hook">Permission hook</label>
          <select id="hook" value={hook ? "1" : "0"} onChange={(e) => setHook(e.target.value === "1")}>
            <option value="1">On: re-check every filing</option>
            <option value="0">Off (for comparison only)</option>
          </select>
          <label htmlFor="guard">Injection guard</label>
          <select id="guard" value={guard ? "1" : "0"} onChange={(e) => setGuard(e.target.value === "1")}>
            <option value="1">On: retailer text never instructs the model</option>
            <option value="0">Off (for comparison only)</option>
          </select>
        </div>
        <div className="actions mt">
          <button className="btn primary" type="submit" disabled={running || seedBad}>
            ▶ Run the nine blocks
          </button>
          <span className="muted small">
            A dry run: nothing is sent to a retailer. Model: {config?.model_enabled ? "on (uses credits)" : "off"}.
          </span>
        </div>
      </form>
      <section className="card">
        <h3>Progress</h3>
        <div className="progress" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
          <span style={{ width: `${pct}%` }} />
        </div>
        <Pipeline steps={running ? undefined : results?.steps} live={running ? { done: job?.steps_done ?? 0 } : undefined} />
        {job?.state === "error" && <p className="error">The run failed: {job.error}</p>}
        <h3 className="mt">Log</h3>
        <pre className="log" ref={logRef}>
          {log.length ? log.join("\n") : "No run in this session yet."}
        </pre>
      </section>
    </div>
  );
}
