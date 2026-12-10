"""python -m demo.app.backend [--host H] [--port P] [--reload]: run the API (and the
built UI) with logging configured. Production: one process, no reload."""

from __future__ import annotations

import argparse
import logging
import os

import uvicorn

# Watch the Python code only (not node_modules or the data folders).
RELOAD_DIRS = ["demo/app/backend", "blocks", "contract", "usecase"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default=os.environ.get("SHELFGUARD_HOST", "127.0.0.1"))
    ap.add_argument(
        "--port", type=int, default=int(os.environ.get("SHELFGUARD_PORT", "8000"))
    )
    ap.add_argument("--reload", action="store_true", help="development only")
    args = ap.parse_args()
    logging.basicConfig(
        level=os.environ.get("SHELFGUARD_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    uvicorn.run(
        "demo.app.backend.main:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        reload_dirs=RELOAD_DIRS if args.reload else None,
        proxy_headers=True,
        log_level=os.environ.get("SHELFGUARD_LOG_LEVEL", "info").lower(),
    )


if __name__ == "__main__":
    main()
