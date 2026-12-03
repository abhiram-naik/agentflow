import { useEffect, useRef, useState } from "react";
import { formatDuration } from "../graph";
import { ROLE_BY_ID } from "../roles";
import { describeEvent, RUN_TERMINAL, wordCount } from "../runState";
import type { RunEvent, RunState, ServerConfig } from "../types";
import { Icon } from "./Icons";
import { Markdown } from "./Markdown";
import { Timeline } from "./Timeline";

interface Props {
  config: ServerConfig | null;
  input: string;
  onInput: (v: string) => void;
  mode: "demo" | "claude";
  onMode: (m: "demo" | "claude") => void;
  accessCode: string;
  onAccessCode: (v: string) => void;
  canRun: boolean;
  starting: boolean;
  startError: string | null;
  onRun: () => void;
  onStop: () => void;
  run: RunState | null;
  log: RunEvent[];
  now: number;
  order: string[];
  selected: string | null;
  onSelect: (id: string | null) => void;
}

const STATUS_ICON: Record<string, string> = {
  succeeded: "check",
  failed: "x",
  skipped: "skip",
  cancelled: "stop",
  retrying: "retry",
};

export function RunPanel(p: Props) {
  const { run } = p;
  const [tab, setTab] = useState<"outputs" | "timeline" | "events">("outputs");
  const running = !!run && !RUN_TERMINAL.has(run.status);
  const liveDisabled = !p.config?.live_enabled;

  return (
    <div className="runpanel">
      <section className="run-form">
        <label className="field-label" htmlFor="wf-input">
          Workflow input
        </label>
        <textarea
          id="wf-input"
          className="input-area"
          value={p.input}
          onChange={(e) => p.onInput(e.target.value)}
          placeholder="What should the agents work on?"
          rows={4}
          disabled={running}
          spellCheck={false}
        />
        <div className="run-controls">
          <div className="segmented" role="radiogroup" aria-label="Mode">
            <button className={p.mode === "demo" ? "on" : ""} onClick={() => p.onMode("demo")} disabled={running}>
              Demo agents
            </button>
            <button
              className={p.mode === "claude" ? "on" : ""}
              onClick={() => p.onMode("claude")}
              disabled={running || liveDisabled}
              title={liveDisabled ? "Live mode needs ANTHROPIC_API_KEY on the server" : `Each agent calls ${p.config?.model}`}
            >
              <Icon name="sparkle" size={13} /> Live (Claude)
            </button>
          </div>
          {running ? (
            <button className="btn danger" onClick={p.onStop}>
              <Icon name="stop" size={14} /> Stop
            </button>
          ) : (
            <button className="btn primary" onClick={p.onRun} disabled={!p.canRun || p.starting || !p.input.trim()}>
              <Icon name="play" size={14} /> {p.starting ? "Starting..." : "Run workflow"}
            </button>
          )}
        </div>
        {p.mode === "claude" && p.config?.live_requires_code && (
          <input
            className="text-input"
            type="password"
            placeholder="Access code for live mode"
            value={p.accessCode}
            onChange={(e) => p.onAccessCode(e.target.value)}
          />
        )}
        {p.mode === "demo" && (
          <p className="hint">
            Demo agents stream scripted, role-specific answers, so this works without an API key. The scheduling,
            parallelism, retries and streaming are all real.
          </p>
        )}
        {p.startError && <div className="banner error">{p.startError}</div>}
      </section>

      {!run && (
        <div className="empty-run">
          <Icon name="flow" size={28} />
          <p>
            Press <b>Run workflow</b> to execute the graph. Nodes light up as they work, parallel branches run at the
            same time, and every agent's output streams in here.
          </p>
        </div>
      )}

      {run && (
        <>
          <RunHeader run={run} now={p.now} />
          <div className="tabs">
            {(["outputs", "timeline", "events"] as const).map((t) => (
              <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>
                {t === "outputs" ? "Outputs" : t === "timeline" ? "Timeline" : `Events (${p.log.length})`}
              </button>
            ))}
          </div>
          <div className="tab-body">
            {tab === "outputs" && <Outputs {...p} run={run} />}
            {tab === "timeline" && <Timeline run={run} now={p.now} order={p.order} />}
            {tab === "events" && <EventLog run={run} log={p.log} />}
          </div>
        </>
      )}
    </div>
  );
}

