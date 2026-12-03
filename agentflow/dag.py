"""Graph checks and ordering for a workflow DAG.

Everything here is pure (no I/O) so it is easy to test: validation with readable error
messages, Kahn's topological sort, execution "stages" (nodes that can run in parallel), and
descendant lookups used to skip work downstream of a failed node.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .models import WorkflowSpec


class DagError(ValueError):
    """The workflow is not a valid DAG. ``errors`` lists every problem found."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class Graph:
    order: list[str]  # node ids in insertion order
    preds: dict[str, list[str]]
    succs: dict[str, list[str]]

    @classmethod
    def from_spec(cls, spec: WorkflowSpec) -> Graph:
        order = [n.id for n in spec.nodes]
        preds: dict[str, list[str]] = {n: [] for n in order}
        succs: dict[str, list[str]] = {n: [] for n in order}
        for e in spec.edges:
            if e.source in succs and e.target in preds and e.target not in succs[e.source]:
                succs[e.source].append(e.target)
                preds[e.target].append(e.source)
        return cls(order, preds, succs)

    def descendants(self, node_id: str) -> list[str]:
        """All nodes reachable from ``node_id`` (not including it), breadth-first."""
        seen: set[str] = set()
        out: list[str] = []
        queue = deque(self.succs[node_id])
        while queue:
            n = queue.popleft()
            if n in seen:
                continue
            seen.add(n)
            out.append(n)
            queue.extend(self.succs[n])
        return out


def find_cycle(graph: Graph) -> list[str] | None:
    """Return one cycle as a list of node ids (first id repeated at the end), or None."""
    white, grey, black = 0, 1, 2
    color = {n: white for n in graph.order}
    parent: dict[str, str] = {}

    for start in graph.order:
        if color[start] != white:
            continue
        # Iterative DFS so a long chain cannot hit Python's recursion limit.
        stack: list[tuple[str, int]] = [(start, 0)]
        color[start] = grey
        while stack:
            node, i = stack[-1]
            if i < len(graph.succs[node]):
                stack[-1] = (node, i + 1)
                nxt = graph.succs[node][i]
                if color[nxt] == grey:  # back edge: walk parents from node back to nxt
                    cycle = [node]
                    while cycle[-1] != nxt:
                        cycle.append(parent[cycle[-1]])
                    cycle.reverse()
                    return cycle + [nxt]
                if color[nxt] == white:
                    parent[nxt] = node
                    color[nxt] = grey
                    stack.append((nxt, 0))
            else:
                color[node] = black
                stack.pop()
    return None


def topological_order(graph: Graph) -> list[str]:
    """Kahn's algorithm. Ties keep the order nodes were added, so the result is stable."""
    indeg = {n: len(graph.preds[n]) for n in graph.order}
    queue = deque(n for n in graph.order if indeg[n] == 0)
    out: list[str] = []
    while queue:
        n = queue.popleft()
        out.append(n)
        for s in graph.succs[n]:
            indeg[s] -= 1
            if indeg[s] == 0:
                queue.append(s)
    if len(out) != len(graph.order):
        raise DagError(["workflow contains a cycle"])
    return out


def stages(graph: Graph) -> list[list[str]]:
    """Group nodes by longest-path depth: every node in a stage can run in parallel."""
    depth: dict[str, int] = {}
    for n in topological_order(graph):
        depth[n] = max((depth[p] + 1 for p in graph.preds[n]), default=0)
    out: list[list[str]] = [[] for _ in range(max(depth.values(), default=-1) + 1)]
    for n in graph.order:
        out[depth[n]].append(n)
    return out


def validate(spec: WorkflowSpec, max_nodes: int = 30) -> Graph:
    """Check the workflow and return its graph, or raise DagError listing every problem."""
    errors: list[str] = []
    labels = {n.id: n.label for n in spec.nodes}

    def name(node_id: str) -> str:
        return f'"{labels.get(node_id, node_id)}"'

    if not spec.nodes:
        raise DagError(["workflow has no nodes"])
    if len(spec.nodes) > max_nodes:
        errors.append(f"workflow has {len(spec.nodes)} nodes; the limit is {max_nodes}")

    ids = [n.id for n in spec.nodes]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        errors.append(f"duplicate node ids: {', '.join(dupes)}")

    known = set(ids)
    seen_edges: set[tuple[str, str]] = set()
    for e in spec.edges:
        if e.source not in known or e.target not in known:
            errors.append(f"edge {e.source} -> {e.target} points to a node that does not exist")
        elif e.source == e.target:
            errors.append(f"{name(e.source)} is connected to itself")
        elif (e.source, e.target) in seen_edges:
            errors.append(f"duplicate edge {name(e.source)} -> {name(e.target)}")
        seen_edges.add((e.source, e.target))

    graph = Graph.from_spec(spec)
    kinds = {n.id: n.kind for n in spec.nodes}
    inputs = [n for n in ids if kinds[n] == "input"]
    outputs = [n for n in ids if kinds[n] == "output"]
    if len(inputs) != 1:
        errors.append(f"a workflow needs exactly one Input node (found {len(inputs)})")
    if not outputs:
        errors.append("a workflow needs at least one Output node")
    for n in inputs:
        if graph.preds[n]:
            errors.append(f"the Input node {name(n)} cannot have incoming connections")
    for n in outputs:
        if graph.succs[n]:
            errors.append(f"the Output node {name(n)} cannot have outgoing connections")
        if not graph.preds[n]:
            errors.append(f"the Output node {name(n)} is not connected to anything")
    for n in ids:
        if kinds[n] == "agent" and not graph.preds[n]:
            errors.append(f"agent {name(n)} has no input: connect something into it")

    cycle = find_cycle(graph)
    if cycle:
        errors.append("cycle detected: " + " -> ".join(labels.get(n, n) for n in cycle))
    elif len(inputs) == 1:
        reachable = set(graph.descendants(inputs[0])) | {inputs[0]}
        stranded = [n for n in ids if n not in reachable and graph.preds[n]]
        if stranded:
            errors.append("not reachable from the Input node: " + ", ".join(name(n) for n in stranded))

    if errors:
        raise DagError(errors)
    return graph
