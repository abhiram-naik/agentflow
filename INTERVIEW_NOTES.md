# AgentFlow: interview notes

How to explain this project in an interview, and the questions you are likely to get.

## 30-second pitch

"AgentFlow is a visual builder for multi-agent AI workflows. You drag agents like a researcher, a writer and a
critic onto a canvas, connect them, and run it. The backend treats the workflow as a DAG: it validates it,
schedules each agent as soon as its inputs are ready so independent branches run in parallel, retries failures
with exponential backoff, and streams every token to the browser over Server-Sent Events. Run state is
event-sourced and stored in SQLite, so any run can be replayed. It's FastAPI with asyncio on the backend and
React, TypeScript and React Flow on the frontend, with 59 backend tests and CI."

## Walk through one run (be ready to draw this)

1. The browser POSTs the workflow JSON and the input to `/api/runs`.
2. `dag.validate` checks it: exactly one input node, at least one output, no self loops or duplicate edges,
   every node reachable, no cycles (iterative DFS; the error names the cycle path).
3. `RunManager.start` creates the run state, saves it, and starts an asyncio task.
4. The `Executor` keeps `waiting[node] = number of unfinished inputs`. Nodes with 0 go in the ready list. Each
   ready node becomes a task; `asyncio.wait(FIRST_COMPLETED)` returns whenever any node finishes; its children's
   counters drop, and any that reach 0 start immediately.
5. An agent attempt holds a semaphore slot (max parallel agents), runs under `asyncio.timeout`, and streams
   chunks from the provider. Each chunk becomes a `node_delta` event.
6. On failure: retryable errors back off `base * 2^(attempt-1) * jitter` and retry (the slot is released while
   sleeping). After the last attempt, the node fails and all its descendants are marked `skipped`; other branches
   continue. The run ends `failed` with the list of failed nodes.
7. Every event goes through `_publish`: assign `seq`, apply to state with the reducer, push to subscriber queues,
   and (except token deltas) append to SQLite and update the snapshot.
8. The browser's `EventSource` applies the same reducer (`runState.ts`), batching events per animation frame.

## Likely questions

**Why a DAG? Why not let agents call each other freely?**
A DAG makes execution predictable: you know the order, what can run in parallel, and the run always ends (no
cycles means no infinite loops). It's the model used by Airflow, CI pipelines and build systems. Loops (e.g.
"critic sends it back until good") can be added as a bounded construct, such as a node with `max_iterations`.

**How do you detect cycles?**
DFS with three colours (unvisited, on the stack, done). Seeing an "on the stack" node means a back edge, which is
a cycle; I walk parent pointers to report the path. It's iterative, so a 3,000-node chain doesn't hit Python's
recursion limit (there's a test). Kahn's algorithm (topological sort) would also detect it: if fewer nodes come
out than went in, there's a cycle. In the editor, `wouldCreateCycle` refuses an edge if the target can already
reach the source.

**What's the time complexity?**
Validation and topological sort are O(V + E). Scheduling does O(1) work per edge when a node finishes. Skipping
descendants is a BFS, O(V + E) worst case.

**Why not run stage by stage (all of level 1, then level 2)?**
A stage only finishes when its slowest node does. With ready-queue scheduling a child starts the moment its own
inputs are done. Example: if A is slow and B is fast, B's child doesn't wait for A.

**How do you prove the parallelism is real in tests?**
`test_independent_branches_run_concurrently`: both branch agents wait on a barrier that only opens when both have
started. If the engine ran them one after another, the test would deadlock and hit its timeout. No `sleep`
timing, so it isn't flaky. Another test counts in-flight calls to prove the parallelism cap is respected.

**Why asyncio and not threads?**
The work is I/O bound (waiting on an LLM API). One event loop can hold many concurrent agents with little
overhead, and asyncio gives clean timeouts and cancellation. CPU-heavy steps would go to a process pool.

**How do retries work, and why jitter?**
Exponential backoff gives an overloaded service time to recover. Jitter (random 0.8 to 1.2x) stops many clients
from retrying at the same instant (thundering herd). Not every error is retried: an invalid API key or a model
refusal will fail the same way again, so those fail immediately.

**What happens to partial output when an attempt fails?**
`node_started` for the next attempt resets the node's output, so a retry never appends to half an answer. The
failed attempt is still recorded in the node's `attempts` list (that's what the striped bars on the timeline are).

