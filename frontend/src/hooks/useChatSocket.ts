import { useEffect, useRef, useCallback } from "react";

export type ChatEvent =
  | { type: "agent_message"; text: string }
  | { type: "thinking" }
  | { type: "patient"; data: Record<string, unknown> }
  | { type: "triage"; data: Record<string, unknown> }
  | { type: "hospitals"; data: unknown[] }
  | { type: "eta"; data: Record<string, unknown> }
  | { type: "summary"; data: Record<string, unknown> }
  | { type: "ambulance_booked"; data: Record<string, unknown> }
  | { type: "self_transport" }
  | { type: "location_ack"; address: string }
  | { type: "error"; message: string }
  | { type: "pong" };

interface UseChatSocketOptions {
  sessionId: string;
  onEvent: (event: ChatEvent) => void;
}

export function useChatSocket({ sessionId, onEvent }: UseChatSocketOptions) {
  const wsRef = useRef<WebSocket | null>(null);
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;
  // Guard against React StrictMode double-mount firing two connections
  const mountedRef = useRef(false);

  useEffect(() => {
    // Deduplicate: if already connected for this sessionId, skip
    if (mountedRef.current) return;
    mountedRef.current = true;

    const protocol = window.location.protocol === "https:" ? "wss" : "ws";
    const url = `${protocol}://${window.location.host}/ws/chat/${sessionId}`;
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onmessage = (e) => {
      try {
        const event = JSON.parse(e.data) as ChatEvent;
        onEventRef.current(event);
      } catch {
        /* ignore malformed */
      }
    };

    ws.onerror = () => console.error("[ChatWS] error");

    return () => {
      mountedRef.current = false;
      ws.close();
    };
  }, [sessionId]);

  const sendMessage = useCallback((text: string) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "message", text }));
    }
  }, []);

  const sendLocation = useCallback((lat: number, lng: number, address: string) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "location", lat, lng, address }));
    }
  }, []);

  return { sendMessage, sendLocation };
}
