"use client";

import { useMemo, useState, useRef, useEffect } from "react";

type AnalyzeResponse = {
  emr: any;
  differential: any;
  icd: any;
  patient_summary: string;
  spoken_response: string; // ✅ NEW
};

const SAMPLE_CASES: Record<string, string> = {
  Pneumonia: `Doctor: What brings you in today?
Patient: I’ve had a fever for 3 days and a bad cough with yellow mucus.
Doctor: Any chest pain or shortness of breath?
Patient: Slight shortness of breath when climbing stairs. I feel tired.
Doctor: Any medical history?
Patient: No major conditions. No allergies. Not taking medications.`,
};

function downloadJson(filename: string, data: any) {
  const blob = new Blob([JSON.stringify(data, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export default function Page() {
  const [isRecording, setIsRecording] = useState(false);
  const [sttSupported, setSttSupported] = useState(true);
  const recognitionRef = useRef<any>(null);

  const [transcript, setTranscript] = useState("");
  const [loading, setLoading] = useState(false);
  const [res, setRes] = useState<AnalyzeResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  // -----------------------------
  // STT INITIALIZATION
  // -----------------------------
  useEffect(() => {
    const SpeechRecognition =
      (window as any).SpeechRecognition ||
      (window as any).webkitSpeechRecognition;

    if (!SpeechRecognition) {
      setSttSupported(false);
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = "en-US";

    recognition.onresult = (event: any) => {
      let finalText = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const chunk = event.results[i][0].transcript;
        if (event.results[i].isFinal) finalText += chunk + " ";
      }
      if (finalText.trim()) {
        setTranscript((prev) => (prev + " " + finalText).trim());
      }
    };

    recognition.onend = () => setIsRecording(false);
    recognitionRef.current = recognition;
  }, []);

  function startSTT() {
    if (!recognitionRef.current) return;
    recognitionRef.current.start();
    setIsRecording(true);
  }

  function stopSTT() {
    if (!recognitionRef.current) return;
    recognitionRef.current.stop();
    setIsRecording(false);
  }

  // -----------------------------
  // ✅ ELEVENLABS TTS
  // -----------------------------
  async function speakWithElevenLabs(text: string) {
    try {
      const r = await fetch("http://localhost:8000/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });

      if (!r.ok) {
        const txt = await r.text();
        throw new Error(txt);
      }

      const blob = await r.blob();
      const audioUrl = URL.createObjectURL(blob);

      if (audioRef.current) {
        audioRef.current.pause();
      }

      const audio = new Audio(audioUrl);
      audioRef.current = audio;
      audio.play();
    } catch (err: any) {
      setError(err.message || "TTS failed");
    }
  }

  function stopSpeaking() {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
  }

  const redFlags: string[] = useMemo(() => {
    if (!res?.differential) return [];
    return res.differential.red_flags || [];
  }, [res]);

  async function runAnalyze() {
    setLoading(true);
    setError(null);
    setRes(null);

    try {
      const r = await fetch("http://localhost:8000/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ transcript }),
      });

      if (!r.ok) throw new Error(await r.text());

      const data = (await r.json()) as AnalyzeResponse;
      setRes(data);

      // 🔥 Automatically speak conversational script
      if (data.spoken_response) {
        speakWithElevenLabs(data.spoken_response);
      }
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main style={{ padding: 24 }}>
      <h1>Axxess Diagnostic Assistant</h1>

      <textarea
        value={transcript}
        onChange={(e) => setTranscript(e.target.value)}
        style={{ width: "100%", height: 200 }}
      />

      <div style={{ marginTop: 10 }}>
        {sttSupported &&
          (!isRecording ? (
            <button onClick={startSTT}>🎤 Start Recording</button>
          ) : (
            <button onClick={stopSTT}>⏹ Stop Recording</button>
          ))}

        <button onClick={runAnalyze}>
          {loading ? "Generating..." : "Generate Insights"}
        </button>

        {res && (
          <>
            <button onClick={() => downloadJson("emr.json", res)}>
              Export EMR
            </button>

            {/* 🔥 Speak conversational script */}
            <button onClick={() => speakWithElevenLabs(res.spoken_response)}>
              🔊 Speak Response
            </button>

            <button onClick={stopSpeaking}>🛑 Stop</button>
          </>
        )}
      </div>

      {error && <div style={{ color: "red" }}>{error}</div>}

      {res && (
        <>
          {redFlags.length > 0 && (
            <div style={{ color: "red" }}>
              ⚠ Red Flags: {redFlags.join(", ")}
            </div>
          )}

          <Card title="EMR" value={res.emr} />
          <Card title="Differential" value={res.differential} />
          <Card title="ICD" value={res.icd} />
          <TextCard title="Patient Summary" value={res.patient_summary} />
        </>
      )}
    </main>
  );
}

function Card({ title, value }: { title: string; value: any }) {
  return (
    <div style={{ marginTop: 20 }}>
      <h3>{title}</h3>
      <pre>{JSON.stringify(value, null, 2)}</pre>
    </div>
  );
}

function TextCard({ title, value }: { title: string; value?: string }) {
  return (
    <div style={{ marginTop: 20 }}>
      <h3>{title}</h3>
      <div>{value ?? "—"}</div>
    </div>
  );
}