function RunHeader({ run, now }: { run: RunState; now: number }) {
  const agents = run.spec.nodes.filter((n) => n.kind === "agent");
  const done = agents.filter((n) => run.nodes[n.id]?.status === "succeeded").length;
  const retries = agents.reduce((acc, n) => acc + Math.max(0, (run.nodes[n.id]?.attempts.length ?? 0) - 1), 0);
  const start = run.started_at ?? run.created_at;
  const elapsed = (run.finished_at ?? now) - start;
  return (
    <div className="run-header">
      <div className="run-stats">
        <span className={`pill pill-${run.status} big`}>{run.status}</span>
        <span className="stat">
          <Icon name="clock" size={13} /> {formatDuration(Math.max(0, elapsed))}
        </span>
        <span className="stat">
          <Icon name="check" size={13} /> {done}/{agents.length} agents
        </span>
        <span className="stat">
          <Icon name="retry" size={13} /> {retries} {retries === 1 ? "retry" : "retries"}
        </span>
        <span className="stat mode">{run.mode === "claude" ? "Live" : "Demo"}</span>
      </div>
      {run.error && <div className={`banner ${run.status === "cancelled" ? "info" : "error"}`}>{run.error}</div>}
    </div>
  );
}

function Outputs({ run, order, selected, onSelect }: Props & { run: RunState }) {
  const nodes = order.map((id) => run.spec.nodes.find((n) => n.id === id)!).filter(Boolean);
  const finals = nodes.filter((n) => n.kind === "output" && run.nodes[n.id]?.status === "succeeded");
  const agents = nodes.filter((n) => n.kind === "agent");
  const refs = useRef<Record<string, HTMLDivElement | null>>({});

  useEffect(() => {
    if (selected) refs.current[selected]?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [selected]);

  return (
    <div className="outputs">
      {finals.map((n) => (
        <div key={n.id} className="final-card">
          <div className="final-head">
            <span>
              <Icon name="output" size={14} /> {n.label}
            </span>
            <CopyButton text={run.nodes[n.id].output} />
          </div>
          <Markdown text={run.nodes[n.id].output} />
        </div>
      ))}
      <div className="agent-list">
        {agents.map((n) => {
          const s = run.nodes[n.id];
          const meta = ROLE_BY_ID[n.config.role] ?? ROLE_BY_ID.custom;
          const live = s.status === "running";
          const open = selected === n.id || live || (s.status === "retrying" && !!s.output);
          const dur = s.started_at && s.finished_at ? formatDuration(s.finished_at - s.started_at) : null;
          return (
            <div
              key={n.id}
              ref={(el) => {
                refs.current[n.id] = el;
              }}
              className={`agent-out ${open ? "open" : ""} status-${s.status}`}
              style={{ ["--role" as string]: `var(${meta.color})` }}
            >
              <button className="agent-out-head" onClick={() => onSelect(selected === n.id ? null : n.id)}>
                <span className={`status-ico s-${s.status}`}>
                  {live ? <span className="spinner" /> : <Icon name={STATUS_ICON[s.status] ?? "clock"} size={12} />}
                </span>
                <span className="agent-out-label">{n.label}</span>
                <span className="agent-out-meta">
                  {s.attempts.length > 1 && <span className="chip warn">{s.attempts.length} attempts</span>}
                  {live ? `${wordCount(s.output)} words` : dur ?? s.status}
                </span>
                <Icon name="chevron" size={14} className="chev" />
              </button>
              {open && (
                <div className="agent-out-body">
                  {s.attempts
                    .filter((a) => a.status === "failed" && a.error)
                    .map((a) => (
                      <div key={a.attempt} className="attempt-err">
                        <Icon name="retry" size={12} /> Attempt {a.attempt}: {a.error}
                      </div>
                    ))}
                  {s.output ? (
                    <Markdown text={s.output} streaming={live} />
                  ) : (
                    <p className="muted small">
                      {s.status === "pending"
                        ? "Waiting for upstream agents."
                        : s.status === "skipped"
                          ? s.error
                          : s.status === "failed"
                            ? s.error
                            : "No output."}
                    </p>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function EventLog({ run, log }: { run: RunState; log: RunEvent[] }) {
  const label = (id: string) => run.spec.nodes.find((n) => n.id === id)?.label ?? id;
  const start = run.started_at ?? run.created_at;
  if (!log.length) return <p className="muted small pad">No events yet.</p>;
  return (
    <ol className="event-log">
      {log.map((e) => (
        <li key={e.seq} className={`ev ev-${e.type}`}>
          <span className="ev-time">+{Math.max(0, e.ts - start).toFixed(2)}s</span>
          <span className="ev-seq">#{e.seq}</span>
          <span className="ev-text">{describeEvent(e, label)}</span>
        </li>
      ))}
    </ol>
  );
}

function CopyButton({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      className="icon-btn"
      title="Copy"
      onClick={() => {
        navigator.clipboard?.writeText(text).then(() => {
          setDone(true);
          setTimeout(() => setDone(false), 1200);
        });
      }}
    >
      <Icon name={done ? "check" : "copy"} size={14} />
    </button>
  );
}
