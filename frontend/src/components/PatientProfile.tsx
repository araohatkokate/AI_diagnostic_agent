import { User, AlertTriangle, Pill, Heart } from "lucide-react";
import type { PatientProfile as PatientProfileType } from "../types";
import clsx from "clsx";

interface Props {
  patient: PatientProfileType;
}

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  if (!value || (Array.isArray(value) && value.length === 0)) return null;
  return (
    <div className="flex gap-2 text-sm">
      <span className="w-28 shrink-0 text-gray-500 text-xs pt-0.5">
        {label}
      </span>
      <span className="text-gray-200 flex-1">{value}</span>
    </div>
  );
}

function TagList({ items }: { items: string[] }) {
  if (!items.length) return null;
  return (
    <div className="flex flex-wrap gap-1">
      {items.map((i) => (
        <span
          key={i}
          className="badge bg-gray-800 text-gray-300 border border-gray-700"
        >
          {i}
        </span>
      ))}
    </div>
  );
}

export function PatientProfile({ patient }: Props) {
  const statusFlags = [
    !patient.conscious && {
      label: "UNCONSCIOUS",
      color: "bg-red-900 text-red-200",
    },
    !patient.breathing && {
      label: "NOT BREATHING",
      color: "bg-red-900 text-red-200",
    },
    patient.bleeding && {
      label: "BLEEDING",
      color: "bg-orange-900 text-orange-200",
    },
    patient.trauma && {
      label: "TRAUMA",
      color: "bg-yellow-900 text-yellow-200",
    },
  ].filter(Boolean) as { label: string; color: string }[];

  return (
    <div className="card animate-fade-in">
      <div className="card-header">
        <User size={14} />
        Patient Profile
      </div>

      {/* Critical flags */}
      {statusFlags.length > 0 && (
        <div className="flex flex-wrap gap-1.5 mb-3">
          {statusFlags.map((f) => (
            <span
              key={f.label}
              className={clsx("badge font-semibold", f.color)}
            >
              <AlertTriangle size={10} className="mr-1" />
              {f.label}
            </span>
          ))}
        </div>
      )}

      <div className="flex flex-col gap-2.5">
        <Row
          label="Identity"
          value={
            patient.age || patient.sex
              ? `${patient.age ?? "?"}yo ${patient.sex ?? "Unknown"}`
              : null
          }
        />
        <Row label="Chief Complaint" value={patient.chief_complaint} />
        <Row
          label="Onset"
          value={
            patient.onset_minutes != null
              ? `${patient.onset_minutes} min ago`
              : null
          }
        />
        <Row
          label="Pain"
          value={patient.pain_scale != null ? `${patient.pain_scale}/10` : null}
        />

        {patient.symptoms.length > 0 && (
          <div className="flex gap-2">
            <span className="w-28 shrink-0 text-gray-500 text-xs pt-0.5">
              Symptoms
            </span>
            <TagList items={patient.symptoms} />
          </div>
        )}

        {patient.pre_existing_conditions.length > 0 && (
          <div className="flex gap-2">
            <span className="w-28 shrink-0 text-gray-500 text-xs pt-0.5">
              <Heart size={11} className="inline mr-1" />
              PMH
            </span>
            <TagList items={patient.pre_existing_conditions} />
          </div>
        )}

        {patient.medications.length > 0 && (
          <div className="flex gap-2">
            <span className="w-28 shrink-0 text-gray-500 text-xs pt-0.5">
              <Pill size={11} className="inline mr-1" />
              Meds
            </span>
            <TagList items={patient.medications} />
          </div>
        )}

        {patient.allergies.length > 0 && (
          <div className="flex gap-2">
            <span className="w-28 shrink-0 text-gray-500 text-xs pt-0.5 text-red-400">
              Allergies
            </span>
            <TagList items={patient.allergies} />
          </div>
        )}

        {patient.additional_notes && (
          <p className="text-xs text-gray-400 border-t border-gray-800 pt-2 mt-1 italic">
            {patient.additional_notes}
          </p>
        )}
      </div>
    </div>
  );
}
