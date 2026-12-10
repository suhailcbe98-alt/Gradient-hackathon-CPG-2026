import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";
import { EmptyState, ErrorBoundary } from "./components/ui";
import { when } from "./lib/format";
import { AgreementsPage } from "./pages/Agreements";
import { DeductionsPage } from "./pages/Deductions";
import { DisputesPage } from "./pages/Disputes";
import { OverviewPage } from "./pages/Overview";
import { QueuePage } from "./pages/Queue";
import { ResearchPage } from "./pages/Research";
import { RunPage } from "./pages/Run";
import { useAppData } from "./state/AppData";

const NAV: { to: string; label: string; icon: string; title: string; badge?: "queue" | "disputes" }[] = [
  { to: "/", label: "Overview", icon: "◫", title: "Overview" },
  { to: "/queue", label: "Analyst queue", icon: "☰", title: "Analyst queue", badge: "queue" },
  { to: "/deductions", label: "All deductions", icon: "≡", title: "All deductions" },
  { to: "/disputes", label: "Disputes", icon: "➚", title: "Disputes", badge: "disputes" },
  { to: "/agreements", label: "Agreements", icon: "§", title: "Agreements" },
  { to: "/run", label: "Run pipeline", icon: "▶", title: "Run pipeline" },
  { to: "/research", label: "Research & proof", icon: "✦", title: "Research & proof" },
];

function useTheme(): [string, () => void] {
  const [theme, setTheme] = useState(() => localStorage.getItem("shelfguard.theme") ?? (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    localStorage.setItem("shelfguard.theme", theme);
  }, [theme]);
  return [theme, () => setTheme((t) => (t === "dark" ? "light" : "dark"))];
}

function Sidebar() {
  const { results, status, user, setUser } = useAppData();
  const [theme, toggle] = useTheme();
  const rows = results?.rows ?? [];
  const badge = {
    queue: rows.filter((r) => ["open", "held"].includes(status(r))).length,
    disputes: rows.filter((r) => status(r) === "filed").length,
  };
  return (
    <aside className="rail">
      <Link to="/" className="brand">
        <span className="logo" aria-hidden>
          ✓
        </span>
        <span>
          <b>ShelfGuard</b>
          <small>Deduction recovery</small>
        </span>
      </Link>
      <nav aria-label="Main">
        {NAV.map((n) => (
          <NavLink key={n.to} to={n.to} end={n.to === "/"}>
            <span className="nav-icon" aria-hidden>
              {n.icon}
            </span>
            {n.label}
            {n.badge && badge[n.badge] > 0 && <em className="badge">{badge[n.badge]}</em>}
          </NavLink>
        ))}
      </nav>
      <div className="rail-foot">
        <label>
          Signed in as
          <input value={user} onChange={(e) => setUser(e.target.value)} placeholder="your name" maxLength={60} />
        </label>
        <button className="btn ghost" onClick={toggle}>
          ◐ {theme === "dark" ? "Light" : "Dark"} theme
        </button>
        <a className="muted small" href="/api/docs" target="_blank" rel="noreferrer">
          API docs ↗
        </a>
      </div>
    </aside>
  );
}

function TopBar() {
  const { results, job, startRun } = useAppData();
  const loc = useLocation();
  const nav = useNavigate();
  const page = NAV.find((n) => (n.to === "/" ? loc.pathname === "/" : loc.pathname.startsWith(n.to)));
  const m = results?.meta;
  const running = job?.state === "running";
  return (
    <header className="top">
      <div>
        <h1>{page?.title ?? "ShelfGuard"}</h1>
        {m && (
          <div className="sub">
            {m.company} · data set “{m.dataset}” · {results.rows.length} deductions · {m.agreements} agreements · as of {m.as_of} ·{" "}
            {m.model === "offline" ? "offline (rules + fuzzy matching)" : m.model}
          </div>
        )}
      </div>
      <div className="top-r">
        {running ? (
          <span className="chip tone-info">
            <span className="spinner" aria-hidden /> Running step {job.steps_done}/{job.total}
          </span>
        ) : (
          m && <span className="muted small">Last run {when(m.run_at)}</span>
        )}
        <button
          className="btn primary"
          disabled={running}
          onClick={() => (loc.pathname === "/run" ? void startRun({ dataset: m?.dataset ?? null }) : nav("/run"))}
        >
          ▶ Run again
        </button>
      </div>
    </header>
  );
}

/** Pages that need results show a clear state until there are some. */
function NeedsResults({ children }: { children: ReactNode }) {
  const { results, loading, job } = useAppData();
  if (loading) return <p className="muted pad">Loading…</p>;
  if (!results)
    return (
      <EmptyState
        title="No results yet"
        action={
          <Link className="btn primary" to="/run">
            Go to Run pipeline
          </Link>
        }
      >
        {job?.state === "running" ? "The first run is in progress…" : "Run the pipeline to check the deductions."}
      </EmptyState>
    );
  return <>{children}</>;
}

export function App() {
  const { offline, refresh } = useAppData();
  const loc = useLocation();
  return (
    <div className="app">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <Sidebar />
      <div className="main">
        <TopBar />
        {offline && (
          <div className="banner" role="alert">
            {offline}. <button className="btn small" onClick={() => void refresh()}>Retry</button>
          </div>
        )}
        <main id="main">
          <ErrorBoundary key={loc.pathname}>
            <Routes>
              <Route path="/" element={<NeedsResults><OverviewPage /></NeedsResults>} />
              <Route path="/queue" element={<NeedsResults><QueuePage /></NeedsResults>} />
              <Route path="/deductions" element={<NeedsResults><DeductionsPage /></NeedsResults>} />
              <Route path="/disputes" element={<NeedsResults><DisputesPage /></NeedsResults>} />
              <Route path="/agreements/:docId?" element={<NeedsResults><AgreementsPage /></NeedsResults>} />
              <Route path="/run" element={<RunPage />} />
              <Route path="/research" element={<ResearchPage />} />
              <Route
                path="*"
                element={
                  <EmptyState title="Page not found" action={<Link className="btn primary" to="/">Back to the overview</Link>}>
                    There is no page at {loc.pathname}.
                  </EmptyState>
                }
              />
            </Routes>
          </ErrorBoundary>
        </main>
      </div>
    </div>
  );
}
