"""Seed script with realistic synthetic demo data for NEXORA Support Agent."""

from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database.db import get_connection, initialize_database, record_audit_log, transaction  # noqa: E402


def _iso_days_ago(days: int) -> str:
    return (date.today() - timedelta(days=days)).isoformat()


def _ts_days_ago(days: int, hour: int = 10) -> str:
    dt = datetime.now(timezone.utc) - timedelta(days=days)
    return dt.replace(hour=hour, minute=15, second=0, microsecond=0).isoformat(
        timespec="seconds"
    )


def seed_database(db_path: Path | str | None = None, *, reset: bool = False) -> dict[str, int]:
    """Initialize schema and seed demo records idempotently.

    When ``reset=True``, clears existing rows before reseeding.
    """
    resolved = initialize_database(db_path)

    with get_connection(resolved) as conn:
        existing_customers = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        if existing_customers > 0 and not reset:
            return {
                "customers": existing_customers,
                "orders": conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0],
                "refund_requests": conn.execute("SELECT COUNT(*) FROM refund_requests").fetchone()[0],
                "audit_logs": conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0],
                "seeded": 0,
            }

        customers = [
            ("CUST-101", "Aarav Mehta", "aarav.mehta@example.com", "+91-98000-11001", "vip", _ts_days_ago(180)),
            ("CUST-102", "Priya Sharma", "priya.sharma@example.com", "+91-98000-11002", "plus", _ts_days_ago(120)),
            ("CUST-103", "Rohan Patel", "rohan.patel@example.com", "+91-98000-11003", "standard", _ts_days_ago(95)),
            ("CUST-104", "Ananya Nair", "ananya.nair@example.com", "+91-98000-11004", "standard", _ts_days_ago(60)),
        ]

        orders = [
            # Aarav Mehta (CUST-101)
            ("ORD-1001", "CUST-101", "Wireless Noise-Cancelling Headphones", "electronics", 1, 199.99, "delivered", "paid", "Mock Card ending 4242", _iso_days_ago(10), _iso_days_ago(6), "TRK-NX-88101"),
            ("ORD-1002", "CUST-101", "Ergonomic Desk Chair Cushion", "standard", 1, 49.50, "delivered", "paid", "Mock Card ending 4242", _iso_days_ago(17), _iso_days_ago(12), "TRK-NX-88102"),
            ("ORD-1003", "CUST-101", "Mechanical Gaming Keyboard", "electronics", 1, 129.00, "delivered", "paid", "Mock Card ending 4242", _iso_days_ago(27), _iso_days_ago(22), "TRK-NX-88103"),
            ("ORD-1004", "CUST-101", "Running Shoes Pro", "standard", 1, 89.00, "shipped", "paid", "Mock Card ending 4242", _iso_days_ago(2), None, "TRK-NX-88104"),
            # Priya Sharma (CUST-102)
            ("ORD-1005", "CUST-102", "Smart Fitness Watch", "electronics", 1, 149.99, "delivered", "paid", "Mock Card ending 7781", _iso_days_ago(9), _iso_days_ago(5), "TRK-NX-88201"),
            ("ORD-1006", "CUST-102", "Ceramic Coffee Mug Set", "standard", 2, 34.00, "delivered", "paid", "Mock Card ending 7781", _iso_days_ago(45), _iso_days_ago(40), "TRK-NX-88202"),
            ("ORD-1007", "CUST-102", "NEXORA Digital Gift Card", "digital_gift_card", 1, 100.00, "delivered", "paid", "Mock Card ending 7781", _iso_days_ago(3), _iso_days_ago(3), None),
            ("ORD-1008", "CUST-102", "Insulated Travel Flask", "standard", 1, 28.00, "processing", "paid", "Mock Card ending 7781", _iso_days_ago(1), None, None),
            # Rohan Patel (CUST-103)
            ("ORD-1009", "CUST-103", "Leather Laptop Sleeve", "standard", 1, 54.99, "delivered", "paid", "Mock Card ending 1923", _iso_days_ago(12), _iso_days_ago(8), "TRK-NX-88301"),
            ("ORD-1010", "CUST-103", "Canvas Backpack", "standard", 1, 79.99, "refunded", "refunded", "Mock Card ending 1923", _iso_days_ago(20), _iso_days_ago(16), "TRK-NX-88302"),
            # Ananya Nair (CUST-104)
            ("ORD-1011", "CUST-104", "Clearance Winter Scarf", "final_sale", 1, 22.00, "delivered", "paid", "Mock Card ending 5504", _iso_days_ago(7), _iso_days_ago(4), "TRK-NX-88401"),
            ("ORD-1012", "CUST-104", "USB-C Multiport Hub", "electronics", 1, 64.00, "delivered", "paid", "Mock Card ending 5504", _iso_days_ago(13), _iso_days_ago(9), "TRK-NX-88402"),
        ]

        refund_requests = [
            (
                "REQ-2001", "ORD-1002", "CUST-101", 49.50,
                "Cushion arrived slightly too firm for my desk chair and is still unused in original packaging.",
                "PENDING",
                "ELIGIBLE: Delivered 12 days ago (within 30-day standard window). Category 'standard' is refundable.",
                "refund_policy.md#2-refund-time-windows",
                _ts_days_ago(2, 11), None, None, None, None, None, None, None,
            ),
            (
                "REQ-2002", "ORD-1005", "CUST-102", 149.99,
                "Screen flickers intermittently after charging; requesting full refund under electronics return window.",
                "PENDING",
                "ELIGIBLE: Delivered 5 days ago (within 15-day electronics window). Category 'electronics' is refundable.",
                "refund_policy.md#2-refund-time-windows",
                _ts_days_ago(1, 14), None, None, None, None, None, None, None,
            ),
            (
                "REQ-2003", "ORD-1009", "CUST-103", 54.99,
                "Ordered the wrong size sleeve for my 16-inch laptop. Unopened box.",
                "APPROVED",
                "ELIGIBLE: Delivered 8 days ago (within 30-day standard window). Category 'standard' is refundable.",
                "refund_policy.md#6-human-approval--processing-timeline",
                _ts_days_ago(3, 9), "admin@nexora.local", _ts_days_ago(1, 16),
                "Verified unopened condition and within 30-day window. Approved for mock refund execution.",
                "admin@nexora.local", _ts_days_ago(1, 16), None, None,
            ),
            (
                "REQ-2004", "ORD-1010", "CUST-103", 79.99,
                "Zipper defect on main compartment upon arrival.",
                "EXECUTED",
                "ELIGIBLE: Delivered within 30-day standard window. Category 'standard' is refundable.",
                "refund_policy.md#6-human-approval--processing-timeline",
                _ts_days_ago(11, 10), "admin@nexora.local", _ts_days_ago(10, 12),
                "Confirmed defective zipper from photo review.",
                "admin@nexora.local", _ts_days_ago(10, 12), _ts_days_ago(10, 13), "MOCK-REF-SEED2004",
            ),
            (
                "REQ-2005", "ORD-1012", "CUST-104", 64.00,
                "Changed mind after removing serial sticker and discarding packaging.",
                "REJECTED",
                "ELIGIBLE (time window): Delivered 9 days ago (within 15-day electronics window). Escalated for condition check.",
                "refund_policy.md#4-non-refundable-items",
                _ts_days_ago(4, 15), "admin@nexora.local", _ts_days_ago(3, 17),
                "Missing essential serial label per Section 4 of Refund Policy. Rejected; customer may contact warranty support.",
                None, None, None, None,
            ),
        ]

        with transaction(conn):
            if reset:
                conn.execute("DELETE FROM audit_logs;")
                conn.execute("DELETE FROM refund_requests;")
                conn.execute("DELETE FROM orders;")
                conn.execute("DELETE FROM customers;")

            conn.executemany(
                """
                INSERT INTO customers (customer_id, full_name, email, phone, tier, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                customers,
            )
            conn.executemany(
                """
                INSERT INTO orders (
                    order_id, customer_id, item_name, category, quantity, amount,
                    order_status, payment_status, payment_summary, order_date,
                    delivered_date, tracking_number
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                orders,
            )
            conn.executemany(
                """
                INSERT INTO refund_requests (
                    request_id, order_id, customer_id, requested_amount, reason,
                    status, eligibility_summary, policy_reference, created_at,
                    reviewed_by, reviewed_at, reviewer_notes, approved_by,
                    approved_at, executed_at, mock_refund_ref
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                refund_requests,
            )

            # Seed realistic audit history
            seed_events = [
                ("SYSTEM", "seed_script", "DATABASE_SEEDED", "DATABASE", "nexora_support.db", "SUCCESS",
                 "Initialized synthetic demo data: 4 customers, 12 orders, 5 refund requests.", _ts_days_ago(11, 8)),
                ("CUSTOMER", "CUST-103", "REFUND_REQUEST_CREATED", "REFUND_REQUEST", "REQ-2004", "SUCCESS",
                 "Created PENDING refund request for order ORD-1010 ($79.99).", _ts_days_ago(11, 10)),
                ("ADMIN", "admin@nexora.local", "REFUND_APPROVED", "REFUND_REQUEST", "REQ-2004", "SUCCESS",
                 "Approved refund request REQ-2004 for order ORD-1010. Note: Confirmed defective zipper.", _ts_days_ago(10, 12)),
                ("ADMIN", "admin@nexora.local", "MOCK_REFUND_EXECUTED", "REFUND_REQUEST", "REQ-2004", "SUCCESS",
                 "Executed MOCK refund MOCK-REF-SEED2004 ($79.99) for order ORD-1010 after verifying APPROVED status in SQLite.", _ts_days_ago(10, 13)),
                ("CUSTOMER", "CUST-104", "REFUND_REQUEST_CREATED", "REFUND_REQUEST", "REQ-2005", "SUCCESS",
                 "Created PENDING refund request for order ORD-1012 ($64.00).", _ts_days_ago(4, 15)),
                ("ADMIN", "admin@nexora.local", "REFUND_REJECTED", "REFUND_REQUEST", "REQ-2005", "SUCCESS",
                 "Rejected refund request REQ-2005 for order ORD-1012. Note: Missing essential serial label.", _ts_days_ago(3, 17)),
                ("CUSTOMER", "CUST-103", "REFUND_REQUEST_CREATED", "REFUND_REQUEST", "REQ-2003", "SUCCESS",
                 "Created PENDING refund request for order ORD-1009 ($54.99).", _ts_days_ago(3, 9)),
                ("ADMIN", "admin@nexora.local", "REFUND_APPROVED", "REFUND_REQUEST", "REQ-2003", "SUCCESS",
                 "Approved refund request REQ-2003 for order ORD-1009. Ready for mock execution.", _ts_days_ago(1, 16)),
                ("CUSTOMER", "CUST-101", "REFUND_REQUEST_CREATED", "REFUND_REQUEST", "REQ-2001", "SUCCESS",
                 "Created PENDING refund request for order ORD-1002 ($49.50).", _ts_days_ago(2, 11)),
                ("CUSTOMER", "CUST-102", "REFUND_REQUEST_CREATED", "REFUND_REQUEST", "REQ-2002", "SUCCESS",
                 "Created PENDING refund request for order ORD-1005 ($149.99).", _ts_days_ago(1, 14)),
            ]
            for actor_type, actor_id, action, res_type, res_id, outcome, details, ts in seed_events:
                record_audit_log(
                    conn,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    action=action,
                    resource_type=res_type,
                    resource_id=res_id,
                    outcome=outcome,
                    details=details,
                    timestamp=ts,
                )

        return {
            "customers": len(customers),
            "orders": len(orders),
            "refund_requests": len(refund_requests),
            "audit_logs": len(seed_events),
            "seeded": 1,
        }


def main() -> None:
    reset = "--reset" in sys.argv
    stats = seed_database(reset=reset)
    if stats["seeded"]:
        print(
            f"Seeded database: {stats['customers']} customers, {stats['orders']} orders, "
            f"{stats['refund_requests']} refund requests, {stats['audit_logs']} audit logs."
        )
    else:
        print(
            f"Database already contains data ({stats['customers']} customers, "
            f"{stats['orders']} orders). Pass --reset to reseed."
        )


if __name__ == "__main__":
    main()
