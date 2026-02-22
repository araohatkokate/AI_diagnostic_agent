import { useState, useEffect, useCallback } from "react";
import { Phone, PhoneCall, RefreshCw, ChevronDown, ChevronUp } from "lucide-react";
import clsx from "clsx";
import type { PatientRecord } from "../types";

const SEVERITY_COLORS: Record<number, string> = {
  1: "#FF1744",
  2: "#FF6D00",
  3: "#FFD600",
  4: "#00C853",
  5: "#1565C0",
};

function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return iso;
  }
}

function formatPhone(phone: string | null): string {
  if (!phone || phone === "unknown") return "Unknown caller";
  // Simple E.164 → readable
  if (phone.startsWith("+1") && phone.length === 12) {
    return `(${phone.slice(2, 5)}) ${phone.slice(5, 8)}-${phone.slice(8)}`;
  }
  return phone;
}

interface RecordRowProps {
  record: PatientRecord;
}

function RecordRow({ record }: RecordRowProps) {
  const [expanded, setExpanded] = useState(false);

  const severity = record.triage?.severity_level;
  const color = severity ? SEVERITY_COLORS[severity] : "#666";
  const label = record.triage?.severity_label ?? "—";
  const hospital = record.top_hospital?.hospital.name ?? "—";
  const eta = record.top_hospital?.eta_minutes
    ? `${Math.round(record.top_hospital.eta_minutes)} min`
    : "—";
  const complaint = record.patient?.chief_complaint ?? record.transcript?.slice(0, 60) ?? "—";
  const isPhone = record.source === "phone_call";

  return (
    <div className="border border-gray-800 rounded-lg overflow-hidden text-xs">
      {/* Row header */}
      <button
        onClick={() => setExpanded((e) => !e)}
        className="w-full flex items-start gap-3 p-3 hover:bg-gray-800/60 transition-colors text-left"
      >
        {/* Source icon */}
        <div className="mt-0.5 shrink-0">
          {isPhone ? (
            <PhoneCall size={13} className="text-blue-400" />
          ) : (
            <span className="text-gray-500 text-[11px]">⌨️</span>
          )}
        </div>

        {/* Main info */}
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            {/* Severity badge */}
            {severity && (
              <span
                className="inline-block rounded px-1.5 py-0.5 text-[10px] font-bold text-black"
                style={{ backgroundColor: color }}
              >
                ESI {severity}
              </span>
            )}
            <span className="text-gray-300 font-medium truncate">{label}</span>
            <span className="ml-auto text-gray-600 shrink-0">
              {formatTime(record.created_at)}
            </span>
          </div>

          <p className="text-gray-400 truncate">{complaint}</p>

          <div className="flex items-center gap-3 mt-1 text-gray-600">
            {isPhone && (
              <span className="text-blue-500/70">
                {formatPhone(record.caller_phone)}
              </span>
            )}
            <span className="truncate">🏥 {hospital}</span>
            <span className="shrink-0">⏱ {eta}</span>
          </div>
        </div>

        {/* Expand chevron */}
        <div className="shrink-0 mt-1 text-gray-600">
          {expanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
        </div>
      </button>

      {/* Expanded: ER summary */}
      {expanded && record.er_summary && (
        <div className="border-t border-gray-800 bg-gray-900/60 px-3 py-2">
          <p className="text-gray-500 font-medium mb-1 text-[10px] uppercase tracking-wider">
            ER Handoff Summary
          </p>
          <pre className="text-gray-300 font-mono text-[10px] whitespace-pre-wrap leading-relaxed">
            {record.er_summary.full_text}
          </pre>
        </div>
      )}
    </div>
  );
}

// ── Main Panel ────────────────────────────────────────────────────────────────

export function CallsPanel() {
  const [records, setRecords] = useState<PatientRecord[]>([]);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState<"all" | "phone_call" | "web">("all");

  const fetchRecords = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch("/api/patients");
      if (!res.ok) return;
      const data = await res.json();
      setRecords((data.patients ?? []) as PatientRecord[]);
    } catch {
      // silently ignore network errors in the panel
    } finally {
      setLoading(false);
    }
  }, []);

  // Initial load + poll every 10 s
  useEffect(() => {
    fetchRecords();
    const id = setInterval(fetchRecords, 10_000);
    return () => clearInterval(id);
  }, [fetchRecords]);

  const filtered = filter === "all" ? records : records.filter((r) => r.source === filter);

  const phoneCalls = records.filter((r) => r.source === "phone_call").length;
  const webCalls = records.filter((r) => r.source === "web").length;

  return (
    <div className="card flex flex-col gap-3">
      {/* Header */}
      <div className="card-header justify-between">
        <span className="flex items-center gap-2">
          <Phone size={14} className="text-blue-400" />
          Case History
        </span>
        <button
          onClick={fetchRecords}
          disabled={loading}
          className="text-gray-600 hover:text-gray-400 transition-colors"
          title="Refresh"
        >
          <RefreshCw size={12} className={clsx(loading && "animate-spin")} />
        </button>
      </div>

      {/* Filter tabs */}
      <div className="flex border border-gray-800 rounded-lg overflow-hidden">
        {(
          [
            { key: "all", label: `All (${records.length})` },
            { key: "phone_call", label: `📞 Calls (${phoneCalls})` },
            { key: "web", label: `⌨️ Web (${webCalls})` },
          ] as const
        ).map(({ key, label }) => (
          <button
            key={key}
            onClick={() => setFilter(key)}
            className={clsx(
              "flex-1 py-1.5 text-[11px] font-medium transition-colors",
              filter === key
                ? "bg-gray-700 text-white"
                : "text-gray-500 hover:text-gray-300",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Records list */}
      {filtered.length === 0 ? (
        <p className="text-center text-gray-600 text-xs py-6">
          {records.length === 0 ? "No cases yet" : "No cases for this filter"}
        </p>
      ) : (
        <div className="flex flex-col gap-2 max-h-[480px] overflow-y-auto pr-0.5">
          {filtered.map((r) => (
            <RecordRow key={r.session_id} record={r} />
          ))}
        </div>
      )}
    </div>
  );
}
