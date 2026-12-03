export type NodeKind = "input" | "agent" | "output";
export type Role =
  | "planner"
  | "researcher"
  | "analyst"
  | "writer"
  | "critic"
  | "editor"
  | "reviewer"
  | "coder"
  | "summarizer"
  | "custom";

export interface NodeConfig {
  role: Role;
  instructions: string;
  timeout_s: number;
  max_retries: number;
  simulate_failures: number;
}

export interface SpecNode {
  id: string;
  kind: NodeKind;
  label: string;
  config: NodeConfig;
  position: { x: number; y: number };
}

export interface SpecEdge {
  source: string;
  target: string;
}

export interface WorkflowSpec {
  name: string;
  description: string;
  nodes: SpecNode[];
  edges: SpecEdge[];
}

export interface Template {
  id: string;
  name: string;
  tagline: string;
  icon: string;
  default_input: string;
  spec: WorkflowSpec;
}

export interface SavedWorkflow {
  id: string;
  name: string;
  description: string;
  spec: WorkflowSpec;
  updated_at: number;
}

export type RunStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled" | "interrupted";
export type NodeStatus = "pending" | "running" | "retrying" | "succeeded" | "failed" | "skipped" | "cancelled";

export interface Attempt {
  attempt: number;
  started_at: number;
  finished_at: number | null;
  status: string;
  error: string | null;
}

export interface NodeState {
  status: NodeStatus;
  attempt: number;
  output: string;
  error: string | null;
  started_at: number | null;
  finished_at: number | null;
  attempts: Attempt[];
}

export interface RunState {
  id: string;
  workflow_id: string | null;
  workflow_name: string;
  spec: WorkflowSpec;
  input: string;
  mode: "demo" | "claude";
  status: RunStatus;
  error: string | null;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  nodes: Record<string, NodeState>;
  last_seq: number;
}

export interface RunEvent {
  seq: number;
  type: string;
  ts: number;
  node_id?: string;
  [key: string]: unknown;
}

export interface RunSummary {
  id: string;
  workflow_id: string | null;
  workflow_name: string;
  input: string;
  mode: "demo" | "claude";
  status: RunStatus;
  error: string | null;
  created_at: number;
  started_at: number | null;
  finished_at: number | null;
  agents: number;
  agents_succeeded: number;
  retries: number;
}

export interface ServerConfig {
  live_enabled: boolean;
  live_requires_code: boolean;
  model: string;
  max_nodes: number;
  max_parallel_nodes: number;
  version: string;
}

export interface Validation {
  valid: boolean;
  errors: string[];
  order: string[];
  stages: string[][];
}
