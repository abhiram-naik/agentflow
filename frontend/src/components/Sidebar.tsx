import { timeAgo } from "../graph";
import { ROLES } from "../roles";
import type { SavedWorkflow, Template } from "../types";
import { Icon } from "./Icons";

export const DRAG_TYPE = "application/agentflow-node";

interface Props {
  templates: Template[];
  saved: SavedWorkflow[];
  activeTemplate: string | null;
  activeSaved: string | null;
  locked: boolean;
  onTemplate: (t: Template) => void;
  onSaved: (w: SavedWorkflow) => void;
  onDeleteSaved: (w: SavedWorkflow) => void;
  onAdd: (kind: "agent" | "output", role?: string) => void;
}

export function Sidebar(p: Props) {
  const drag = (e: React.DragEvent, payload: object) => {
    e.dataTransfer.setData(DRAG_TYPE, JSON.stringify(payload));
    e.dataTransfer.effectAllowed = "move";
  };
  return (
    <aside className="sidebar">
      <div className="side-section">
        <div className="side-title">Templates</div>
        {p.templates.map((t) => (
          <button
            key={t.id}
            className={`tpl${p.activeTemplate === t.id ? " on" : ""}`}
            onClick={() => p.onTemplate(t)}
            disabled={p.locked}
          >
            <span className="tpl-icon">
              <Icon name={t.icon} size={15} />
            </span>
            <span>
              <span className="tpl-name">{t.name}</span>
              <span className="tpl-tag">{t.tagline}</span>
            </span>
          </button>
        ))}
      </div>

      <div className="side-section">
        <div className="side-title">
          Agents <span className="side-sub">drag onto the canvas</span>
        </div>
        <div className="palette">
          {ROLES.map((r) => (
            <div
              key={r.role}
              className={`pal-item${p.locked ? " disabled" : ""}`}
              draggable={!p.locked}
              onDragStart={(e) => drag(e, { kind: "agent", role: r.role })}
              onDoubleClick={() => !p.locked && p.onAdd("agent", r.role)}
              style={{ ["--role" as string]: `var(${r.color})` }}
              title={`${r.blurb}. Drag onto the canvas, or double-click to add.`}
            >
              <span className="pal-icon">
                <Icon name={r.icon} size={14} />
              </span>
              <span className="pal-name">{r.name}</span>
            </div>
          ))}
          <div
            className={`pal-item io${p.locked ? " disabled" : ""}`}
            draggable={!p.locked}
            onDragStart={(e) => drag(e, { kind: "output" })}
            onDoubleClick={() => !p.locked && p.onAdd("output")}
            title="Output node: collects a final result"
          >
            <span className="pal-icon">
              <Icon name="output" size={14} />
            </span>
            <span className="pal-name">Output</span>
          </div>
        </div>
      </div>

      <div className="side-section grow">
        <div className="side-title">My workflows</div>
        {p.saved.length === 0 && <p className="side-empty">Saved workflows appear here.</p>}
        {p.saved.map((w) => (
          <div key={w.id} className={`saved${p.activeSaved === w.id ? " on" : ""}`}>
            <button className="saved-open" onClick={() => p.onSaved(w)} disabled={p.locked}>
              <Icon name="folder" size={14} />
              <span className="saved-name">{w.name}</span>
              <span className="saved-time">{timeAgo(w.updated_at)}</span>
            </button>
            <button className="icon-btn" title="Delete" onClick={() => p.onDeleteSaved(w)} disabled={p.locked}>
              <Icon name="trash" size={13} />
            </button>
          </div>
        ))}
      </div>
    </aside>
  );
}
