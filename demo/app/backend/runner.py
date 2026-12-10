"""Background runs of the use case, one at a time, with a live log."""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
import threading
import traceback
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from usecase.run import run_usecase

from .config import Settings
from .payload import build_results
from .schemas import DATASET_PATTERN, Dataset, Job, JobLog, RunOptions, RunSettings
from .store import Store

log = logging.getLogger("shelfguard.runner")
_STEP = re.compile(r"\[(\d+)/(\d+)\]")
_SAFE = re.compile(DATASET_PATTERN)
MAX_LOG_LINES = 5000


class RunInProgress(RuntimeError):
    pass


def list_datasets(data_root: Path) -> list[Dataset]:
    out: list[Dataset] = []
    if not data_root.exists():
        return out
    for d in sorted(data_root.iterdir()):
        meta, deds = d / "meta.json", d / "deductions.csv"
        if not (d.is_dir() and meta.exists() and deds.exists() and _SAFE.match(d.name)):
            continue
        m = json.loads(meta.read_text(encoding="utf-8"))
        with deds.open(encoding="utf-8") as f:
            count = max(sum(1 for _ in f) - 1, 0)
        out.append(Dataset(name=d.name, seed=m.get("seed"), as_of=m.get("as_of_date"),
                           deductions=count))  # fmt: skip
    return out


class Runner:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        on_done: Callable[[str], None] | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.on_done = on_done
        self._lock = threading.Lock()
        self._job = Job(state="idle")
        self._log: list[str] = []
        self._thread: threading.Thread | None = None

    # state ------------------------------------------------------------
    def job(self) -> Job:
        with self._lock:
            return self._job.model_copy(update={"log_size": len(self._log)})

    def log_since(self, since: int) -> JobLog:
        with self._lock:
            since = max(0, min(since, len(self._log)))
            return JobLog(lines=self._log[since:], next=len(self._log))

    def wait(self, timeout: float | None = None) -> None:
        t = self._thread
        if t is not None:
            t.join(timeout)

    # control ----------------------------------------------------------
    def start(self, options: RunOptions) -> Job:
        with self._lock:
            if self._job.state == "running":
                raise RunInProgress("a run is already in progress")
            self._log = []
            self._job = Job(
                state="running",
                started_at=datetime.now().isoformat(timespec="seconds"),
                options=options,
            )
            self._thread = threading.Thread(
                target=self._run, args=(options,), name="shelfguard-run", daemon=True
            )
            self._thread.start()
        return self.job()

    def _write(self, text: str) -> None:
        for line in str(text).splitlines():
            if not line.strip():
                continue
            with self._lock:
                if len(self._log) < MAX_LOG_LINES:
                    self._log.append(line)
                m = _STEP.match(line.strip())
                if m:
                    self._job.steps_done, self._job.total = int(m[1]), int(m[2])

    def _finish(
        self, state: Literal["done", "error"], error: str | None = None
    ) -> None:
        with self._lock:
            self._job.state = state
            self._job.error = error
            self._job.finished_at = datetime.now().isoformat(timespec="seconds")

    def _run(self, opts: RunOptions) -> None:
        s = self.settings
        try:
            dataset = opts.dataset or self.store.current_dataset() or s.default_dataset
            if opts.seed is not None:
                dataset = f"seed_{opts.seed}"
                self._write(
                    f"Generating made-up data with seed {opts.seed} into data/{dataset}"
                )
                res = subprocess.run(
                    [sys.executable, str(s.root / "data" / "generate.py"),
                     "--seed", str(opts.seed), "--out", str(s.data_root / dataset)],
                    cwd=s.root, capture_output=True, text=True, check=False, timeout=600,
                )  # fmt: skip
                if res.returncode != 0:
                    raise RuntimeError(
                        (res.stderr or "data generation failed").strip()[-500:]
                    )
                self._write(f"Data ready: data/{dataset}")
            data_dir = s.data_root / dataset
            if not _SAFE.match(dataset) or not (data_dir / "deductions.csv").exists():
                raise RuntimeError(f"no data set named {dataset!r}: generate one first")

            overrides: dict[str, dict[str, Any]] = {
                "check": {},
                "file": {},
                "track": {},
            }
            if opts.method:
                overrides["check"]["method"] = opts.method
            if opts.auto_file_limit_inr is not None:
                overrides["file"]["auto_file_limit_inr"] = opts.auto_file_limit_inr
            if opts.permission_hook is not None:
                overrides["file"]["permission_hook"] = opts.permission_hook
            if opts.dispute_window_days is not None:
                overrides["track"]["dispute_window_days"] = opts.dispute_window_days
            if opts.injection_guard is not None:
                overrides["match"] = {"injection_guard": opts.injection_guard}
                overrides["check"]["injection_guard"] = opts.injection_guard
            overrides = {k: v for k, v in overrides.items() if v}

            if not s.use_model:
                self._write(
                    "Model: off for app runs (set SHELFGUARD_USE_MODEL=true to use one)"
                )
            run = run_usecase(
                s.usecase,
                data_dir=data_dir,
                unattended=True,
                model="from_env" if s.use_model else None,
                overrides=overrides,
                write_record=True,
                runs_dir=s.state_dir / "records",
                log=self._write,
            )
            if run.record.status != "ok":
                raise RuntimeError(f"run {run.record.status}: {run.record.error}")
            settings = RunSettings(
                method=opts.method or "agent",
                auto_file_limit_inr=0.0,
                permission_hook=opts.permission_hook is not False,
                dispute_window_days=opts.dispute_window_days or 90,
                injection_guard=opts.injection_guard is not False,
                model_enabled=s.use_model,
            )
            results = build_results(run, data_dir, s.company, settings)
            self.store.save_results(results)
            self._finish("done")
            log.info("run %s finished on %s", run.record.run_id, dataset)
            if self.on_done:
                self.on_done(dataset)
        except Exception as exc:  # reported to the user through the job
            self._write("ERROR: " + str(exc))
            log.error("run failed: %s\n%s", exc, traceback.format_exc())
            self._finish("error", str(exc)[:500])
