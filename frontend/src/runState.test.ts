import { describe, expect, it } from "vitest";
import { applyEvent, applyEvents, describeEvent } from "./runState";
import type { RunEvent, RunState } from "./types";

const ev = (seq: number, type: string, data: Record<string, unknown> = {}): RunEvent => ({ seq, type, ts: seq, ...data });

function initial(): RunState {
  const node = { status: "pending" as const, attempt: 0, output: "", error: null, started_at: null, finished_at: null, attempts: [] };
  return {
    id: "run_1",
    workflow_id: null,
    workflow_name: "W",
    spec: { name: "W", description: "", nodes: [], edges: [] },
    input: "x",
    mode: "demo",
    status: "queued",
    error: null,
    created_at: 0,
    started_at: null,
    finished_at: null,
    nodes: { a: { ...node }, b: { ...node } },
    last_seq: 0,
  };
}

describe("applyEvent (mirror of agentflow/state.py)", () => {
  it("streams deltas, resets output on retry, and records attempts", () => {
    const s = applyEvents(initial(), [
      ev(1, "run_started"),
      ev(2, "node_started", { node_id: "a", attempt: 1 }),
      ev(3, "node_delta", { node_id: "a", text: "half" }),
      ev(4, "node_retry", { node_id: "a", attempt: 1, error: "boom", delay_s: 0.5 }),
      ev(5, "node_started", { node_id: "a", attempt: 2 }),
      ev(6, "node_delta", { node_id: "a", text: "Hello " }),
      ev(7, "node_delta", { node_id: "a", text: "world" }),
    ]);
    expect(s.status).toBe("running");
    expect(s.nodes.a.output).toBe("Hello world");
    expect(s.nodes.a.attempts.map((a) => a.status)).toEqual(["failed", "running"]);
    const done = applyEvent(s, ev(8, "node_succeeded", { node_id: "a", output: "Hello world!", duration_ms: 5 }));
    expect(done.nodes.a.status).toBe("succeeded");
    expect(done.nodes.a.output).toBe("Hello world!");
    expect(done.nodes.a.attempts[1].finished_at).toBe(8);
  });

  it("is immutable and touches only the changed node", () => {
    const before = initial();
    const after = applyEvent(before, ev(1, "node_started", { node_id: "a", attempt: 1 }));
    expect(before.nodes.a.status).toBe("pending");
    expect(after.nodes.b).toBe(before.nodes.b);
  });

  it("ignores events already in the snapshot", () => {
    const s = { ...initial(), last_seq: 10 };
    expect(applyEvent(s, ev(5, "run_started"))).toBe(s);
  });

  it("marks skipped nodes and finishes the run", () => {
    const s = applyEvents(initial(), [
      ev(1, "node_skipped", { node_id: "b", reason: 'upstream node "a" failed' }),
      ev(2, "run_finished", { status: "failed", error: "1 node(s) failed: a" }),
    ]);
    expect(s.nodes.b.status).toBe("skipped");
    expect(s.status).toBe("failed");
    expect(s.error).toContain("failed");
  });

  it("describes events for the log", () => {
    const label = (id: string) => id.toUpperCase();
    expect(describeEvent(ev(1, "node_retry", { node_id: "a", error: "429", delay_s: 1.6 }), label)).toBe(
      "A failed (429); retrying in 1.6s",
    );
    expect(describeEvent(ev(2, "node_started", { node_id: "a", attempt: 2 }), label)).toBe("A started attempt 2");
  });
});
