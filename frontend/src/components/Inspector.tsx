import { ROLES, ROLE_BY_ID } from "../roles";
import type { NodeConfig, Role, SpecNode, Validation, WorkflowSpec } from "../types";
import { Icon } from "./Icons";

interface Props {
  spec: WorkflowSpec;
  node: SpecNode | null;
  validation: Validation | null;
  locked: boolean;
  onNode: (id: string, patch: { label?: string; config?: Partial<NodeConfig> }) => void;
  onDelete: (id: string) => void;
  onSpecMeta: (patch: { name?: string; description?: string }) => void;
  onSelect: (id: string) => void;
}

export function Inspector({ spec, node, validation, locked, onNode, onDelete, onSpecMeta, onSelect }: Props) {
  if (!node) return <WorkflowOverview spec={spec} validation={validation} onSpecMeta={onSpecMeta} onSelect={onSelect} />;
  const meta = ROLE_BY_ID[node.config.role] ?? ROLE_BY_ID.custom;
  const isAgent = node.kind === "agent";
  const set = (config: Partial<NodeConfig>) => onNode(node.id, { config });

  return (
    <div className="inspector">
      <div className="insp-title" style={{ ["--role" as string]: `var(${isAgent ? meta.color : "--c-slate"})` }}>
        <span className="fnode-icon">
          <Icon name={isAgent ? meta.icon : node.kind} size={16} />
        </span>
        <div>
          <div className="insp-kind">{isAgent ? meta.name : node.kind === "input" ? "Input node" : "Output node"}</div>
          <div className="insp-id">id: {node.id}</div>
        </div>
      </div>
      {locked && <div className="banner info">Stop the run to edit the workflow.</div>}
      <fieldset disabled={locked}>
        <label className="field-label">Name</label>
        <input
          className="text-input"
          value={node.label}
          maxLength={60}
          onChange={(e) => onNode(node.id, { label: e.target.value })}
        />

        {node.kind === "input" && (
          <p className="hint">The text you type in the Run panel enters the workflow here and is given to every agent.</p>
        )}
        {node.kind === "output" && (
          <p className="hint">Collects the final answer. With several inputs, their outputs are combined under headings.</p>
        )}

        {isAgent && (
          <>
            <label className="field-label">Role</label>
            <div className="role-grid">
              {ROLES.map((r) => (
                <button
                  key={r.role}
                  type="button"
                  className={`role-chip${node.config.role === r.role ? " on" : ""}`}
                  style={{ ["--role" as string]: `var(${r.color})` }}
                  onClick={() => set({ role: r.role as Role })}
                  title={r.blurb}
                >
                  <Icon name={r.icon} size={13} /> {r.name}
                </button>
              ))}
            </div>

            <label className="field-label">Instructions</label>
            <textarea
              className="input-area"
              rows={5}
              maxLength={4000}
              placeholder={`Extra instructions for this ${meta.name.toLowerCase()} (optional)`}
              value={node.config.instructions}
              onChange={(e) => set({ instructions: e.target.value })}
            />

            <div className="field-row">
              <div>
                <label className="field-label">Timeout per attempt (s)</label>
                <input
                  className="text-input"
                  type="number"
                  min={1}
                  max={600}
                  value={node.config.timeout_s}
                  onChange={(e) => set({ timeout_s: clamp(+e.target.value, 1, 600) })}
                />
              </div>
              <div>
                <label className="field-label">Max retries</label>
                <input
                  className="text-input"
                  type="number"
                  min={0}
                  max={5}
                  value={node.config.max_retries}
                  onChange={(e) => set({ max_retries: clamp(+e.target.value, 0, 5) })}
                />
              </div>
            </div>
            <label className="field-label">Simulated failures (demo mode)</label>
            <input
              className="text-input"
              type="number"
              min={0}
              max={10}
              value={node.config.simulate_failures}
              onChange={(e) => set({ simulate_failures: clamp(+e.target.value, 0, 10) })}
            />
            <p className="hint">
              The first N attempts fail part-way, so you can watch retries with exponential backoff, and see what gets
              skipped when retries run out.
            </p>
          </>
        )}
        {node.kind !== "input" && (
          <button type="button" className="btn ghost danger-text" onClick={() => onDelete(node.id)}>
            <Icon name="trash" size={14} /> Delete node
          </button>
        )}
      </fieldset>
    </div>
  );
}

function WorkflowOverview({
  spec,
  validation,
  onSpecMeta,
  onSelect,
}: {
  spec: WorkflowSpec;
  validation: Validation | null;
  onSpecMeta: Props["onSpecMeta"];
  onSelect: (id: string) => void;
}) {
  const label = (id: string) => spec.nodes.find((n) => n.id === id)?.label ?? id;
  return (
    <div className="inspector">
      <label className="field-label">Workflow name</label>
      <input
        className="text-input"
        value={spec.name}
        maxLength={80}
        onChange={(e) => onSpecMeta({ name: e.target.value })}
      />
      <label className="field-label">Description</label>
      <textarea
        className="input-area"
        rows={3}
        maxLength={500}
        value={spec.description}
        onChange={(e) => onSpecMeta({ description: e.target.value })}
      />

      <div className="section-title">
        Execution plan
        {validation && (
          <span className={`pill ${validation.valid ? "pill-succeeded" : "pill-failed"}`}>
            {validation.valid ? "valid DAG" : "invalid"}
          </span>
        )}
      </div>
      {validation && !validation.valid && (
        <ul className="errors">
          {validation.errors.map((e) => (
            <li key={e}>
              <Icon name="alert" size={13} /> {e}
            </li>
          ))}
        </ul>
      )}
      {validation?.valid && (
        <ol className="stages">
          {validation.stages.map((stage, i) => (
            <li key={i}>
              <span className="stage-no">{i + 1}</span>
              <div className="stage-nodes">
                {stage.map((id) => (
                  <button key={id} className="stage-node" onClick={() => onSelect(id)}>
                    {label(id)}
                  </button>
                ))}
                {stage.length > 1 && <span className="chip">parallel</span>}
              </div>
            </li>
          ))}
        </ol>
      )}
      <p className="hint">
        Nodes in the same stage have no dependency on each other, so they run at the same time. The scheduler starts a
        node as soon as all of its inputs are done, not when the whole stage is.
      </p>
      <p className="hint">Click a node to edit it. Drag from a node's right edge to another node to connect them.</p>
    </div>
  );
}

function clamp(v: number, lo: number, hi: number) {
  return Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : lo;
}
