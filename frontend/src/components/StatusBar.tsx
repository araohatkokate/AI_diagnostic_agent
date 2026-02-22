import { type PipelineStatus } from "../types";
import { Loader2, CheckCircle2, AlertCircle, Mic, Cpu } from "lucide-react";
import clsx from "clsx";

interface Props {
  status: PipelineStatus;
  message: string;
}

const ICON_MAP: Record<PipelineStatus, React.ReactNode> = {
  idle: null,
  recording: <Mic size={13} className="text-red-400 animate-pulse" />,
  transcribing: <Loader2 size={13} className="text-yellow-400 animate-spin" />,
  processing: <Cpu size={13} className="text-blue-400 animate-pulse" />,
  complete: <CheckCircle2 size={13} className="text-green-400" />,
  error: <AlertCircle size={13} className="text-red-400" />,
};

const COLOR_MAP: Record<PipelineStatus, string> = {
  idle: "bg-gray-900 text-gray-500",
  recording: "bg-red-950/60 text-red-300 border-red-900/50",
  transcribing: "bg-yellow-950/60 text-yellow-300 border-yellow-900/50",
  processing: "bg-blue-950/60 text-blue-300 border-blue-900/50",
  complete: "bg-green-950/60 text-green-300 border-green-900/50",
  error: "bg-red-950/60 text-red-300 border-red-900/50",
};

export function StatusBar({ status, message }: Props) {
  if (status === "idle") return null;

  return (
    <div
      className={clsx(
        "border-b px-6 py-2 text-xs font-mono flex items-center gap-2 transition-all duration-300",
        COLOR_MAP[status],
      )}
    >
      {ICON_MAP[status]}
      <span>{message}</span>
    </div>
  );
}
