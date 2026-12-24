import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowLeft,
  FileSearch,
  Lock,
  Menu,
  MessageSquare,
  Package,
  ShieldCheck,
  X,
} from "lucide-react";
import { api, CustomerSummary, HealthResponse, MetricsResponse } from "../lib/api";
import { AnimatedCounter } from "../components/AnimatedCounter";
import { StatusBadge } from "../components/StatusBadge";
import { ChatView } from "../components/views/ChatView";
import { OrdersView } from "../components/views/OrdersView";
import { AdminView } from "../components/views/AdminView";
import { AuditView } from "../components/views/AuditView";

type TabKey = "chat" | "orders" | "admin" | "audit";

const NAV_ITEMS: { key: TabKey; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { key: "chat", label: "Customer Support Chat", icon: MessageSquare },
  { key: "orders", label: "Order Information", icon: Package },
  { key: "admin", label: "Admin Approval Dashboard", icon: ShieldCheck },
  { key: "audit", label: "Audit Logs", icon: FileSearch },
];

export const WorkspacePage: React.FC = () => {
  const [activeTab, setActiveTab] = useState<TabKey>("chat");
  const [customers, setCustomers] = useState<CustomerSummary[]>([]);
  const [selectedCid, setSelectedCid] = useState<string>("");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [adminToken, setAdminToken] = useState<string | null>(
    () => window.sessionStorage.getItem("nexora_admin_token")
  );
  const [adminId, setAdminId] = useState<string | null>(
    () => window.sessionStorage.getItem("nexora_admin_id")
  );
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);

  const refreshTelemetry = async () => {
    try {
      const [h, m] = await Promise.all([api.health(), api.metrics()]);
      setHealth(h);
      setMetrics(m);
    } catch {
      // ignore transient network errors on passive telemetry
    }
  };

  useEffect(() => {
    (async () => {
      try {
        const res = await api.customers();
        setCustomers(res.customers);
        if (res.customers.length > 0) setSelectedCid(res.customers[0].customer_id);
      } catch {
        // handled by empty state
      }
      await refreshTelemetry();
      if (adminToken) {
        api.adminSession(adminToken).catch(() => {
          setAdminToken(null);
          setAdminId(null);
          window.sessionStorage.removeItem("nexora_admin_token");
          window.sessionStorage.removeItem("nexora_admin_id");
        });
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleAdminAuth = (token: string | null, id: string | null) => {
    setAdminToken(token);
    setAdminId(id);
    if (token && id) {
      window.sessionStorage.setItem("nexora_admin_token", token);
      window.sessionStorage.setItem("nexora_admin_id", id);
    } else {
      window.sessionStorage.removeItem("nexora_admin_token");
      window.sessionStorage.removeItem("nexora_admin_id");
    }
  };

  const activeCustomer = customers.find((c) => c.customer_id === selectedCid) ?? customers[0];

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between p-4">
      <div className="space-y-5">
        {/* Brand */}
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center border border-white/20 bg-[#101012] font-mono text-xs font-semibold text-white">
              NX
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-white">NEXORA</div>
              <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-slate-400">
                Control Room
              </div>
            </div>
          </div>
          <button
            onClick={() => setMobileMenuOpen(false)}
            className="lg:hidden rounded-lg p-1 text-slate-400 hover:bg-white/10"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Navigation Tabs with Animated layoutId Pill */}
        <nav className="space-y-1">
          {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
            const active = activeTab === key;
            return (
              <button
                key={key}
                onClick={() => {
                  setActiveTab(key);
                  setMobileMenuOpen(false);
                }}
                className={`relative flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-xs font-medium transition cursor-pointer ${
                  active ? "text-white" : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {active && (
                  <motion.div
                    layoutId="sidebar-active-pill"
                    transition={{ type: "spring", stiffness: 380, damping: 30 }}
                    className="absolute inset-0 rounded-xl border border-violet-400/35 bg-gradient-to-r from-violet-600/25 to-indigo-600/15"
                  />
                )}
                <Icon className={`relative z-10 h-4 w-4 ${active ? "text-violet-300" : ""}`} />
                <span className="relative z-10">{label}</span>
              </button>
            );
          })}
        </nav>

        {/* Demo Customer Session Switcher */}
        <div className="rounded-xl border border-white/8 bg-[#05050A]/65 p-3">
          <div className="font-mono text-[10px] uppercase tracking-[0.12em] text-slate-500 mb-2">
            Demo Customer Session
          </div>
          <select
            value={selectedCid}
            onChange={(e) => setSelectedCid(e.target.value)}
            className="w-full rounded-lg border border-white/10 bg-[#0B0D14] px-2.5 py-2 text-xs text-white focus:border-violet-400/50 focus:outline-none"
          >
            {customers.map((c) => (
              <option key={c.customer_id} value={c.customer_id}>
                {c.full_name} • {c.customer_id}
              </option>
            ))}
          </select>
          {activeCustomer && (
            <div className="mt-2.5 flex items-center justify-between gap-2">
              <div className="min-w-0">
                <div className="truncate font-mono text-[10px] text-slate-400">
                  {activeCustomer.masked_email}
                </div>
              </div>
              <StatusBadge status={activeCustomer.tier} />
            </div>
          )}
        </div>
      </div>

      {/* Bottom Live AI Engine Telemetry Card */}
      <div className="space-y-3 pt-4">
        <div className="rounded-xl border border-white/8 bg-[#05050A]/75 p-3.5 space-y-3">
          <div className="flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
              AI Engine
            </span>
            <StatusBadge status={health?.ai_mode === "gemini" ? "GEMINI" : "FALLBACK"} />
          </div>
          <div className="font-mono text-[11px] text-slate-200 truncate">
            {health?.gemini_configured
              ? `Live Gemini • ${health.gemini_model}`
              : "Fallback Demo Mode"}
          </div>
          <div className="grid grid-cols-2 gap-2 border-t border-white/8 pt-2.5">
            <div>
              <div className="font-mono text-base font-bold text-amber-400">
                <AnimatedCounter value={metrics?.refunds.PENDING.count ?? 0} />
              </div>
              <div className="font-mono text-[9px] uppercase text-slate-500">Pending</div>
            </div>
            <div>
              <div className="font-mono text-base font-bold text-sky-400">
                <AnimatedCounter value={metrics?.refunds.APPROVED.count ?? 0} />
              </div>
              <div className="font-mono text-[9px] uppercase text-slate-500">Ready</div>
            </div>
          </div>
          <div className="flex items-center gap-1.5 rounded-lg border border-emerald-500/20 bg-emerald-500/10 px-2.5 py-1.5 font-mono text-[9px] text-emerald-300">
            <Lock className="h-3 w-3 shrink-0" />
            <span>Mock Refunds — Zero Real Payments</span>
          </div>
        </div>

        <Link
          to="/"
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-white/8 bg-white/[0.02] px-3 py-2 text-xs text-slate-400 transition hover:border-violet-400/35 hover:text-white"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Overview
        </Link>
      </div>
    </div>
  );

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.45 }}
      className="flex min-h-screen bg-black text-slate-100 nx-grid-bg"
    >
      {/* Desktop Persistent Glass Sidebar */}
      <aside className="hidden lg:block w-72 shrink-0 border-r border-white/[0.07] bg-[#050506]/96 backdrop-blur-2xl sticky top-0 h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer Sidebar */}
      <AnimatePresence>
        {mobileMenuOpen && (
          <>
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMobileMenuOpen(false)}
              className="fixed inset-0 z-40 bg-black/70 lg:hidden"
            />
            <motion.aside
              initial={{ x: -288 }}
              animate={{ x: 0 }}
              exit={{ x: -288 }}
              transition={{ type: "spring", stiffness: 320, damping: 32 }}
              className="fixed inset-y-0 left-0 z-50 w-72 border-r border-white/10 bg-[#050506] lg:hidden"
            >
              {sidebarContent}
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      {/* Main Content Stage */}
      <main className="flex-1 min-w-0">
        {/* Mobile Top Bar */}
        <div className="flex lg:hidden items-center justify-between border-b border-white/[0.07] bg-[#050506]/96 px-4 py-3 backdrop-blur-xl sticky top-0 z-30">
          <button
            onClick={() => setMobileMenuOpen(true)}
            className="rounded-lg border border-white/10 p-1.5 text-slate-200"
          >
            <Menu className="h-4 w-4" />
          </button>
          <span className="font-mono text-xs font-semibold text-white">NEXORA Workspace</span>
          <StatusBadge status={health?.ai_mode === "gemini" ? "GEMINI" : "FALLBACK"} />
        </div>

        <div className="mx-auto max-w-6xl px-4 sm:px-7 py-6">
          {!activeCustomer ? (
            <div className="rounded-2xl border border-white/10 bg-[#0B0D14]/70 p-8 text-center text-sm text-slate-400">
              Connecting to NEXORA FastAPI backend on <code className="text-sky-300">127.0.0.1:8000</code>...
            </div>
          ) : (
            <AnimatePresence mode="wait">
              <motion.div
                key={activeTab}
                initial={{ opacity: 0, y: 8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -6 }}
                transition={{ duration: 0.2 }}
              >
                {activeTab === "chat" && (
                  <ChatView
                    customer={activeCustomer}
                    aiMode={health?.ai_mode || "fallback"}
                    geminiModel={health?.gemini_model || "gemini-3.5-flash-lite"}
                    onStateChanged={refreshTelemetry}
                  />
                )}
                {activeTab === "orders" && (
                  <OrdersView customer={activeCustomer} onStateChanged={refreshTelemetry} />
                )}
                {activeTab === "admin" && (
                  <AdminView
                    adminToken={adminToken}
                    adminId={adminId}
                    onAdminAuth={handleAdminAuth}
                    onStateChanged={refreshTelemetry}
                  />
                )}
                {activeTab === "audit" && <AuditView adminToken={adminToken} />}
              </motion.div>
            </AnimatePresence>
          )}
        </div>
      </main>
    </motion.div>
  );
};
