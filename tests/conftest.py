import asyncio
import dataclasses

import pytest

from agentflow.config import Settings
from agentflow.models import WorkflowSpec


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Fast, deterministic settings: instant demo output, no backoff, no API key, temp database."""
    return dataclasses.replace(
        Settings(),
        live_enabled=False,
        live_access_code="",
        demo_delay=0.0,
        retry_base_delay=0.0,
        db_path=tmp_path / "test.db",
        static_dir=tmp_path / "no-ui",
    )


def node(node_id, kind="agent", label=None, role="custom", **config):
    return {"id": node_id, "kind": kind, "label": label or node_id, "config": {"role": role, **config}}


def spec(nodes, edges, name="Test workflow") -> WorkflowSpec:
    return WorkflowSpec.model_validate(
        {"name": name, "nodes": nodes, "edges": [{"source": s, "target": t} for s, t in edges]}
    )


def diamond(**agent_config) -> WorkflowSpec:
    """input -> a, b (parallel) -> c -> output"""
    return spec(
        [
            node("in", "input"),
            node("a", **agent_config),
            node("b", **agent_config),
            node("c", **agent_config),
            node("out", "output"),
        ],
        [("in", "a"), ("in", "b"), ("a", "c"), ("b", "c"), ("c", "out")],
    )


def run_async(coro, timeout=20):
    """Run a coroutine with an overall timeout so a scheduling bug fails instead of hanging CI."""

    async def guarded():
        return await asyncio.wait_for(coro, timeout)

    return asyncio.run(guarded())
