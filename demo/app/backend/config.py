"""Settings for the API, read once from the environment at start-up.

Every setting has a safe default, so `python -m demo.app.backend` works on a
fresh clone. The model is off unless SHELFGUARD_USE_MODEL is true: runs started
from the app never spend model credits by accident.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _flag(value: str | None, default: bool) -> bool:
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    root: Path
    data_root: Path
    state_dir: Path
    usecase: Path
    frontend_dist: Path
    company: str
    use_model: bool
    autorun: bool
    default_dataset: str
    cors_origins: tuple[str, ...]


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    e = os.environ if env is None else env
    root = Path(e.get("SHELFGUARD_ROOT") or ROOT).resolve()
    origins = e.get("SHELFGUARD_CORS_ORIGINS", "http://localhost:5173")
    return Settings(
        root=root,
        data_root=Path(e.get("SHELFGUARD_DATA_ROOT") or root / "data").resolve(),
        state_dir=Path(
            e.get("SHELFGUARD_STATE_DIR") or root / "runs" / "app"
        ).resolve(),
        usecase=root / "usecase" / "usecase.yaml",
        frontend_dist=Path(
            e.get("SHELFGUARD_FRONTEND_DIST")
            or root / "demo" / "app" / "frontend" / "dist"
        ).resolve(),
        company=e.get("SHELFGUARD_COMPANY", "Sunvale Consumer Products"),
        use_model=_flag(e.get("SHELFGUARD_USE_MODEL"), False),
        autorun=_flag(e.get("SHELFGUARD_AUTORUN"), True),
        default_dataset=e.get("SHELFGUARD_DATASET", "out"),
        cors_origins=tuple(o.strip() for o in origins.split(",") if o.strip()),
    )
