import type { RunState, RunSummary, SavedWorkflow, ServerConfig, Template, Validation, WorkflowSpec } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public details: string[] = [],
  ) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: init?.body ? { "Content-Type": "application/json" } : undefined,
  });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = body?.detail;
    if (detail && typeof detail === "object" && "errors" in detail)
      throw new ApiError(detail.message, res.status, detail.errors as string[]);
    const msg = typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d) => d.msg).join("; ") : res.statusText;
    throw new ApiError(msg || `Request failed (${res.status})`, res.status);
  }
  return body as T;
}

const json = (method: string, data: unknown): RequestInit => ({ method, body: JSON.stringify(data) });

export const api = {
  config: () => call<ServerConfig>("/api/config"),
  templates: () => call<Template[]>("/api/templates"),
  validate: (spec: WorkflowSpec) => call<Validation>("/api/workflows/validate", json("POST", spec)),
  workflows: () => call<SavedWorkflow[]>("/api/workflows"),
  createWorkflow: (spec: WorkflowSpec) => call<SavedWorkflow>("/api/workflows", json("POST", spec)),
  updateWorkflow: (id: string, spec: WorkflowSpec) => call<SavedWorkflow>(`/api/workflows/${id}`, json("PUT", spec)),
  deleteWorkflow: (id: string) => call<void>(`/api/workflows/${id}`, { method: "DELETE" }),
  startRun: (body: { spec: WorkflowSpec; input: string; mode: "demo" | "claude"; workflow_id?: string | null; access_code?: string }) =>
    call<RunState>("/api/runs", json("POST", body)),
  run: (id: string) => call<RunState>(`/api/runs/${id}`),
  runs: (limit = 40) => call<RunSummary[]>(`/api/runs?limit=${limit}`),
  cancel: (id: string) => call<{ cancelled: boolean }>(`/api/runs/${id}/cancel`, { method: "POST" }),
  eventsUrl: (id: string, after = 0) => `/api/runs/${id}/events?after=${after}`,
};
