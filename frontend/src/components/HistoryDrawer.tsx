import { useEffect, useState } from "react";
import { api } from "../api";
import { formatDuration, timeAgo } from "../graph";
import type { RunSummary } from "../types";
import { Icon } from "./Icons";

export function HistoryDrawer({ onClose, onOpen, activeRun }: { onClose: () => void; onOpen: (id: string) => void; activeRun: string | null }) {
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.runs().then(setRuns, (e: Error) => setError(e.message));
  }, []);

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()} aria-label="Run history">
        <div className="drawer-head">
          <div>
            <div className="drawer-title">Run history</div>
            <div className="drawer-sub">Every run is saved in SQLite with its full event log.</div>
          </div>
          <button className="icon-btn" onClick={onClose} title="Close">
            <Icon name="x" size={16} />
          </button>
        </div>
        {error && <div className="banner error">{error}</div>}
        {!runs && !error && <p className="muted pad">Loading...</p>}
        {runs?.length === 0 && <p className="muted pad">No runs yet. Run a workflow and it shows up here.</p>}
        <ul className="history">
          {runs?.map((r) => {
            const dur = r.started_at && r.finished_at ? formatDuration(r.finished_at - r.started_at) : "-";
            return (
              <li key={r.id}>
                <button className={`hist-item${activeRun === r.id ? " on" : ""}`} onClick={() => onOpen(r.id)}>
                  <div className="hist-top">
                    <span className={`pill pill-${r.status}`}>{r.status}</span>
                    <span className="hist-name">{r.workflow_name}</span>
                    <span className="hist-time">{timeAgo(r.created_at)}</span>
                  </div>
                  <div className="hist-input">{r.input}</div>
                  <div className="hist-meta">
                    <span>
                      <Icon name="check" size={12} /> {r.agents_succeeded}/{r.agents} agents
                    </span>
                    <span>
                      <Icon name="clock" size={12} /> {dur}
                    </span>
                    <span>
                      <Icon name="retry" size={12} /> {r.retries}
                    </span>
                    <span className="hist-mode">{r.mode === "claude" ? "Live" : "Demo"}</span>
                  </div>
                </button>
              </li>
            );
          })}
        </ul>
      </aside>
    </div>
  );
}
