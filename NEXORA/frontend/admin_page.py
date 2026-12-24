"""Admin Approval Dashboard with startup-grade HITL review queue."""

from __future__ import annotations

import hmac

import streamlit as st

from config.settings import get_settings
from database.db import write_audit_log
from frontend.styles import (
    render_hero,
    render_kpi_card,
    render_workflow_stepper,
    status_badge,
)
from refunds.workflow import (
    RefundSecurityError,
    RefundWorkflowError,
    approve_refund_request,
    execute_approved_refund,
    get_refund_metrics,
    list_refund_requests,
    reject_refund_request,
)


def _is_admin_authenticated() -> bool:
    return bool(st.session_state.get("admin_authenticated", False))


def _render_admin_login() -> None:
    render_hero(
        "Admin Approval Console",
        "Restricted human-in-the-loop review queue. Authenticate to approve, reject, or execute mock refunds.",
        eyebrow="SECURITY GATE · HUMAN ADMIN ONLY",
    )

    _, center_col, _ = st.columns([0.6, 2.2, 0.6])
    with center_col:
        with st.container(border=True):
            st.markdown("#### 🛡️ Administrator Sign-In")
            st.caption(
                "AI agents and customers cannot approve or execute refunds. "
                "Evaluation default passcode: `admin123` (configurable via `ADMIN_PASSCODE` in `.env`)."
            )
            with st.form("admin_login_form"):
                admin_id = st.text_input("Administrator ID", value="admin@nexora.local")
                passcode = st.text_input("Admin Passcode", type="password", placeholder="Enter passcode")
                login_btn = st.form_submit_button(
                    "Unlock Admin Dashboard", type="primary", width="stretch"
                )
            if login_btn:
                settings = get_settings()
                expected = settings.admin_passcode
                if admin_id.strip() and hmac.compare_digest(passcode.strip(), expected):
                    st.session_state.admin_authenticated = True
                    st.session_state.admin_id = admin_id.strip()
                    write_audit_log(
                        actor_type="ADMIN",
                        actor_id=admin_id.strip(),
                        action="ADMIN_LOGIN",
                        resource_type="ADMIN_DASHBOARD",
                        resource_id="admin_console",
                        outcome="SUCCESS",
                        details="Administrator unlocked the approval dashboard.",
                    )
                    st.rerun()
                else:
                    write_audit_log(
                        actor_type="ADMIN",
                        actor_id=admin_id.strip() or "unknown",
                        action="ADMIN_LOGIN_FAILED",
                        resource_type="ADMIN_DASHBOARD",
                        resource_id="admin_console",
                        outcome="DENIED",
                        details="Invalid administrator passcode submitted.",
                    )
                    st.error("Invalid passcode. Please check ADMIN_PASSCODE in your .env file.")


