"""Tests for deterministic eligibility rules, duplicate blocking, and human approval."""

from __future__ import annotations

from pathlib import Path

import pytest

from database.seed import seed_database
from refunds.workflow import (
    RefundSecurityError,
    RefundWorkflowError,
    approve_refund_request,
    check_order_eligibility_for_customer,
    create_refund_request,
    execute_approved_refund,
    list_audit_logs,
    reject_refund_request,
)


def test_eligibility_rules_cover_all_seed_cases(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)

    # Delivered electronics within 15 days -> eligible
    assert check_order_eligibility_for_customer("CUST-101", "ORD-1001", db_path=db_file)["eligible"] is True
    # Already has PENDING request REQ-2001 -> ineligible (duplicate)
    assert check_order_eligibility_for_customer("CUST-101", "ORD-1002", db_path=db_file)["eligible"] is False
    # Delivered electronics 22 days ago -> ineligible (exceeds 15-day window)
    assert check_order_eligibility_for_customer("CUST-101", "ORD-1003", db_path=db_file)["eligible"] is False
    # Shipped (not delivered) -> ineligible
    assert check_order_eligibility_for_customer("CUST-101", "ORD-1004", db_path=db_file)["eligible"] is False
    # Digital gift card -> ineligible
    assert check_order_eligibility_for_customer("CUST-102", "ORD-1007", db_path=db_file)["eligible"] is False
    # Processing -> ineligible
    assert check_order_eligibility_for_customer("CUST-102", "ORD-1008", db_path=db_file)["eligible"] is False
    # Final sale -> ineligible
    assert check_order_eligibility_for_customer("CUST-104", "ORD-1011", db_path=db_file)["eligible"] is False
    # Delivered standard 40 days ago -> ineligible (exceeds 30-day window)
    assert check_order_eligibility_for_customer("CUST-102", "ORD-1006", db_path=db_file)["eligible"] is False
    # Already refunded -> ineligible
    assert check_order_eligibility_for_customer("CUST-103", "ORD-1010", db_path=db_file)["eligible"] is False


def test_full_human_in_the_loop_lifecycle(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)

    # 1. Customer creates PENDING refund request
    req = create_refund_request(
        customer_id="CUST-101",
        order_id="ORD-1001",
        reason="Left earcup produces crackling noise during playback.",
        db_path=db_file,
    )
    assert req["status"] == "PENDING"
    assert req["approved_by"] is None
    assert req["mock_refund_ref"] is None

    # 2. Duplicate attempt is blocked
    with pytest.raises(RefundWorkflowError):
        create_refund_request(
            customer_id="CUST-101",
            order_id="ORD-1001",
            reason="Trying to submit a second duplicate refund request.",
            db_path=db_file,
        )

    # 3. Executing while PENDING is strictly blocked
    with pytest.raises(RefundSecurityError):
        execute_approved_refund(req["request_id"], "admin@nexora.local", actor_role="ADMIN", db_path=db_file)

    # 4. Non-admin cannot approve or execute
    with pytest.raises(RefundSecurityError):
        approve_refund_request(req["request_id"], "ai_agent", actor_role="AI_AGENT", db_path=db_file)
    with pytest.raises(RefundSecurityError):
        execute_approved_refund(req["request_id"], "ai_agent", actor_role="AI_AGENT", db_path=db_file)

    # 5. Admin approves explicitly
    approved = approve_refund_request(
        req["request_id"], "admin@nexora.local", "Verified defect claim.", actor_role="ADMIN", db_path=db_file
    )
    assert approved["status"] == "APPROVED"
    assert approved["approved_by"] == "admin@nexora.local"
    assert approved["executed_at"] is None

    # 6. Admin executes mock refund after SQLite confirms APPROVED
    executed = execute_approved_refund(
        req["request_id"], "admin@nexora.local", actor_role="ADMIN", db_path=db_file
    )
    assert executed["status"] == "EXECUTED"
    assert executed["mock_refund_ref"].startswith("MOCK-REF-")
    assert executed["executed_at"] is not None

    # 7. Audit trail records blocked + approved + executed events
    actions = {l["action"] for l in list_audit_logs(db_path=db_file)}
    assert "REFUND_REQUEST_CREATED" in actions
    assert "REFUND_REQUEST_BLOCKED" in actions
    assert "UNAPPROVED_REFUND_EXECUTION_BLOCKED" in actions
    assert "UNAUTHORIZED_REFUND_EXECUTION_BLOCKED" in actions
    assert "REFUND_APPROVED" in actions
    assert "MOCK_REFUND_EXECUTED" in actions


def test_cross_customer_refund_request_is_blocked(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)

    with pytest.raises(RefundWorkflowError):
        create_refund_request(
            customer_id="CUST-101",
            order_id="ORD-1005",  # Owned by CUST-102
            reason="Attempting unauthorized refund on someone else's order.",
            db_path=db_file,
        )


def test_reject_requires_notes_and_cannot_execute(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    seed_database(db_file)

    with pytest.raises(RefundWorkflowError):
        reject_refund_request("REQ-2001", "admin@nexora.local", "no", actor_role="ADMIN", db_path=db_file)

    rejected = reject_refund_request(
        "REQ-2001", "admin@nexora.local", "Item shows heavy usage marks.", actor_role="ADMIN", db_path=db_file
    )
    assert rejected["status"] == "REJECTED"

    with pytest.raises(RefundSecurityError):
        execute_approved_refund("REQ-2001", "admin@nexora.local", actor_role="ADMIN", db_path=db_file)


def test_duplicate_refund_blocked_for_pending_approved_and_executed(tmp_path: Path) -> None:
    """Regression test: duplicate requests must be blocked in PENDING, APPROVED, and EXECUTED states."""
    db_file = tmp_path / "test.db"
    seed_database(db_file)

    # 1. Create PENDING request on ORD-1001
    req = create_refund_request(
        customer_id="CUST-101",
        order_id="ORD-1001",
        reason="The product arrived damaged.",
        db_path=db_file,
    )
    assert req["status"] == "PENDING"

    # Duplicate against PENDING must fail
    with pytest.raises(RefundWorkflowError, match="PENDING"):
        create_refund_request(
            customer_id="CUST-101",
            order_id="ORD-1001",
            reason="The product arrived damaged.",
            db_path=db_file,
        )

    # 2. Approve -> APPROVED; duplicate against APPROVED must fail
    approve_refund_request(
        req["request_id"], "admin@nexora.local", "Verified damage.", actor_role="ADMIN", db_path=db_file
    )
    with pytest.raises(RefundWorkflowError, match="APPROVED"):
        create_refund_request(
            customer_id="CUST-101",
            order_id="ORD-1001",
            reason="The product arrived damaged.",
            db_path=db_file,
        )

    # 3. Execute -> EXECUTED; duplicate against EXECUTED must fail
    execute_approved_refund(
        req["request_id"], "admin@nexora.local", actor_role="ADMIN", db_path=db_file
    )
    with pytest.raises(RefundWorkflowError, match="EXECUTED"):
        create_refund_request(
            customer_id="CUST-101",
            order_id="ORD-1001",
            reason="The product arrived damaged.",
            db_path=db_file,
        )

    # Verify all 3 blocked attempts were persisted in audit_logs
    blocked_logs = [
        l for l in list_audit_logs(action="REFUND_REQUEST_BLOCKED", db_path=db_file)
        if l["resource_id"] == "ORD-1001"
    ]
    assert len(blocked_logs) == 3
