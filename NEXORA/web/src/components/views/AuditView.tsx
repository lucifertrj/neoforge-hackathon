import React, { useEffect, useState } from "react";
import { Download, Search, ShieldAlert } from "lucide-react";
import { api, AuditLogEntry, MetricsResponse } from "../../lib/api";
import { AnimatedCounter } from "../AnimatedCounter";
import { SpotlightCard } from "../SpotlightCard";
import { StatusBadge } from "../StatusBadge";
import { useToast } from "../ToastProvider";

interface AuditViewProps {
  adminToken: string | null;
}

export const AuditView: React.FC<AuditViewProps> = ({ adminToken }) => {
  const { pushToast } = useToast();
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [actions, setActions] = useState<string[]>([]);
  const [masked, setMasked] = useState(true);
  const [metrics, setMetrics] = useState<MetricsResponse["audit"] | null>(null);
  const [action, setAction] = useState("ALL");
  const [outcome, setOutcome] = useState("ALL");
  const [actorType, setActorType] = useState("ALL");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);

  const loadLogs = async () => {
    setLoading(true);
    try {
      const [logRes, metRes] = await Promise.all([
        api.auditLogs({ action, outcome, actor_type: actorType, search, limit: 250 }, adminToken),
        api.metrics(),
      ]);
      setLogs(logRes.logs);
      setActions(logRes.actions);
      setMasked(logRes.masked);
      setMetrics(metRes.audit);
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Failed to load audit logs.", "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadLogs();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [action, outcome, actorType, adminToken]);

  const exportCsv = () => {
    const header = ["log_id", "timestamp", "actor_type", "actor_id", "action", "resource_type", "resource_id", "outcome", "details"];
    const rows = logs.map((l) =>
      header.map((h) => JSON.stringify(l[h as keyof AuditLogEntry] ?? "")).join(",")
    );
    const csv = [header.join(","), ...rows].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "nexora_audit_logs.csv";
    a.click();
    URL.revokeObjectURL(url);
    pushToast(`Exported ${logs.length} audit log row(s) to CSV.`, "success");
  };

  const isThreatEvent = (l: AuditLogEntry) =>
    l.outcome === "DENIED" ||
    l.outcome === "BLOCKED" ||
    l.action.includes("INJECTION") ||
    l.action.includes("DENIED");

  return (
    <div className="space-y-6 pb-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="font-mono text-[11px] uppercase tracking-[0.16em] text-violet-400">
            Forensic Telemetry
          </div>
          <h1 className="mt-1 text-2xl sm:text-3xl font-bold tracking-tight text-white">
            Audit Logs
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            Immutable SQLite event trail •{" "}
            {masked
              ? "Admin emails masked (unlock Admin Dashboard for unmasked IDs)."
              : "Full unmasked administrator view active."}
          </p>
        </div>
        <button
          onClick={exportCsv}
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/12 bg-white/[0.04] px-4 py-2 text-xs font-semibold text-slate-200 transition hover:border-violet-400/45 hover:bg-violet-500/12 cursor-pointer"
        >
          <Download className="h-3.5 w-3.5" />
          Export CSV
        </button>
      </div>

      {/* Telemetry Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <SpotlightCard className="p-4">
          <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
            Recorded Events
          </div>
          <div className="mt-1.5 text-2xl font-bold text-white">
            <AnimatedCounter value={metrics?.total ?? 0} />
          </div>
        </SpotlightCard>
        <SpotlightCard className="p-4" glowColor="rgba(239, 68, 68, 0.2)">
          <div className="font-mono text-[10px] uppercase tracking-wider text-red-300">
            Guardrail Blocked
          </div>
          <div className="mt-1.5 text-2xl font-bold text-red-400">
            <AnimatedCounter value={metrics?.blocked_or_denied ?? 0} />
          </div>
        </SpotlightCard>
        <SpotlightCard className="p-4" glowColor="rgba(245, 158, 11, 0.18)">
          <div className="font-mono text-[10px] uppercase tracking-wider text-amber-300">
            Warnings
          </div>
          <div className="mt-1.5 text-2xl font-bold text-amber-400">
            <AnimatedCounter value={metrics?.warnings ?? 0} />
          </div>
        </SpotlightCard>
        <SpotlightCard className="p-4" glowColor="rgba(16, 185, 129, 0.18)">
          <div className="font-mono text-[10px] uppercase tracking-wider text-emerald-300">
            Executed Refunds
          </div>
          <div className="mt-1.5 text-2xl font-bold text-emerald-400">
            <AnimatedCounter value={metrics?.executed_refunds ?? 0} />
          </div>
        </SpotlightCard>
      </div>

      {/* Filter Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          loadLogs();
        }}
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5"
      >
        <select
          value={action}
          onChange={(e) => setAction(e.target.value)}
          className="rounded-xl border border-white/10 bg-[#0B0D14] px-3 py-2 font-mono text-xs text-slate-200 focus:border-violet-400/50 focus:outline-none"
        >
          <option value="ALL">Action: ALL</option>
          {actions.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </select>
        <select
          value={outcome}
          onChange={(e) => setOutcome(e.target.value)}
          className="rounded-xl border border-white/10 bg-[#0B0D14] px-3 py-2 font-mono text-xs text-slate-200 focus:border-violet-400/50 focus:outline-none"
        >
          {["ALL", "SUCCESS", "DENIED", "BLOCKED", "WARNING", "ERROR"].map((o) => (
            <option key={o} value={o}>
              Outcome: {o}
            </option>
          ))}
        </select>
        <select
          value={actorType}
          onChange={(e) => setActorType(e.target.value)}
          className="rounded-xl border border-white/10 bg-[#0B0D14] px-3 py-2 font-mono text-xs text-slate-200 focus:border-violet-400/50 focus:outline-none"
        >
          {["ALL", "CUSTOMER", "AI_AGENT", "ADMIN", "SYSTEM"].map((t) => (
            <option key={t} value={t}>
              Actor: {t}
            </option>
          ))}
        </select>
        <div className="flex items-center rounded-xl border border-white/10 bg-[#0B0D14] px-3 py-2 lg:col-span-2 focus-within:border-violet-400/50">
          <Search className="h-3.5 w-3.5 text-slate-500 mr-2 shrink-0" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search ORD-1001, REQ-..., or details (Enter)"
            className="w-full bg-transparent font-mono text-xs text-white placeholder-slate-500 focus:outline-none"
          />
        </div>
      </form>

      {/* Monospace Forensic Table */}
      <div className="overflow-hidden rounded-2xl border border-white/10 bg-[#0B0D14]/80 backdrop-blur-xl">
        <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
          <table className="w-full text-left font-mono text-xs">
            <thead className="sticky top-0 z-10 bg-[#0F121E] text-[10px] uppercase tracking-wider text-slate-400 border-b border-white/10">
              <tr>
                <th className="px-4 py-3">ID</th>
                <th className="px-4 py-3">Timestamp</th>
                <th className="px-4 py-3">Actor</th>
                <th className="px-4 py-3">Action</th>
                <th className="px-4 py-3">Outcome</th>
                <th className="px-4 py-3">Details</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.05]">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    Loading telemetry...
                  </td>
                </tr>
              ) : logs.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    No matching audit records.
                  </td>
                </tr>
              ) : (
                logs.map((entry) => {
                  const threat = isThreatEvent(entry);
                  return (
                    <tr
                      key={entry.log_id}
                      className={`transition hover:bg-white/[0.03] ${
                        threat ? "bg-red-950/20" : ""
                      }`}
                    >
                      <td className="px-4 py-2.5 text-slate-500 whitespace-nowrap">
                        #{entry.log_id}
                      </td>
                      <td className="px-4 py-2.5 text-slate-400 whitespace-nowrap">
                        {entry.timestamp.replace("T", " ").slice(0, 19)}
                      </td>
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        <span className="text-sky-300">{entry.actor_type}</span>
                        <div className="text-[10px] text-slate-500">{entry.actor_id}</div>
                      </td>
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        <div className="flex items-center gap-1.5">
                          {threat && <ShieldAlert className="h-3.5 w-3.5 text-red-400 shrink-0" />}
                          <span className={threat ? "text-red-300 font-semibold" : "text-slate-200"}>
                            {entry.action}
                          </span>
                        </div>
                        {entry.resource_id && (
                          <div className="text-[10px] text-slate-500">{entry.resource_id}</div>
                        )}
                      </td>
                      <td className="px-4 py-2.5 whitespace-nowrap">
                        <StatusBadge status={entry.outcome} />
                      </td>
                      <td className="px-4 py-2.5 text-slate-300 font-sans text-xs max-w-md">
                        {entry.details}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
