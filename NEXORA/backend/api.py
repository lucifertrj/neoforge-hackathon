"""FastAPI REST API wrapping existing NEXORA Python logic & SQLite database.

All security invariants (ownership verification, deterministic eligibility,
duplicate blocking, RBAC admin approval, SQLite-reverified mock execution,
and audit logging) remain strictly enforced on the backend.
"""

from __future__ import annotations

import hmac
import os
import secrets
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent.support_agent import ALLOWED_AGENT_TOOLS, CustomerSupportAgent
from config.settings import get_settings
from database.db import write_audit_log
from database.seed import seed_database
from orders.service import (
    get_customer_profile,
    get_order_for_customer,
    get_orders_for_customer,
    list_customers_for_selector,
)
from refunds.workflow import (
    RefundSecurityError,
    RefundWorkflowError,
    approve_refund_request,
    check_order_eligibility_for_customer,
    create_refund_request,
    execute_approved_refund,
    get_refund_metrics,
    list_audit_logs,
    list_refund_requests,
    reject_refund_request,
)

# Ensure schema & initial seed exist if starting against an empty DB (never resets existing data)
seed_database(reset=False)

app = FastAPI(
    title="NEXORA Support Governance API",
    description="AI Customer Support & Human-in-the-Loop Refund Governance API",
    version="2.0.0",
)

_extra_origins = [
    o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        *_extra_origins,
    ],
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory admin session store: token -> admin_id
_ADMIN_SESSIONS: dict[str, str] = {}


# --- Pydantic Models ---


class ChatTurn(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str


class ChatRequest(BaseModel):
    customer_id: str = Field(..., min_length=3, max_length=32)
    message: str = Field(..., min_length=1, max_length=2000)
    chat_history: list[ChatTurn] = Field(default_factory=list)


class OrderLookupRequest(BaseModel):
    customer_id: str = Field(..., min_length=3, max_length=32)
    order_id: str = Field(..., min_length=3, max_length=32)


class RefundCreateRequest(BaseModel):
    customer_id: str = Field(..., min_length=3, max_length=32)
    order_id: str = Field(..., min_length=3, max_length=32)
    reason: str = Field(..., min_length=10, max_length=500)
    requested_amount: float | None = Field(default=None, gt=0)


class AdminLoginRequest(BaseModel):
    admin_id: str = Field(default="admin@nexora.local", min_length=2, max_length=100)
    passcode: str = Field(..., min_length=1, max_length=128)


class AdminDecisionRequest(BaseModel):
    reviewer_notes: str = Field(default="", max_length=500)


# --- Helpers ---


def _extract_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return authorization.strip()


def require_admin(authorization: str | None = Header(default=None)) -> str:
    """Verify Bearer admin session token; fail closed with 401."""
    token = _extract_token(authorization)
    if not token or token not in _ADMIN_SESSIONS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Administrator authentication required.",
        )
    return _ADMIN_SESSIONS[token]


def _optional_admin(authorization: str | None = Header(default=None)) -> str | None:
    token = _extract_token(authorization)
    if token and token in _ADMIN_SESSIONS:
        return _ADMIN_SESSIONS[token]
    return None


def _get_agent() -> CustomerSupportAgent:
    return CustomerSupportAgent()


# --- Public / Telemetry Endpoints ---


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    settings = get_settings()
    metrics = get_refund_metrics()
    return {
        "status": "ok",
        "service": "nexora-api",
        "gemini_configured": settings.is_gemini_configured,
        "gemini_model": settings.gemini_model,
        "ai_mode": "gemini" if settings.is_gemini_configured else "fallback",
        "allowed_agent_tools": list(ALLOWED_AGENT_TOOLS),
        "mock_payments_only": True,
        "pending_approvals": metrics["PENDING"]["count"],
        "ready_to_execute": metrics["APPROVED"]["count"],
    }


@app.get("/api/metrics")
def get_metrics() -> dict[str, Any]:
    refund_metrics = get_refund_metrics()
    logs = list_audit_logs(limit=500)
    return {
        "refunds": refund_metrics,
        "audit": {
            "total": len(logs),
            "blocked_or_denied": sum(1 for l in logs if l["outcome"] in ("DENIED", "BLOCKED")),
            "warnings": sum(1 for l in logs if l["outcome"] == "WARNING"),
            "executed_refunds": sum(1 for l in logs if l["action"] == "MOCK_REFUND_EXECUTED"),
        },
    }


