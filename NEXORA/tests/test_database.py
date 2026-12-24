"""Tests for SQLite database schema, foreign keys, and idempotent seeding."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from database.db import get_connection, initialize_database
from database.seed import seed_database


def test_schema_creates_all_required_tables(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    initialize_database(db_file)
    with get_connection(db_file) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    assert {"customers", "orders", "refund_requests", "audit_logs"}.issubset(tables)


def test_seed_is_idempotent_and_populates_demo_records(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    first = seed_database(db_file)
    assert first["seeded"] == 1
    assert first["customers"] == 4
    assert first["orders"] == 12
    assert first["refund_requests"] == 5
    assert first["audit_logs"] >= 8

    second = seed_database(db_file)
    assert second["seeded"] == 0
    assert second["customers"] == 4
    assert second["orders"] == 12


def test_db_unique_index_blocks_duplicate_active_refund(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)
    # ORD-1002 already has PENDING REQ-2001 in seed data
    with get_connection(db_file) as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                """
                INSERT INTO refund_requests (
                    request_id, order_id, customer_id, requested_amount,
                    reason, status, eligibility_summary, created_at
                )
                VALUES (
                    'REQ-DUP1', 'ORD-1002', 'CUST-101', 49.50,
                    'Duplicate test insertion directly against SQLite.', 'PENDING',
                    'Test', '2026-01-01T00:00:00+00:00'
                )
                """
            )
