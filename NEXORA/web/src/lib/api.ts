export interface CustomerSummary {
  customer_id: string;
  full_name: string;
  masked_email: string;
  tier: "standard" | "plus" | "vip" | string;
}

export interface CustomerProfile extends CustomerSummary {
  masked_phone: string;
  created_at: string;
}

export interface EligibilityResult {
  found: boolean;
  eligible: boolean;
  summary: string;
  reasons?: string[];
  policy_reference?: string;
  window_days?: number;
  days_since_delivery?: number | null;
  max_refundable_amount?: number;
}

export interface OrderRecord {
  order_id: string;
  customer_id: string;
  item_name: string;
  category: string;
  quantity: number;
  amount: number;
  order_status: string;
  payment_status: string;
  payment_summary: string;
  order_date: string;
  delivered_date: string | null;
  tracking_number: string | null;
  latest_refund_status?: string | null;
  latest_refund_id?: string | null;
  eligibility?: EligibilityResult;
}

export interface RefundRequestRecord {
  request_id: string;
  order_id: string;
  customer_id: string;
  requested_amount: number;
  reason: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXECUTED" | string;
  eligibility_summary: string;
  policy_reference?: string | null;
  created_at: string;
  reviewed_by?: string | null;
  reviewed_at?: string | null;
  reviewer_notes?: string | null;
  approved_by?: string | null;
  approved_at?: string | null;
  executed_at?: string | null;
  mock_refund_ref?: string | null;
  item_name?: string;
  category?: string;
  order_status?: string;
  payment_summary?: string;
  delivered_date?: string | null;
  order_amount?: number;
  customer_name?: string;
  customer_tier?: string;
}

export interface ToolEvent {
  tool: string;
  args: Record<string, unknown>;
  status: string;
  summary: string;
}

export interface ChatResponse {
  reply: string;
  mode: "gemini" | "fallback" | string;
  model_name: string;
  tool_events: ToolEvent[];
  security_warnings: string[];
  created_request: RefundRequestRecord | null;
  policy_citations: string[];
}

export interface HealthResponse {
  status: string;
  service: string;
  gemini_configured: boolean;
  gemini_model: string;
  ai_mode: "gemini" | "fallback" | string;
  allowed_agent_tools: string[];
  mock_payments_only: boolean;
  pending_approvals: number;
  ready_to_execute: number;
}

export interface MetricsResponse {
  refunds: {
    PENDING: { count: number; total: number };
    APPROVED: { count: number; total: number };
    REJECTED: { count: number; total: number };
    EXECUTED: { count: number; total: number };
  };
  audit: {
    total: number;
    blocked_or_denied: number;
    warnings: number;
    executed_refunds: number;
  };
}

export interface AuditLogEntry {
  log_id: number;
  timestamp: string;
  actor_type: string;
  actor_id: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  outcome: string;
  details: string;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/+$/, "");

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init.headers || {}),
    },
  });
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail =
      data && typeof data === "object" && "detail" in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed (${res.status})`;
    throw new ApiError(detail, res.status);
  }
  return data as T;
}

function authHeader(token?: string | null): HeadersInit {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),
  metrics: () => request<MetricsResponse>("/api/metrics"),
  customers: () => request<{ customers: CustomerSummary[] }>("/api/customers"),
  orders: (customerId: string) =>
    request<{ customer: CustomerProfile; orders: OrderRecord[] }>(
      `/api/orders?customer_id=${encodeURIComponent(customerId)}`
    ),
  lookupOrder: (customerId: string, orderId: string) =>
    request<{ order: OrderRecord; eligibility: EligibilityResult }>("/api/orders/lookup", {
      method: "POST",
      body: JSON.stringify({ customer_id: customerId, order_id: orderId }),
    }),
  myRefunds: (customerId: string) =>
    request<{ requests: RefundRequestRecord[] }>(
      `/api/refunds/my?customer_id=${encodeURIComponent(customerId)}`
    ),
  createRefundRequest: (payload: {
    customer_id: string;
    order_id: string;
    reason: string;
    requested_amount?: number;
  }) =>
    request<{ request: RefundRequestRecord }>("/api/refunds/request", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  chat: (payload: {
    customer_id: string;
    message: string;
    chat_history: { role: "user" | "assistant"; content: string }[];
  }) =>
    request<ChatResponse>("/api/chat", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  adminLogin: (adminId: string, passcode: string) =>
    request<{ token: string; admin_id: string }>("/api/admin/login", {
      method: "POST",
      body: JSON.stringify({ admin_id: adminId, passcode }),
    }),
  adminLogout: (token: string) =>
    request<{ ok: boolean }>("/api/admin/logout", {
      method: "POST",
      headers: authHeader(token),
    }),
  adminSession: (token: string) =>
    request<{ authenticated: boolean; admin_id: string }>("/api/admin/session", {
      headers: authHeader(token),
    }),
  adminRefunds: (token: string, status = "ALL") =>
    request<{ requests: RefundRequestRecord[]; metrics: MetricsResponse["refunds"] }>(
      `/api/admin/refunds?status=${encodeURIComponent(status)}`,
      { headers: authHeader(token) }
    ),
  adminApprove: (token: string, requestId: string, reviewerNotes: string) =>
    request<{ request: RefundRequestRecord; metrics: MetricsResponse["refunds"] }>(
      `/api/admin/refunds/${encodeURIComponent(requestId)}/approve`,
      {
        method: "POST",
        headers: authHeader(token),
        body: JSON.stringify({ reviewer_notes: reviewerNotes }),
      }
    ),
  adminReject: (token: string, requestId: string, reviewerNotes: string) =>
    request<{ request: RefundRequestRecord; metrics: MetricsResponse["refunds"] }>(
      `/api/admin/refunds/${encodeURIComponent(requestId)}/reject`,
      {
        method: "POST",
        headers: authHeader(token),
        body: JSON.stringify({ reviewer_notes: reviewerNotes }),
      }
    ),
  adminExecute: (token: string, requestId: string) =>
    request<{ request: RefundRequestRecord; metrics: MetricsResponse["refunds"] }>(
      `/api/admin/refunds/${encodeURIComponent(requestId)}/execute`,
      {
        method: "POST",
        headers: authHeader(token),
      }
    ),
  auditLogs: (
    params: { action?: string; outcome?: string; actor_type?: string; search?: string; limit?: number },
    token?: string | null
  ) => {
    const qs = new URLSearchParams();
    if (params.action) qs.set("action", params.action);
    if (params.outcome) qs.set("outcome", params.outcome);
    if (params.actor_type) qs.set("actor_type", params.actor_type);
    if (params.search) qs.set("search", params.search);
    if (params.limit) qs.set("limit", String(params.limit));
    return request<{ logs: AuditLogEntry[]; masked: boolean; actions: string[] }>(
      `/api/audit-logs?${qs.toString()}`,
      { headers: authHeader(token) }
    );
  },
};
