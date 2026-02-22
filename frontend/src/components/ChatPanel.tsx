import { useState, useRef, useEffect, useCallback } from "react";
import { Send, Bot, User, Ambulance, CheckCircle, Loader2, MapPin, Clock, UserRound } from "lucide-react";
import clsx from "clsx";
import { useChatSocket, type ChatEvent } from "../hooks/useChatSocket";
import type { UserLocation } from "../hooks/useLocation";
import type {
  PatientProfile, TriageResult, HospitalRecommendation,
  ETAResult, ERSummary, AmbulanceBooking, DoctorBooking,
} from "../types";

// ── Message types ─────────────────────────────────────────────────────────────

type MessageRole = "agent" | "user" | "system";

interface ChatMessage {
  id: string;
  role: MessageRole;
  text?: string;
  booking?: AmbulanceBooking;
  doctorBooking?: DoctorBooking;
  isThinking?: boolean;
  isSelfTransport?: boolean;
}

// ── Event callbacks passed up to App.tsx ─────────────────────────────────────

export interface ChatPipelineCallbacks {
  onPatient: (data: PatientProfile) => void;
  onTriage: (data: TriageResult) => void;
  onHospitals: (data: HospitalRecommendation[]) => void;
  onEta: (data: ETAResult) => void;
  onSummary: (data: ERSummary) => void;
  onReset: () => void;
}

interface Props {
  sessionId: string;
  callbacks: ChatPipelineCallbacks;
  location?: UserLocation | null;
}

// ── Booking card ──────────────────────────────────────────────────────────────

function BookingCard({ booking }: { booking: AmbulanceBooking }) {
  return (
    <div className="border border-green-700/50 bg-green-900/20 rounded-xl p-3 text-xs max-w-full">
      <div className="flex items-center gap-2 mb-2">
        <Ambulance size={14} className="text-green-400" />
        <span className="text-green-400 font-semibold">Ambulance Dispatched</span>
        <span className="ml-auto text-green-600 font-mono text-[10px] bg-green-900/40 px-1.5 py-0.5 rounded">
          #{booking.booking_id}
        </span>
      </div>
      <div className="flex flex-col gap-1 text-gray-300">
        <div className="flex items-center gap-1.5">
          <MapPin size={10} className="text-gray-500 shrink-0" />
          <span className="truncate">{booking.hospital_name}</span>
        </div>
        <div className="flex items-center gap-1.5">
          <Clock size={10} className="text-gray-500 shrink-0" />
          <span>ETA ~{Math.round(booking.eta_minutes)} min · {booking.dispatcher_unit}</span>
        </div>
        <div className="flex items-center gap-1.5 mt-1">
          <CheckCircle size={10} className="text-green-400 shrink-0" />
          <span className="text-green-400 capitalize">{booking.status}</span>
        </div>
      </div>
    </div>
  );
}

// ── Doctor booking card ───────────────────────────────────────────────

function DoctorBookingCard({ booking }: { booking: DoctorBooking }) {
  return (
    <div className="border border-purple-700/50 bg-purple-900/20 rounded-xl p-3 text-xs max-w-full">
      <div className="flex items-center gap-2 mb-2">
        <UserRound size={14} className="text-purple-400" />
        <span className="text-purple-300 font-semibold">Doctor Pre-Booked</span>
        <span className="ml-auto text-purple-600 font-mono text-[10px] bg-purple-900/40 px-1.5 py-0.5 rounded">
          #{booking.booking_id}
        </span>
      </div>
      <div className="flex flex-col gap-1 text-gray-300">
        <div className="flex items-center gap-1.5">
          <UserRound size={10} className="text-gray-500 shrink-0" />
          <span className="font-medium">{booking.doctor_name}</span>
          <span className="text-gray-500">{booking.doctor_title}</span>
        </div>
        <div className="flex items-center gap-1.5">
          <MapPin size={10} className="text-gray-500 shrink-0" />
          <span className="truncate">{booking.hospital_name}</span>
        </div>
        <div className="flex items-center gap-1.5">
          <CheckCircle size={10} className="text-gray-500 shrink-0" />
          <span className="text-gray-400">{booking.specialty}</span>
        </div>
        <div className="flex items-center gap-1.5 mt-1">
          <CheckCircle size={10} className="text-purple-400 shrink-0" />
          <span className="text-purple-400 capitalize">{booking.status}</span>
        </div>
      </div>
    </div>
  );
}

// ── Self-transport card ───────────────────────────────────────────────────────

function SelfTransportCard() {
  return (
    <div className="border border-blue-700/50 bg-blue-900/20 rounded-xl p-3 text-xs max-w-full">
      <div className="flex items-center gap-2">
        <CheckCircle size={14} className="text-blue-400" />
        <span className="text-blue-300 font-medium">Hospital Notified</span>
      </div>
      <p className="text-gray-400 mt-1">
        Your case has been shared with the hospital. They'll be ready when you arrive.
      </p>
    </div>
  );
}

// ── Thinking indicator ────────────────────────────────────────────────────────

function ThinkingBubble() {
  return (
    <div className="flex items-end gap-2">
      <div className="w-6 h-6 rounded-full bg-red-900/50 flex items-center justify-center shrink-0">
        <Bot size={12} className="text-red-400" />
      </div>
      <div className="bg-gray-800 rounded-2xl rounded-bl-sm px-3.5 py-2.5 flex items-center gap-1.5">
        <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce [animation-delay:-0.3s]" />
        <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce [animation-delay:-0.15s]" />
        <span className="w-1.5 h-1.5 bg-gray-400 rounded-full animate-bounce" />
      </div>
    </div>
  );
}

// ── Main ChatPanel ────────────────────────────────────────────────────────────

