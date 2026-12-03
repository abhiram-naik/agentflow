import { formatDuration } from "../graph";
import { ROLE_BY_ID } from "../roles";
import type { RunState } from "../types";

/** Gantt chart of every attempt: parallel branches show up as overlapping bars. */
export function Timeline({ run, now, order }: { run: RunState; now: number; order: string[] }) {
  const start = run.started_at ?? run.created_at;
  const end = run.finished_at ?? now;
  const total = Math.max(1, end - start);
  const ticks = niceTicks(total);
  const agents = order
    .map((id) => run.spec.nodes.find((n) => n.id === id)!)
    .filter((n) => n && n.kind === "agent");

  return (
    <div className="timeline">
      <div className="tl-axis">
        <div className="tl-name" />
        <div className="tl-track">
          {ticks.map((t) => (
            <span key={t} className="tl-tick" style={{ left: `${(t / total) * 100}%` }}>
              {t === 0 ? "0s" : formatDuration(t)}
            </span>
          ))}
        </div>
      </div>
      {agents.map((n) => {
        const s = run.nodes[n.id];
        const color = `var(${ROLE_BY_ID[n.config.role]?.color ?? "--c-slate"})`;
        return (
          <div key={n.id} className="tl-row">
            <div className="tl-name" title={n.label}>
              <span className="tl-swatch" style={{ background: color }} />
              {n.label}
            </div>
            <div className="tl-track">
              {ticks.map((t) => (
                <span key={t} className="tl-grid" style={{ left: `${(t / total) * 100}%` }} />
              ))}
              {s.attempts.map((a) => {
                const from = a.started_at - start;
                const to = (a.finished_at ?? now) - start;
                return (
                  <span
                    key={a.attempt}
                    className={`tl-bar tl-${a.status}`}
                    style={{
                      left: `${(from / total) * 100}%`,
                      width: `max(3px, ${((to - from) / total) * 100}%)`,
                      ["--bar" as string]: color,
                    }}
                    title={`Attempt ${a.attempt}: ${a.status}${a.error ? ` (${a.error})` : ""}, ${formatDuration(to - from)}`}
                  />
                );
              })}
              {s.status === "skipped" && <span className="tl-note">skipped</span>}
            </div>
          </div>
        );
      })}
      <div className="tl-legend">
        <span>
          <i className="tl-key ok" /> succeeded
        </span>
        <span>
          <i className="tl-key failed" /> failed attempt
        </span>
        <span>
          <i className="tl-key running" /> running
        </span>
        <span className="muted">Overlapping bars ran in parallel.</span>
      </div>
    </div>
  );
}

function niceTicks(total: number): number[] {
  const steps = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300];
  const step = steps.find((s) => total / s <= 6) ?? 600;
  const out: number[] = [];
  for (let t = 0; t <= total + 1e-9; t += step) out.push(Math.round(t * 10) / 10);
  return out;
}
