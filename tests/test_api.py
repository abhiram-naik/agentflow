"""HTTP API end to end with the real demo provider (instant output) and a temp database."""

import dataclasses
import json

import pytest
from fastapi.testclient import TestClient

from agentflow.main import create_app
from agentflow.templates import list_templates


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


def template(tid):
    return next(t for t in list_templates() if t["id"] == tid)


def read_sse(client, run_id, after=0):
    events = []
    with client.stream("GET", f"/api/runs/{run_id}/events?after={after}") as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        for line in resp.iter_lines():
            if line.startswith("data: ") and line != "data: {}":
                events.append(json.loads(line[6:]))
    return events


def start(client, tid, **extra):
    t = template(tid)
    resp = client.post("/api/runs", json={"spec": t["spec"], "input": t["default_input"], "mode": "demo", **extra})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_health_config_templates(client):
    assert client.get("/api/health").json()["status"] == "ok"
    cfg = client.get("/api/config").json()
    assert cfg["live_enabled"] is False
    ids = [t["id"] for t in client.get("/api/templates").json()]
    assert ids == ["research-report", "product-launch", "code-review", "resilience-demo"]


@pytest.mark.parametrize("tid", ["research-report", "product-launch", "code-review"])
def test_template_runs_end_to_end_over_sse(client, tid):
    run = start(client, tid)
    assert run["status"] == "queued"
    events = read_sse(client, run["id"])
    assert events[-1] == {**events[-1], "type": "run_finished", "status": "succeeded"}
    final = client.get(f"/api/runs/{run['id']}").json()
    assert final["status"] == "succeeded"
    outputs = [n for n in template(tid)["spec"]["nodes"] if n["kind"] == "output"]
    assert all(len(final["nodes"][o["id"]]["output"]) > 200 for o in outputs)


def test_resilience_template_shows_retry_and_isolation(client):
    run = start(client, "resilience-demo")
    events = read_sse(client, run["id"])
    final = client.get(f"/api/runs/{run['id']}").json()
    nodes = final["nodes"]
    assert final["status"] == "failed"
    assert nodes["metrics"]["status"] == "succeeded" and len(nodes["metrics"]["attempts"]) == 2
    assert nodes["changelog"]["status"] == "failed" and len(nodes["changelog"]["attempts"]) == 3
    assert nodes["digest"]["status"] == "skipped" and nodes["out_digest"]["status"] == "skipped"
    assert nodes["out_update"]["status"] == "succeeded"
    assert sum(e["type"] == "node_retry" for e in events) == 3


def test_sse_resume_after_and_last_event_id(client):
    run = start(client, "code-review")
    all_events = read_sse(client, run["id"])
    persisted = [e for e in all_events if e["type"] != "node_delta"]
    assert read_sse(client, run["id"], after=5) == [e for e in persisted if e["seq"] > 5]
    with client.stream("GET", f"/api/runs/{run['id']}/events", headers={"Last-Event-ID": "7"}) as resp:
        seqs = [json.loads(x[6:])["seq"] for x in resp.iter_lines() if x.startswith("data: ") and x != "data: {}"]
    assert seqs and min(seqs) > 7


def test_invalid_workflow_is_rejected_with_reasons(client):
    spec = template("code-review")["spec"]
    spec["edges"].append({"source": "lead", "target": "security"})  # creates a cycle
    resp = client.post("/api/runs", json={"spec": spec, "input": "x", "mode": "demo"})
    assert resp.status_code == 422
    assert any("cycle detected" in e for e in resp.json()["detail"]["errors"])
    check = client.post("/api/workflows/validate", json=spec).json()
    assert check["valid"] is False


def test_validate_returns_stages(client):
    check = client.post("/api/workflows/validate", json=template("code-review")["spec"]).json()
    assert check["valid"] is True
    assert check["stages"][1] == ["security", "perf", "readability"]


def test_input_limits(client):
    spec = template("code-review")["spec"]
    assert client.post("/api/runs", json={"spec": spec, "input": "   ", "mode": "demo"}).status_code == 422
    assert client.post("/api/runs", json={"spec": spec, "input": "x" * 7000, "mode": "demo"}).status_code == 422


def test_live_mode_needs_a_key_and_access_code(settings):
    spec = template("code-review")["spec"]
    with TestClient(create_app(settings)) as c:
        r = c.post("/api/runs", json={"spec": spec, "input": "x", "mode": "claude"})
        assert r.status_code == 400
    live = dataclasses.replace(settings, live_enabled=True, live_access_code="s3cret")
    with TestClient(create_app(live)) as c:
        r = c.post("/api/runs", json={"spec": spec, "input": "x", "mode": "claude", "access_code": "wrong"})
        assert r.status_code == 403


def test_workflow_crud(client):
    spec = template("research-report")["spec"]
    created = client.post("/api/workflows", json=spec).json()
    assert created["id"].startswith("wf_")
    spec["name"] = "Renamed"
    assert client.put(f"/api/workflows/{created['id']}", json=spec).json()["name"] == "Renamed"
    assert [w["name"] for w in client.get("/api/workflows").json()] == ["Renamed"]
    assert client.delete(f"/api/workflows/{created['id']}").status_code == 204
    assert client.get(f"/api/workflows/{created['id']}").status_code == 404


def test_run_history_and_cancel_of_finished_run(client):
    run = start(client, "code-review", workflow_id="wf_x")
    read_sse(client, run["id"])
    history = client.get("/api/runs").json()
    assert history[0]["id"] == run["id"]
    assert history[0]["agents"] == 4 and history[0]["agents_succeeded"] == 4
    assert client.get("/api/runs?workflow_id=wf_x").json()[0]["id"] == run["id"]
    assert client.post(f"/api/runs/{run['id']}/cancel").json() == {"cancelled": False}
    assert client.get("/api/runs/run_missing").status_code == 404


def test_history_survives_restart(settings):
    with TestClient(create_app(settings)) as c:
        run = start(c, "code-review")
        read_sse(c, run["id"])
    with TestClient(create_app(settings)) as c:
        again = c.get(f"/api/runs/{run['id']}").json()
        assert again["status"] == "succeeded"
        assert len(read_sse(c, run["id"])) > 5  # replayed from the database


def test_spa_fallback(settings, tmp_path):
    ui = tmp_path / "ui"
    (ui / "assets").mkdir(parents=True)
    (ui / "index.html").write_text("<title>AgentFlow</title>")
    with TestClient(create_app(dataclasses.replace(settings, static_dir=ui))) as c:
        assert "AgentFlow" in c.get("/runs/abc").text
        assert c.get("/api/nope").status_code == 404
