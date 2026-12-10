"""Durable state: the analyst's decisions (SQLite, append-only) and the latest
results per data set (JSON files). Nothing here is ever updated in place:
a decision is a new row, so the table is the audit trail."""

from __future__ import annotations

import sqlite3
import threading
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .schemas import Action, Decision, Results
from .workflow import LABELS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    seq          INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset      TEXT NOT NULL,
    deduction_id TEXT NOT NULL,
    action       TEXT NOT NULL,
    note         TEXT NOT NULL DEFAULT '',
    user         TEXT NOT NULL DEFAULT '',
    at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS decisions_by_line ON decisions (dataset, deduction_id, seq);
CREATE TABLE IF NOT EXISTS app_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class Store:
    def __init__(self, state_dir: Path) -> None:
        self.dir = state_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.dir / "shelfguard.db", check_same_thread=False)
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # decisions ----------------------------------------------------------
    def add_decision(
        self, dataset: str, deduction_id: str, action: Action, note: str, user: str
    ) -> Decision:
        at = datetime.now().isoformat(timespec="seconds")
        user = user.strip() or "analyst"
        with self._lock:
            self._db.execute(
                "INSERT INTO decisions (dataset, deduction_id, action, note, user, at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (dataset, deduction_id, action, note.strip(), user, at),
            )
            self._db.commit()
        return Decision(
            action=action, label=LABELS[action], note=note.strip(), user=user, at=at
        )

    def decisions(self, dataset: str) -> dict[str, list[Decision]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT deduction_id, action, note, user, at FROM decisions "
                "WHERE dataset = ? ORDER BY seq",
                (dataset,),
            ).fetchall()
        out: dict[str, list[Decision]] = defaultdict(list)
        for did, action, note, user, at in rows:
            out[did].append(
                Decision(
                    action=action, label=LABELS[action], note=note, user=user, at=at
                )
            )
        return dict(out)

    # results ------------------------------------------------------------
    def save_results(self, results: Results) -> None:
        path = self.dir / f"results_{results.meta.dataset}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(results.model_dump_json(), encoding="utf-8")
        tmp.replace(path)  # atomic: a reader never sees half a file
        self.set_state("current_dataset", results.meta.dataset)

    def load_results(self, dataset: str) -> Results | None:
        path = self.dir / f"results_{dataset}.json"
        if not path.exists():
            return None
        try:
            return Results.model_validate_json(path.read_text(encoding="utf-8"))
        except ValueError:
            return None  # written by an older version: the next run replaces it

    def current_dataset(self) -> str | None:
        return self.get_state("current_dataset")

    # small key-value state ----------------------------------------------
    def set_state(self, key: str, value: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO app_state (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
            self._db.commit()

    def get_state(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute(
                "SELECT value FROM app_state WHERE key = ?", (key,)
            ).fetchone()
        return str(row[0]) if row else None
