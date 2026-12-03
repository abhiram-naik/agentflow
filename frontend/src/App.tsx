import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  addEdge,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Connection,
  type Edge,
  type EdgeChange,
  type NodeChange,
} from "@xyflow/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "./api";
import { nodeTypes, type FlowNodeType } from "./components/FlowNode";
import { HistoryDrawer } from "./components/HistoryDrawer";
import { Icon } from "./components/Icons";
import { Inspector } from "./components/Inspector";
import { RunPanel } from "./components/RunPanel";
import { DRAG_TYPE, Sidebar } from "./components/Sidebar";
import { autoLayout, canConnect, newNodeId, stagesOf } from "./graph";
import { defaultConfig, ROLE_BY_ID } from "./roles";
import { RunContext } from "./runContext";
import { RUN_TERMINAL } from "./runState";
import type { NodeConfig, Role, SavedWorkflow, ServerConfig, SpecNode, Template, Validation, WorkflowSpec } from "./types";
import { useNow, useRun } from "./useRun";

const REPO_URL = "https://github.com/abhiram-naik/agentflow";

function toFlow(spec: WorkflowSpec): { nodes: FlowNodeType[]; edges: Edge[] } {
  return {
    nodes: spec.nodes.map((n) => ({
      id: n.id,
      type: n.kind === "agent" ? "agent" : "io",
      position: n.position,
      data: { kind: n.kind, label: n.label, config: n.config },
      deletable: n.kind !== "input",
    })),
    edges: spec.edges.map((e) => ({ id: `${e.source}->${e.target}`, source: e.source, target: e.target })),
  };
}

function toSpec(nodes: FlowNodeType[], edges: Edge[], meta: { name: string; description: string }): WorkflowSpec {
  return {
    ...meta,
    nodes: nodes.map((n) => ({
      id: n.id,
      kind: n.data.kind,
      label: n.data.label,
      config: n.data.config,
      position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
    })),
    edges: edges.map((e) => ({ source: e.source, target: e.target })),
  };
}

