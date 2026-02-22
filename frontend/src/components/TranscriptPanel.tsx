import { FileText, Copy, Check } from "lucide-react";
import { useState } from "react";

interface Props {
  transcript: string;
}

export function TranscriptPanel({ transcript }: Props) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(transcript);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="card animate-fade-in">
      <div className="card-header justify-between">
        <span className="flex items-center gap-2">
          <FileText size={14} />
          Live Transcript
        </span>
        <button
          onClick={handleCopy}
          className="text-gray-500 hover:text-gray-300 transition-colors"
          title="Copy transcript"
        >
          {copied ? (
            <Check size={13} className="text-green-400" />
          ) : (
            <Copy size={13} />
          )}
        </button>
      </div>
      <p className="text-sm text-gray-300 leading-relaxed font-mono whitespace-pre-wrap break-words max-h-48 overflow-y-auto">
        {transcript}
      </p>
    </div>
  );
}
