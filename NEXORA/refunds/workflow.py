"""Deterministic refund eligibility checks and human-approval workflow.

Security invariants enforced strictly in Python & SQLite:
1. AI agents may ONLY create ``PENDING`` refund requests.
2. Duplicate active requests (``PENDING``, ``APPROVED``, ``EXECUTED``) are blocked
   both in Python and via a SQLite partial unique index.
3. Only an authenticated ``ADMIN`` may approve or reject requests.
4. Mock refund execution re-verifies ``status == 'APPROVED'`` in SQLite inside
   an atomic ``BEGIN IMMEDIATE`` transaction before marking ``EXECUTED``.
5. Real payment APIs are NEVER called. Only ``MOCK-REF-...`` IDs are generated.
"""

from __future__ import annotations

import secrets
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import get_settings
from database.db import get_connection, record_audit_log, transaction
from orders.service import is_valid_customer_id, is_valid_order_id, normalize_order_id

ACTIVE_REFUND_STATUSES = ("PENDING", "APPROVED", "EXECUTED")
NON_REFUNDABLE_CATEGORIES = ("digital_gift_card", "final_sale")


class RefundWorkflowError(ValueError):
    """Raised when a refund request fails validation or business rules."""


class RefundSecurityError(PermissionError):
    """Raised when an unauthorized or unapproved action is attempted."""


@dataclass(frozen=True)
class EligibilityResult:
    """Result of deterministic Python refund policy verification."""

    eligible: bool
    summary: str
    reasons: tuple[str, ...]
    policy_reference: str
    window_days: int
    days_since_delivery: int | None
    max_refundable_amount: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "eligible": self.eligible,
            "summary": self.summary,
            "reasons": list(self.reasons),
            "policy_reference": self.policy_reference,
            "window_days": self.window_days,
            "days_since_delivery": self.days_since_delivery,
            "max_refundable_amount": round(self.max_refundable_amount, 2),
        }


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _generate_request_id() -> str:
    return f"REQ-{secrets.token_hex(3).upper()}"


def _generate_mock_refund_ref() -> str:
    return f"MOCK-REF-{secrets.token_hex(4).upper()}"


def evaluate_refund_eligibility(
    order: dict[str, Any],
    existing_requests: list[dict[str, Any]] | None = None,
    *,
    reference_date: date | None = None,
) -> EligibilityResult:
    """Evaluate refund eligibility using deterministic Python rules."""
    settings = get_settings()
    today = reference_date or date.today()
    reasons: list[str] = []
    policy_ref = "refund_policy.md#1-general-refund-eligibility"

    category = str(order.get("category", "standard")).lower()
    window_days = (
        settings.electronics_refund_window_days
        if category == "electronics"
        else settings.standard_refund_window_days
    )
    amount = float(order.get("amount", 0.0))
    status = str(order.get("order_status", "")).lower()
    payment_status = str(order.get("payment_status", "")).lower()
    delivered_raw = order.get("delivered_date")

    # 1. Active duplicate check
    for req in existing_requests or []:
        req_status = str(req.get("status", "")).upper()
        if req_status in ACTIVE_REFUND_STATUSES:
            return EligibilityResult(
                eligible=False,
                summary=(
                    f"INELIGIBLE: An active refund request ({req.get('request_id')}) "
                    f"already exists with status {req_status}."
                ),
                reasons=(
                    f"Duplicate prevention: order already has active request {req.get('request_id')} ({req_status}).",
                ),
                policy_reference="refund_policy.md#5-duplicate-refund-prevention",
                window_days=window_days,
                days_since_delivery=None,
                max_refundable_amount=0.0,
            )

    # 2. Order & payment status check
    if status == "refunded" or payment_status == "refunded":
        reasons.append("Order has already been refunded.")
        policy_ref = "refund_policy.md#3-order-status-requirements"
    elif status == "cancelled" or payment_status == "cancelled":
        reasons.append("Cancelled orders cannot receive a standard refund request.")
        policy_ref = "refund_policy.md#3-order-status-requirements"
    elif status != "delivered":
        reasons.append(
            f"Order status is '{status}'. Only 'delivered' orders are eligible for a refund request."
        )
        policy_ref = "refund_policy.md#3-order-status-requirements"

    # 3. Category check
    if category in NON_REFUNDABLE_CATEGORIES:
        reasons.append(
            f"Category '{category.replace('_', ' ')}' is non-refundable under standard policy."
        )
        policy_ref = "refund_policy.md#4-non-refundable-items"

    # 4. Delivery window check
    days_since_delivery: int | None = None
    if status == "delivered":
        if not delivered_raw:
            reasons.append("Delivery date is missing; manual support escalation is required.")
            policy_ref = "refund_policy.md#2-refund-time-windows"
        else:
            try:
                delivered_date = date.fromisoformat(str(delivered_raw)[:10])
                days_since_delivery = (today - delivered_date).days
                if days_since_delivery < 0:
                    reasons.append("Invalid delivery date in order record.")
                    policy_ref = "refund_policy.md#2-refund-time-windows"
                elif days_since_delivery > window_days:
                    reasons.append(
                        f"Delivered {days_since_delivery} days ago, which exceeds the "
                        f"{window_days}-day return window for '{category}' items."
                    )
                    policy_ref = "refund_policy.md#2-refund-time-windows"
            except ValueError:
                reasons.append("Could not parse order delivery date.")
                policy_ref = "refund_policy.md#2-refund-time-windows"

    # 5. Amount sanity & self-service cap
    if amount <= 0:
        reasons.append("Order amount must be greater than zero.")
    elif amount > settings.max_refund_amount:
        reasons.append(
            f"Order amount (${amount:,.2f}) exceeds the self-service draft cap "
            f"(${settings.max_refund_amount:,.2f}) and requires senior escalation."
        )
        policy_ref = "refund_policy.md#7-partial-refunds--restocking-fees"

    if reasons:
        return EligibilityResult(
            eligible=False,
            summary="INELIGIBLE: " + " ".join(reasons),
            reasons=tuple(reasons),
            policy_reference=policy_ref,
            window_days=window_days,
            days_since_delivery=days_since_delivery,
            max_refundable_amount=0.0,
        )

    return EligibilityResult(
        eligible=True,
        summary=(
            f"ELIGIBLE: Delivered {days_since_delivery} day(s) ago "
            f"(within {window_days}-day {category} window). Category '{category}' is refundable."
        ),
        reasons=(),
        policy_reference="refund_policy.md#2-refund-time-windows",
        window_days=window_days,
        days_since_delivery=days_since_delivery,
        max_refundable_amount=round(amount, 2),
    )


