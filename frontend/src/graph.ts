// Pure graph helpers used by the editor (the server does the authoritative validation).
import type { SpecEdge, SpecNode, WorkflowSpec } from "./types";

/** Would adding source -> target create a cycle? True if target already reaches source. */
export function wouldCreateCycle(edges: SpecEdge[], source: string, target: string): boolean {
  if (source === target) return true;
  const succ = new Map<string, string[]>();
  for (const e of edges) succ.set(e.source, [...(succ.get(e.source) ?? []), e.target]);
  const stack = [target];
  const seen = new Set<string>();
  while (stack.length) {
    const n = stack.pop()!;
    if (n === source) return true;
    if (seen.has(n)) continue;
    seen.add(n);
    stack.push(...(succ.get(n) ?? []));
  }
  return false;
}

/** Can this connection be drawn? (direction rules + no duplicates + no cycles) */
export function canConnect(nodes: SpecNode[], edges: SpecEdge[], source: string, target: string): boolean {
  const kind = (id: string) => nodes.find((n) => n.id === id)?.kind;
  if (kind(source) === "output" || kind(target) === "input") return false;
  if (edges.some((e) => e.source === source && e.target === target)) return false;
  return !wouldCreateCycle(edges, source, target);
}

/** Longest-path stages (same rule as the server); nodes in a cycle are left out. */
export function stagesOf(nodes: SpecNode[], edges: SpecEdge[]): string[][] {
  const preds = new Map<string, string[]>(nodes.map((n) => [n.id, []]));
  const indeg = new Map<string, number>(nodes.map((n) => [n.id, 0]));
  for (const e of edges) {
    if (!preds.has(e.target) || !preds.has(e.source)) continue;
    preds.get(e.target)!.push(e.source);
    indeg.set(e.target, indeg.get(e.target)! + 1);
  }
  const depth = new Map<string, number>();
  const queue = nodes.filter((n) => indeg.get(n.id) === 0).map((n) => n.id);
  while (queue.length) {
    const n = queue.shift()!;
    depth.set(n, Math.max(0, ...preds.get(n)!.map((p) => (depth.get(p) ?? 0) + 1)));
    for (const e of edges)
      if (e.source === n) {
        indeg.set(e.target, indeg.get(e.target)! - 1);
        if (indeg.get(e.target) === 0) queue.push(e.target);
      }
  }
  const out: string[][] = [];
  for (const n of nodes) {
    const d = depth.get(n.id);
    if (d === undefined) continue;
    (out[d] ??= []).push(n.id);
  }
  return out.filter(Boolean);
}

/** Arrange nodes left to right by stage, centred vertically. */
export function autoLayout(spec: WorkflowSpec, colWidth = 280, rowHeight = 150): WorkflowSpec {
  const stages = stagesOf(spec.nodes, spec.edges);
  const pos = new Map<string, { x: number; y: number }>();
  const tallest = Math.max(1, ...stages.map((s) => s.length));
  stages.forEach((stage, i) => {
    const offset = ((tallest - stage.length) * rowHeight) / 2;
    stage.forEach((id, j) => pos.set(id, { x: i * colWidth, y: offset + j * rowHeight }));
  });
  return { ...spec, nodes: spec.nodes.map((n) => ({ ...n, position: pos.get(n.id) ?? n.position })) };
}

export function newNodeId(prefix: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  for (;;) {
    const id = `${prefix}_${Math.random().toString(36).slice(2, 6)}`;
    if (!used.has(id)) return id;
  }
}

export function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const m = Math.floor(seconds / 60);
  return `${m}m ${Math.round(seconds - m * 60)}s`;
}

export function timeAgo(ts: number, now = Date.now() / 1000): string {
  const s = Math.max(0, now - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}
