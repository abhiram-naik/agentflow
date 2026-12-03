import { describe, expect, it } from "vitest";
import { autoLayout, canConnect, formatDuration, stagesOf, wouldCreateCycle } from "./graph";
import { defaultConfig } from "./roles";
import type { SpecNode, WorkflowSpec } from "./types";

const n = (id: string, kind: SpecNode["kind"] = "agent"): SpecNode => ({
  id,
  kind,
  label: id,
  config: defaultConfig(),
  position: { x: 0, y: 0 },
});
const nodes = [n("in", "input"), n("a"), n("b"), n("c"), n("out", "output")];
const edges = [
  { source: "in", target: "a" },
  { source: "in", target: "b" },
  { source: "a", target: "c" },
  { source: "b", target: "c" },
  { source: "c", target: "out" },
];

describe("graph helpers", () => {
  it("detects connections that would create a cycle", () => {
    expect(wouldCreateCycle(edges, "c", "a")).toBe(true);
    expect(wouldCreateCycle(edges, "a", "a")).toBe(true);
    expect(wouldCreateCycle(edges, "a", "b")).toBe(false);
  });

  it("enforces direction rules and blocks duplicates", () => {
    expect(canConnect(nodes, edges, "out", "a")).toBe(false); // nothing leaves an output
    expect(canConnect(nodes, edges, "a", "in")).toBe(false); // nothing enters the input
    expect(canConnect(nodes, edges, "in", "a")).toBe(false); // duplicate
    expect(canConnect(nodes, edges, "a", "b")).toBe(true);
  });

  it("groups nodes into parallel stages by longest path", () => {
    expect(stagesOf(nodes, edges)).toEqual([["in"], ["a", "b"], ["c"], ["out"]]);
    expect(stagesOf(nodes, [...edges, { source: "a", target: "b" }])).toEqual([["in"], ["a"], ["b"], ["c"], ["out"]]);
  });

  it("lays nodes out left to right by stage", () => {
    const spec: WorkflowSpec = { name: "x", description: "", nodes, edges };
    const pos = Object.fromEntries(autoLayout(spec, 100, 50).nodes.map((x) => [x.id, x.position]));
    expect(pos.in.x).toBe(0);
    expect(pos.a.x).toBe(100);
    expect(pos.b.x).toBe(100);
    expect(pos.a.y).not.toBe(pos.b.y);
    expect(pos.out.x).toBe(300);
  });

  it("formats durations", () => {
    expect(formatDuration(3.21)).toBe("3.2s");
    expect(formatDuration(75)).toBe("1m 15s");
  });
});