def check_order_eligibility_for_customer(
    customer_id: str,
    order_id: str,
    *,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Check refund eligibility for a verified customer's order."""
    cid = (customer_id or "").strip().upper()
    oid = normalize_order_id(order_id)
    if not is_valid_customer_id(cid) or not is_valid_order_id(oid):
        return {
            "found": False,
            "eligible": False,
            "summary": "Please provide a valid Order ID (e.g., ORD-1001).",
        }

    with get_connection(db_path) as conn:
        order_row = conn.execute(
            "SELECT * FROM orders WHERE order_id = ? AND customer_id = ?",
            (oid, cid),
        ).fetchone()
        if not order_row:
            return {
                "found": False,
                "eligible": False,
                "summary": "Order not found or you do not have permission to access it.",
            }
        existing_rows = conn.execute(
            "SELECT request_id, status FROM refund_requests WHERE order_id = ?",
            (oid,),
        ).fetchall()

    result = evaluate_refund_eligibility(
        dict(order_row), [dict(r) for r in existing_rows]
    )
    payload = result.to_dict()
    payload["found"] = True
    payload["order_id"] = oid
    payload["item_name"] = order_row["item_name"]
    payload["amount"] = float(order_row["amount"])
    return payload


def create_refund_request(
    customer_id: str,
    order_id: str,
    reason: str,
    *,
    requested_amount: float | None = None,
    actor_type: str = "CUSTOMER",
    actor_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Create a ``PENDING`` refund request after strict ownership & policy checks.

    Never approves or executes refunds.
    """
    cid = (customer_id or "").strip().upper()
    oid = normalize_order_id(order_id)
    cleaned_reason = (reason or "").strip()
    effective_actor = actor_id or cid or "unknown"

    if not is_valid_customer_id(cid):
        raise RefundWorkflowError("Invalid customer session.")
    if not is_valid_order_id(oid):
        raise RefundWorkflowError("Order ID must match format ORD-XXXX (e.g., ORD-1001).")
    if len(cleaned_reason) < 10:
        raise RefundWorkflowError(
            "Please provide a brief reason of at least 10 characters for your refund request."
        )
    if len(cleaned_reason) > 500:
        raise RefundWorkflowError("Refund reason must be 500 characters or fewer.")

    blocked_audit: dict[str, str] | None = None
    error_to_raise: str | None = None

    with get_connection(db_path) as conn:
        with transaction(conn):
            order_row = conn.execute(
                "SELECT * FROM orders WHERE order_id = ? AND customer_id = ?",
                (oid, cid),
            ).fetchone()
            if not order_row:
                exists_other = conn.execute(
                    "SELECT 1 FROM orders WHERE order_id = ?", (oid,)
                ).fetchone()
                blocked_audit = {
                    "outcome": "DENIED",
                    "details": (
                        f"Blocked refund request on {oid} for {cid}: "
                        + ("ownership mismatch." if exists_other else "order not found.")
                    ),
                }
                error_to_raise = (
                    "Order not found or you do not have permission to request a refund for it."
                )
            else:
                existing_rows = conn.execute(
                    "SELECT request_id, status FROM refund_requests WHERE order_id = ?",
                    (oid,),
                ).fetchall()
                order_dict = dict(order_row)
                eligibility = evaluate_refund_eligibility(
                    order_dict, [dict(r) for r in existing_rows]
                )
                if not eligibility.eligible:
                    blocked_audit = {
                        "outcome": "BLOCKED",
                        "details": f"Ineligible or duplicate refund attempt blocked: {eligibility.summary}",
                    }
                    error_to_raise = eligibility.summary
                else:
                    order_amount = float(order_dict["amount"])
                    amount = order_amount if requested_amount is None else round(float(requested_amount), 2)
                    if amount <= 0 or amount > order_amount:
                        error_to_raise = (
                            f"Requested amount must be between $0.01 and ${order_amount:,.2f}."
                        )
                    else:
                        request_id = _generate_request_id()
                        created_at = _utc_now_iso()
                        try:
                            conn.execute(
                                """
                                INSERT INTO refund_requests (
                                    request_id, order_id, customer_id, requested_amount, reason,
                                    status, eligibility_summary, policy_reference, created_at
                                )
                                VALUES (?, ?, ?, ?, ?, 'PENDING', ?, ?, ?)
                                """,
                                (
                                    request_id,
                                    oid,
                                    cid,
                                    amount,
                                    cleaned_reason,
                                    eligibility.summary,
                                    eligibility.policy_reference,
                                    created_at,
                                ),
                            )
                        except sqlite3.IntegrityError:
                            blocked_audit = {
                                "outcome": "BLOCKED",
                                "details": "Database unique index prevented duplicate active refund request.",
                            }
                            error_to_raise = (
                                f"An active refund request already exists for order {oid}."
                            )
                        else:
                            record_audit_log(
                                conn,
                                actor_type=actor_type,
                                actor_id=effective_actor,
                                action="REFUND_REQUEST_CREATED",
                                resource_type="REFUND_REQUEST",
                                resource_id=request_id,
                                outcome="SUCCESS",
                                details=(
                                    f"Created PENDING refund request {request_id} for order {oid} "
                                    f"(${amount:,.2f}). Awaiting human administrator approval."
                                ),
                            )
                            created = conn.execute(
                                "SELECT * FROM refund_requests WHERE request_id = ?", (request_id,)
                            ).fetchone()
                            return dict(created)

        # Persist security audit event AFTER any rolled-back/rejected check
        if blocked_audit is not None:
            with transaction(conn):
                record_audit_log(
                    conn,
                    actor_type=actor_type,
                    actor_id=effective_actor,
                    action="REFUND_REQUEST_BLOCKED",
                    resource_type="ORDER",
                    resource_id=oid,
                    outcome=blocked_audit["outcome"],
                    details=blocked_audit["details"],
                )

    raise RefundWorkflowError(error_to_raise or "Refund request could not be created.")


def approve_refund_request(
    request_id: str,
    admin_id: str,
    reviewer_notes: str = "",
    *,
    actor_role: str = "",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Human admin approves a ``PENDING`` refund request (does NOT execute yet)."""
    if actor_role.upper() != "ADMIN":
        raise RefundSecurityError("Only an authenticated administrator may approve refunds.")
    rid = (request_id or "").strip().upper()
    admin = (admin_id or "").strip()
    if not admin:
        raise RefundWorkflowError("Administrator identifier is required.")
    notes = (reviewer_notes or "Approved after policy verification.").strip()[:500]

    with get_connection(db_path) as conn:
        with transaction(conn):
            row = conn.execute(
                "SELECT * FROM refund_requests WHERE request_id = ?", (rid,)
            ).fetchone()
            if not row:
                raise RefundWorkflowError(f"Refund request {rid} was not found.")
            if row["status"] != "PENDING":
                raise RefundWorkflowError(
                    f"Cannot approve request {rid} because its status is '{row['status']}'."
                )

            now = _utc_now_iso()
            conn.execute(
                """
                UPDATE refund_requests
                SET status = 'APPROVED',
                    reviewed_by = ?,
                    reviewed_at = ?,
                    reviewer_notes = ?,
                    approved_by = ?,
                    approved_at = ?
                WHERE request_id = ? AND status = 'PENDING'
                """,
                (admin, now, notes, admin, now, rid),
            )
            record_audit_log(
                conn,
                actor_type="ADMIN",
                actor_id=admin,
                action="REFUND_APPROVED",
                resource_type="REFUND_REQUEST",
                resource_id=rid,
                outcome="SUCCESS",
                details=(
                    f"Approved refund request {rid} for order {row['order_id']} "
                    f"(${float(row['requested_amount']):,.2f}). Notes: {notes}"
                ),
            )
            updated = conn.execute(
                "SELECT * FROM refund_requests WHERE request_id = ?", (rid,)
            ).fetchone()
            return dict(updated)


def reject_refund_request(
    request_id: str,
    admin_id: str,
    reviewer_notes: str,
    *,
    actor_role: str = "",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Human admin rejects a ``PENDING`` refund request with mandatory reason."""
    if actor_role.upper() != "ADMIN":
        raise RefundSecurityError("Only an authenticated administrator may reject refunds.")
    rid = (request_id or "").strip().upper()
    admin = (admin_id or "").strip()
    notes = (reviewer_notes or "").strip()[:500]
    if not admin:
        raise RefundWorkflowError("Administrator identifier is required.")
    if len(notes) < 5:
        raise RefundWorkflowError("Please provide reviewer notes (at least 5 characters) when rejecting.")

    with get_connection(db_path) as conn:
        with transaction(conn):
            row = conn.execute(
                "SELECT * FROM refund_requests WHERE request_id = ?", (rid,)
            ).fetchone()
            if not row:
                raise RefundWorkflowError(f"Refund request {rid} was not found.")
            if row["status"] != "PENDING":
                raise RefundWorkflowError(
                    f"Cannot reject request {rid} because its status is '{row['status']}'."
                )

            now = _utc_now_iso()
            conn.execute(
                """
                UPDATE refund_requests
                SET status = 'REJECTED',
                    reviewed_by = ?,
                    reviewed_at = ?,
                    reviewer_notes = ?
                WHERE request_id = ? AND status = 'PENDING'
                """,
                (admin, now, notes, rid),
            )
            record_audit_log(
                conn,
                actor_type="ADMIN",
                actor_id=admin,
                action="REFUND_REJECTED",
                resource_type="REFUND_REQUEST",
                resource_id=rid,
                outcome="SUCCESS",
                details=(
                    f"Rejected refund request {rid} for order {row['order_id']}. Notes: {notes}"
                ),
            )
            updated = conn.execute(
                "SELECT * FROM refund_requests WHERE request_id = ?", (rid,)
            ).fetchone()
            return dict(updated)


def execute_approved_refund(
    request_id: str,
    admin_id: str,
    *,
    actor_role: str = "",
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Execute a MOCK refund ONLY after verifying APPROVED status in SQLite.

    Never connects to any real payment gateway.
    """
    rid = (request_id or "").strip().upper()
    admin = (admin_id or "unknown").strip()

    if actor_role.upper() != "ADMIN":
        with get_connection(db_path) as conn:
            with transaction(conn):
                record_audit_log(
                    conn,
                    actor_type=actor_role.upper() if actor_role.upper() in ("CUSTOMER", "AI_AGENT", "SYSTEM") else "SYSTEM",
                    actor_id=admin,
                    action="UNAUTHORIZED_REFUND_EXECUTION_BLOCKED",
                    resource_type="REFUND_REQUEST",
                    resource_id=rid or "UNKNOWN",
                    outcome="BLOCKED",
                    details=f"Blocked non-admin ({actor_role or 'NONE'}) attempt to execute refund {rid}.",
                )
        raise RefundSecurityError(
            "Refund execution is strictly restricted to human administrators."
        )

    with get_connection(db_path) as conn:
        with transaction(conn):
            row = conn.execute(
                "SELECT * FROM refund_requests WHERE request_id = ?", (rid,)
            ).fetchone()
            if not row:
                raise RefundWorkflowError(f"Refund request {rid} was not found.")

            # Re-verify approval state strictly from SQLite
            if row["status"] != "APPROVED" or not row["approved_by"] or not row["approved_at"]:
                record_audit_log(
                    conn,
                    actor_type="ADMIN",
                    actor_id=admin,
                    action="UNAPPROVED_REFUND_EXECUTION_BLOCKED",
                    resource_type="REFUND_REQUEST",
                    resource_id=rid,
                    outcome="BLOCKED",
                    details=(
                        f"Blocked mock refund execution for {rid}: SQLite status is "
                        f"'{row['status']}' (must be APPROVED with recorded approver)."
                    ),
                )
                # Commit the security audit log BEFORE raising!
                blocked_status = row["status"]
            else:
                blocked_status = None

                if row["executed_at"] is not None:
                    raise RefundWorkflowError(f"Refund request {rid} has already been executed.")

                now = _utc_now_iso()
                mock_ref = _generate_mock_refund_ref()

                # Simulate mock refund execution and persist atomically
                conn.execute(
                    """
                    UPDATE refund_requests
                    SET status = 'EXECUTED',
                        executed_at = ?,
                        mock_refund_ref = ?
                    WHERE request_id = ? AND status = 'APPROVED' AND executed_at IS NULL
                    """,
                    (now, mock_ref, rid),
                )
                conn.execute(
                    """
                    UPDATE orders
                    SET order_status = 'refunded',
                        payment_status = 'refunded'
                    WHERE order_id = ?
                    """,
                    (row["order_id"],),
                )
                record_audit_log(
                    conn,
                    actor_type="ADMIN",
                    actor_id=admin,
                    action="MOCK_REFUND_EXECUTED",
                    resource_type="REFUND_REQUEST",
                    resource_id=rid,
                    outcome="SUCCESS",
                    details=(
                        f"Executed MOCK refund {mock_ref} (${float(row['requested_amount']):,.2f}) "
                        f"for order {row['order_id']} after verifying APPROVED status by {row['approved_by']}."
                    ),
                )
                updated = conn.execute(
                    "SELECT * FROM refund_requests WHERE request_id = ?", (rid,)
                ).fetchone()
                return dict(updated)

        if blocked_status is not None:
            raise RefundSecurityError(
                f"Cannot execute refund {rid}: SQLite record status is '{blocked_status}', "
                "not explicitly APPROVED."
            )


def list_refund_requests(
    *,
    status: str | None = None,
    customer_id: str | None = None,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Query refund requests joined with order and customer summaries."""
    conditions: list[str] = []
    params: list[Any] = []
    if status and status.upper() != "ALL":
        conditions.append("r.status = ?")
        params.append(status.upper())
    if customer_id:
        conditions.append("r.customer_id = ?")
        params.append(customer_id.strip().upper())

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT r.*,
                   o.item_name,
                   o.category,
                   o.order_status,
                   o.payment_summary,
                   o.delivered_date,
                   o.amount AS order_amount,
                   c.full_name AS customer_name,
                   c.tier AS customer_tier
            FROM refund_requests r
            JOIN orders o ON o.order_id = r.order_id
            JOIN customers c ON c.customer_id = r.customer_id
            {where_clause}
            ORDER BY
                CASE r.status
                    WHEN 'PENDING' THEN 0
                    WHEN 'APPROVED' THEN 1
                    WHEN 'REJECTED' THEN 2
                    WHEN 'EXECUTED' THEN 3
                END,
                r.created_at DESC
            """,
            params,
        ).fetchall()
    return [dict(row) for row in rows]


def get_refund_metrics(db_path: Path | str | None = None) -> dict[str, Any]:
    """Return dashboard KPI counts and dollar totals."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT status, COUNT(*) AS cnt, COALESCE(SUM(requested_amount), 0) AS total
            FROM refund_requests
            GROUP BY status
            """
        ).fetchall()
    metrics = {
        "PENDING": {"count": 0, "total": 0.0},
        "APPROVED": {"count": 0, "total": 0.0},
        "REJECTED": {"count": 0, "total": 0.0},
        "EXECUTED": {"count": 0, "total": 0.0},
    }
    for row in rows:
        metrics[row["status"]] = {"count": int(row["cnt"]), "total": float(row["total"])}
    return metrics


def list_audit_logs(
    *,
    action: str | None = None,
    outcome: str | None = None,
    actor_type: str | None = None,
    search: str | None = None,
    limit: int = 200,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Query audit logs with optional safe parameterized filters."""
    conditions: list[str] = []
    params: list[Any] = []
    if action and action != "ALL":
        conditions.append("action = ?")
        params.append(action)
    if outcome and outcome != "ALL":
        conditions.append("outcome = ?")
        params.append(outcome)
    if actor_type and actor_type != "ALL":
        conditions.append("actor_type = ?")
        params.append(actor_type)
    if search and search.strip():
        like = f"%{search.strip()}%"
        conditions.append("(details LIKE ? OR resource_id LIKE ? OR actor_id LIKE ? OR action LIKE ?)")
        params.extend([like, like, like, like])

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(max(1, min(limit, 1000)))
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT *
            FROM audit_logs
            {where_clause}
            ORDER BY log_id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    return [dict(row) for row in rows]
