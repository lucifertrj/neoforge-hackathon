import React from "react";

const STYLES: Record<string, string> = {
  PENDING: "bg-amber-500/15 text-amber-300 border-amber-400/35",
  APPROVED: "bg-sky-500/15 text-sky-300 border-sky-400/35",
  EXECUTED: "bg-emerald-500/15 text-emerald-300 border-emerald-400/35",
  REJECTED: "bg-red-500/15 text-red-300 border-red-400/35",
  DELIVERED: "bg-emerald-500/15 text-emerald-300 border-emerald-400/35",
  SHIPPED: "bg-sky-500/15 text-sky-300 border-sky-400/35",
  PROCESSING: "bg-violet-500/15 text-violet-300 border-violet-400/35",
  REFUNDED: "bg-teal-500/15 text-teal-300 border-teal-400/35",
  CANCELLED: "bg-slate-500/15 text-slate-300 border-slate-400/25",
  SUCCESS: "bg-emerald-500/15 text-emerald-300 border-emerald-400/35",
  DENIED: "bg-red-500/20 text-red-300 border-red-500/45",
  BLOCKED: "bg-red-500/20 text-red-300 border-red-500/45",
  WARNING: "bg-amber-500/15 text-amber-300 border-amber-400/35",
  ERROR: "bg-red-500/20 text-red-300 border-red-500/45",
  ELIGIBLE: "bg-emerald-500/15 text-emerald-300 border-emerald-400/35",
  INELIGIBLE: "bg-slate-500/15 text-slate-300 border-slate-400/25",
  PENDING_CREATED: "bg-amber-500/15 text-amber-300 border-amber-400/35",
  DENIED_OR_NOT_FOUND: "bg-red-500/20 text-red-300 border-red-500/45",
  VIP: "bg-amber-400/15 text-amber-200 border-amber-400/40",
  PLUS: "bg-indigo-500/15 text-indigo-300 border-indigo-400/35",
  STANDARD: "bg-slate-500/15 text-slate-300 border-slate-400/25",
  GEMINI: "bg-violet-500/15 text-violet-300 border-violet-400/35",
  FALLBACK: "bg-slate-500/15 text-slate-300 border-slate-400/30",
};

export const StatusBadge: React.FC<{ status: string; className?: string }> = ({
  status,
  className = "",
}) => {
  const key = (status || "UNKNOWN").toUpperCase();
  const cls = STYLES[key] || "bg-slate-500/15 text-slate-300 border-slate-400/25";
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider ${cls} ${className}`}
    >
      {key.replace(/_/g, " ")}
    </span>
  );
};
