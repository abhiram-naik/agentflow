"""Run state as a pure reducer over events (event sourcing).

The engine never mutates run state directly: it publishes events, and the state is
``reduce(events)``. The React UI runs the same reducer (frontend/src/runState.ts), so a client
that loads a snapshot and then applies streamed events always ends up with the server's view.
"""

from __future__ import annotations

import copy
from typing import Any

RUN_TERMINAL = {"succeeded", "failed", "cancelled", "interrupted"}
NODE_TERMINAL = {"succeeded", "failed", "skipped", "cancelled"}


def new_node_state() -> dict[str, Any]:
    return {
        "status": "pending",
        "attempt": 0,
        "output": "",
        "error": None,
        "started_at": None,
        "finished_at": None,
        # One entry per attempt: {attempt, started_at, finished_at, status, error}
        "attempts": [],
    }


def new_run_state(
    run_id: str,
    *,
    spec: dict[str, Any],
    input_text: str,
    mode: str,
    workflow_id: str | None,
    created_at: float,
) -> dict[str, Any]:
    return {
        "id": run_id,
        "workflow_id": workflow_id,
        "workflow_name": spec.get("name", "Untitled workflow"),
        "spec": spec,
        "input": input_text,
        "mode": mode,
        "status": "queued",
        "error": None,
        "created_at": created_at,
        "started_at": None,
        "finished_at": None,
        "nodes": {n["id"]: new_node_state() for n in spec["nodes"]},
        "last_seq": 0,
    }


def _close_attempt(node: dict[str, Any], ts: float, status: str, error: str | None = None) -> None:
    if node["attempts"] and node["attempts"][-1]["finished_at"] is None:
        node["attempts"][-1].update(finished_at=ts, status=status, error=error)


def apply_event(state: dict[str, Any], event: dict[str, Any]) -> dict[str, Any]:
    """Apply one event to ``state`` in place and return it. Unknown events are ignored."""
    kind = event["type"]
    ts = event["ts"]
    node = state["nodes"].get(event.get("node_id", ""))
    state["last_seq"] = max(state["last_seq"], event["seq"])

    if kind == "run_started":
        state["status"] = "running"
        state["started_at"] = ts
    elif kind == "run_finished":
        state["status"] = event["status"]
        state["error"] = event.get("error")
        state["finished_at"] = ts
    elif node is None:
        return state
    elif kind == "node_started":
        node.update(status="running", attempt=event["attempt"], output="", error=None)
        node["started_at"] = node["started_at"] or ts
        node["attempts"].append(
            {"attempt": event["attempt"], "started_at": ts, "finished_at": None, "status": "running", "error": None}
        )
    elif kind == "node_delta":
        node["output"] += event["text"]
    elif kind == "node_retry":
        node.update(status="retrying", error=event["error"])
        _close_attempt(node, ts, "failed", event["error"])
    elif kind == "node_succeeded":
        node.update(status="succeeded", output=event["output"], error=None, finished_at=ts)
        _close_attempt(node, ts, "succeeded")
    elif kind == "node_failed":
        node.update(status="failed", error=event["error"], finished_at=ts)
        _close_attempt(node, ts, "failed", event["error"])
    elif kind in ("node_skipped", "node_cancelled"):
        status = "skipped" if kind == "node_skipped" else "cancelled"
        node.update(status=status, error=event.get("reason"), finished_at=ts)
        _close_attempt(node, ts, status, event.get("reason"))
    return state


def reduce(initial: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    state = copy.deepcopy(initial)
    for e in events:
        apply_event(state, e)
    return state


def summary(state: dict[str, Any]) -> dict[str, Any]:
    """Small view of a run for history lists."""
    nodes = state["nodes"]
    agent_ids = [n["id"] for n in state["spec"]["nodes"] if n["kind"] == "agent"]
    return {
        "id": state["id"],
        "workflow_id": state["workflow_id"],
        "workflow_name": state["workflow_name"],
        "input": state["input"][:160],
        "mode": state["mode"],
        "status": state["status"],
        "error": state["error"],
        "created_at": state["created_at"],
        "started_at": state["started_at"],
        "finished_at": state["finished_at"],
        "agents": len(agent_ids),
        "agents_succeeded": sum(1 for i in agent_ids if nodes[i]["status"] == "succeeded"),
        "retries": sum(max(0, len(nodes[i]["attempts"]) - 1) for i in agent_ids),
    }
