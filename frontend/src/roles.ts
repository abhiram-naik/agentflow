import type { NodeConfig, Role } from "./types";

export interface RoleMeta {
  role: Role;
  name: string;
  blurb: string;
  color: string; // CSS variable name holding the role's accent colour
  icon: string;
}

export const ROLES: RoleMeta[] = [
  { role: "planner", name: "Planner", blurb: "Breaks the task into steps", color: "--c-violet", icon: "planner" },
  { role: "researcher", name: "Researcher", blurb: "Gathers facts and evidence", color: "--c-blue", icon: "researcher" },
  { role: "analyst", name: "Analyst", blurb: "Compares options, recommends", color: "--c-teal", icon: "analyst" },
  { role: "writer", name: "Writer", blurb: "Drafts clear prose", color: "--c-amber", icon: "writer" },
  { role: "critic", name: "Critic", blurb: "Finds gaps and weak spots", color: "--c-rose", icon: "critic" },
  { role: "editor", name: "Editor", blurb: "Polishes the final version", color: "--c-green", icon: "editor" },
  { role: "reviewer", name: "Code reviewer", blurb: "Reviews code for one concern", color: "--c-orange", icon: "reviewer" },
  { role: "coder", name: "Coder", blurb: "Writes code and tests", color: "--c-indigo", icon: "coder" },
  { role: "summarizer", name: "Summarizer", blurb: "Merges inputs into one", color: "--c-pink", icon: "summarizer" },
  { role: "custom", name: "Custom agent", blurb: "Your own instructions", color: "--c-slate", icon: "custom" },
];

export const ROLE_BY_ID: Record<Role, RoleMeta> = Object.fromEntries(ROLES.map((r) => [r.role, r])) as Record<Role, RoleMeta>;

export function defaultConfig(role: Role = "custom"): NodeConfig {
  return { role, instructions: "", timeout_s: 90, max_retries: 2, simulate_failures: 0 };
}
