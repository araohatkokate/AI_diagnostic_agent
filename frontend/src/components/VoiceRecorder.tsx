


import { useState, useRef, useCallback } from "react";
import { Mic, MicOff, Send, Square, Play } from "lucide-react";
import clsx from "clsx";
import type { PipelineStatus } from "../types";

// ── Demo scenarios ────────────────────────────────────────────────────────────
const DEMO_SCENARIOS = [
  {
    label: "♥ Cardiac (58M)",
    text: "Help! My husband is 58 years old, he's been having crushing chest pain for the last 20 minutes. It's radiating down his left arm and he's sweating heavily. He has a history of high blood pressure and takes metoprolol. He's conscious but says the pain is about a 9 out of 10. He's having trouble breathing.",
  },
  {
    label: "🧠 Stroke (72F)",
    text: "My mother is 72 years old, she suddenly can't speak properly and the right side of her face is drooping. Her right arm is very weak. This started about 15 minutes ago out of nowhere. She's conscious and trying to say something but the words aren't coming out right. She has diabetes and atrial fibrillation.",
  },
  {
    label: "🚗 Trauma (34M)",
    text: "There's been a car accident on Highway 9. A 34-year-old male driver was hit at high speed, significant damage to the vehicle. He's conscious but confused, has a large laceration on his head, possible broken right leg, and is complaining of severe abdominal pain. He's been in and out of consciousness.",
  },
  {
    label: "🍼 Pediatric (4F)",
    text: "My 4-year-old daughter is having trouble breathing. She was stung by a bee about 10 minutes ago and her lips are starting to swell. She's wheezing and seems scared. Her skin is getting blotchy and red. She doesn't have an EpiPen. Please hurry!",
  },
];

interface Props {
  status: PipelineStatus;
  onAudioReady: (blob: Blob) => void;
  onTextSubmit: (text: string) => void;
  onStatusChange: (s: PipelineStatus) => void;
}

export function VoiceRecorder({
  status,
  onAudioReady,
  onTextSubmit,
  onStatusChange,
}: Props) {
  const [isRecording, setIsRecording] = useState(false);
  const [demoText, setDemoText] = useState("");
  const [tab, setTab] = useState<"voice" | "text">("voice");
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  const startRecording = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      // Lower bitrate → smaller file → faster upload & faster Whisper processing
      const mr = new MediaRecorder(stream, {
        mimeType: "audio/webm;codecs=opus",
        audioBitsPerSecond: 16_000,
      });
      mediaRecorderRef.current = mr;
      chunksRef.current = [];

      mr.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };

      mr.onstop = () => {
        const blob = new Blob(chunksRef.current, { type: "audio/webm" });
        stream.getTracks().forEach((t) => t.stop());
        onAudioReady(blob);
      };

      mr.start(250);
      setIsRecording(true);
      onStatusChange("recording");
    } catch {
      alert("Microphone access denied. Use the text tab instead.");
    }
  }, [onAudioReady, onStatusChange]);

  const stopRecording = useCallback(() => {
    mediaRecorderRef.current?.stop();
    setIsRecording(false);
    onStatusChange("transcribing");
  }, [onStatusChange]);

  const isActive = status === "processing" || status === "transcribing";

  return (
    <div className="card">
      <div className="card-header">
        <Mic size={14} />
        Emergency Input
      </div>

      {/* Tabs */}
      <div className="flex border border-gray-800 rounded-lg overflow-hidden mb-4">
        {(["voice", "text"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={clsx(
              "flex-1 py-1.5 text-xs font-medium transition-colors",
              tab === t
                ? "bg-gray-700 text-white"
                : "text-gray-500 hover:text-gray-300",
            )}
          >
            {t === "voice" ? "🎙 Voice" : "⌨️ Text"}
          </button>
        ))}
      </div>

      {tab === "voice" ? (
        <div className="flex flex-col items-center gap-5 py-4">
          {/* Pulsing Record Button */}
          <div className="relative flex items-center justify-center">
            {isRecording && (
              <span className="absolute w-20 h-20 rounded-full bg-red-600/20 record-pulse" />
            )}
            <button
              onClick={isRecording ? stopRecording : startRecording}
              disabled={isActive}
              className={clsx(
                "relative w-16 h-16 rounded-full flex items-center justify-center transition-all duration-200 shadow-lg",
                isRecording
                  ? "bg-red-600 hover:bg-red-500 ring-4 ring-red-600/40"
                  : "bg-gray-800 hover:bg-gray-700 ring-2 ring-gray-700",
                isActive && "opacity-40 cursor-not-allowed",
              )}
            >
              {isRecording ? (
                <Square size={22} className="text-white fill-white" />
              ) : (
                <Mic size={22} className="text-gray-300" />
              )}
            </button>
          </div>
          <p className="text-xs text-gray-500 text-center">
            {isRecording
              ? "Recording… press stop when done"
              : "Press to record emergency call audio"}
          </p>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          {/* Demo presets */}
          <div className="grid grid-cols-2 gap-1.5">
            {DEMO_SCENARIOS.map((s) => (
              <button
                key={s.label}
                onClick={() => setDemoText(s.text)}
                disabled={isActive}
                className="text-left text-xs bg-gray-800 hover:bg-gray-700 rounded-lg px-2.5 py-2 
                           text-gray-300 transition-colors disabled:opacity-40"
              >
                {s.label}
              </button>
            ))}
          </div>

          <textarea
            value={demoText}
            onChange={(e) => setDemoText(e.target.value)}
            placeholder="Paste or type emergency call transcript…"
            disabled={isActive}
            rows={6}
            className="w-full bg-gray-800 border border-gray-700 rounded-lg px-3 py-2 text-sm 
                       text-gray-200 placeholder-gray-600 resize-none focus:outline-none 
                       focus:ring-1 focus:ring-blue-500 disabled:opacity-40"
          />
          <button
            onClick={() => demoText.trim() && onTextSubmit(demoText.trim())}
            disabled={!demoText.trim() || isActive}
            className="btn-primary justify-center"
          >
            <Send size={14} />
            Run Triage Pipeline
          </button>
        </div>
      )}
    </div>
  );
}
