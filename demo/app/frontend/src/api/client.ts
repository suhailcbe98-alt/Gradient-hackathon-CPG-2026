import type {
  Action,
  AppConfig,
  Dataset,
  Decision,
  Decisions,
  DocumentText,
  Job,
  JobLog,
  Reports,
  Results,
  RunOptions,
} from "./types";

/** An error the API answered with (status and its `detail`), or a network failure (status 0). */
export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

const TIMEOUT_MS = 20_000;

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), TIMEOUT_MS);
  let res: Response;
  try {
    res = await fetch(path, {
      ...init,
      signal: ctrl.signal,
      headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}), ...init?.headers },
    });
  } catch (e) {
    throw new ApiError(0, e instanceof DOMException && e.name === "AbortError" ? "the server took too long to answer" : "cannot reach the ShelfGuard server");
  } finally {
    clearTimeout(timer);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body: unknown = await res.json();
      if (body && typeof body === "object" && "detail" in body) {
        const d = (body as { detail: unknown }).detail;
        detail = typeof d === "string" ? d : Array.isArray(d) ? d.map((x: { msg?: string }) => x.msg ?? "").join("; ") : detail;
      }
    } catch {
      /* not JSON: keep the status text */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

const post = <T>(path: string, body: unknown) => request<T>(path, { method: "POST", body: JSON.stringify(body) });

export const api = {
  config: () => request<AppConfig>("/api/config"),
  results: () => request<Results>("/api/results"),
  decisions: () => request<Decisions>("/api/decisions"),
  datasets: () => request<Dataset[]>("/api/datasets"),
  documents: () => request<string[]>("/api/documents"),
  document: (id: string) => request<DocumentText>(`/api/documents/${encodeURIComponent(id)}`),
  reports: () => request<Reports>("/api/reports"),
  job: () => request<Job>("/api/runs/current"),
  jobLog: (since: number) => request<JobLog>(`/api/runs/current/log?since=${since}`),
  startRun: (options: RunOptions) => post<Job>("/api/runs", options),
  decide: (id: string, action: Action, note: string, user: string) =>
    post<Decision>(`/api/deductions/${encodeURIComponent(id)}/decisions`, { action, note, user }),
  packUrl: (id: string) => `/api/deductions/${encodeURIComponent(id)}/pack`,
  exportUrl: "/api/exports/disputes.csv",
};
