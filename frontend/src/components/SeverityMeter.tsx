import { ShieldAlert } from "lucide-react";
import type { TriageResult } from "../types";
import clsx from "clsx";

interface Props {
  triage: TriageResult;
}

const LEVEL_DESCRIPTIONS = [
  "",
  "Resuscitation required — life-threatening",
  "Emergent — high risk, see within 10 min",
  "Urgent — stable, multiple resources",
  "Less-Urgent — stable, one resource",
  "Non-Urgent — no immediate resources",
];

const BG_MAP: Record<number, string> = {
  1: "bg-red-950/80 border-red-700/50",
  2: "bg-orange-950/80 border-orange-700/50",
  3: "bg-yellow-950/80 border-yellow-700/50",
  4: "bg-green-950/80 border-green-700/50",
  5: "bg-blue-950/80 border-blue-700/50",
};

const NUM_BG: Record<number, string> = {
  1: "bg-red-600",
  2: "bg-orange-500",
  3: "bg-yellow-500",
  4: "bg-green-500",
  5: "bg-blue-600",
};

export function SeverityMeter({ triage }: Props) {
  const lvl = triage.severity_level;

  return (
    <div className={clsx("card border animate-fade-in", BG_MAP[lvl])}>
      <div className="card-header">
        <ShieldAlert size={14} />
        ESI Triage Level
      </div>

      <div className="flex items-center gap-4 mb-4">
        {/* Large level number */}
        <div
          className={clsx(
            "w-16 h-16 rounded-2xl flex items-center justify-center shrink-0 shadow-lg",
            NUM_BG[lvl],
          )}
        >
          <span className="text-3xl font-black text-white">{lvl}</span>
        </div>
        <div>
          <p className="text-xl font-bold text-white">
            {triage.severity_label}
          </p>
          <p className="text-xs text-gray-400 mt-0.5">
            {LEVEL_DESCRIPTIONS[lvl]}
          </p>
        </div>
      </div>

      {/* 5-segment bar */}
      <div className="flex gap-1 mb-4">
        {[1, 2, 3, 4, 5].map((n) => (
          <div
            key={n}
            className={clsx(
              "h-2 flex-1 rounded-full transition-all duration-500",
              n <= lvl ? NUM_BG[n] : "bg-gray-800",
            )}
          />
        ))}
      </div>

      {/* Red flags */}
      {triage.red_flags.length > 0 && (
        <div className="mb-3">
          <p className="text-xs font-semibold text-red-400 mb-1.5">Red Flags</p>
          <ul className="space-y-1">
            {triage.red_flags.map((f) => (
              <li
                key={f}
                className="text-xs text-red-300 flex items-start gap-1.5"
              >
                <span className="mt-0.5">⚠</span> {f}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Reasoning */}
      <p className="text-xs text-gray-400 leading-relaxed border-t border-white/5 pt-3">
        {triage.reasoning}
      </p>

      {/* Specialties */}
      {triage.recommended_specialties.length > 0 && (
        <div className="mt-3 pt-3 border-t border-white/5">
          <p className="text-xs text-gray-500 mb-1.5">Required Specialties</p>
          <div className="flex flex-wrap gap-1">
            {triage.recommended_specialties.slice(0, 5).map((s) => (
              <span
                key={s}
                className="badge bg-gray-800 text-gray-300 border border-gray-700"
              >
                {s}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
