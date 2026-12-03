"""The interface every agent backend implements: stream text for one node attempt."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol


class ProviderError(Exception):
    """An attempt failed. ``retryable`` tells the engine whether trying again can help."""

    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class Upstream:
    label: str
    role: str
    output: str


@dataclass(frozen=True)
class AgentRequest:
    run_id: str
    node_id: str
    label: str
    role: str
    instructions: str
    workflow_input: str
    upstream: list[Upstream] = field(default_factory=list)
    attempt: int = 1
    simulate_failures: int = 0


class Provider(Protocol):
    name: str

    def stream(self, req: AgentRequest) -> AsyncIterator[str]:
        """Yield the agent's answer in chunks. Raise ProviderError on failure."""
        ...
