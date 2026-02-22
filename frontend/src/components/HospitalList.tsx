import { useState } from "react";
import { Building2, Clock, Bed, Navigation, Zap, UserRound, CheckCircle2, XCircle } from "lucide-react";
import type { HospitalRecommendation, ETAResult, Doctor, DoctorBooking } from "../types";
import clsx from "clsx";

interface Props {
  hospitals: HospitalRecommendation[];
  eta: ETAResult | null;
  sessionId: string;
}

function TraumaLevel({ level }: { level: number | null }) {
  if (!level) return null;
  const colors = ["", "bg-red-700", "bg-orange-700", "bg-yellow-700"];
  return (
    <span
      className={clsx(
        "text-[10px] font-bold text-white px-1.5 py-0.5 rounded",
        colors[level] ?? "bg-gray-700",
      )}
    >
      L{level} TRAUMA
    </span>
  );
}

function DoctorRow({
  doctor,
  hospitalId,
  sessionId,
}: {
  doctor: Doctor;
  hospitalId: string;
  sessionId: string;
}) {
  const [booking, setBooking] = useState<DoctorBooking | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleBook = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `/api/hospitals/${hospitalId}/doctors/${doctor.id}/book`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ session_id: sessionId }),
        },
      );
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error((body as { detail?: string }).detail ?? `HTTP ${res.status}`);
      }
      const data: DoctorBooking = await res.json();
      setBooking(data);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Booking failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex items-center justify-between gap-2 py-1.5 border-b border-gray-700/40 last:border-b-0">
      <div className="flex items-center gap-2 min-w-0">
        <span
          className={clsx(
            "shrink-0 w-2 h-2 rounded-full",
            doctor.available ? "bg-green-400" : "bg-red-500",
          )}
        />
        <div className="min-w-0">
          <p className="text-xs font-medium text-white truncate">
            {doctor.name}
            <span className="text-gray-500 font-normal ml-1">{doctor.title}</span>
          </p>
          <p className="text-[10px] text-gray-400 truncate">{doctor.specialty}</p>
          {!doctor.available && (
            <p className="text-[10px] text-orange-400">
              Available in {doctor.next_available_minutes} min
            </p>
          )}
        </div>
      </div>

      <div className="shrink-0">
        {booking ? (
          <div className="flex items-center gap-1 text-[10px] text-green-400 font-mono">
            <CheckCircle2 size={11} />
            {booking.booking_id}
          </div>
        ) : error ? (
          <div className="flex items-center gap-1 text-[10px] text-red-400">
            <XCircle size={11} />
            <span className="max-w-[80px] truncate">{error}</span>
          </div>
        ) : (
          <button
            onClick={handleBook}
            disabled={!doctor.available || loading}
            className={clsx(
              "text-[10px] font-semibold px-2 py-0.5 rounded transition-all",
              doctor.available && !loading
                ? "bg-blue-600 hover:bg-blue-500 text-white"
                : "bg-gray-700 text-gray-500 cursor-not-allowed",
            )}
          >
            {loading ? "…" : "Book"}
          </button>
        )}
      </div>
    </div>
  );
}