def render_admin_page() -> None:
    """Render the protected Admin Approval Dashboard."""
    if not _is_admin_authenticated():
        _render_admin_login()
        return

    admin_id = st.session_state.get("admin_id", "admin@nexora.local")

    render_hero(
        "Admin Approval Console",
        "Review policy-checked refund requests, record human decisions, and execute approved mock refunds.",
        eyebrow="ADMIN OPERATIONS · HITL ENFORCED",
    )

    top_l, top_r = st.columns([3.5, 1])
    with top_l:
        st.markdown(
            f'<div class="nx-sec-banner">✅ Signed in as <strong>{admin_id}</strong> · '
            "Mock refund execution re-verifies <code>status == 'APPROVED'</code> in SQLite atomically.</div>",
            unsafe_allow_html=True,
        )
    with top_r:
        if st.button("🔒 Lock Dashboard", width="stretch"):
            write_audit_log(
                actor_type="ADMIN",
                actor_id=admin_id,
                action="ADMIN_LOGOUT",
                resource_type="ADMIN_DASHBOARD",
                resource_id="admin_console",
                outcome="SUCCESS",
                details="Administrator locked the approval dashboard.",
            )
            st.session_state.admin_authenticated = False
            st.session_state.pop("admin_id", None)
            st.rerun()

    # KPI Row
    metrics = get_refund_metrics()
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card(
            "Pending Review",
            str(metrics["PENDING"]["count"]),
            f"${metrics['PENDING']['total']:,.2f} awaiting decision",
            "⏳",
        )
    with k2:
        render_kpi_card(
            "Approved (Ready)",
            str(metrics["APPROVED"]["count"]),
            f"${metrics['APPROVED']['total']:,.2f} ready to execute",
            "⚡",
        )
    with k3:
        render_kpi_card(
            "Executed (Mock)",
            str(metrics["EXECUTED"]["count"]),
            f"${metrics['EXECUTED']['total']:,.2f} simulated",
            "💸",
        )
    with k4:
        render_kpi_card(
            "Rejected",
            str(metrics["REJECTED"]["count"]),
            f"${metrics['REJECTED']['total']:,.2f} declined",
            "🛑",
        )

    st.divider()

    filter_status = st.selectbox(
        "Filter refund requests by status",
        options=["ALL", "PENDING", "APPROVED", "EXECUTED", "REJECTED"],
        index=0,
    )
    requests = list_refund_requests(status=filter_status)

    if not requests:
        st.info(f"No refund requests found with status `{filter_status}`.")
        return

    for req in requests:
        rid = req["request_id"]
        status = req["status"]
        with st.container(border=True):
            h_left, h_right = st.columns([3.2, 1.3])
            with h_left:
                st.markdown(
                    f"### `{rid}` · {req['item_name']} &nbsp; {status_badge(status)}",
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"Order: **`{req['order_id']}`** · Customer: **{req['customer_name']}** "
                    f"(`{req['customer_id']}`, {req['customer_tier'].upper()}) · "
                    f"Category: `{req['category']}` · Submitted: {req['created_at']}"
                )
            with h_right:
                st.markdown(
                    f"<div style='text-align:right; font-size:1.45rem; font-weight:800;'>"
                    f"${float(req['requested_amount']):,.2f}</div>"
                    f"<div style='text-align:right; font-size:0.78rem; color:#64748b;'>"
                    f"{req['payment_summary']}</div>",
                    unsafe_allow_html=True,
                )

            render_workflow_stepper(status)

            st.markdown(f"**Customer Reason:** {req['reason']}")
            st.markdown(
                f"**Policy Check:** {req['eligibility_summary']} "
                f"*(Ref: `{req['policy_reference'] or 'refund_policy.md'}`)*"
            )

            if req.get("reviewer_notes"):
                st.caption(
                    f"Reviewer: **{req.get('reviewed_by') or 'N/A'}** at {req.get('reviewed_at') or 'N/A'} — "
                    f"*{req['reviewer_notes']}*"
                )
            if req.get("mock_refund_ref"):
                st.success(
                    f"Mock refund executed at {req['executed_at']} · Reference: `{req['mock_refund_ref']}`"
                )

            if status == "PENDING":
                notes_input = st.text_input(
                    "Reviewer notes (optional for approval, required min. 5 chars for rejection)",
                    placeholder="e.g., Verified within 15-day window and intact serial label.",
                    key=f"notes_{rid}",
                )
                btn_approve, btn_reject, _ = st.columns([1.15, 1.15, 2.2])
                with btn_approve:
                    if st.button("✅ Approve", key=f"approve_{rid}", type="primary", width="stretch"):
                        try:
                            approve_refund_request(
                                rid, admin_id, notes_input, actor_role="ADMIN"
                            )
                            st.success(f"Approved `{rid}`. You can now execute the mock refund.")
                            st.rerun()
                        except (RefundWorkflowError, RefundSecurityError) as exc:
                            st.error(str(exc))
                with btn_reject:
                    if st.button("❌ Reject", key=f"reject_{rid}", width="stretch"):
                        try:
                            reject_refund_request(
                                rid, admin_id, notes_input, actor_role="ADMIN"
                            )
                            st.warning(f"Rejected `{rid}` and recorded reviewer notes.")
                            st.rerun()
                        except (RefundWorkflowError, RefundSecurityError) as exc:
                            st.error(str(exc))

            elif status == "APPROVED":
                st.info(
                    f"Explicitly approved by **{req['approved_by']}** at {req['approved_at']}. "
                    "Click below to verify approval in SQLite and execute the simulated (mock) refund."
                )
                exec_col, _ = st.columns([1.6, 2.8])
                with exec_col:
                    if st.button(
                        "💸 Execute Mock Refund",
                        key=f"exec_{rid}",
                        type="primary",
                        width="stretch",
                    ):
                        try:
                            updated = execute_approved_refund(
                                rid, admin_id, actor_role="ADMIN"
                            )
                            st.success(
                                f"Mock refund executed! Reference: `{updated['mock_refund_ref']}`"
                            )
                            st.rerun()
                        except (RefundWorkflowError, RefundSecurityError) as exc:
                            st.error(str(exc))