**Explain the streaming design. Why SSE instead of WebSockets?**
Data only flows server to browser, so SSE is enough. It's plain HTTP (works through proxies and load balancers),
and the browser reconnects automatically sending `Last-Event-ID`; the server resumes after that sequence number.
I also send a keep-alive comment every 15 seconds so idle proxies don't cut the connection.

**How does a late subscriber avoid missing events?**
In `subscribe()`, copying the backlog and registering the queue happen with no `await` in between. In asyncio
nothing else can run between them, so no event can fall into the gap. The backlog is sent first, then the queue.

**What's event sourcing here, and why?**
The engine never sets state directly; it publishes events and state = reduce(events). Benefits: replay for free,
the same reducer on server and client keeps them consistent, and history/debugging is just reading the log. A
test rebuilds the final state from the persisted events and checks it equals the saved snapshot.

**Why don't you persist every token?**
A run produces thousands of token events. The final text is in `node_succeeded`, so persisting only the
lifecycle events keeps the database small and the state still rebuilds exactly. Live viewers get tokens from
memory.

**What happens if the server crashes mid-run?**
On startup, runs still marked `queued`/`running` are marked `interrupted` and their unfinished nodes `cancelled`,
so the history never shows a run "running" forever. Resuming a run would need checkpointing node outputs (we
already store them) and restarting only the unfinished nodes: a good next step.

**How would you scale this to many servers?**
Today in-flight runs live in one process (that's why it runs one worker). To scale: put runs on a job queue
(Redis/Celery or a Postgres-backed queue) with workers; publish events to Redis pub/sub (or Postgres
LISTEN/NOTIFY) so any API server can stream any run; move SQLite to Postgres. The SSE contract wouldn't change.

**How do you stop someone from spending your API credits on the public demo?**
Live mode is off unless the server has an API key, and if `LIVE_ACCESS_CODE` is set the request must include it
(compared with `secrets.compare_digest` to avoid timing leaks). There are also limits on concurrent runs, nodes
per workflow, input length and per-run time.

**How is the Claude call made?**
One streamed Messages API call per agent attempt (`AsyncAnthropic().beta.messages.stream`), with the role's system
prompt plus the node's instructions, and the upstream agents' outputs passed in tagged blocks. Adaptive thinking
with a configurable effort, and server-side refusal fallback. SDK errors are mapped to retryable (rate limit,
5xx, network) or not (auth, bad request, refusal). Tested with a fake client, so no network in CI.

**What was hard?**
- Cancellation: a task cancelled before it ever started never runs its `try/except`, so it never published
  `run_finished`. Fixed with a done-callback safety net (`_ensure_finished`), with a test.
- SSE keep-alives: wrapping an async generator's `__anext__` in `wait_for` cancels and closes the generator on
  timeout. The fix was to time out on the queue read inside the generator and yield a heartbeat marker.
- Re-rendering per token would be slow; the client buffers events and applies them once per animation frame.

**What would you add next?**
Conditional edges (route by an agent's answer), bounded loops (critic sends work back up to N times), resuming
interrupted runs from stored outputs, per-run cost and token tracking, and tool use inside agents (web search).

## Numbers to remember

- 4 templates; up to 30 nodes per workflow; 4 agents in parallel by default.
- Retries: up to 5 per node, backoff 0.8s x 2^n with jitter; timeout 1 to 600 s per attempt.
- 59 backend tests + 10 frontend tests; CI on Python 3.11, 3.12, 3.13 plus a Docker smoke test.
