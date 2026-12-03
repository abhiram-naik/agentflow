"""Workflow schema: a workflow is a DAG of nodes (input, agents, output) joined by edges."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

NodeKind = Literal["input", "agent", "output"]
Role = Literal[
    "planner",
    "researcher",
    "analyst",
    "writer",
    "critic",
    "editor",
    "reviewer",
    "coder",
    "summarizer",
    "custom",
]


class Position(BaseModel):
    x: float = 0
    y: float = 0


class NodeConfig(BaseModel):
    role: Role = "custom"
    instructions: str = Field(default="", max_length=4000)
    # Per attempt. A timed-out attempt counts as a failure and is retried.
    timeout_s: float = Field(default=90, ge=1, le=600)
    max_retries: int = Field(default=2, ge=0, le=5)
    # Demo mode only: fail the first N attempts so retries and failure handling can be seen.
    simulate_failures: int = Field(default=0, ge=0, le=10)


class Node(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    kind: NodeKind = "agent"
    label: str = Field(min_length=1, max_length=60)
    config: NodeConfig = Field(default_factory=NodeConfig)
    position: Position = Field(default_factory=Position)


class Edge(BaseModel):
    source: str
    target: str


class WorkflowSpec(BaseModel):
    name: str = Field(default="Untitled workflow", min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    nodes: list[Node]
    edges: list[Edge]