export function HospitalList({ hospitals, eta, sessionId }: Props) {
  return (
    <div className="card animate-fade-in">
      <div className="card-header">
        <Building2 size={14} />
        Hospital Recommendations
      </div>

      <div className="flex flex-col gap-4">
        {hospitals.map((rec, idx) => {
          const h = rec.hospital;
          const isTop = idx === 0;
          const etaMin = idx === 0 && eta ? eta.eta_minutes : rec.eta_minutes;
          const etaMethod = idx === 0 && eta ? eta.method : "simulated";

          return (
            <div
              key={h.id}
              className={clsx(
                "rounded-xl p-4 border transition-all",
                isTop
                  ? "border-blue-600/50 bg-blue-950/30"
                  : "border-gray-700/50 bg-gray-800/40",
              )}
            >
              {/* Header row */}
              <div className="flex items-start justify-between gap-2 mb-2">
                <div className="flex items-center gap-2">
                  {isTop && (
                    <span className="badge bg-blue-600 text-white text-[10px] font-bold">
                      ★ TOP MATCH
                    </span>
                  )}
                  <TraumaLevel level={h.trauma_level} />
                </div>
                {/* ETA badge */}
                <div
                  className={clsx(
                    "flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-bold",
                    isTop
                      ? "bg-green-900/70 text-green-300"
                      : "bg-gray-700/70 text-gray-300",
                  )}
                >
                  <Navigation size={11} />
                  {etaMin} min
                  {etaMethod === "google_maps" && (
                    <Zap size={9} className="text-yellow-400" />
                  )}
                </div>
              </div>

              <h3 className="font-semibold text-white text-sm mb-1">
                {h.name}
              </h3>
              {/* Area / county pill */}
              {(h.area || h.county) && (
                <div className="flex items-center gap-1.5 mb-1.5">
                  {h.area && (
                    <span className="badge bg-indigo-900/60 text-indigo-300 text-[10px]">
                      📍 {h.area}
                    </span>
                  )}
                  {h.county && (
                    <span className="badge bg-gray-700/60 text-gray-400 text-[10px]">
                      {h.county}
                    </span>
                  )}
                  {h.distance_km != null && (
                    <span className="badge bg-gray-800 text-gray-400 text-[10px]">
                      {h.distance_km.toFixed(1)} km away
                    </span>
                  )}
                </div>
              )}
              <p className="text-xs text-gray-500 mb-2">{h.address}</p>

              {/* Stats row */}
              <div className="grid grid-cols-3 gap-2 mb-2">
                <Stat
                  icon={<Bed size={11} />}
                  label="Beds"
                  value={h.beds_available}
                  color="text-green-400"
                />
                <Stat
                  icon={<Bed size={11} />}
                  label="ICU"
                  value={h.icu_beds_available}
                  color="text-blue-400"
                />
                <Stat
                  icon={<Clock size={11} />}
                  label="Wait"
                  value={`${h.current_wait_minutes}m`}
                  color="text-yellow-400"
                />
              </div>

              {/* Specialties */}
              <div className="flex flex-wrap gap-1 mb-2">
                {h.specialties.slice(0, 3).map((s) => (
                  <span
                    key={s}
                    className="badge bg-gray-700 text-gray-300 text-[10px]"
                  >
                    {s}
                  </span>
                ))}
                {h.specialties.length > 3 && (
                  <span className="badge bg-gray-800 text-gray-500 text-[10px]">
                    +{h.specialties.length - 3}
                  </span>
                )}
              </div>

              {/* Match reason */}
              <p className="text-[11px] text-gray-400 italic mb-3">
                {rec.match_reason}
              </p>

              {/* Doctors */}
              {h.doctors && h.doctors.length > 0 && (
                <div className="border-t border-gray-700/50 pt-2.5">
                  <div className="flex items-center gap-1.5 mb-1.5">
                    <UserRound size={11} className="text-gray-400" />
                    <span className="text-[10px] font-semibold text-gray-400 uppercase tracking-wide">
                      On-Call Doctors
                    </span>
                  </div>
                  <div>
                    {h.doctors.map((doc) => (
                      <DoctorRow
                        key={doc.id}
                        doctor={doc}
                        hospitalId={h.id}
                        sessionId={sessionId}
                      />
                    ))}
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Stat({
  icon,
  label,
  value,
  color,
}: {
  icon: React.ReactNode;
  label: string;
  value: string | number;
  color: string;
}) {
  return (
    <div className="flex flex-col items-center bg-gray-900/60 rounded-lg p-1.5">
      <span className={clsx("mb-0.5", color)}>{icon}</span>
      <span className={clsx("text-sm font-bold", color)}>{value}</span>
      <span className="text-[10px] text-gray-500">{label}</span>
    </div>
  );
}
