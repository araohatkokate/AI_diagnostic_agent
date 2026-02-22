import { useState } from "react";
import type { UserLocation, LocationStatus } from "../hooks/useLocation";

interface Props {
  location: UserLocation;
  onManualAddress: (address: string) => void;
}

const STATUS_STYLES: Record<LocationStatus, string> = {
  idle:       "bg-gray-700 text-gray-300",
  requesting: "bg-blue-900 text-blue-300",
  granted:    "bg-green-900 text-green-300",
  denied:     "bg-red-900 text-red-300",
};

const STATUS_ICON: Record<LocationStatus, string> = {
  idle:       "●",
  requesting: "◌",
  granted:    "◉",
  denied:     "✕",
};

const STATUS_LABEL: Record<LocationStatus, string> = {
  idle:       "Location not requested",
  requesting: "Requesting location…",
  granted:    "",   // replaced by address
  denied:     "Location unavailable",
};

export function LocationBanner({ location, onManualAddress }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");

  const submit = () => {
    if (draft.trim()) {
      onManualAddress(draft.trim());
      setDraft("");
    }
    setEditing(false);
  };

  const label =
    location.status === "granted" && location.address
      ? location.address
      : STATUS_LABEL[location.status];

  return (
    <div
      className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-sm ${STATUS_STYLES[location.status]}`}
    >
      <span className="text-xs font-bold">{STATUS_ICON[location.status]}</span>

      {editing ? (
        <>
          <input
            autoFocus
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submit()}
            placeholder="Enter your address…"
            className="bg-transparent flex-1 outline-none placeholder-red-400 text-red-200"
          />
          <button
            onClick={submit}
            className="text-xs underline opacity-70 hover:opacity-100"
          >
            OK
          </button>
        </>
      ) : (
        <>
          <span className="flex-1 truncate">{label || "—"}</span>
          {location.status === "denied" && (
            <button
              onClick={() => setEditing(true)}
              className="text-xs underline opacity-70 hover:opacity-100 whitespace-nowrap"
            >
              Enter manually
            </button>
          )}
          {location.status === "granted" && (
            <button
              onClick={() => setEditing(true)}
              className="text-xs underline opacity-50 hover:opacity-100 whitespace-nowrap"
            >
              Change
            </button>
          )}
        </>
      )}
    </div>
  );
}
