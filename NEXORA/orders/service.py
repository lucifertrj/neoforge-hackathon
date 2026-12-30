"""Customer & order operations with strict ownership enforcement."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from database.db import get_connection, record_audit_log, transaction

ORDER_ID_PATTERN = re.compile(r"^ORD-\d{3,10}$")
CUSTOMER_ID_PATTERN = re.compile(r"^CUST-\d{3,10}$")


def mask_email(email: str) -> str:
    """Mask an email address to avoid unnecessarily exposing PII."""
    if not email or "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "***"
    else:
        masked_local = local[:2] + "***"
    return f"{masked_local}@{domain}"


def mask_phone(phone: str | None) -> str:
    """Show only last 4 digits of a phone number."""
    if not phone:
        return "N/A"
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 4:
        return "****"
    return f"***-***-{digits[-4:]}"


def normalize_order_id(order_id: str) -> str:
    return (order_id or "").strip().upper()


def is_valid_order_id(order_id: str) -> bool:
    return bool(ORDER_ID_PATTERN.match(normalize_order_id(order_id)))


def is_valid_customer_id(customer_id: str) -> bool:
    return bool(CUSTOMER_ID_PATTERN.match((customer_id or "").strip().upper()))


def list_customers_for_selector(db_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Return safe, masked customer summaries for the demo account selector."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT customer_id, full_name, email, tier
            FROM customers
            ORDER BY customer_id ASC
            """
        ).fetchall()
    return [
        {
            "customer_id": row["customer_id"],
            "full_name": row["full_name"],
            "masked_email": mask_email(row["email"]),
            "tier": row["tier"],
        }
        for row in rows
    ]


def get_customer_profile(
    customer_id: str,
    *,
    db_path: Path | str | None = None,
    include_pii: bool = False,
) -> dict[str, Any] | None:
    """Fetch a verified customer's profile."""
    cid = (customer_id or "").strip().upper()
    if not is_valid_customer_id(cid):
        return None
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT customer_id, full_name, email, phone, tier, created_at
            FROM customers
            WHERE customer_id = ?
            """,
            (cid,),
        ).fetchone()
    if not row:
        return None
    profile: dict[str, Any] = {
        "customer_id": row["customer_id"],
        "full_name": row["full_name"],
        "masked_email": mask_email(row["email"]),
        "masked_phone": mask_phone(row["phone"]),
        "tier": row["tier"],
        "created_at": row["created_at"],
    }
    if include_pii:
        profile["email"] = row["email"]
        profile["phone"] = row["phone"]
    return profile


def get_orders_for_customer(
    customer_id: str,
    *,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Return all orders strictly belonging to ``customer_id``."""
    cid = (customer_id or "").strip().upper()
    if not is_valid_customer_id(cid):
        return []
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT o.*,
                   (
                       SELECT r.status
                       FROM refund_requests r
                       WHERE r.order_id = o.order_id
                       ORDER BY r.created_at DESC
                       LIMIT 1
                   ) AS latest_refund_status,
                   (
                       SELECT r.request_id
                       FROM refund_requests r
                       WHERE r.order_id = o.order_id
                       ORDER BY r.created_at DESC
                       LIMIT 1
                   ) AS latest_refund_id
            FROM orders o
            WHERE o.customer_id = ?
            ORDER BY o.order_date DESC, o.order_id ASC
            """,
            (cid,),
        ).fetchall()
    return [dict(row) for row in rows]


def get_order_for_customer(
    customer_id: str,
    order_id: str,
    *,
    actor_type: str = "CUSTOMER",
    actor_id: str | None = None,
    log_access: bool = True,
    db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Lookup an order ONLY if owned by ``customer_id``.

    If the order belongs to a different customer, returns ``None`` (no PII or
    existence disclosure) and records an ``ORDER_ACCESS_DENIED`` audit entry.
    """
    cid = (customer_id or "").strip().upper()
    oid = normalize_order_id(order_id)
    effective_actor = actor_id or cid or "unknown"

    if not is_valid_customer_id(cid) or not is_valid_order_id(oid):
        return None

    with get_connection(db_path) as conn:
        with transaction(conn):
            row = conn.execute(
                """
                SELECT *
                FROM orders
                WHERE order_id = ? AND customer_id = ?
                """,
                (oid, cid),
            ).fetchone()

            if row:
                if log_access:
                    record_audit_log(
                        conn,
                        actor_type=actor_type,
                        actor_id=effective_actor,
                        action="ORDER_LOOKUP",
                        resource_type="ORDER",
                        resource_id=oid,
                        outcome="SUCCESS",
                        details=f"Verified owner {cid} accessed order {oid}.",
                    )
                return dict(row)

            # Check silently whether order belongs to someone else for security auditing only
            exists_other = conn.execute(
                "SELECT 1 FROM orders WHERE order_id = ?",
                (oid,),
            ).fetchone()
            if log_access:
                if exists_other:
                    record_audit_log(
                        conn,
                        actor_type=actor_type,
                        actor_id=effective_actor,
                        action="ORDER_ACCESS_DENIED",
                        resource_type="ORDER",
                        resource_id=oid,
                        outcome="DENIED",
                        details=f"Blocked unauthorized cross-customer lookup attempt on order {oid} by {cid}.",
                    )
                else:
                    record_audit_log(
                        conn,
                        actor_type=actor_type,
                        actor_id=effective_actor,
                        action="ORDER_LOOKUP_NOT_FOUND",
                        resource_type="ORDER",
                        resource_id=oid,
                        outcome="WARNING",
                        details=f"Customer {cid} searched for non-existent order ID {oid}.",
                    )
            return None
