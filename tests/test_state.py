from agentflow.state import apply_event, new_run_state, reduce, summary

SPEC = {
    "name": "W",
    "nodes": [{"id": "in", "kind": "input"}, {"id": "a", "kind": "agent"}, {"id": "out", "kind": "output"}],
    "edges": [],
}


def ev(seq, kind, **data):
    return {"seq": seq, "type": kind, "ts": float(seq), **data}


def initial():
    return new_run_state("run_1", spec=SPEC, input_text="hi", mode="demo", workflow_id=None, created_at=0.0)


def test_retry_resets_output_and_records_attempts():
    events = [
        ev(1, "run_started"),
        ev(2, "node_started", node_id="a", attempt=1),
        ev(3, "node_delta", node_id="a", text="partial"),
        ev(4, "node_retry", node_id="a", attempt=1, error="boom", delay_s=0.5),
        ev(5, "node_started", node_id="a", attempt=2),
        ev(6, "node_delta", node_id="a", text="good"),
        ev(7, "node_succeeded", node_id="a", output="good answer", duration_ms=10),
        ev(8, "run_finished", status="succeeded"),
    ]
    state = reduce(initial(), events)
    a = state["nodes"]["a"]
    assert a["status"] == "succeeded"
    assert a["output"] == "good answer"
    assert a["attempt"] == 2
    assert [x["status"] for x in a["attempts"]] == ["failed", "succeeded"]
    assert a["attempts"][0]["error"] == "boom"
    assert a["started_at"] == 2.0 and a["finished_at"] == 7.0
    assert state["status"] == "succeeded" and state["last_seq"] == 8


def test_reduce_does_not_mutate_initial():
    init = initial()
    reduce(init, [ev(1, "run_started")])
    assert init["status"] == "queued"


def test_skipped_and_unknown_events():
    state = initial()
    apply_event(state, ev(1, "node_skipped", node_id="out", reason="upstream failed"))
    apply_event(state, ev(2, "something_new", node_id="a"))
    apply_event(state, ev(3, "node_delta", node_id="missing", text="x"))
    assert state["nodes"]["out"]["status"] == "skipped"
    assert state["nodes"]["out"]["error"] == "upstream failed"
    assert state["last_seq"] == 3


def test_summary_counts_agents_and_retries():
    events = [
        ev(1, "node_started", node_id="a", attempt=1),
        ev(2, "node_retry", node_id="a", attempt=1, error="x", delay_s=0),
        ev(3, "node_started", node_id="a", attempt=2),
        ev(4, "node_succeeded", node_id="a", output="ok", duration_ms=1),
    ]
    s = summary(reduce(initial(), events))
    assert s["agents"] == 1 and s["agents_succeeded"] == 1 and s["retries"] == 1
