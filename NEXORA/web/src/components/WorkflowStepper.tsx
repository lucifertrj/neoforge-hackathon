import React from "react";
import { Check, Clock, ShieldAlert, Zap } from "lucide-react";

export const WorkflowStepper: React.FC<{ status: string }> = ({ status }) => {
  const s = (status || "").toUpperCase();

  const stages = [
    { key: "req", label: "Requested" },
    { key: "rev", label: "Human Review" },
    { key: "dec", label: s === "REJECTED" ? "Rejected" : "Approved" },
    { key: "exe", label: "Mock Executed" },
  ];

  const getState = (idx: number): "done" | "active" | "rejected" | "idle" => {
    if (s === "PENDING") return idx === 0 ? "done" : idx === 1 ? "active" : "idle";
    if (s === "APPROVED") return idx <= 1 ? "done" : idx === 2 ? "active" : "idle";
    if (s === "EXECUTED") return "done";
    if (s === "REJECTED") return idx <= 1 ? "done" : idx === 2 ? "rejected" : "idle";
    return "idle";
  };

  return (
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 my-3">
      {stages.map((st, idx) => {
        const state = getState(idx);
        const cls =
          state === "done"
            ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
            : state === "active"
            ? "border-sky-500/45 bg-sky-500/12 text-sky-200 shadow-[0_0_20px_-8px_rgba(56,189,248,0.5)]"
            : state === "rejected"
            ? "border-red-500/45 bg-red-500/12 text-red-300"
            : "border-white/8 bg-white/[0.02] text-slate-500";
        return (
          <div
            key={st.key}
            className={`flex items-center justify-center gap-1.5 rounded-lg border px-2.5 py-1.5 font-mono text-[11px] font-medium ${cls}`}
          >
            {state === "done" && <Check className="h-3 w-3 shrink-0" />}
            {state === "active" && (idx === 2 ? <Zap className="h-3 w-3 shrink-0" /> : <Clock className="h-3 w-3 shrink-0" />)}
            {state === "rejected" && <ShieldAlert className="h-3 w-3 shrink-0" />}
            <span className="truncate">{idx + 1}. {st.label}</span>
          </div>
        );
      })}
    </div>
  );
};
