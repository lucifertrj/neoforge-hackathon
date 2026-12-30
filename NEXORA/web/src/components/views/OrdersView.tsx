import React, { useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  CheckCircle2,
  Gift,
  Headphones,
  Package,
  Search,
  ShieldAlert,
  Tag,
  X,
} from "lucide-react";
import {
  api,
  CustomerSummary,
  OrderRecord,
  RefundRequestRecord,
} from "../../lib/api";
import { SpotlightCard } from "../SpotlightCard";
import { StatusBadge } from "../StatusBadge";
import { WorkflowStepper } from "../WorkflowStepper";
import { useToast } from "../ToastProvider";

interface OrdersViewProps {
  customer: CustomerSummary;
  onStateChanged: () => void;
}

const CategoryIcon: React.FC<{ category: string }> = ({ category }) => {
  if (category === "electronics") return <Headphones className="h-4 w-4 text-sky-300" />;
  if (category === "digital_gift_card") return <Gift className="h-4 w-4 text-violet-300" />;
  if (category === "final_sale") return <Tag className="h-4 w-4 text-amber-300" />;
  return <Package className="h-4 w-4 text-slate-300" />;
};

export const OrdersView: React.FC<OrdersViewProps> = ({ customer, onStateChanged }) => {
  const { pushToast } = useToast();
  const [orders, setOrders] = useState<OrderRecord[]>([]);
  const [requests, setRequests] = useState<RefundRequestRecord[]>([]);
  const [filter, setFilter] = useState("ALL");
  const [loading, setLoading] = useState(true);
  const [lookupId, setLookupId] = useState("");
  const [lookupResult, setLookupResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [draftOrder, setDraftOrder] = useState<OrderRecord | null>(null);
  const [reason, setReason] = useState("");
  const [amount, setAmount] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadData = async () => {
    setLoading(true);
    try {
      const [ordRes, refRes] = await Promise.all([
        api.orders(customer.customer_id),
        api.myRefunds(customer.customer_id),
      ]);
      setOrders(ordRes.orders);
      setRequests(refRes.requests);
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Failed to load orders.", "error");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setLookupResult(null);
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [customer.customer_id]);

  const handleLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!lookupId.trim()) return;
    try {
      const res = await api.lookupOrder(customer.customer_id, lookupId.trim());
      setLookupResult({
        ok: true,
        text: `Ownership verified: ${res.order.order_id} — ${res.order.item_name} ($${res.order.amount.toFixed(2)}, ${res.order.order_status}).`,
      });
      pushToast(`Verified ownership for ${res.order.order_id}.`, "success");
      onStateChanged();
    } catch (err) {
      setLookupResult({
        ok: false,
        text:
          err instanceof Error
            ? `${err.message} (Recorded in Audit Logs.)`
            : "Access denied.",
      });
      pushToast("Unauthorized lookup blocked & audited.", "error");
      onStateChanged();
    }
  };

  const handleSubmitRefund = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draftOrder) return;
    setSubmitting(true);
    try {
      const res = await api.createRefundRequest({
        customer_id: customer.customer_id,
        order_id: draftOrder.order_id,
        reason,
        requested_amount: Number(amount),
      });
      pushToast(
        `Created PENDING refund request ${res.request.request_id} for human approval.`,
        "success"
      );
      setDraftOrder(null);
      setReason("");
      await loadData();
      onStateChanged();
    } catch (err) {
      pushToast(err instanceof Error ? err.message : "Refund submission blocked.", "error");
      onStateChanged();
    } finally {
      setSubmitting(false);
    }
  };

  const visibleOrders =
    filter === "ALL" ? orders : orders.filter((o) => o.order_status === filter);

  return (
    <div className="space-y-6 pb-8">
      {/* Header + Ownership Isolation Tester */}
      <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4">
        <div>
          <div className="font-mono text-[11px] uppercase tracking-[0.16em] text-sky-400">
            Ownership-Isolated Portal
          </div>
          <h1 className="mt-1 text-2xl sm:text-3xl font-bold tracking-tight text-white">
            Order Information
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Showing verified SQLite orders exclusively for{" "}
            <span className="text-white font-medium">{customer.full_name}</span> (
            <span className="font-mono text-sky-300">{customer.customer_id}</span>).
          </p>
        </div>

        <form onSubmit={handleLookup} className="flex items-center gap-2">
          <div className="flex items-center rounded-xl border border-white/10 bg-[#0B0D14]/80 px-3 py-2 focus-within:border-violet-400/50">
            <Search className="h-3.5 w-3.5 text-slate-500 mr-2" />
            <input
              value={lookupId}
              onChange={(e) => setLookupId(e.target.value)}
              placeholder="Verify ID (e.g. ORD-1005)"
              className="bg-transparent font-mono text-xs text-white placeholder-slate-500 focus:outline-none w-44"
            />
          </div>
          <button
            type="submit"
            className="rounded-xl border border-violet-400/35 bg-violet-600/20 px-4 py-2 text-xs font-semibold text-violet-100 transition hover:bg-violet-600/35 cursor-pointer"
          >
            Verify
          </button>
        </form>
      </div>

      {lookupResult && (
        <div
          className={`flex items-center gap-2.5 rounded-xl border px-4 py-3 text-xs ${
            lookupResult.ok
              ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-200"
              : "border-red-500/40 bg-red-500/10 text-red-200"
          }`}
        >
          {lookupResult.ok ? (
            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
          ) : (
            <ShieldAlert className="h-4 w-4 text-red-400 shrink-0" />
          )}
          <span>{lookupResult.text}</span>
        </div>
      )}

      {/* Filter Pills */}
      <div className="flex flex-wrap gap-2">
        {["ALL", "delivered", "shipped", "processing", "refunded", "cancelled"].map((st) => (
          <button
            key={st}
            onClick={() => setFilter(st)}
            className={`rounded-full px-3.5 py-1.5 font-mono text-[11px] uppercase tracking-wider border transition cursor-pointer ${
              filter === st
                ? "border-violet-400/50 bg-violet-600/25 text-white"
                : "border-white/8 bg-white/[0.02] text-slate-400 hover:border-white/20 hover:text-slate-200"
            }`}
          >
            {st}
          </button>
        ))}
      </div>

      {/* Orders Grid */}
      {loading ? (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-44 rounded-2xl border border-white/8 nx-shimmer" />
          ))}
        </div>
      ) : visibleOrders.length === 0 ? (
        <div className="rounded-2xl border border-white/8 bg-[#0B0D14]/60 p-8 text-center text-sm text-slate-400">
          No orders found matching status <span className="font-mono text-white">{filter}</span>.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {visibleOrders.map((order) => {
            const elig = order.eligibility;
            return (
              <SpotlightCard key={order.order_id} tilt className="p-5">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.04]">
                      <CategoryIcon category={order.category} />
                    </div>
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-semibold text-sky-300">
                          {order.order_id}
                        </span>
                        <StatusBadge status={order.order_status} />
                        {order.latest_refund_status && (
                          <StatusBadge status={order.latest_refund_status} />
                        )}
                      </div>
                      <h3 className="mt-1 text-base font-semibold text-white">{order.item_name}</h3>
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="font-mono text-lg font-bold text-white">
                      ${Number(order.amount).toFixed(2)}
                    </div>
                    <div className="font-mono text-[10px] text-slate-500">Qty {order.quantity}</div>
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-2 rounded-xl border border-white/6 bg-[#05050A]/50 px-3 py-2.5 font-mono text-[11px] text-slate-400">
                  <div>
                    <span className="text-slate-500">Category:</span>{" "}
                    <span className="text-slate-200">{order.category.replace(/_/g, " ")}</span>
                  </div>
                  <div>
                    <span className="text-slate-500">Delivered:</span>{" "}
                    <span className="text-slate-200">{order.delivered_date || "In transit"}</span>
                  </div>
                </div>

                <div className="mt-3 text-xs leading-relaxed">
                  {elig?.eligible ? (
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 rounded-xl border border-emerald-500/25 bg-emerald-500/10 px-3 py-2.5 text-emerald-200">
                      <span className="flex-1">{elig.summary}</span>
                      <button
                        onClick={() => {
                          setDraftOrder(order);
                          setAmount(String(order.amount.toFixed(2)));
                          setReason("");
                        }}
                        className="shrink-0 rounded-lg bg-emerald-500 px-3 py-1.5 font-mono text-[11px] font-semibold text-slate-950 transition hover:bg-emerald-400 cursor-pointer"
                      >
                        Request Refund
                      </button>
                    </div>
                  ) : (
                    <div className="rounded-xl border border-white/8 bg-white/[0.025] px-3 py-2 text-slate-400">
                      {elig?.summary || "Eligibility unavailable"}
                    </div>
                  )}
                </div>
              </SpotlightCard>
            );
          })}
        </div>
      )}

      {/* Refund Request Tracker */}
      {requests.length > 0 && (
        <div className="space-y-3 pt-2">
          <h2 className="text-lg font-bold text-white">Your Refund Request Tracker</h2>
          {requests.map((req) => (
            <div key={req.request_id} className="nx-glass rounded-2xl p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-violet-300">
                    {req.request_id}
                  </span>
                  <span className="text-sm font-medium text-white">
                    {req.order_id} — {req.item_name}
                  </span>
                  <StatusBadge status={req.status} />
                </div>
                <div className="font-mono text-sm font-bold text-white">
                  ${Number(req.requested_amount).toFixed(2)}
                </div>
              </div>
              <WorkflowStepper status={req.status} />
              <div className="text-xs text-slate-400">{req.reason}</div>
              {req.mock_refund_ref && (
                <div className="mt-1.5 font-mono text-[11px] text-emerald-300">
                  Mock Reference: {req.mock_refund_ref}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Refund Draft Modal */}
      <AnimatePresence>
        {draftOrder && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4"
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.95, y: 12 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95, y: 12 }}
              className="w-full max-w-md rounded-2xl border border-white/15 bg-[#0B0D14] p-6 shadow-2xl"
            >
              <div className="flex items-center justify-between mb-4">
                <div>
                  <div className="font-mono text-[10px] uppercase tracking-wider text-amber-300">
                    Creates PENDING Request Only
                  </div>
                  <h3 className="text-lg font-bold text-white">
                    Refund for {draftOrder.order_id}
                  </h3>
                </div>
                <button
                  onClick={() => setDraftOrder(null)}
                  className="rounded-lg p-1.5 text-slate-400 hover:bg-white/10 hover:text-white cursor-pointer"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <form onSubmit={handleSubmitRefund} className="space-y-4">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Requested Amount (max ${draftOrder.amount.toFixed(2)})
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0.01"
                    max={draftOrder.amount}
                    required
                    value={amount}
                    onChange={(e) => setAmount(e.target.value)}
                    className="w-full rounded-xl border border-white/12 bg-[#05050A] px-3 py-2 font-mono text-sm text-white focus:border-violet-400/60 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    Reason (min. 10 characters)
                  </label>
                  <textarea
                    rows={3}
                    required
                    minLength={10}
                    maxLength={500}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                    placeholder="Describe the defect or reason for your refund request..."
                    className="w-full rounded-xl border border-white/12 bg-[#05050A] px-3 py-2 text-sm text-white focus:border-violet-400/60 focus:outline-none"
                  />
                </div>
                <div className="flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setDraftOrder(null)}
                    className="rounded-xl border border-white/10 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-white/5 cursor-pointer"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="rounded-xl bg-gradient-to-r from-violet-600 to-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-50 cursor-pointer"
                  >
                    {submitting ? "Submitting..." : "Submit PENDING Request"}
                  </button>
                </div>
              </form>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};
