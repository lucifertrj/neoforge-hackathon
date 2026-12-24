"""SQLite connection management and schema definition."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from config.settings import get_settings

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT,
    tier TEXT NOT NULL DEFAULT 'standard' CHECK (tier IN ('standard', 'plus', 'vip')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    item_name TEXT NOT NULL,
    category TEXT NOT NULL CHECK (category IN ('standard', 'electronics', 'digital_gift_card', 'final_sale')),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    amount REAL NOT NULL CHECK (amount >= 0),
    order_status TEXT NOT NULL CHECK (order_status IN ('processing', 'shipped', 'delivered', 'cancelled', 'refunded')),
    payment_status TEXT NOT NULL DEFAULT 'paid' CHECK (payment_status IN ('paid', 'refunded', 'cancelled')),
    payment_summary TEXT NOT NULL DEFAULT 'Mock Card ending 4242',
    order_date TEXT NOT NULL,
    delivered_date TEXT,
    tracking_number TEXT,
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS refund_requests (
    request_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    requested_amount REAL NOT NULL CHECK (requested_amount > 0),
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXECUTED')),
    eligibility_summary TEXT NOT NULL,
    policy_reference TEXT,
    created_at TEXT NOT NULL,
    reviewed_by TEXT,
    reviewed_at TEXT,
    reviewer_notes TEXT,
    approved_by TEXT,
    approved_at TEXT,
    executed_at TEXT,
    mock_refund_ref TEXT,
    FOREIGN KEY (order_id) REFERENCES orders(order_id) ON DELETE CASCADE,
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id) ON DELETE CASCADE
);

-- Enforce duplicate refund prevention directly at the database level
CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_refund_per_order
    ON refund_requests(order_id)
    WHERE status IN ('PENDING', 'APPROVED', 'EXECUTED');

CREATE TABLE IF NOT EXISTS audit_logs (
    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    actor_type TEXT NOT NULL CHECK (actor_type IN ('CUSTOMER', 'AI_AGENT', 'ADMIN', 'SYSTEM')),
    actor_id TEXT NOT NULL,
    action TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT,
    outcome TEXT NOT NULL CHECK (outcome IN ('SUCCESS', 'DENIED', 'BLOCKED', 'WARNING', 'ERROR')),
    details TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_refund_requests_status ON refund_requests(status);
CREATE INDEX IF NOT EXISTS idx_refund_requests_customer_id ON refund_requests(customer_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON audit_logs(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(action);
"""


def get_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve and ensure the parent directory for the SQLite database exists."""
    path = Path(db_path) if db_path is not None else get_settings().resolved_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Create a configured SQLite connection with foreign keys and Row factory."""
    resolved = get_db_path(db_path)
    conn = sqlite3.connect(str(resolved), timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a SQLite connection and ensuring clean close."""
    conn = connect(db_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run an atomic IMMEDIATE transaction to prevent race conditions."""
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def initialize_database(db_path: Path | str | None = None) -> Path:
    """Create all tables and indexes if they do not already exist."""
    resolved = get_db_path(db_path)
    with get_connection(resolved) as conn:
        conn.executescript(SCHEMA_SQL)
    return resolved


def record_audit_log(
    conn: sqlite3.Connection,
    *,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    details: str,
    outcome: str = "SUCCESS",
    resource_id: str | None = None,
    timestamp: str | None = None,
) -> int:
    """Insert an immutable audit event using an existing connection."""
    from datetime import datetime, timezone

    ts = timestamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
    cursor = conn.execute(
        """
        INSERT INTO audit_logs (
            timestamp, actor_type, actor_id, action,
            resource_type, resource_id, outcome, details
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ts,
            actor_type,
            actor_id,
            action,
            resource_type,
            resource_id,
            outcome,
            details[:1000],
        ),
    )
    return int(cursor.lastrowid)


def write_audit_log(
    *,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    details: str,
    outcome: str = "SUCCESS",
    resource_id: str | None = None,
    db_path: Path | str | None = None,
) -> int:
    """Standalone helper to record an audit log event in its own transaction."""
    with get_connection(db_path) as conn:
        with transaction(conn):
            return record_audit_log(
                conn,
                actor_type=actor_type,
                actor_id=actor_id,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                outcome=outcome,
                details=details,
            )
