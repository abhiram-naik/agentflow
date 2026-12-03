// Mirror of agentflow/state.py: run state is a pure reduction over events. Returns new objects
// (never mutates) so React can re-render only what changed.
import type { NodeState, RunEvent, RunState } from "./types";

export const RUN_TERMINAL = new Set(["succeeded", "failed", "cancelled", "interrupted"]);

function closeAttempt(node: NodeState, ts: number, status: string, error: string | null = null): NodeState["attempts"] {
  const attempts = node.attempts.slice();
  const last = attempts[attempts.length - 1];
  if (last && last.finished_at === null) attempts[attempts.length - 1] = { ...last, finished_at: ts, status, error };
  return attempts;
}

export function applyEvent(state: RunState, e: RunEvent): RunState {
  if (e.seq <= state.last_seq) return state; // already applied (snapshot or duplicate delivery)
  const next: RunState = { ...state, last_seq: e.seq };
  const ts = e.ts;

  if (e.type === "run_started") return { ...next, status: "running", started_at: ts };
  if (e.type === "run_finished")
    return { ...next, status: e.status as RunState["status"], error: (e.error as string) ?? null, finished_at: ts };

  const id = e.node_id;
  const node = id ? state.nodes[id] : undefined;
  if (!id || !node) return next;
  let n: NodeState = node;

  switch (e.type) {
    case "node_started":
      n = {
        ...node,
        status: "running",
        attempt: e.attempt as number,
        output: "",
        error: null,
        started_at: node.started_at ?? ts,
        attempts: [
          ...node.attempts,
          { attempt: e.attempt as number, started_at: ts, finished_at: null, status: "running", error: null },
        ],
      };
      break;
    case "node_delta":
      n = { ...node, output: node.output + (e.text as string) };
      break;
    case "node_retry":
      n = { ...node, status: "retrying", error: e.error as string, attempts: closeAttempt(node, ts, "failed", e.error as string) };
      break;
    case "node_succeeded":
      n = { ...node, status: "succeeded", output: e.output as string, error: null, finished_at: ts, attempts: closeAttempt(node, ts, "succeeded") };
      break;
    case "node_failed":
      n = { ...node, status: "failed", error: e.error as string, finished_at: ts, attempts: closeAttempt(node, ts, "failed", e.error as string) };
      break;
    case "node_skipped":
    case "node_cancelled": {
      const status = e.type === "node_skipped" ? "skipped" : "cancelled";
      const reason = (e.reason as string) ?? null;
      n = { ...node, status, error: reason, finished_at: ts, attempts: closeAttempt(node, ts, status, reason) };
      break;
    }
    default:
      return next;
  }
  return { ...next, nodes: { ...state.nodes, [id]: n } };
}

export function applyEvents(state: RunState, events: RunEvent[]): RunState {
  return events.reduce(applyEvent, state);
}

export function wordCount(text: string): number {
  const m = text.match(/\S+/g);
  return m ? m.length : 0;
}

export function describeEvent(e: RunEvent, label: (id: string) => string): string {
  const who = e.node_id ? label(e.node_id) : "";
  switch (e.type) {
    case "run_started":
      return "Run started";
    case "run_finished":
      return `Run ${e.status}${e.error ? `: ${e.error}` : ""}`;
    case "node_started":
      return (e.attempt as number) > 1 ? `${who} started attempt ${e.attempt}` : `${who} started`;
    case "node_retry":
      return `${who} failed (${e.error}); retrying in ${e.delay_s}s`;
    case "node_succeeded":
      return `${who} finished in ${((e.duration_ms as number) / 1000).toFixed(1)}s`;
    case "node_failed":
      return `${who} failed: ${e.error}`;
    case "node_skipped":
      return `${who} skipped: ${e.reason}`;
    case "node_cancelled":
      return `${who} cancelled`;
    default:
      return e.type;
  }
}
