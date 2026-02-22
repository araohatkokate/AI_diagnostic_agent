import { useEffect, useRef, useCallback } from "react";
import type { WebSocketEvent } from "../types";

export function useWebSocket(
  sessionId: string | null,
  onEvent: (event: WebSocketEvent) => void,
) {
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!sessionId) return;

    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const url = `${protocol}://${window.location.host}/ws/${sessionId}`;
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onmessage = (e) => {
      try {
        const event: WebSocketEvent = JSON.parse(e.data);
        onEvent(event);
      } catch {
        /* ignore malformed */
      }
    };

    ws.onerror = () => {
      console.error("[WS] connection error");
    };

    return () => {
      ws.close();
    };
  }, [sessionId]); // eslint-disable-line react-hooks/exhaustive-deps

  const send = useCallback((payload: object) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(payload));
    }
  }, []);

  return { send };
}
