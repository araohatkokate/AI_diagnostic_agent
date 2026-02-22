import { ClipboardList, Copy, Check } from "lucide-react";
import type { ERSummary as ERSummaryType } from "../types";
import { useState } from "react";

interface Props {
  summary: ERSummaryType;
}

export function ERSummary({ summary }: Props) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(summary.full_text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="card border-green-800/30 animate-fade-in">
      <div className="card-header justify-between">
        <span className="flex items-center gap-2">
          <ClipboardList size={14} className="text-green-400" />
          ER Handoff Summary
        </span>
        <button
          onClick={handleCopy}
          className="text-gray-500 hover:text-gray-300 transition-colors"
          title="Copy summary"
        >
          {copied ? (
            <Check size={13} className="text-green-400" />
          ) : (
            <Copy size={13} />
          )}
        </button>
      </div>

      {/* Quick stats bar */}
      <div className="grid grid-cols-2 gap-2 mb-4">
        <QuickStat label="Patient" value={summary.patient_brief} />
        <QuickStat
          label="Severity"
          value={summary.severity_statement}
          highlight
        />
        <QuickStat label="Destination" value={summary.primary_recommendation} />
        <QuickStat label="ETA" value={summary.eta_statement} />
      </div>

      {/* Full text */}
      <div className="bg-gray-800/60 rounded-lg p-3 border border-gray-700/50">
        <pre className="text-xs text-gray-200 font-mono whitespace-pre-wrap leading-relaxed">
          {summary.full_text}
        </pre>
      </div>
    </div>
  );
}

function QuickStat({
  label,
  value,
  highlight = false,
}: {
  label: string;
  value: string;
  highlight?: boolean;
}) {
  return (
    <div className="bg-gray-800/60 rounded-lg px-2.5 py-2">
      <p className="text-[10px] text-gray-500 uppercase tracking-wide mb-0.5">
        {label}
      </p>
      <p
        className={`text-xs font-semibold truncate ${highlight ? "text-red-300" : "text-gray-200"}`}
      >
        {value}
      </p>
    </div>
  );
}
