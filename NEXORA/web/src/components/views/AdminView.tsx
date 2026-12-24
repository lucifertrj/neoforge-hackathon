import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  KeyRound,
  Loader2,
  Lock,
  Play,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { api, MetricsResponse, RefundRequestRecord } from "../../lib/api";
import { AnimatedCounter } from "../AnimatedCounter";
import { SpotlightCard } from "../SpotlightCard";
import { StatusBadge } from "../StatusBadge";
import { WorkflowStepper } from "../WorkflowStepper";
import { useToast } from "../ToastProvider";

interface AdminViewProps {
  adminToken: string | null;
  adminId: string | null;
  onAdminAuth: (token: string | null, adminId: string | null) => void;
  onStateChanged: () => void;
}

export const AdminView: React.FC<AdminViewProps> = ({
  adminToken,
  adminId,
  onAdminAuth,
  onStateChanged,
}) => {
  const { pushToast } = useToast();
  const [loginId, setLoginId] = useState("admin@nexora.local");
  const [passcode, setPasscode] = useState("");
  const [authLoading, setAuthLoading] = useState(false);

  const [statusFilter, setStatusFilter] = useState("ALL");
  const [requests, setRequests] = useState<RefundRequestRecord[]>([]);
  const [metrics, setMetrics] = useState<MetricsResponse["refunds"] | null>(null);
  const [notesMap, setNotesMap] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [loadingList, setLoadingList] = useState(false);

  const loadQueue = async (token: string, filter = statusFilter) => {
    setLoadingList(true);
    try {
      const res = await api.adminRefunds(token, filter);
      setRequests(res.requests);
      setMetrics(res.metrics);
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Failed to load admin queue.", "error");
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    if (adminToken) loadQueue(adminToken, statusFilter);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [adminToken, statusFilter]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthLoading(true);
    try {
      const res = await api.adminLogin(loginId, passcode);
      onAdminAuth(res.token, res.admin_id);
      setPasscode("");
      pushToast(`Authenticated as ${res.admin_id}.`, "success");
      onStateChanged();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Invalid passcode.", "error");
      onStateChanged();
    } finally {
      setAuthLoading(false);
    }
  };

  const handleLogout = async () => {
    if (adminToken) {
      await api.adminLogout(adminToken).catch(() => {});
    }
    onAdminAuth(null, null);
    pushToast("Admin Control Room locked.", "info");
    onStateChanged();
  };

  const runAction = async (
    requestId: string,
    action: "approve" | "reject" | "execute"
  ) => {
    if (!adminToken) return;
    setBusyId(`${requestId}:${action}`);
    try {
      if (action === "approve") {
        await api.adminApprove(adminToken, requestId, notesMap[requestId] || "");
        pushToast(`Approved ${requestId}. Ready for mock execution.`, "success");
      } else if (action === "reject") {
        await api.adminReject(adminToken, requestId, notesMap[requestId] || "");
        pushToast(`Rejected ${requestId} and recorded reviewer notes.`, "info");
      } else {
        const res = await api.adminExecute(adminToken, requestId);
        pushToast(
          `Executed mock refund ${res.request.mock_refund_ref} after SQLite verification.`,
          "success"
        );
      }
      await loadQueue(adminToken, statusFilter);
      onStateChanged();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Action failed.", "error");
      onStateChanged();
    } finally {
      setBusyId(null);
    }
  };

  if (!adminToken) {
    return (
      <div className="flex min-h-[72vh] items-center justify-center px-4">
        <SpotlightCard className="w-full max-w-md p-7" glowColor="rgba(124, 58, 237, 0.24)">
          <div className="mb-5 flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-violet-400/35 bg-violet-600/20 text-violet-300">
              <KeyRound className="h-5 w-5" />
            </div>
            <div>
              <div className="font-mono text-[10px] uppercase tracking-[0.16em] text-amber-300">
                Security Gate
              </div>
              <h1 className="text-xl font-bold text-white">Admin Approval Control Room</h1>
            </div>
          </div>

          <p className="text-xs leading-relaxed text-slate-400 mb-5">
            AI agents and customers cannot approve or execute refunds. Authenticate with the
            administrator passcode to unlock human review actions.{" "}
            <span className="font-mono text-slate-300">Demo default: admin123</span>
          </p>

          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Administrator ID
              </label>
              <input
                value={loginId}
                onChange={(e) => setLoginId(e.target.value)}
                required
                className="w-full rounded-xl border border-white/12 bg-[#05050A] px-3.5 py-2.5 font-mono text-sm text-white focus:border-violet-400/60 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-300 mb-1.5">
                Passcode
              </label>
              <input
                type="password"
                value={passcode}
                onChange={(e) => setPasscode(e.target.value)}
                required
                placeholder="Enter ADMIN_PASSCODE"
                className="w-full rounded-xl border border-white/12 bg-[#05050A] px-3.5 py-2.5 font-mono text-sm text-white focus:border-violet-400/60 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={authLoading}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-violet-600 to-indigo-600 px-4 py-2.5 text-sm font-semibold text-white shadow-[0_0_24px_-6px_rgba(124,58,237,0.85)] transition hover:brightness-110 disabled:opacity-50 cursor-pointer"
            >
              {authLoading && <Loader2 className="h-4 w-4 animate-spin" />}
              Unlock Control Room
            </button>
          </form>
        </SpotlightCard>
      </div>
    );
  }

  const kpis = [
    {
      label: "Pending Review",
      count: metrics?.PENDING.count ?? 0,
      total: metrics?.PENDING.total ?? 0,
      accent: "text-amber-400",
      glow: "rgba(245, 158, 11, 0.16)",
    },
    {
      label: "Approved / Ready",
      count: metrics?.APPROVED.count ?? 0,
      total: metrics?.APPROVED.total ?? 0,
      accent: "text-sky-400",
      glow: "rgba(56, 189, 248, 0.16)",
    },
    {
      label: "Executed (Mock)",
      count: metrics?.EXECUTED.count ?? 0,
      total: metrics?.EXECUTED.total ?? 0,
      accent: "text-emerald-400",
      glow: "rgba(16, 185, 129, 0.16)",
    },
    {
      label: "Rejected",
      count: metrics?.REJECTED.count ?? 0,
      total: metrics?.REJECTED.total ?? 0,
      accent: "text-red-400",
      glow: "rgba(239, 68, 68, 0.16)",
    },
  ];

  return (
    <div className="space-y-6 pb-8">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="font-mono text-[11px] uppercase tracking-[0.16em] text-amber-400">
            HITL Control Center
          </div>
          <h1 className="mt-1 text-2xl sm:text-3xl font-bold tracking-tight text-white">
            Admin Approval Dashboard
          </h1>
          <p className="mt-1 text-xs text-slate-400 flex items-center gap-1.5">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
            Authenticated as <span className="font-mono text-white">{adminId}</span> • Mock execution re-verifies{" "}
            <span className="font-mono text-emerald-300">APPROVED</span> status in SQLite.
          </p>
        </div>
        <button
          onClick={handleLogout}
          className="inline-flex items-center gap-1.5 rounded-xl border border-white/12 bg-white/[0.04] px-4 py-2 text-xs font-semibold text-slate-200 transition hover:border-red-400/40 hover:text-red-200 cursor-pointer"
        >
          <Lock className="h-3.5 w-3.5" />
          Lock Dashboard
        </button>
      </div>

      {/* Animated KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {kpis.map((k) => (
          <SpotlightCard key={k.label} className="p-4 sm:p-5" glowColor={k.glow}>
            <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
              {k.label}
            </div>
            <div className={`mt-2 text-3xl font-bold ${k.accent}`}>
              <AnimatedCounter value={k.count} />
            </div>
            <div className="mt-1 font-mono text-[11px] text-slate-500">
              $<AnimatedCounter value={k.total} decimals={2} />
            </div>
          </SpotlightCard>
        ))}
      </div>

      {/* Filter Tabs */}
      <div className="flex flex-wrap gap-2">
        {["ALL", "PENDING", "APPROVED", "EXECUTED", "REJECTED"].map((tab) => (
          <button
            key={tab}
            onClick={() => setStatusFilter(tab)}
            className={`rounded-full border px-3.5 py-1.5 font-mono text-[11px] uppercase tracking-wider transition cursor-pointer ${
              statusFilter === tab
                ? "border-violet-400/55 bg-violet-600/25 text-white"
                : "border-white/8 bg-white/[0.02] text-slate-400 hover:border-white/20 hover:text-slate-200"
            }`}
          >
            {tab}
          </button>
        ))}
      </div>

      {/* Review Queue */}
      {loadingList ? (
        <div className="space-y-3">
          {[1, 2].map((i) => (
            <div key={i} className="h-44 rounded-2xl border border-white/8 nx-shimmer" />
          ))}
        </div>
      ) : requests.length === 0 ? (
        <div className="rounded-2xl border border-white/8 bg-[#0B0D14]/60 p-8 text-center text-sm text-slate-400">
          No refund requests with status <span className="font-mono text-white">{statusFilter}</span>.
        </div>
      ) : (
        <div className="space-y-4">
          {requests.map((req) => {
            const rid = req.request_id;
            return (
              <SpotlightCard key={rid} className="p-5 sm:p-6">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-violet-300">
                        {rid}
                      </span>
                      <StatusBadge status={req.status} />
                      <span className="font-mono text-[11px] text-sky-300">{req.order_id}</span>
                      {req.customer_tier && <StatusBadge status={req.customer_tier} />}
                    </div>
                    <h3 className="mt-1.5 text-lg font-bold text-white">
                      {req.item_name || req.order_id}
                    </h3>
                    <div className="mt-0.5 text-xs text-slate-400">
                      Customer: <span className="text-slate-200 font-medium">{req.customer_name}</span> (
                      <span className="font-mono">{req.customer_id}</span>) • Submitted{" "}
                      <span className="font-mono">{req.created_at}</span>
                    </div>
                  </div>
                  <div className="text-right">
                    <div className="font-mono text-2xl font-bold text-white">
                      ${Number(req.requested_amount).toFixed(2)}
                    </div>
                    <div className="font-mono text-[10px] text-slate-500">
                      {req.payment_summary || "Mock Payment"}
                    </div>
                  </div>
                </div>

                <WorkflowStepper status={req.status} />

                <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs">
                  <div className="rounded-xl border border-white/8 bg-[#05050A]/55 p-3">
                    <div className="font-mono text-[10px] uppercase tracking-wider text-slate-500 mb-1">
                      AI-Drafted / Customer Reason
                    </div>
                    <p className="text-slate-200 leading-relaxed">{req.reason}</p>
                  </div>
                  <div className="rounded-xl border border-white/8 bg-[#05050A]/55 p-3">
                    <div className="font-mono text-[10px] uppercase tracking-wider text-slate-500 mb-1">
                      Deterministic Eligibility & Duplicate Check
                    </div>
                    <p className="text-emerald-300 leading-relaxed">{req.eligibility_summary}</p>
                  </div>
                </div>

                {req.reviewer_notes && (
                  <div className="mt-3 text-xs text-slate-400">
                    Reviewer <span className="font-mono text-slate-200">{req.reviewed_by}</span>:{" "}
                    <span className="italic text-slate-300">{req.reviewer_notes}</span>
                  </div>
                )}

                {req.mock_refund_ref && (
                  <div className="mt-3 inline-flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 font-mono text-xs text-emerald-300">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Executed {req.executed_at} • Ref: {req.mock_refund_ref}
                  </div>
                )}

                {req.status === "PENDING" && (
                  <div className="mt-4 pt-4 border-t border-white/8 flex flex-col sm:flex-row gap-2.5">
                    <input
                      value={notesMap[rid] ?? ""}
                      onChange={(e) =>
                        setNotesMap((prev) => ({ ...prev, [rid]: e.target.value }))
                      }
                      placeholder="Reviewer notes (optional for approve, min 5 chars for reject)"
                      className="flex-1 rounded-xl border border-white/12 bg-[#05050A] px-3.5 py-2 text-xs text-white placeholder-slate-500 focus:border-violet-400/60 focus:outline-none"
                    />
                    <button
                      disabled={busyId !== null}
                      onClick={() => runAction(rid, "approve")}
                      className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50 cursor-pointer"
                    >
                      {busyId === `${rid}:approve` ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <CheckCircle2 className="h-3.5 w-3.5" />
                      )}
                      Approve
                    </button>
                    <button
                      disabled={busyId !== null}
                      onClick={() => runAction(rid, "reject")}
                      className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-red-500/40 bg-red-500/15 px-4 py-2 text-xs font-semibold text-red-200 transition hover:bg-red-500/25 disabled:opacity-50 cursor-pointer"
                    >
                      {busyId === `${rid}:reject` ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <XCircle className="h-3.5 w-3.5" />
                      )}
                      Reject
                    </button>
                  </div>
                )}

                {req.status === "APPROVED" && (
                  <div className="mt-4 pt-4 border-t border-white/8 flex flex-wrap items-center justify-between gap-3">
                    <span className="text-xs text-sky-200">
                      Approved by <span className="font-mono">{req.approved_by}</span> — ready for
                      SQLite-verified mock execution.
                    </span>
                    <button
                      disabled={busyId !== null}
                      onClick={() => runAction(rid, "execute")}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-sky-500 to-violet-600 px-5 py-2 text-xs font-semibold text-white shadow-[0_0_24px_-6px_rgba(56,189,248,0.8)] transition hover:brightness-110 disabled:opacity-50 cursor-pointer"
                    >
                      {busyId === `${rid}:execute` ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Play className="h-3.5 w-3.5" />
                      )}
                      Execute Refund (Mock)
                    </button>
                  </div>
                )}
              </SpotlightCard>
            );
          })}
        </div>
      )}
    </div>
  );
};
