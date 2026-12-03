"""The executor and run manager with scripted fake providers (no network, no sleeps to tune)."""

import asyncio

from conftest import diamond, node, run_async, spec

from agentflow.dag import validate
from agentflow.engine import BusyError, RunManager
from agentflow.providers.base import ProviderError
from agentflow.state import new_run_state, reduce
from agentflow.store import Store


class FakeProvider:
    """Answers "<node_id> done". ``script[node_id]`` is a list of behaviours, one per attempt:
    "ok", "fail", "fatal" (non-retryable), "hang" (never finishes)."""

    name = "fake"

    def __init__(self, script=None, barrier_nodes=(), max_parallel_seen=None):
        self.script = {k: list(v) for k, v in (script or {}).items()}
        self.requests = []
        self.in_flight = 0
        self.max_in_flight = 0
        # Nodes in barrier_nodes wait until all of them have started: proves they ran concurrently.
        self.barrier_nodes = set(barrier_nodes)
        self.started_barrier_nodes: set[str] = set()
        self.barrier = asyncio.Event()

    async def stream(self, req):
        self.requests.append(req)
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            behaviour = self.script.get(req.node_id, ["ok"]).pop(0) if self.script.get(req.node_id) else "ok"
            if req.node_id in self.barrier_nodes:
                self.started_barrier_nodes.add(req.node_id)
                if self.started_barrier_nodes == self.barrier_nodes:
                    self.barrier.set()
                await self.barrier.wait()
            yield f"{req.node_id} "
            await asyncio.sleep(0)
            if behaviour == "fail":
                raise ProviderError("transient")
            if behaviour == "fatal":
                raise ProviderError("bad key", retryable=False)
            if behaviour == "hang":
                await asyncio.Event().wait()
            yield "done"
        finally:
            self.in_flight -= 1


async def run_to_end(manager, s, provider, input_text="topic"):
    snap = manager.start(s, validate(s), input_text, provider, "demo")
    events = [e async for e in manager.subscribe(snap["id"])]
    return manager.snapshot(snap["id"]), events


def make_manager(settings):
    return RunManager(Store(settings.db_path), settings)


def statuses(state):
    return {k: v["status"] for k, v in state["nodes"].items()}


def test_runs_all_nodes_in_dependency_order(settings):
    async def go():
        manager = make_manager(settings)
        provider = FakeProvider()
        state, events = await run_to_end(manager, diamond(), provider)
        return state, events, provider

    state, events, provider = run_async(go())
    assert state["status"] == "succeeded"
    assert set(statuses(state).values()) == {"succeeded"}
    done_seq = {e["node_id"]: e["seq"] for e in events if e["type"] == "node_succeeded"}
    start_seq = {e["node_id"]: e["seq"] for e in events if e["type"] == "node_started"}
    for parent, child in [("in", "a"), ("in", "b"), ("a", "c"), ("b", "c"), ("c", "out")]:
        assert done_seq[parent] < start_seq[child]
    # c receives both parents' outputs; the input node's text arrives as workflow_input instead.
    c_req = next(r for r in provider.requests if r.node_id == "c")
    assert [u.label for u in c_req.upstream] == ["a", "b"]
    assert [u.output for u in c_req.upstream] == ["a done", "b done"]
    assert c_req.workflow_input == "topic"
    assert state["nodes"]["out"]["output"] == "c done"
    assert events[0]["type"] == "run_started" and events[-1]["type"] == "run_finished"
    assert [e["text"] for e in events if e["type"] == "node_delta" and e["node_id"] == "a"] == ["a ", "done"]
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))


def test_independent_branches_run_concurrently(settings):
    async def go():
        provider = FakeProvider(barrier_nodes={"a", "b"})  # deadlocks unless a and b overlap
        state, _ = await run_to_end(make_manager(settings), diamond(), provider)
        return state, provider

    state, provider = run_async(go(), timeout=10)
    assert state["status"] == "succeeded"
    assert provider.max_in_flight == 2


def test_parallelism_limit_is_respected(settings):
    import dataclasses

    s = spec(
        [node("in", "input")] + [node(f"w{i}") for i in range(5)] + [node("out", "output")],
        [("in", f"w{i}") for i in range(5)] + [(f"w{i}", "out") for i in range(5)],
    )

    async def go():
        provider = FakeProvider()
        manager = make_manager(dataclasses.replace(settings, max_parallel_nodes=2))
        state, _ = await run_to_end(manager, s, provider)
        return state, provider

    state, provider = run_async(go())
    assert state["status"] == "succeeded"
    assert provider.max_in_flight <= 2
    assert "## w0" in state["nodes"]["out"]["output"]  # several inputs are combined with headings


def test_transient_failure_is_retried(settings):
    async def go():
        provider = FakeProvider({"a": ["fail", "fail", "ok"]})
        return await run_to_end(make_manager(settings), diamond(max_retries=2), provider)

    state, events = run_async(go())
    assert state["status"] == "succeeded"
    a = state["nodes"]["a"]
    assert a["attempt"] == 3
    assert [x["status"] for x in a["attempts"]] == ["failed", "failed", "succeeded"]
    assert a["output"] == "a done"  # partial text from failed attempts is discarded
    retries = [e for e in events if e["type"] == "node_retry"]
    assert [r["attempt"] for r in retries] == [1, 2]


