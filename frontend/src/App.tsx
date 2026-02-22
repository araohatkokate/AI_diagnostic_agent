import { useState, useCallback, useMemo } from "react";
import type { PatientProfile, TriageResult, HospitalRecommendation, ETAResult, ERSummary } from "./types";
import { ChatPanel, type ChatPipelineCallbacks } from "./components/ChatPanel";
import { PatientProfile as PatientProfilePanel } from "./components/PatientProfile";
import { SeverityMeter } from "./components/SeverityMeter";
import { HospitalList } from "./components/HospitalList";
import { ERSummary as ERSummaryPanel } from "./components/ERSummary";
import { CallsPanel } from "./components/CallsPanel";
import { LocationBanner } from "./components/LocationBanner";
import { useLocation } from "./hooks/useLocation";
import { Activity } from "lucide-react";

interface PipelineState {
  patient: PatientProfile | null;
  triage: TriageResult | null;
  hospitals: HospitalRecommendation[];
  eta: ETAResult | null;
  summary: ERSummary | null;
}

const EMPTY: PipelineState = {
  patient: null,
  triage: null,
  hospitals: [],
  eta: null,
  summary: null,
};

export default function App() {
  const [sessionId, setSessionId] = useState<string>(() => crypto.randomUUID());
  const [pipeline, setPipeline] = useState<PipelineState>(EMPTY);
  const { location, setManualAddress } = useLocation();

  const handleReset = useCallback(() => {
    setSessionId(crypto.randomUUID());
    setPipeline(EMPTY);
  }, []);

  const callbacks: ChatPipelineCallbacks = useMemo(
    () => ({
      onPatient:   (d) => setPipeline((p) => ({ ...p, patient: d })),
      onTriage:    (d) => setPipeline((p) => ({ ...p, triage: d })),
      onHospitals: (d) => setPipeline((p) => ({ ...p, hospitals: d })),
      onEta:       (d) => setPipeline((p) => ({ ...p, eta: d })),
      onSummary:   (d) => setPipeline((p) => ({ ...p, summary: d })),
      onReset:     handleReset,
    }),
    [handleReset],
  );

  return (
    <div className="min-h-screen bg-gray-950 text-gray-100">
      {/* ── Header ──────────────────────────────────────────────────────── */}
      <header className="border-b border-gray-800 bg-gray-900/80 backdrop-blur sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-6 py-3 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="text-red-500 text-2xl">🚑</span>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-white">
                AI Emergency Triage Agent
              </h1>
              <p className="text-xs text-gray-500">
                Conversational real-time ER routing
              </p>
            </div>
          </div>
          <div className="flex items-center gap-4">
            <LocationBanner location={location} onManualAddress={setManualAddress} />
            <Activity size={16} className="text-green-400 animate-pulse" />
            <span className="text-xs text-green-400 font-mono">LIVE</span>
          </div>
        </div>
      </header>

      {/* ── Main Grid ────────────────────────────────────────────────────── */}
      <main className="max-w-7xl mx-auto px-6 py-6 grid grid-cols-12 gap-5">

        {/* Left: Conversational AI dispatcher */}
        <div className="col-span-12 lg:col-span-4">
          <ChatPanel sessionId={sessionId} callbacks={callbacks} location={location} />
        </div>

        {/* Middle: Severity + Patient profile */}
        <div className="col-span-12 lg:col-span-4 flex flex-col gap-5">
          {pipeline.triage
            ? <SeverityMeter triage={pipeline.triage} />
            : <EmptySlot label="Severity Assessment" hint="Appears after triage runs" />}
          {pipeline.patient
            ? <PatientProfilePanel patient={pipeline.patient} />
            : <EmptySlot label="Patient Profile" hint="Built from your description" />}
        </div>

        {/* Right: Hospital recommendations + ER summary */}
        <div className="col-span-12 lg:col-span-4 flex flex-col gap-5">
          {pipeline.hospitals.length > 0
            ? <HospitalList hospitals={pipeline.hospitals} eta={pipeline.eta} sessionId={sessionId} />
            : <EmptySlot label="Hospital Recommendations" hint="Top matches shown here" />}
          {pipeline.summary
            ? <ERSummaryPanel summary={pipeline.summary} />
            : <EmptySlot label="ER Handoff Summary" hint="Sent to hospital on dispatch" />}
        </div>

        {/* Bottom row: Case / call history */}
        <div className="col-span-12">
          <CallsPanel />
        </div>

      </main>
    </div>
  );
}

// ── Empty placeholder ─────────────────────────────────────────────────────────
function EmptySlot({ label, hint }: { label: string; hint: string }) {
  return (
    <div className="card border-dashed border-gray-800/60 flex flex-col items-center justify-center py-8 gap-1.5">
      <p className="text-xs font-medium text-gray-700">{label}</p>
      <p className="text-[10px] text-gray-800">{hint}</p>
    </div>
  );
}