@app.get("/api/customers")
def list_customers() -> dict[str, Any]:
    return {"customers": list_customers_for_selector()}


# --- Customer-Scoped Endpoints ---


@app.get("/api/orders")
def get_customer_orders(customer_id: str = Query(..., min_length=3)) -> dict[str, Any]:
    profile = get_customer_profile(customer_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Customer session not found.")

    orders = get_orders_for_customer(profile["customer_id"])
    enriched = []
    for order in orders:
        eligibility = check_order_eligibility_for_customer(
            profile["customer_id"], order["order_id"]
        )
        enriched.append({**order, "eligibility": eligibility})

    return {"customer": profile, "orders": enriched}


@app.post("/api/orders/lookup")
def lookup_order(payload: OrderLookupRequest) -> dict[str, Any]:
    profile = get_customer_profile(payload.customer_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Customer session not found.")

    order = get_order_for_customer(
        profile["customer_id"],
        payload.order_id,
        actor_type="CUSTOMER",
        actor_id=profile["customer_id"],
        log_access=True,
    )
    if not order:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Order not found or you do not have permission to view it.",
        )

    eligibility = check_order_eligibility_for_customer(
        profile["customer_id"], order["order_id"]
    )
    return {"order": order, "eligibility": eligibility}


@app.get("/api/refunds/my")
def get_my_refunds(customer_id: str = Query(..., min_length=3)) -> dict[str, Any]:
    profile = get_customer_profile(customer_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Customer session not found.")
    return {"requests": list_refund_requests(customer_id=profile["customer_id"])}


@app.post("/api/refunds/request")
def submit_refund_request(payload: RefundCreateRequest) -> dict[str, Any]:
    profile = get_customer_profile(payload.customer_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Customer session not found.")

    try:
        created = create_refund_request(
            customer_id=profile["customer_id"],
            order_id=payload.order_id,
            reason=payload.reason,
            requested_amount=payload.requested_amount,
            actor_type="CUSTOMER",
            actor_id=profile["customer_id"],
        )
    except RefundWorkflowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"request": created}


@app.post("/api/chat")
def chat_with_agent(payload: ChatRequest) -> dict[str, Any]:
    profile = get_customer_profile(payload.customer_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Customer session not found.")

    agent = _get_agent()
    history = [{"role": t.role, "content": t.content} for t in payload.chat_history]
    resp = agent.handle_message(
        customer_id=profile["customer_id"],
        customer_name=profile["full_name"],
        message=payload.message,
        chat_history=history,
    )
    return {
        "reply": resp.reply,
        "mode": resp.mode,
        "model_name": resp.model_name,
        "tool_events": resp.tool_events,
        "security_warnings": resp.security_warnings,
        "created_request": resp.created_request,
        "policy_citations": resp.policy_citations,
    }


# --- Admin Auth & HITL Approval Endpoints ---


@app.post("/api/admin/login")
def admin_login(payload: AdminLoginRequest) -> dict[str, Any]:
    settings = get_settings()
    admin_id = payload.admin_id.strip() or "admin@nexora.local"
    if not hmac.compare_digest(payload.passcode.strip(), settings.admin_passcode):
        write_audit_log(
            actor_type="ADMIN",
            actor_id=admin_id,
            action="ADMIN_LOGIN_FAILED",
            resource_type="ADMIN_DASHBOARD",
            resource_id="admin_console",
            outcome="DENIED",
            details="Invalid administrator passcode submitted via API.",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid administrator passcode.",
        )

    token = secrets.token_urlsafe(32)
    _ADMIN_SESSIONS[token] = admin_id
    write_audit_log(
        actor_type="ADMIN",
        actor_id=admin_id,
        action="ADMIN_LOGIN",
        resource_type="ADMIN_DASHBOARD",
        resource_id="admin_console",
        outcome="SUCCESS",
        details="Administrator authenticated into the approval control room.",
    )
    return {"token": token, "admin_id": admin_id}


@app.post("/api/admin/logout")
def admin_logout(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = _extract_token(authorization)
    if token and token in _ADMIN_SESSIONS:
        admin_id = _ADMIN_SESSIONS.pop(token)
        write_audit_log(
            actor_type="ADMIN",
            actor_id=admin_id,
            action="ADMIN_LOGOUT",
            resource_type="ADMIN_DASHBOARD",
            resource_id="admin_console",
            outcome="SUCCESS",
            details="Administrator locked the approval control room.",
        )
    return {"ok": True}


@app.get("/api/admin/session")
def admin_session_check(admin_id: str = Depends(require_admin)) -> dict[str, Any]:
    return {"authenticated": True, "admin_id": admin_id}


@app.get("/api/admin/refunds")
def admin_list_refunds(
    status_filter: str = Query(default="ALL", alias="status"),
    admin_id: str = Depends(require_admin),
) -> dict[str, Any]:
    _ = admin_id
    return {
        "requests": list_refund_requests(status=status_filter),
        "metrics": get_refund_metrics(),
    }


@app.post("/api/admin/refunds/{request_id}/approve")
def admin_approve_refund(
    request_id: str,
    payload: AdminDecisionRequest,
    admin_id: str = Depends(require_admin),
) -> dict[str, Any]:
    try:
        updated = approve_refund_request(
            request_id=request_id,
            admin_id=admin_id,
            reviewer_notes=payload.reviewer_notes,
            actor_role="ADMIN",
        )
    except RefundSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RefundWorkflowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"request": updated, "metrics": get_refund_metrics()}


@app.post("/api/admin/refunds/{request_id}/reject")
def admin_reject_refund(
    request_id: str,
    payload: AdminDecisionRequest,
    admin_id: str = Depends(require_admin),
) -> dict[str, Any]:
    try:
        updated = reject_refund_request(
            request_id=request_id,
            admin_id=admin_id,
            reviewer_notes=payload.reviewer_notes,
            actor_role="ADMIN",
        )
    except RefundSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RefundWorkflowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"request": updated, "metrics": get_refund_metrics()}


@app.post("/api/admin/refunds/{request_id}/execute")
def admin_execute_refund(
    request_id: str,
    admin_id: str = Depends(require_admin),
) -> dict[str, Any]:
    try:
        updated = execute_approved_refund(
            request_id=request_id,
            admin_id=admin_id,
            actor_role="ADMIN",
        )
    except RefundSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RefundWorkflowError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"request": updated, "metrics": get_refund_metrics()}


# --- Audit Logs ---


@app.get("/api/audit-logs")
def get_audit_logs_api(
    action: str = Query(default="ALL"),
    outcome: str = Query(default="ALL"),
    actor_type: str = Query(default="ALL"),
    search: str = Query(default=""),
    limit: int = Query(default=250, ge=1, le=1000),
    admin_id: str | None = Depends(_optional_admin),
) -> dict[str, Any]:
    logs = list_audit_logs(
        action=action,
        outcome=outcome,
        actor_type=actor_type,
        search=search,
        limit=limit,
    )
    if not admin_id:
        sanitized = []
        for entry in logs:
            copy = dict(entry)
            actor = copy.get("actor_id", "")
            if isinstance(actor, str) and "@" in actor:
                copy["actor_id"] = "admin:***"
            sanitized.append(copy)
        logs = sanitized

    return {
        "logs": logs,
        "masked": admin_id is None,
        "actions": sorted({entry["action"] for entry in list_audit_logs(limit=500)}),
    }


# --- Production SPA Static Serving (when web/dist is built) ---
from pathlib import Path as _Path  # noqa: E402
from fastapi.responses import FileResponse as _FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles as _StaticFiles  # noqa: E402

_DIST_DIR = _Path(__file__).resolve().parent.parent / "web" / "dist"
if _DIST_DIR.exists():
    _assets_dir = _DIST_DIR / "assets"
    if _assets_dir.exists():
        app.mount("/assets", _StaticFiles(directory=str(_assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> _FileResponse:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = _DIST_DIR / full_path
        if full_path and candidate.is_file():
            return _FileResponse(candidate)
        return _FileResponse(_DIST_DIR / "index.html")