function Editor() {
  const flow = useReactFlow();
  const [nodes, setNodes, onNodesChangeBase] = useNodesState<FlowNodeType>([]);
  const [edges, setEdges, onEdgesChangeBase] = useEdgesState<Edge>([]);
  const [meta, setMeta] = useState({ name: "Untitled workflow", description: "" });
  const [config, setConfig] = useState<ServerConfig | null>(null);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [saved, setSaved] = useState<SavedWorkflow[]>([]);
  const [activeTemplate, setActiveTemplate] = useState<string | null>(null);
  const [workflowId, setWorkflowId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [mode, setMode] = useState<"demo" | "claude">("demo");
  const [accessCode, setAccessCode] = useState("");
  const [runId, setRunId] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [validation, setValidation] = useState<Validation | null>(null);
  const [tab, setTab] = useState<"run" | "inspect">("run");
  const [historyOpen, setHistoryOpen] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const toastTimer = useRef<number>(0);

  const { run, log, error: runError } = useRun(runId);
  const running = !!run && !RUN_TERMINAL.has(run.status);
  const now = useNow(running);

  const spec = useMemo(() => toSpec(nodes, edges, meta), [nodes, edges, meta]);
  const selectedNode: SpecNode | null = useMemo(() => {
    const n = nodes.find((x) => x.selected);
    return n ? spec.nodes.find((s) => s.id === n.id) ?? null : null;
  }, [nodes, spec]);
  const order = useMemo(
    () => (validation?.valid ? validation.order : stagesOf(spec.nodes, spec.edges).flat()),
    [validation, spec],
  );

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.clearTimeout(toastTimer.current);
    toastTimer.current = window.setTimeout(() => setToast(null), 2600);
  }, []);

  const load = useCallback(
    (s: WorkflowSpec, opts: { input?: string; template?: string | null; workflowId?: string | null; runId?: string | null }) => {
      const f = toFlow(s);
      setNodes(f.nodes);
      setEdges(f.edges);
      setMeta({ name: s.name, description: s.description });
      if (opts.input !== undefined) setInput(opts.input);
      setActiveTemplate(opts.template ?? null);
      setWorkflowId(opts.workflowId ?? null);
      setRunId(opts.runId ?? null);
      setStartError(null);
      setTimeout(() => flow.fitView({ padding: 0.12, duration: 300, maxZoom: 1.1 }), 30);
    },
    [flow, setNodes, setEdges],
  );

  // ----- initial data -----
  useEffect(() => {
    api.config().then(setConfig, () => undefined);
    api.workflows().then(setSaved, () => undefined);
    const fromUrl = new URLSearchParams(window.location.search).get("run");
    api.templates().then((ts) => {
      setTemplates(ts);
      if (fromUrl) {
        api.run(fromUrl).then(
          (r) => load(r.spec, { input: r.input, runId: r.id, workflowId: r.workflow_id }),
          () => load(ts[0].spec, { input: ts[0].default_input, template: ts[0].id }),
        );
      } else if (ts[0]) {
        load(ts[0].spec, { input: ts[0].default_input, template: ts[0].id });
      }
    });
  }, [load]);

  // Keep ?run=<id> in the URL so a run can be shared or reopened.
  useEffect(() => {
    const url = new URL(window.location.href);
    if (runId) url.searchParams.set("run", runId);
    else url.searchParams.delete("run");
    window.history.replaceState(null, "", url);
  }, [runId]);

  // ----- server-side validation (debounced) -----
  const structureKey = useMemo(
    () => JSON.stringify([spec.nodes.map((n) => [n.id, n.kind, n.label]), spec.edges]),
    [spec],
  );
  useEffect(() => {
    if (!spec.nodes.length) return;
    const t = setTimeout(() => {
      api.validate(spec).then(setValidation, () => setValidation(null));
    }, 250);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [structureKey]);

  // ----- editing -----
  const clearRunIfStructural = useCallback(
    (changes: { type: string }[]) => {
      if (runId && !running && changes.some((c) => c.type === "remove" || c.type === "add")) setRunId(null);
    },
    [runId, running],
  );
  const onNodesChange = useCallback(
    (changes: NodeChange<FlowNodeType>[]) => {
      clearRunIfStructural(changes);
      onNodesChangeBase(changes);
    },
    [clearRunIfStructural, onNodesChangeBase],
  );
  const onEdgesChange = useCallback(
    (changes: EdgeChange<Edge>[]) => {
      clearRunIfStructural(changes);
      onEdgesChangeBase(changes);
    },
    [clearRunIfStructural, onEdgesChangeBase],
  );
  const onConnect = useCallback(
    (c: Connection) => {
      if (runId) setRunId(null);
      setEdges((es) => addEdge({ ...c, id: `${c.source}->${c.target}` }, es));
    },
    [runId, setEdges],
  );
  const isValidConnection = useCallback(
    (c: Connection | Edge) => canConnect(spec.nodes, spec.edges, c.source, c.target),
    [spec],
  );

  const addNode = useCallback(
    (kind: "agent" | "output", role: string | undefined, position?: { x: number; y: number }) => {
      const r = (role ?? "custom") as Role;
      const base = kind === "output" ? "Output" : ROLE_BY_ID[r].name;
      const labels = new Set(nodes.map((n) => n.data.label));
      let label = base;
      for (let i = 2; labels.has(label); i++) label = `${base} ${i}`;
      const id = newNodeId(kind === "output" ? "output" : r, nodes.map((n) => n.id));
      const pos =
        position ??
        flow.screenToFlowPosition({ x: window.innerWidth / 2, y: window.innerHeight / 2 });
      setNodes((ns) => [
        ...ns.map((n) => ({ ...n, selected: false })),
        {
          id,
          type: kind === "agent" ? "agent" : "io",
          position: pos,
          data: { kind, label, config: defaultConfig(kind === "agent" ? r : "custom") },
          selected: true,
        },
      ]);
      if (runId) setRunId(null);
      setTab("inspect");
    },
    [nodes, flow, setNodes, runId],
  );

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      const raw = e.dataTransfer.getData(DRAG_TYPE);
      if (!raw || running) return;
      const { kind, role } = JSON.parse(raw) as { kind: "agent" | "output"; role?: string };
      const p = flow.screenToFlowPosition({ x: e.clientX, y: e.clientY });
      addNode(kind, role, { x: p.x - 110, y: p.y - 35 });
    },
    [flow, addNode, running],
  );

  const updateNode = useCallback(
    (id: string, patch: { label?: string; config?: Partial<NodeConfig> }) => {
      setNodes((ns) =>
        ns.map((n) =>
          n.id === id
            ? {
                ...n,
                data: {
                  ...n.data,
                  label: patch.label ?? n.data.label,
                  config: { ...n.data.config, ...(patch.config ?? {}) },
                },
              }
            : n,
        ),
      );
    },
    [setNodes],
  );

  const deleteNode = useCallback(
    (id: string) => {
      setNodes((ns) => ns.filter((n) => n.id !== id));
      setEdges((es) => es.filter((e) => e.source !== id && e.target !== id));
      if (runId) setRunId(null);
    },
    [setNodes, setEdges, runId],
  );

  const selectNode = useCallback(
    (id: string | null) => setNodes((ns) => ns.map((n) => ({ ...n, selected: n.id === id }))),
    [setNodes],
  );

  // ----- actions -----
  const startRun = async () => {
    setStarting(true);
    setStartError(null);
    try {
      const snap = await api.startRun({
        spec,
        input,
        mode,
        workflow_id: workflowId,
        access_code: mode === "claude" ? accessCode : undefined,
      });
      setRunId(snap.id);
      setTab("run");
    } catch (e) {
      const err = e as ApiError;
      setStartError(err.details?.length ? `${err.message} ${err.details.join("; ")}` : err.message);
    } finally {
      setStarting(false);
    }
  };

  const stopRun = () => {
    if (runId) api.cancel(runId).catch(() => undefined);
  };

  const save = async () => {
    try {
      const w = workflowId ? await api.updateWorkflow(workflowId, spec) : await api.createWorkflow(spec);
      setWorkflowId(w.id);
      setActiveTemplate(null);
      setSaved(await api.workflows());
      notify(`Saved "${w.name}"`);
    } catch (e) {
      const err = e as ApiError;
      notify(err.details?.length ? `Can't save: ${err.details[0]}` : `Can't save: ${err.message}`);
    }
  };

  const tidy = () => {
    const laid = autoLayout(spec);
    const pos = new Map(laid.nodes.map((n) => [n.id, n.position]));
    setNodes((ns) => ns.map((n) => ({ ...n, position: pos.get(n.id) ?? n.position })));
    setTimeout(() => flow.fitView({ padding: 0.12, duration: 300, maxZoom: 1.1 }), 30);
  };

  // Animate edges into running nodes; colour edges out of finished ones.
  const statusKey = run ? Object.entries(run.nodes).map(([k, v]) => k + v.status).join() : "";
  const styledEdges = useMemo(() => {
    if (!run) return edges;
    return edges.map((e) => {
      const src = run.nodes[e.source]?.status;
      const dst = run.nodes[e.target]?.status;
      const active = src === "succeeded" && (dst === "running" || dst === "retrying");
      const cls = active ? "edge-active" : src === "succeeded" && dst === "succeeded" ? "edge-done" : dst === "skipped" ? "edge-skipped" : "";
      return { ...e, animated: active, className: cls };
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [edges, statusKey]);

  const runCtx = useMemo(() => ({ run, now }), [run, now]);
  const canRun = !!validation?.valid && !running;

  return (
    <RunContext.Provider value={runCtx}>
      <div className="app">
        <header className="topbar">
          <div className="brand">
            <img src="/favicon.svg" alt="" width={28} height={28} />
            <div>
              <div className="brand-name">AgentFlow</div>
              <div className="brand-sub">Multi-agent workflow builder</div>
            </div>
          </div>
          <div className="wf-title">
            <input
              className="wf-name"
              value={meta.name}
              onChange={(e) => setMeta((m) => ({ ...m, name: e.target.value }))}
              aria-label="Workflow name"
              maxLength={80}
            />
            {validation && (
              <span className={`chip ${validation.valid ? "ok" : "bad"}`} title={validation.errors.join("\n")}>
                <Icon name={validation.valid ? "check" : "alert"} size={12} />
                {validation.valid
                  ? `${spec.nodes.filter((n) => n.kind === "agent").length} agents · ${validation.stages.length} stages`
                  : `${validation.errors.length} problem${validation.errors.length > 1 ? "s" : ""}`}
              </span>
            )}
          </div>
          <div className="top-actions">
            <button className="btn ghost" onClick={tidy} disabled={running} title="Arrange nodes by stage">
              <Icon name="layout" size={14} /> Auto-layout
            </button>
            <button className="btn ghost" onClick={save} disabled={running}>
              <Icon name="save" size={14} /> Save
            </button>
            <button className="btn ghost" onClick={() => setHistoryOpen(true)}>
              <Icon name="history" size={14} /> History
            </button>
            <a className="btn ghost icon-only" href={REPO_URL} target="_blank" rel="noreferrer" title="Source on GitHub">
              <Icon name="github" size={15} />
            </a>
          </div>
        </header>

        <div className="body">
          <Sidebar
            templates={templates}
            saved={saved}
            activeTemplate={activeTemplate}
            activeSaved={workflowId}
            locked={running}
            onTemplate={(t) => load(t.spec, { input: t.default_input, template: t.id })}
            onSaved={(w) => load(w.spec, { workflowId: w.id })}
            onDeleteSaved={async (w) => {
              await api.deleteWorkflow(w.id).catch(() => undefined);
              if (workflowId === w.id) setWorkflowId(null);
              setSaved(await api.workflows());
              notify(`Deleted "${w.name}"`);
            }}
            onAdd={(kind, role) => addNode(kind, role)}
          />

          <main className="canvas" onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
            <ReactFlow
              nodes={nodes}
              edges={styledEdges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              isValidConnection={isValidConnection}
              onNodeClick={() => setTab((t) => (run ? t : "inspect"))}
              nodesConnectable={!running}
              deleteKeyCode={running ? null : ["Backspace", "Delete"]}
              fitView
              minZoom={0.3}
              maxZoom={1.6}
              defaultEdgeOptions={{ type: "smoothstep" }}
              proOptions={{ hideAttribution: true }}
            >
              <Background variant={BackgroundVariant.Dots} gap={22} size={1.4} />
              <MiniMap pannable zoomable className="minimap" nodeStrokeWidth={3} style={{ width: 180, height: 120 }} />
              <Controls showInteractive={false} />
            </ReactFlow>
            {running && (
              <div className="canvas-badge">
                <span className="pulse" /> Running · editing is paused
              </div>
            )}
            {runError && <div className="canvas-badge error">{runError}</div>}
          </main>

          <aside className="right">
            <div className="right-tabs">
              <button className={tab === "run" ? "on" : ""} onClick={() => setTab("run")}>
                <Icon name="play" size={13} /> Run
              </button>
              <button className={tab === "inspect" ? "on" : ""} onClick={() => setTab("inspect")}>
                <Icon name="custom" size={13} /> {selectedNode ? "Node" : "Workflow"}
              </button>
            </div>
            <div className="right-body">
              {tab === "run" ? (
                <RunPanel
                  config={config}
                  input={input}
                  onInput={setInput}
                  mode={mode}
                  onMode={setMode}
                  accessCode={accessCode}
                  onAccessCode={setAccessCode}
                  canRun={canRun}
                  starting={starting}
                  startError={startError ?? (validation && !validation.valid ? "Fix the workflow before running: " + validation.errors[0] : null)}
                  onRun={startRun}
                  onStop={stopRun}
                  run={run}
                  log={log}
                  now={now}
                  order={order}
                  selected={selectedNode?.id ?? null}
                  onSelect={selectNode}
                />
              ) : (
                <Inspector
                  spec={spec}
                  node={selectedNode}
                  validation={validation}
                  locked={running}
                  onNode={updateNode}
                  onDelete={deleteNode}
                  onSpecMeta={(patch) => setMeta((m) => ({ ...m, ...patch }))}
                  onSelect={(id) => selectNode(id)}
                />
              )}
            </div>
          </aside>
        </div>

        {historyOpen && (
          <HistoryDrawer
            activeRun={runId}
            onClose={() => setHistoryOpen(false)}
            onOpen={(id) => {
              api.run(id).then((r) => {
                load(r.spec, { input: r.input, runId: r.id, workflowId: r.workflow_id });
                setTab("run");
                setHistoryOpen(false);
              });
            }}
          />
        )}
        {toast && <div className="toast">{toast}</div>}
      </div>
    </RunContext.Provider>
  );
}

export default function App() {
  return (
    <ReactFlowProvider>
      <Editor />
    </ReactFlowProvider>
  );
}