def test_failure_skips_only_descendants(settings):
    # in -> a -> c -> out1 ; in -> b -> out2. When a fails, c and out1 are skipped but b finishes.
    s = spec(
        [
            node("in", "input"),
            node("a", max_retries=1),
            node("b"),
            node("c"),
            node("out1", "output"),
            node("out2", "output"),
        ],
        [("in", "a"), ("a", "c"), ("c", "out1"), ("in", "b"), ("b", "out2")],
    )

    async def go():
        provider = FakeProvider({"a": ["fail", "fail"]})
        return await run_to_end(make_manager(settings), s, provider)

    state, _ = run_async(go())
    assert statuses(state) == {
        "in": "succeeded",
        "a": "failed",
        "b": "succeeded",
        "c": "skipped",
        "out1": "skipped",
        "out2": "succeeded",
    }
    assert state["status"] == "failed"
    assert state["error"] == "1 node(s) failed: a"
    assert len(state["nodes"]["a"]["attempts"]) == 2
    assert 'upstream node "a" failed' in state["nodes"]["c"]["error"]


def test_non_retryable_error_fails_immediately(settings):
    async def go():
        provider = FakeProvider({"a": ["fatal", "ok"]})
        return await run_to_end(make_manager(settings), diamond(max_retries=3), provider)

    state, events = run_async(go())
    assert state["nodes"]["a"]["status"] == "failed"
    assert state["nodes"]["a"]["error"] == "bad key"
    assert not [e for e in events if e["type"] == "node_retry"]


def test_attempt_timeout(settings):
    async def go():
        provider = FakeProvider({"a": ["hang"]})
        return await run_to_end(make_manager(settings), diamond(timeout_s=1, max_retries=0), provider)

    state, _ = run_async(go())
    assert state["nodes"]["a"]["status"] == "failed"
    assert "timed out after 1s" in state["nodes"]["a"]["error"]
    assert state["nodes"]["c"]["status"] == "skipped"


def test_cancel_stops_running_nodes(settings):
    async def go():
        manager = make_manager(settings)
        provider = FakeProvider({"a": ["hang"], "b": ["hang"]})
        s = diamond()
        snap = manager.start(s, validate(s), "topic", provider, "demo")
        events = manager.subscribe(snap["id"])
        async for e in events:  # wait until both branches are running
            if e["type"] == "node_started" and e["node_id"] == "b":
                break
        assert manager.cancel(snap["id"])
        rest = [e async for e in events]
        return manager.snapshot(snap["id"]), rest, manager

    state, rest, manager = run_async(go())
    assert state["status"] == "cancelled"
    assert statuses(state)["a"] == "cancelled" and statuses(state)["c"] == "cancelled"
    assert rest[-1]["type"] == "run_finished"
    assert not manager.active
    assert not manager.cancel(state["id"])  # already finished


def test_late_subscriber_gets_backlog_then_live_events(settings):
    async def go():
        manager = make_manager(settings)
        s = diamond()
        snap = manager.start(s, validate(s), "topic", FakeProvider(), "demo")
        first = [e async for e in manager.subscribe(snap["id"])]
        # After the run: replay from the database, starting after seq 3.
        replay = [e async for e in manager.subscribe(snap["id"], after=3)]
        return first, replay

    first, replay = run_async(go())
    persisted = [e for e in first if e["type"] != "node_delta"]
    assert replay == [e for e in persisted if e["seq"] > 3]


def test_persisted_events_rebuild_the_final_state(settings):
    """Event sourcing invariant: snapshot == reduce(initial, persisted events), deltas not needed."""

    async def go():
        manager = make_manager(settings)
        s = diamond()
        state, _ = await run_to_end(manager, s, FakeProvider({"a": ["fail", "ok"]}))
        return manager, state

    manager, state = run_async(go())
    stored = manager.store.get_run(state["id"])
    assert stored == state
    initial = new_run_state(
        state["id"],
        spec=state["spec"],
        input_text=state["input"],
        mode="demo",
        workflow_id=None,
        created_at=state["created_at"],
    )
    events = manager.store.events_after(state["id"], 0)
    assert all(e["type"] != "node_delta" for e in events)
    assert reduce(initial, events) == stored


def test_concurrent_run_limit(settings):
    import dataclasses

    async def go():
        manager = make_manager(dataclasses.replace(settings, max_concurrent_runs=1))
        s = diamond()
        provider = FakeProvider({"a": ["hang"]})
        snap = manager.start(s, validate(s), "x", provider, "demo")
        try:
            manager.start(s, validate(s), "x", provider, "demo")
        except BusyError:
            busy = True
        else:
            busy = False
        manager.cancel(snap["id"])
        [e async for e in manager.subscribe(snap["id"])]
        return busy

    assert run_async(go()) is True


def test_cancel_before_the_run_task_starts(settings):
    async def go():
        manager = make_manager(settings)
        s = diamond()
        snap = manager.start(s, validate(s), "x", FakeProvider(), "demo")
        manager.cancel(snap["id"])  # the task has not had a chance to run yet
        events = [e async for e in manager.subscribe(snap["id"])]
        return manager.snapshot(snap["id"]), events, manager

    state, events, manager = run_async(go())
    assert state["status"] == "cancelled"
    assert set(statuses(state).values()) == {"cancelled"}
    assert events[-1]["type"] == "run_finished"
    assert not manager.active


def test_interrupted_runs_are_marked_on_restart(settings):
    # Simulate a process that died mid-run: the database still says "running".
    s = diamond()
    state = new_run_state(
        "run_dead", spec=s.model_dump(), input_text="x", mode="demo", workflow_id=None, created_at=1.0
    )
    state["status"] = "running"
    state["nodes"]["a"]["status"] = "running"
    state["nodes"]["in"]["status"] = "succeeded"
    Store(settings.db_path).save_run(state)

    fresh = Store(settings.db_path)
    assert fresh.mark_interrupted() == 1
    saved = fresh.get_run("run_dead")
    assert saved["status"] == "interrupted"
    assert saved["nodes"]["a"]["status"] == "cancelled"
    assert saved["nodes"]["in"]["status"] == "succeeded"
    assert fresh.mark_interrupted() == 0
