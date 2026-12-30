"""Audit Logs page with telemetry metrics, filtering, and CSV export."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from frontend.styles import render_hero, render_kpi_card
from refunds.workflow import list_audit_logs


def render_audit_page() -> None:
    """Render searchable, filterable immutable audit log viewer."""
    is_admin = bool(st.session_state.get("admin_authenticated", False))

    render_hero(
        "Security & Workflow Audit Telemetry",
        "Immutable SQLite trail of order lookups, denied cross-customer access, policy searches, approvals, and mock executions.",
        eyebrow="OBSERVABILITY · TAMPER-EVIDENT TRAIL",
    )

    if not is_admin:
        st.info(
            "Viewing **sanitized audit trail** (read-only). Unlock the **Admin Approval Dashboard** "
            "to view unmasked administrator identifiers."
        )

    all_logs = list_audit_logs(limit=500)
    total_count = len(all_logs)
    blocked_count = sum(1 for l in all_logs if l["outcome"] in ("DENIED", "BLOCKED"))
    warning_count = sum(1 for l in all_logs if l["outcome"] == "WARNING")
    executed_count = sum(1 for l in all_logs if l["action"] == "MOCK_REFUND_EXECUTED")

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("Recorded Events", str(total_count), "Latest 500 entries", "📊")
    with k2:
        render_kpi_card("Denied / Blocked", str(blocked_count), "Security gates enforced", "🛡️")
    with k3:
        render_kpi_card("Warnings", str(warning_count), "Injections / fallbacks", "⚠️")
    with k4:
        render_kpi_card("Mock Refunds", str(executed_count), "Approved & executed", "💸")

    st.divider()

    f1, f2, f3, f4 = st.columns([1.2, 1.0, 1.0, 1.8])
    action_options = ["ALL"] + sorted({l["action"] for l in all_logs})
    with f1:
        selected_action = st.selectbox("Action", options=action_options)
    with f2:
        selected_outcome = st.selectbox(
            "Outcome", options=["ALL", "SUCCESS", "DENIED", "BLOCKED", "WARNING", "ERROR"]
        )
    with f3:
        selected_actor = st.selectbox(
            "Actor Type", options=["ALL", "CUSTOMER", "AI_AGENT", "ADMIN", "SYSTEM"]
        )
    with f4:
        search_term = st.text_input("Search details / ID", placeholder="e.g., ORD-1005, REQ-2001")

    filtered = list_audit_logs(
        action=selected_action,
        outcome=selected_outcome,
        actor_type=selected_actor,
        search=search_term,
        limit=500,
    )

    if not filtered:
        st.info("No audit log records match your current filters.")
        return

    df = pd.DataFrame(filtered)
    if not is_admin:
        df["actor_id"] = df["actor_id"].apply(
            lambda x: "admin:***" if isinstance(x, str) and "@" in x else x
        )

    display_cols = [
        "log_id",
        "timestamp",
        "actor_type",
        "actor_id",
        "action",
        "resource_type",
        "resource_id",
        "outcome",
        "details",
    ]
    st.dataframe(
        df[display_cols],
        width="stretch",
        hide_index=True,
        height=450,
    )

    col_meta, col_dl = st.columns([3.5, 1.2])
    with col_meta:
        st.caption(f"Showing **{len(filtered)}** audit event(s). Newest events appear first.")
    with col_dl:
        csv_bytes = df[display_cols].to_csv(index=False).encode("utf-8")
        st.download_button(
            "⬇️ Download CSV",
            data=csv_bytes,
            file_name="nexora_audit_logs.csv",
            mime="text/csv",
            width="stretch",
        )
