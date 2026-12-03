"""The DAG executor and the run manager.

Executor: schedules nodes as soon as all of their inputs are done (not stage by stage), so
independent branches run in parallel and a slow branch never holds up a fast one. Each agent
attempt runs under a semaphore (max parallel nodes) and a timeout; failures are retried with
exponential backoff and jitter; a node that finally fails causes only its descendants to be
skipped, while unrelated branches keep going.

RunManager: owns in-flight runs. The engine publishes events; the manager numbers them,
applies them to the run state (state.apply_event), persists them, and fans them out to
subscribers (the SSE endpoint). A late subscriber gets the backlog first, then live events.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import logging
import random
import time
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from .config import Settings
from .dag import Graph
from .models import Node, WorkflowSpec
from .providers.base import AgentRequest, Provider, ProviderError, Upstream
from .state import NODE_TERMINAL, RUN_TERMINAL, apply_event, new_run_state
from .store import Store

log = logging.getLogger("agentflow")

Publish = Callable[..., None]


class Executor:
    def __init__(
        self,
        run_id: str,
        spec: WorkflowSpec,
        graph: Graph,
        input_text: str,
        provider: Provider,
        publish: Publish,
        *,
        max_parallel: int,
        retry_base_delay: float,
    ):
        self.run_id = run_id
        self.nodes: dict[str, Node] = {n.id: n for n in spec.nodes}
        self.graph = graph
        self.input_text = input_text
        self.provider = provider
        self.publish = publish
        self.slots = asyncio.Semaphore(max(1, max_parallel))
        self.retry_base_delay = retry_base_delay
        self.status: dict[str, str] = {n: "pending" for n in graph.order}
        self.outputs: dict[str, str] = {}

    async def execute(self) -> tuple[str, str | None]:
        """Run every node. Returns (run status, error message)."""
        waiting = {n: len(self.graph.preds[n]) for n in self.graph.order}
        ready = [n for n in self.graph.order if waiting[n] == 0]
        running: dict[asyncio.Task[bool], str] = {}
        try:
            while ready or running:
                for node_id in ready:
                    self.status[node_id] = "running"
                    running[asyncio.create_task(self._run_node(node_id), name=node_id)] = node_id
                ready = []
                done, _ = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    node_id = running.pop(task)
                    if task.result():
                        self.status[node_id] = "succeeded"
                        for nxt in self.graph.succs[node_id]:
                            waiting[nxt] -= 1
                            if waiting[nxt] == 0 and self.status[nxt] == "pending":
                                ready.append(nxt)
                    else:
                        self.status[node_id] = "failed"
                        self._skip_descendants(node_id)
        except asyncio.CancelledError:
            for task in running:
                task.cancel()
            await asyncio.gather(*running, return_exceptions=True)
            for node_id in self.graph.order:
                if self.status[node_id] not in NODE_TERMINAL:
                    self.status[node_id] = "cancelled"
                    self.publish("node_cancelled", node_id=node_id, reason="run was stopped")
            raise

        failed = [self.nodes[n].label for n in self.graph.order if self.status[n] == "failed"]
        if failed:
            return "failed", f"{len(failed)} node(s) failed: {', '.join(failed)}"
        return "succeeded", None

    def _skip_descendants(self, node_id: str) -> None:
        label = self.nodes[node_id].label
        for d in self.graph.descendants(node_id):
            if self.status[d] == "pending":
                self.status[d] = "skipped"
                self.publish("node_skipped", node_id=d, reason=f'upstream node "{label}" failed')

    async def _run_node(self, node_id: str) -> bool:
        node = self.nodes[node_id]
        if node.kind == "input":
            return self._finish(node_id, self.input_text, time.monotonic())
        if node.kind == "output":
            return self._finish(node_id, self._combine_inputs(node_id), time.monotonic())
        return await self._run_agent(node)

    def _finish(self, node_id: str, output: str, started: float) -> bool:
        self.publish("node_started", node_id=node_id, attempt=1)
        self.outputs[node_id] = output
        self.publish(
            "node_succeeded", node_id=node_id, output=output, duration_ms=int((time.monotonic() - started) * 1000)
        )
        return True

    def _combine_inputs(self, node_id: str) -> str:
        preds = self.graph.preds[node_id]
        if len(preds) == 1:
            return self.outputs[preds[0]]
        return "\n\n---\n\n".join(f"## {self.nodes[p].label}\n\n{self.outputs[p]}" for p in preds)

    async def _run_agent(self, node: Node) -> bool:
        cfg = node.config
        upstream = [
            Upstream(label=self.nodes[p].label, role=self.nodes[p].config.role, output=self.outputs[p])
            for p in self.graph.preds[node.id]
            if self.nodes[p].kind != "input"
        ]
        started = time.monotonic()
        attempts = cfg.max_retries + 1
        for attempt in range(1, attempts + 1):
            req = AgentRequest(
                run_id=self.run_id,
                node_id=node.id,
                label=node.label,
                role=cfg.role,
                instructions=cfg.instructions,
                workflow_input=self.input_text,
                upstream=upstream,
                attempt=attempt,
                simulate_failures=cfg.simulate_failures,
            )
            retryable = True
            async with self.slots:  # held only while working, never during backoff
                self.publish("node_started", node_id=node.id, attempt=attempt)
                try:
                    async with asyncio.timeout(cfg.timeout_s):
                        text = await self._collect(node.id, req)
                except TimeoutError:
                    error = f"attempt timed out after {cfg.timeout_s:g}s"
                except ProviderError as exc:
                    error, retryable = str(exc), exc.retryable
                except Exception as exc:  # a bug in a provider must not kill the whole run
                    log.exception("node %s crashed", node.id)
                    error = f"{type(exc).__name__}: {exc}"
                else:
                    self.outputs[node.id] = text
                    self.publish(
                        "node_succeeded",
                        node_id=node.id,
                        output=text,
                        duration_ms=int((time.monotonic() - started) * 1000),
                    )
                    return True

            if attempt < attempts and retryable:
                delay = self.retry_base_delay * 2 ** (attempt - 1) * random.uniform(0.8, 1.2)
                self.publish("node_retry", node_id=node.id, attempt=attempt, error=error, delay_s=round(delay, 2))
                await asyncio.sleep(delay)
                continue
            self.publish("node_failed", node_id=node.id, error=error, attempts=attempt)
            return False
        return False  # pragma: no cover - the loop always returns

    async def _collect(self, node_id: str, req: AgentRequest) -> str:
        parts: list[str] = []
        async for chunk in self.provider.stream(req):
            if chunk:
                parts.append(chunk)
                self.publish("node_delta", node_id=node_id, text=chunk)
        text = "".join(parts).strip()
        if not text:
            raise ProviderError("the agent returned an empty response")
        return text


# ------------------------------------------------------------------------------------ manager


@dataclass
class ActiveRun:
    state: dict[str, Any]
    events: list[dict[str, Any]] = field(default_factory=list)
    subscribers: list[asyncio.Queue[dict[str, Any]]] = field(default_factory=list)
    task: asyncio.Task[None] | None = None
    seq: int = 0


class BusyError(RuntimeError):
    pass


class RunManager:
    def __init__(self, store: Store, settings: Settings):
        self.store = store
        self.settings = settings
        self.active: dict[str, ActiveRun] = {}

    # ----- lifecycle -----
    def start(
        self,
        spec: WorkflowSpec,
        graph: Graph,
        input_text: str,
        provider: Provider,
        mode: str,
        workflow_id: str | None = None,
    ) -> dict[str, Any]:
        if len(self.active) >= self.settings.max_concurrent_runs:
            raise BusyError("too many workflows are running right now; try again in a minute")
        run_id = "run_" + uuid.uuid4().hex[:12]
        state = new_run_state(
            run_id,
            spec=spec.model_dump(),
            input_text=input_text,
            mode=mode,
            workflow_id=workflow_id,
            created_at=time.time(),
        )
        run = ActiveRun(state=state)
        self.active[run_id] = run
        self.store.save_run(state)
        run.task = asyncio.create_task(self._drive(run, spec, graph, input_text, provider), name=run_id)
        run.task.add_done_callback(lambda _: self._ensure_finished(run))
        return copy.deepcopy(state)

    def _ensure_finished(self, run: ActiveRun) -> None:
        """Safety net: a task cancelled before it ever started never published run_finished."""
        if run.state["status"] not in RUN_TERMINAL:
            for node_id, node in run.state["nodes"].items():
                if node["status"] not in NODE_TERMINAL:
                    self._publish(run, "node_cancelled", node_id=node_id, reason="run was stopped")
            self._publish(run, "run_finished", status="cancelled", error="stopped by the user")
        self.active.pop(run.state["id"], None)

    async def _drive(
        self, run: ActiveRun, spec: WorkflowSpec, graph: Graph, input_text: str, provider: Provider
    ) -> None:
        def publish(kind: str, **data: Any) -> None:
            self._publish(run, kind, **data)

        executor = Executor(
            run.state["id"],
            spec,
            graph,
            input_text,
            provider,
            publish,
            max_parallel=self.settings.max_parallel_nodes,
            retry_base_delay=self.settings.retry_base_delay,
        )
        publish("run_started")
        try:
            async with asyncio.timeout(self.settings.max_run_seconds):
                status, error = await executor.execute()
        except TimeoutError:
            status, error = "failed", f"the run hit the {self.settings.max_run_seconds:g}s time limit"
        except asyncio.CancelledError:
            status, error = "cancelled", "stopped by the user"
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("run %s crashed", run.state["id"])
            status, error = "failed", f"internal error: {type(exc).__name__}"
        publish("run_finished", status=status, error=error)
        self.active.pop(run.state["id"], None)
        with contextlib.suppress(Exception):
            self.store.prune_runs(self.settings.max_saved_runs)

    def _publish(self, run: ActiveRun, kind: str, **data: Any) -> None:
        run.seq += 1
        event = {"seq": run.seq, "type": kind, "ts": time.time(), **data}
        apply_event(run.state, event)
        run.events.append(event)
        for q in run.subscribers:
            q.put_nowait(event)
        if kind != "node_delta":  # token deltas stay in memory; final outputs are persisted
            self.store.append_event(run.state["id"], event)
            self.store.save_run(run.state)

    def cancel(self, run_id: str) -> bool:
        run = self.active.get(run_id)
        if not run or not run.task or run.task.done():
            return False
        run.task.cancel()
        return True

    async def shutdown(self) -> None:
        tasks = [r.task for r in self.active.values() if r.task]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # ----- reads -----
    def snapshot(self, run_id: str) -> dict[str, Any] | None:
        run = self.active.get(run_id)
        if run:
            return copy.deepcopy(run.state)
        return self.store.get_run(run_id)

    async def subscribe(
        self, run_id: str, after: int = 0, heartbeat_s: float | None = None
    ) -> AsyncIterator[dict[str, Any] | None]:
        """Events with seq > after: the backlog first, then live ones until the run finishes.

        With ``heartbeat_s``, yields None whenever no event arrived for that long (for keep-alives).
        """
        run = self.active.get(run_id)
        if run is None:
            for event in self.store.events_after(run_id, after):
                yield event
            return
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        # No await between copying the backlog and subscribing, so no event can fall in the gap.
        backlog = [e for e in run.events if e["seq"] > after]
        run.subscribers.append(queue)
        try:
            for event in backlog:
                yield event
                if event["type"] == "run_finished":
                    return
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), heartbeat_s)
                except TimeoutError:
                    yield None
                    continue
                yield event
                if event["type"] == "run_finished":
                    return
        finally:
            run.subscribers.remove(queue)
