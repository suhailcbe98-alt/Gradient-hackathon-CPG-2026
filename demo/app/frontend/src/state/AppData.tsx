import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "../api/client";
import type { Action, AppConfig, Decision, Decisions, Deduction, Job, Results, RunOptions, Status } from "../api/types";
import { statusOf } from "../lib/domain";
import { useToast } from "./Toast";

interface AppData {
  config: AppConfig | null;
  results: Results | null;
  decisions: Decisions;
  job: Job | null;
  log: string[];
  loading: boolean;
  /** Set when the server cannot be reached at all. */
  offline: string | null;
  user: string;
  setUser: (name: string) => void;
  status: (row: Deduction) => Status;
  history: (id: string) => Decision[];
  decide: (id: string, action: Action, note: string) => Promise<boolean>;
  startRun: (options: RunOptions) => Promise<boolean>;
  refresh: () => Promise<void>;
}

const Ctx = createContext<AppData | null>(null);
const USER_KEY = "shelfguard.user";
const POLL_MS = 700;

export function AppDataProvider({ children }: { children: ReactNode }) {
  const toast = useToast();
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [results, setResults] = useState<Results | null>(null);
  const [decisions, setDecisions] = useState<Decisions>({});
  const [job, setJob] = useState<Job | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [offline, setOffline] = useState<string | null>(null);
  const [user, setUserState] = useState(() => localStorage.getItem(USER_KEY) ?? "");
  const logNext = useRef(0);

  const setUser = useCallback((name: string) => {
    setUserState(name);
    localStorage.setItem(USER_KEY, name);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [cfg, j] = await Promise.all([api.config(), api.job()]);
      setConfig(cfg);
      setJob(j);
      try {
        const [r, d] = await Promise.all([api.results(), api.decisions()]);
        setResults(r);
        setDecisions(d);
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 404)) throw e;
        setResults(null);
      }
      setOffline(null);
    } catch (e) {
      setOffline(e instanceof Error ? e.message : "cannot reach the server");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // While a run is going: poll its state and log; when it ends, reload everything.
  const running = job?.state === "running";
  useEffect(() => {
    if (!running) return;
    let alive = true;
    const tick = async () => {
      try {
        const [j, l] = await Promise.all([api.job(), api.jobLog(logNext.current)]);
        if (!alive) return;
        logNext.current = l.next;
        if (l.lines.length) setLog((prev) => prev.concat(l.lines));
        setJob(j);
        if (j.state === "done") {
          await refresh();
          toast.push("Run finished: the numbers are up to date", "good");
        } else if (j.state === "error") {
          toast.push(`The run failed: ${j.error ?? "see the log"}`, "critical");
        }
      } catch {
        /* a missed poll is retried on the next tick */
      }
    };
    const id = setInterval(() => void tick(), POLL_MS);
    void tick();
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [running, refresh, toast]);

  const decide = useCallback(
    async (id: string, action: Action, note: string) => {
      try {
        const entry = await api.decide(id, action, note, user);
        setDecisions((prev) => ({ ...prev, [id]: [...(prev[id] ?? []), entry] }));
        toast.push(`${id}: ${entry.label}`, "good");
        return true;
      } catch (e) {
        toast.push(`Not saved: ${e instanceof Error ? e.message : String(e)}`, "critical");
        if (e instanceof ApiError && e.status === 409) void refresh(); // someone else decided first
        return false;
      }
    },
    [user, toast, refresh],
  );

  const startRun = useCallback(
    async (options: RunOptions) => {
      try {
        const j = await api.startRun(options);
        logNext.current = 0;
        setLog([]);
        setJob(j);
        toast.push("Run started", "info");
        return true;
      } catch (e) {
        toast.push(e instanceof Error ? e.message : String(e), "critical");
        return false;
      }
    },
    [toast],
  );

  const value = useMemo<AppData>(
    () => ({
      config,
      results,
      decisions,
      job,
      log,
      loading,
      offline,
      user,
      setUser,
      status: (row) => statusOf(row, decisions[row.id]),
      history: (id) => decisions[id] ?? [],
      decide,
      startRun,
      refresh,
    }),
    [config, results, decisions, job, log, loading, offline, user, setUser, decide, startRun, refresh],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAppData(): AppData {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAppData outside AppDataProvider");
  return v;
}

/** The loaded results; only for pages rendered after the results exist. */
export function useResults(): Results {
  const { results } = useAppData();
  if (!results) throw new Error("useResults before results are loaded");
  return results;
}