export function ChatPanel({ sessionId, callbacks, location }: Props) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [thinking, setThinking] = useState(false);
  const [disabled, setDisabled] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const addMessage = useCallback((msg: Omit<ChatMessage, "id">) => {
    setMessages((prev) => [...prev, { ...msg, id: crypto.randomUUID() }]);
  }, []);

  const handleEvent = useCallback(
    (event: ChatEvent) => {
      const e = event as { type: string; text?: string; data?: unknown; message?: string };

      if (e.type === "agent_message") {
        setThinking(false);
        addMessage({ role: "agent", text: e.text });
      } else if (e.type === "thinking") {
        setThinking(true);
      } else if (e.type === "patient") {
        callbacks.onPatient(e.data as PatientProfile);
      } else if (e.type === "triage") {
        callbacks.onTriage(e.data as TriageResult);
      } else if (e.type === "hospitals") {
        callbacks.onHospitals(e.data as HospitalRecommendation[]);
      } else if (e.type === "eta") {
        callbacks.onEta(e.data as ETAResult);
      } else if (e.type === "summary") {
        callbacks.onSummary(e.data as ERSummary);
      } else if (e.type === "ambulance_booked") {
        setThinking(false);
        addMessage({ role: "system", booking: e.data as AmbulanceBooking });
        setDisabled(false);
      } else if (e.type === "doctor_booked") {
        setThinking(false);
        addMessage({ role: "system", doctorBooking: e.data as DoctorBooking });
        setDisabled(false);
      } else if (e.type === "self_transport") {
        setThinking(false);
        addMessage({ role: "system", isSelfTransport: true });
        setDisabled(false);
      } else if (e.type === "error") {
        setThinking(false);
        addMessage({ role: "agent", text: `⚠️ ${e.message ?? "An error occurred."}` });
        setDisabled(false);
      }
    },
    [addMessage, callbacks],
  );

  // Cast to satisfy TypeScript — the discriminated union is correct at runtime
  const { sendMessage, sendLocation } = useChatSocket({
    sessionId,
    onEvent: handleEvent,
  });

  // Send location to backend whenever it is granted / updated
  useEffect(() => {
    if (location?.status === "granted") {
      sendLocation(location.lat, location.lng, location.address);
    }
  }, [location?.lat, location?.lng, location?.status, sendLocation]);

  // Auto-scroll to bottom on new messages
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, thinking]);

  const handleSend = useCallback(() => {
    const text = input.trim();
    if (!text || disabled) return;
    setInput("");
    addMessage({ role: "user", text });
    sendMessage(text);
    inputRef.current?.focus();
  }, [input, disabled, addMessage, sendMessage]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="card flex flex-col h-[600px]">
      {/* Header */}
      <div className="card-header justify-between shrink-0">
        <span className="flex items-center gap-2">
          <Bot size={14} className="text-red-400" />
          Emergency Dispatcher AI
        </span>
        <button
          onClick={callbacks.onReset}
          className="text-[10px] text-gray-600 hover:text-gray-400 transition-colors"
        >
          New Case
        </button>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto py-3 px-1 flex flex-col gap-3 min-h-0">
        {messages.length === 0 && !thinking && (
          <div className="flex-1 flex items-center justify-center">
            <p className="text-gray-700 text-xs text-center">
              Connecting to dispatcher…
            </p>
          </div>
        )}

        {messages.map((msg) => {
          if (msg.isThinking) return null;

          if (msg.role === "system") {
            return (
              <div key={msg.id} className="px-2">
                {msg.booking && <BookingCard booking={msg.booking} />}
                {msg.isSelfTransport && <SelfTransportCard />}
                {msg.doctorBooking && <DoctorBookingCard booking={msg.doctorBooking} />}
              </div>
            );
          }

          const isUser = msg.role === "user";
          return (
            <div
              key={msg.id}
              className={clsx("flex items-end gap-2", isUser && "flex-row-reverse")}
            >
              {/* Avatar */}
              <div
                className={clsx(
                  "w-6 h-6 rounded-full flex items-center justify-center shrink-0",
                  isUser ? "bg-blue-900/50" : "bg-red-900/50",
                )}
              >
                {isUser ? (
                  <User size={12} className="text-blue-400" />
                ) : (
                  <Bot size={12} className="text-red-400" />
                )}
              </div>

              {/* Bubble */}
              <div
                className={clsx(
                  "max-w-[80%] rounded-2xl px-3.5 py-2.5 text-xs leading-relaxed",
                  isUser
                    ? "bg-blue-600/30 text-gray-100 rounded-br-sm"
                    : "bg-gray-800 text-gray-200 rounded-bl-sm",
                )}
              >
                {msg.text}
              </div>
            </div>
          );
        })}

        {thinking && <ThinkingBubble />}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div className="shrink-0 border-t border-gray-800 pt-3 flex gap-2">
        <input
          ref={inputRef}
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          placeholder="Describe the emergency…"
          className={clsx(
            "flex-1 bg-gray-800 border border-gray-700 rounded-lg px-3 py-2",
            "text-xs text-gray-200 placeholder-gray-600",
            "focus:outline-none focus:border-gray-500 transition-colors",
            "disabled:opacity-40 disabled:cursor-not-allowed",
          )}
        />
        <button
          onClick={handleSend}
          disabled={!input.trim() || disabled}
          className={clsx(
            "w-8 h-8 rounded-lg flex items-center justify-center transition-colors shrink-0",
            input.trim() && !disabled
              ? "bg-red-600 hover:bg-red-500 text-white"
              : "bg-gray-800 text-gray-600 cursor-not-allowed",
          )}
        >
          {thinking ? (
            <Loader2 size={13} className="animate-spin" />
          ) : (
            <Send size={13} />
          )}
        </button>
      </div>
    </div>
  );
}
