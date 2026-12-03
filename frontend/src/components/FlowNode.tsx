import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { memo } from "react";
import { formatDuration } from "../graph";
import { ROLE_BY_ID } from "../roles";
import { useRunContext } from "../runContext";
import { wordCount } from "../runState";
import type { NodeState, SpecNode } from "../types";
import { Icon } from "./Icons";

export type FlowNodeData = Omit<SpecNode, "id" | "position">;
export type FlowNodeType = Node<FlowNodeData, "agent" | "io">;

const STATUS_TEXT: Record<string, string> = {
  pending: "Waiting",
  running: "Working",
  retrying: "Retrying",
  succeeded: "Done",
  failed: "Failed",
  skipped: "Skipped",
  cancelled: "Cancelled",
};

function statusLine(s: NodeState, maxAttempts: number, now: number): string {
  const elapsed = s.started_at ? (s.finished_at ?? now) - s.started_at : 0;
  switch (s.status) {
    case "running":
      return `${s.attempt > 1 ? `Attempt ${s.attempt}/${maxAttempts} · ` : ""}${wordCount(s.output)} words · ${formatDuration(elapsed)}`;
    case "retrying":
      return `Attempt ${s.attempt}/${maxAttempts} failed, backing off`;
    case "succeeded":
      return `${formatDuration(elapsed)}${s.attempts.length > 1 ? ` · ${s.attempts.length} attempts` : ""} · ${wordCount(s.output)} words`;
    case "failed":
      return s.error ?? "Failed";
    case "skipped":
      return "Upstream failed";
    case "cancelled":
      return "Stopped";
    default:
      return "Waiting for inputs";
  }
}

function AgentNodeImpl({ id, data, selected }: NodeProps<FlowNodeType>) {
  const { run, now } = useRunContext();
  const meta = ROLE_BY_ID[data.config.role] ?? ROLE_BY_ID.custom;
  const state = run?.nodes[id];
  const status = state?.status ?? "idle";
  return (
    <div
      className={`fnode agent status-${status}${selected ? " selected" : ""}`}
      style={{ ["--role" as string]: `var(${meta.color})` }}
    >
      <Handle type="target" position={Position.Left} />
      <div className="fnode-head">
        <span className="fnode-icon">
          <Icon name={meta.icon} size={16} />
        </span>
        <div className="fnode-titles">
          <div className="fnode-label" title={data.label}>
            {data.label}
          </div>
          <div className="fnode-role">
            <span>{meta.name}</span>
            {state && <span className={`pill pill-${status}`}>{STATUS_TEXT[status]}</span>}
          </div>
        </div>
      </div>
      {state ? (
        <div className="fnode-foot" title={state.error ?? undefined}>
          {(status === "running" || status === "retrying") && <span className="spinner" />}
          <span className="fnode-status">{statusLine(state, data.config.max_retries + 1, now)}</span>
        </div>
      ) : (
        <div className="fnode-foot muted">
          <Icon name="retry" size={12} /> {data.config.max_retries} retries · <Icon name="clock" size={12} />{" "}
          {data.config.timeout_s}s
          {data.config.simulate_failures > 0 && <span className="flaky">flaky ×{data.config.simulate_failures}</span>}
        </div>
      )}
      {status === "running" && <div className="fnode-progress" />}
      <Handle type="source" position={Position.Right} />
    </div>
  );
}

function IoNodeImpl({ id, data, selected }: NodeProps<FlowNodeType>) {
  const { run } = useRunContext();
  const status = run?.nodes[id]?.status ?? "idle";
  const isInput = data.kind === "input";
  return (
    <div className={`fnode io ${data.kind} status-${status}${selected ? " selected" : ""}`}>
      {!isInput && <Handle type="target" position={Position.Left} />}
      <span className="fnode-icon">
        <Icon name={isInput ? "input" : "output"} size={15} />
      </span>
      <div className="fnode-titles">
        <div className="fnode-kind">{isInput ? "Input" : "Output"}</div>
        <div className="fnode-label">{data.label}</div>
      </div>
      {status !== "idle" && status !== "pending" && (
        <span className={`dot dot-${status}`} title={STATUS_TEXT[status]} />
      )}
      {isInput && <Handle type="source" position={Position.Right} />}
    </div>
  );
}

export const AgentNode = memo(AgentNodeImpl);
export const IoNode = memo(IoNodeImpl);
export const nodeTypes = { agent: AgentNode, io: IoNode };
