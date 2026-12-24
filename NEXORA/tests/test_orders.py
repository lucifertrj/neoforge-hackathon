"""Tests for customer ownership isolation and PII masking."""

from __future__ import annotations

from pathlib import Path

from database.seed import seed_database
from orders.service import (
    get_order_for_customer,
    get_orders_for_customer,
    mask_email,
    mask_phone,
)
from refunds.workflow import list_audit_logs


def test_masking_helpers() -> None:
    assert mask_email("aarav.mehta@example.com") == "aa***@example.com"
    assert mask_email("a@example.com") == "a***@example.com"
    assert mask_phone("+91-98000-11001") == "***-***-1001"


def test_customer_sees_only_own_orders(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)

    cust101_orders = get_orders_for_customer("CUST-101", db_path=db_file)
    assert len(cust101_orders) == 4
    assert all(o["customer_id"] == "CUST-101" for o in cust101_orders)

    cust102_orders = get_orders_for_customer("CUST-102", db_path=db_file)
    assert len(cust102_orders) == 4
    assert all(o["customer_id"] == "CUST-102" for o in cust102_orders)


def test_cross_customer_order_lookup_is_denied_and_audited(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)

    # ORD-1005 belongs to CUST-102, NOT CUST-101
    result = get_order_for_customer("CUST-101", "ORD-1005", db_path=db_file)
    assert result is None

    logs = list_audit_logs(action="ORDER_ACCESS_DENIED", db_path=db_file)
    assert len(logs) == 1
    assert logs[0]["outcome"] == "DENIED"
    assert logs[0]["resource_id"] == "ORD-1005"
    assert logs[0]["actor_id"] == "CUST-101"


def test_valid_owner_lookup_succeeds_and_audits(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)

    result = get_order_for_customer("CUST-101", "ord-1001", db_path=db_file)
    assert result is not None
    assert result["order_id"] == "ORD-1001"
    logs = list_audit_logs(action="ORDER_LOOKUP", db_path=db_file)
    assert any(l["resource_id"] == "ORD-1001" and l["outcome"] == "SUCCESS" for l in logs)


def test_invalid_order_id_rejected(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)
    assert get_order_for_customer("CUST-101", "ORD-1001' OR '1'='1", db_path=db_file) is None
