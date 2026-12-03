import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { applyEvents, RUN_TERMINAL } from "./runState";
import type { RunEvent, RunState } from "./types";

/**
 * Follow one run: load its snapshot, then stream events over Server-Sent Events.
 * Events arrive per token, so they are buffered and applied once per animation frame.
 * The SSE stream starts at seq 0 to fill the event log; events already in the snapshot are
 * skipped by the reducer (seq <= last_seq). EventSource reconnects by itself with Last-Event-ID.
 */
export function useRun(runId: string | null, initial?: RunState | null) {
  const [run, setRun] = useState<RunState | null>(initial ?? null);
  const [log, setLog] = useState<RunEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const buffer = useRef<RunEvent[]>([]);
  const frame = useRef<number | null>(null);

  useEffect(() => {
    if (!runId) {
      setRun(null);
      setLog([]);
      return;
    }
    let closed = false;
    let source: EventSource | null = null;
    setError(null);
    setLog([]);
    if (!initial || initial.id !== runId) setRun(null);

    const flush = () => {
      frame.current = null;
      const batch = buffer.current;
      buffer.current = [];
      if (!batch.length || closed) return;
      setRun((prev) => (prev ? applyEvents(prev, batch) : prev));
      const visible = batch.filter((e) => e.type !== "node_delta");
      if (visible.length) setLog((prev) => [...prev, ...visible.filter((e) => !prev.some((p) => p.seq === e.seq))]);
    };

    api
      .run(runId)
      .then((snap) => {
        if (closed) return;
        setRun((prev) => (prev && prev.id === runId && prev.last_seq > snap.last_seq ? prev : snap));
        source = new EventSource(api.eventsUrl(runId, 0));
        source.onmessage = (msg) => {
          buffer.current.push(JSON.parse(msg.data) as RunEvent);
          if (frame.current === null) frame.current = requestAnimationFrame(flush);
        };
        source.addEventListener("end", () => {
          source?.close();
          flush();
        });
        source.onerror = () => {
          // Finished runs end the stream; anything else is retried by the browser automatically.
          if (snap && RUN_TERMINAL.has(snap.status)) source?.close();
        };
      })
      .catch((e: Error) => !closed && setError(e.message));

    return () => {
      closed = true;
      source?.close();
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      frame.current = null;
      buffer.current = [];
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  return { run, log, error };
}

/** Re-render every `ms` while `active` (for elapsed timers and the growing timeline). */
export function useNow(active: boolean, ms = 250): number {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now() / 1000), ms);
    return () => clearInterval(t);
  }, [active, ms]);
  return active ? now : Date.now() / 1000;
}
