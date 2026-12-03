# AgentFlow

**A multi-agent workflow builder.** Drag agents (planner, researchers, writer, critic, reviewers...) onto a canvas,
wire them into a pipeline, press Run, and watch every agent work live. Under the hood the workflow is a **DAG**:
a scheduler runs each agent as soon as its inputs are ready, independent branches run **in parallel**, failed
attempts are **retried with exponential backoff**, and every token streams to the browser over
**Server-Sent Events**. Every run is saved with its full event log, so it can be replayed later.

![CI](https://github.com/abhiram-naik/agentflow/actions/workflows/ci.yml/badge.svg)

**Live demo:** https://agentflow-xlww.onrender.com (free hosting: the first visit after a quiet period takes about a minute to wake up)

![Three analyst agents running in parallel](docs/hero.png)

> The live demo uses **demo agents** (no API key needed): their answers are scripted per role, but the scheduler,
> parallelism, retries, timeouts, streaming and persistence are all real. With an `ANTHROPIC_API_KEY`, **live
> mode** makes every agent a real streamed Claude call.

---

## Features

- **Visual editor** (React Flow): drag agents from the palette, connect them, edit each node's role,
  instructions, timeout and retry count. Connections that would create a cycle are refused while you draw, and
  the server validates the whole graph (one input, reachable nodes, no cycles, with the cycle's path in the error).
- **DAG execution engine** (`agentflow/engine.py`): ready-queue scheduling, so a node starts the moment its last
  input finishes (not when its whole "stage" does). A semaphore caps how many agents run at once.
- **Fault tolerance**: per-attempt timeouts, retries with exponential backoff and jitter, non-retryable errors
  (bad API key, refusals) fail fast, and a failed node only **skips its own descendants**; unrelated branches
  keep going. Cancel a run at any time.
- **Live streaming**: tokens, retries and status changes are pushed over SSE. Reconnects resume from the last
  event (`Last-Event-ID`), and a late viewer gets the backlog first, then live events, with no gap.
- **Event-sourced run state**: the engine only emits events; run state is a pure reducer over them. The same
  reducer runs in Python and TypeScript, and a test proves the persisted events rebuild the stored state exactly.
- **Run history** in SQLite: every run with its events, input and per-agent outputs. Runs that were in flight
  when the server stopped are marked `interrupted` on startup. Share a run with its `?run=<id>` link.
- **Insight panels**: live outputs (Markdown), a **Gantt timeline** of every attempt (parallel work shows up as
  overlapping bars, failed attempts are striped), and an event log.
- **Templates**: research report, product launch kit, code review panel, and a "retries and failures" demo.
- **Two interchangeable agent providers** behind one interface: Claude (async streaming, adaptive thinking,
  refusal fallback) and scripted demo agents. Live mode can be protected with an access code.
- **Tested**: 59 backend tests (DAG rules, scheduler order, real concurrency, parallelism cap, retries, timeouts,
  cancellation, failure isolation, SSE resume, persistence and restart, Claude provider against a fake client)
  + frontend unit tests, CI on Python 3.11 to 3.13, a type-checked UI build, and a Docker smoke test that runs a
  workflow inside the container and follows its event stream.

![A finished code review: three reviewers in parallel, one verdict](docs/run-complete.png)

![Retries and failure isolation on the timeline](docs/retries.png)

## Architecture

```
 React UI (Vite + TS + React Flow)            FastAPI (Python, asyncio)
 ────────────────────────────────             ───────────────────────────────────────────────────────
 canvas  ── POST /api/workflows/validate ──▶   dag.validate(): one input, no cycles, all reachable
 Run     ── POST /api/runs ────────────────▶   RunManager.start() ─▶ asyncio task
                                                 Executor: ready queue ─▶ node tasks (semaphore)
                                                   each attempt: timeout ─▶ provider.stream()
                                                   fail ─▶ backoff + retry  │  final fail ─▶ skip descendants
                                                 publish(event) ─▶ seq++, apply_event(state)
                                                                ├▶ SQLite (events + snapshot; not tokens)
 live view ◀── GET /api/runs/{id}/events (SSE) ◀┘└▶ subscriber queues
   same reducer (runState.ts) applies events, batched per animation frame
```

| Path | What it does |
|---|---|
| `agentflow/dag.py` | Validation with readable errors, cycle path (iterative DFS), Kahn topological sort, parallel stages |
| `agentflow/engine.py` | `Executor` (scheduling, retries, timeouts, skip-on-failure, cancel) and `RunManager` (events, fan-out, replay) |
| `agentflow/state.py` | Run state as a pure reducer over events |
| `agentflow/store.py` | SQLite: workflows, runs (snapshot), run_events (append-only log), pruning, crash recovery |
| `agentflow/providers/` | `claude.py` (streamed Messages API call per node), `demo.py` (scripted agents), shared prompts |
| `agentflow/main.py` | FastAPI routes and the SSE endpoint |
| `frontend/src/` | `App.tsx` (editor), `useRun.ts` (SSE + batching), `runState.ts` (reducer), `components/` |

### API

| Method | Path | |
|---|---|---|
| GET | `/api/templates` | Built-in workflows |
| POST | `/api/workflows/validate` | `{valid, errors, order, stages}` |
| GET/POST/PUT/DELETE | `/api/workflows[/{id}]` | Saved workflows |
| POST | `/api/runs` | Start a run: `{spec, input, mode: "demo" \| "claude"}` |
| GET | `/api/runs`, `/api/runs/{id}` | History, run snapshot |
| GET | `/api/runs/{id}/events?after=N` | Server-Sent Events (also honours `Last-Event-ID`) |
| POST | `/api/runs/{id}/cancel` | Stop a run |

Interactive docs at `/api/docs`.

## Run it locally

Needs Python 3.11+ and Node 22.

```bash
git clone https://github.com/abhiram-naik/agentflow && cd agentflow
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn agentflow.main:app --reload                    # API on http://localhost:8000

cd frontend && npm install && npm run dev               # UI on http://localhost:5173
```

Or everything in one container:

```bash
docker build -t agentflow . && docker run -p 8000:8000 agentflow     # http://localhost:8000
```

**Live mode (optional):** set `ANTHROPIC_API_KEY` before starting the server (see `.env.example`). Each agent
node then makes one streamed Claude call (`claude-opus-5-5` by default, `AGENTFLOW_MODEL` to change it).

### Tests

```bash
ruff check . && pytest                    # backend
cd frontend && npm run typecheck && npm test
```

## Deploy (free)

`render.yaml` deploys the Docker image to Render's free plan as a Blueprint: no database server needed (SQLite).
On the free plan the disk is temporary, so run history resets when the service restarts or redeploys, and the
service sleeps after 15 minutes idle. Add `ANTHROPIC_API_KEY` in the Render dashboard to enable live mode; a
random `LIVE_ACCESS_CODE` is generated so strangers can't spend your credits.

## Design decisions

- **Ready-queue instead of level-by-level execution.** Running stage by stage would make a fast branch wait for
  the slowest node in its stage. Tracking each node's remaining inputs starts work the moment it is possible.
- **asyncio, not threads.** Agents are I/O bound (waiting on an API), so one event loop handles many concurrent
  agents cheaply, and cancellation and timeouts are first-class (`asyncio.timeout`, `Task.cancel`).
- **Events as the source of truth.** One reducer turns events into state, on both server and client, which makes
  replay, reconnect and history the same code path. Tokens are not persisted (the final output is), keeping the
  log small.
- **SSE over WebSockets.** Traffic is one-way (server to browser), SSE works over plain HTTP through proxies, and
  the browser reconnects with `Last-Event-ID` for free.
- **One process on purpose.** In-flight runs and their subscribers live in memory, so the server runs a single
  worker. Scaling out would move the event fan-out to Redis pub/sub and the store to Postgres (see
  INTERVIEW_NOTES.md).

## License

MIT
