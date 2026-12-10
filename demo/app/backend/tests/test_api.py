"""API tests: one real (offline) run on freshly generated data, then every route."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from demo.app.backend.config import ROOT, load_settings
from demo.app.backend.main import create_app
from demo.app.backend.schemas import Action, Decision, Deduction, Route
from demo.app.backend.workflow import allowed, status_of


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    base = tmp_path_factory.mktemp("shelfguard")
    data = base / "data"
    subprocess.run(
        [sys.executable, str(ROOT / "data" / "generate.py"), "--seed", "5", "--out",
         str(data / "out")],
        check=True, capture_output=True,
    )  # fmt: skip
    settings = load_settings(
        {
            "SHELFGUARD_DATA_ROOT": str(data),
            "SHELFGUARD_STATE_DIR": str(base / "state"),
            "SHELFGUARD_FRONTEND_DIST": str(base / "no-ui"),
            "SHELFGUARD_AUTORUN": "false",
        }
    )
    app = create_app(settings)
    with TestClient(app) as c:
        assert c.get("/api/results").status_code == 404
        assert c.post("/api/runs", json={"dataset": "out"}).status_code == 202
        app.state.services.runner.wait(300)
        assert c.get("/api/runs/current").json()["state"] == "done"
        yield c


def test_health_and_config(client: TestClient) -> None:
    h = client.get("/api/health").json()
    assert h == {"status": "ok", "version": "1.0.0", "results": True, "job": "done"}
    cfg = client.get("/api/config").json()
    assert cfg["model_enabled"] is False  # the app never uses a model by default
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"


def test_results_are_complete(client: TestClient) -> None:
    res = client.get("/api/results").json()
    assert len(res["rows"]) == 600
    assert [s["id"] for s in res["steps"]][-1] == "track"
    assert res["meta"]["model"] == "offline" or res["meta"]["model_calls"] == 0
    assert res["totals"]["auto_filed"] > 0 and res["totals"]["analyst"] > 0
    assert res["meta"]["settings"]["auto_file_limit_inr"] == 200000


def test_run_log_and_conflict(client: TestClient) -> None:
    log = client.get("/api/runs/current/log", params={"since": 0}).json()
    assert any(line.startswith("[9/9]") for line in log["lines"])
    tail = client.get("/api/runs/current/log", params={"since": log["next"]}).json()
    assert tail["lines"] == []


def test_documents_and_path_safety(client: TestClient) -> None:
    docs = client.get("/api/documents").json()
    assert docs and any("_amend_" in d for d in docs)
    assert client.get(f"/api/documents/{docs[0]}").json()["text"]
    assert client.get("/api/documents/..%2F..%2Fmeta").status_code == 404
    assert client.get("/api/documents/nope").status_code == 404


def test_analyst_workflow_is_enforced(client: TestClient) -> None:
    rows = client.get("/api/results").json()["rows"]
    queue = next(r for r in rows if r["route"] == "analyst" and r["disputable"] > 0)
    earned = next(r for r in rows if r["route"] == "none")
    url = f"/api/deductions/{queue['id']}/decisions"

    assert client.post(f"/api/deductions/{earned['id']}/decisions",
                       json={"action": "file"}).status_code == 409  # fmt: skip
    assert client.post(url, json={"action": "credited"}).status_code == 409
    r = client.post(url, json={"action": "hold", "note": "need invoice", "user": "QA"})
    assert r.status_code == 201 and r.json()["user"] == "QA"
    assert client.post(url, json={"action": "hold"}).status_code == 409  # already held
    assert client.post(url, json={"action": "file"}).status_code == 201
    assert client.post(url, json={"action": "credited"}).status_code == 201
    hist = client.get("/api/decisions").json()[queue["id"]]
    assert [h["action"] for h in hist] == ["hold", "file", "credited"]
    assert client.post(url, json={"action": "bogus"}).status_code == 422
    assert (
        client.post(url, json={"action": "reopen", "note": "x" * 501}).status_code
        == 422
    )
    assert client.post("/api/deductions/D9999/decisions",
                       json={"action": "file"}).status_code == 404  # fmt: skip


def test_pack_and_export(client: TestClient) -> None:
    rows = client.get("/api/results").json()["rows"]
    filed = next(r for r in rows if r["route"] == "auto_filed")
    p = client.get(f"/api/deductions/{filed['id']}/pack")
    assert p.status_code == 200 and p.text.startswith(
        f"# Deduction dispute {filed['id']}"
    )
    assert "attachment" in p.headers["content-disposition"]
    csv_text = client.get("/api/exports/disputes.csv").text
    assert csv_text.splitlines()[0].startswith("deduction_id,retailer")
    assert filed["id"] in csv_text


def test_run_options_are_validated(client: TestClient) -> None:
    assert client.post("/api/runs", json={"dataset": "../etc"}).status_code == 422
    assert client.post("/api/runs", json={"seed": -1}).status_code == 422
    assert client.post("/api/runs", json={"method": "magic"}).status_code == 422


def test_unknown_api_route_is_json_404(client: TestClient) -> None:
    assert client.get("/api/nope").status_code == 404


def _row(route: Route, disputable: float = 100.0) -> Deduction:
    return Deduction(
        id="D1", retailer="R1", retailer_name="R", ref="", agreements=["A1"],
        finding="invalid", reason="duplicate", amount=100.0, disputable=disputable,
        route=route, route_reason="", why="", checks=[], evidence=[], review=[],
        method="rules", tags=[], deducted_on="", deadline="", days_left=None,
        priority="normal", ledger_status="", pack="# pack" if disputable else "",
    )  # fmt: skip


def _dec(action: Action) -> Decision:
    return Decision(action=action, label="", note="", user="u", at="t")


def test_workflow_rules() -> None:
    assert status_of(_row("auto_filed"), []) == "filed"
    assert allowed(_row("auto_filed"), []) == {"credited", "declined"}
    assert allowed(_row("analyst"), []) == {"file", "accept", "hold"}
    assert allowed(_row("analyst", 0.0), []) == {"accept", "hold"}  # nothing to dispute
    assert allowed(_row("none"), []) == set()
    assert status_of(_row("analyst"), [_dec("accept"), _dec("reopen")]) == "open"
    assert "reopen" in allowed(_row("analyst"), [_dec("accept")])


def test_frontend_is_served_when_built(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>ShelfGuard</title>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    settings = load_settings(
        {
            "SHELFGUARD_DATA_ROOT": str(tmp_path / "data"),
            "SHELFGUARD_STATE_DIR": str(tmp_path / "state"),
            "SHELFGUARD_FRONTEND_DIST": str(dist),
            "SHELFGUARD_AUTORUN": "false",
        }
    )
    with TestClient(create_app(settings)) as c:
        assert "ShelfGuard" in c.get("/queue").text  # deep link -> SPA
        assert c.get("/assets/app.js").text == "console.log(1)"
        assert c.get("/api/nope").status_code == 404
        assert c.get("/api/results").status_code == 404
