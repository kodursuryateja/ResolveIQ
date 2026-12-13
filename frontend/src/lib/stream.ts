import { useEffect, useRef, useState } from "react";
import { apiBase, getToken } from "./api";
import type { Notification, WorkflowEvent } from "./types";

interface StreamOptions {
  investigationId: string | null;
  enabled?: boolean;
  since?: number;
  onEvent: (event: WorkflowEvent) => void;
  onDone?: (status: string) => void;
  onError?: (message: string) => void;
}

/**
 * Authenticated SSE over fetch (EventSource cannot send an Authorization header).
 * Progress is never simulated: every event originates from the persisted backend log.
 */
export function useWorkflowStream({
  investigationId,
  enabled = true,
  since = 0,
  onEvent,
  onDone,
  onError,
}: StreamOptions) {
  const [connected, setConnected] = useState(false);
  const [finished, setFinished] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const handlers = useRef({ onEvent, onDone, onError });
  handlers.current = { onEvent, onDone, onError };

  useEffect(() => {
    if (!enabled || !investigationId) {
      setConnected(false);
      return;
    }
    const controller = new AbortController();
    let cancelled = false;
    let attempt = 0;
    let lastId = since;
    let sawDone = false;
    setConnected(false);
    setFinished(false);
    setError(null);

    const connect = async () => {
      if (cancelled) return;
      try {
        const response = await fetch(
          `${apiBase}/investigations/${encodeURIComponent(investigationId)}/events?since=${lastId}`,
          {
            headers: { Authorization: `Bearer ${getToken() ?? ""}`, Accept: "text/event-stream" },
            signal: controller.signal,
          },
        );
        if (!response.ok || !response.body) {
          throw new Error(`Live stream unavailable (HTTP ${response.status})`);
        }
        setConnected(true);
        setError(null);
        attempt = 0;
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (!cancelled) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() ?? "";
          for (const frame of frames) {
            let eventName = "message";
            let data = "";
            for (const line of frame.split("\n")) {
              if (line.startsWith(":")) continue;
              if (line.startsWith("event:")) eventName = line.slice(6).trim();
              else if (line.startsWith("data:")) data += line.slice(5).trim();
              else if (line.startsWith("id:")) {
                const parsed = Number(line.slice(3).trim());
                if (!Number.isNaN(parsed)) lastId = Math.max(lastId, parsed);
              }
            }
            if (!data) continue;
            if (eventName === "done") {
              sawDone = true;
              let status = "completed";
              try {
                status = JSON.parse(data).status ?? status;
              } catch {
                /* ignore */
              }
              handlers.current.onDone?.(status);
              setFinished(true);
              setConnected(false);
              // Release the body explicitly. Leaving an already-finished reader
              // open surfaces as "stream closed" errors in some browsers.
              void reader.cancel().catch(() => undefined);
              return;
            }
            try {
              handlers.current.onEvent(JSON.parse(data) as WorkflowEvent);
            } catch {
              /* ignore malformed frame */
            }
          }
        }
        void reader.cancel().catch(() => undefined);
        if (!cancelled && !sawDone) {
          setConnected(false);
          scheduleReconnect();
        }
      } catch (err) {
        if (cancelled || (err as Error).name === "AbortError") return;
        setConnected(false);
        const message = (err as Error).message;
        setError(message);
        handlers.current.onError?.(message);
        scheduleReconnect();
      }
    };

    const scheduleReconnect = () => {
      if (cancelled) return;
      attempt += 1;
      if (attempt > 4) {
        setError("Live stream disconnected. Reload to reconnect.");
        return;
      }
      window.setTimeout(connect, Math.min(1000 * attempt, 4000));
    };

    void connect();

    return () => {
      cancelled = true;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [investigationId, enabled, since]);

  return { connected, finished, error };
}

interface NotificationStreamOptions {
  enabled?: boolean;
  onNotification?: (notification: Notification) => void;
  onUnread?: (unread: number) => void;
}

/** Authenticated SSE stream of this account's persisted notifications. */
export function useNotificationStream({
  enabled = true,
  onNotification,
  onUnread,
}: NotificationStreamOptions) {
  const handlers = useRef({ onNotification, onUnread });
  handlers.current = { onNotification, onUnread };

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let cancelled = false;
    let attempt = 0;

    const connect = async () => {
      if (cancelled) return;
      try {
        const response = await fetch(`${apiBase}/notifications/stream`, {
          headers: { Authorization: `Bearer ${getToken() ?? ""}`, Accept: "text/event-stream" },
          signal: controller.signal,
        });
        if (!response.ok || !response.body) {
          throw new Error(`Notification stream unavailable (HTTP ${response.status})`);
        }
        attempt = 0;
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        while (!cancelled) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() ?? "";
          for (const frame of frames) {
            let eventName = "message";
            const dataLines: string[] = [];
            for (const line of frame.split("\n")) {
              if (line.startsWith(":")) continue;
              if (line.startsWith("event:")) eventName = line.slice(6).trim();
              else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
            }
            const data = dataLines.join("");
            if (!data) continue;
            try {
              if (eventName === "notification") {
                handlers.current.onNotification?.(JSON.parse(data) as Notification);
              } else if (eventName === "unread") {
                const parsed = JSON.parse(data) as { unread?: number };
                if (typeof parsed.unread === "number") handlers.current.onUnread?.(parsed.unread);
              }
            } catch {
              /* ignore malformed frame */
            }
          }
        }
        void reader.cancel().catch(() => undefined);
        if (!cancelled) scheduleReconnect();
      } catch (err) {
        if (cancelled || (err as Error).name === "AbortError") return;
        scheduleReconnect();
      }
    };

    const scheduleReconnect = () => {
      if (cancelled) return;
      attempt += 1;
      if (attempt > 4) return;
      window.setTimeout(connect, Math.min(1000 * attempt, 4000));
    };

    void connect();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [enabled]);
}
