"""NEXORA Customer Support Agent - Streamlit Application Entry Point."""

from __future__ import annotations

import html

import streamlit as st

from config.settings import get_settings
from database.seed import seed_database
from frontend.admin_page import render_admin_page
from frontend.audit_page import render_audit_page
from frontend.chat_page import render_chat_page
from frontend.orders_page import render_orders_page
from frontend.styles import inject_styles, status_badge
from orders.service import list_customers_for_selector
from refunds.workflow import get_refund_metrics


def _bootstrap_database() -> None:
    """Ensure SQLite schema and synthetic demo data exist on first launch."""
    if not st.session_state.get("db_bootstrapped", False):
        seed_database(reset=False)
        st.session_state.db_bootstrapped = True


def _initials(name: str) -> str:
    parts = [p for p in (name or "").split() if p]
    if not parts:
        return "NX"
    return "".join(p[0].upper() for p in parts[:2])


def main() -> None:
    st.set_page_config(
        page_title="NEXORA Support · AI + Human Approval",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    _bootstrap_database()
    inject_styles()

    settings = get_settings()
    customers = list_customers_for_selector()
    metrics = get_refund_metrics()
    pending_count = metrics["PENDING"]["count"]
    approved_count = metrics["APPROVED"]["count"]

    with st.sidebar:
        st.markdown(
            """
            <div class="nx-brand-wrap">
                <div class="nx-brand-logo">NX</div>
                <div>
                    <div class="nx-brand-title">NEXORA Support</div>
                    <div class="nx-brand-sub">AI Triage · Human Approval Gate</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Keep navigation labels static so approving/rejecting doesn't reset the active page
        page_labels = [
            "Customer Support Chat",
            "Order Information",
            "Admin Approval Dashboard",
            "Audit Logs",
        ]
        selected_label = st.radio(
            "Navigation",
            options=page_labels,
            key="nav_page",
            label_visibility="collapsed",
        )

        st.divider()

        # Customer session switcher (simulates verified customer login for evaluation)
        st.markdown("**Active Customer Session**")
        customer_options = {
            c["customer_id"]: f"{c['full_name']} ({c['customer_id']})" for c in customers
        }
        if "active_customer_id" not in st.session_state and customers:
            st.session_state.active_customer_id = customers[0]["customer_id"]

        selected_cid = st.selectbox(
            "Signed-in customer",
            options=list(customer_options.keys()),
            format_func=lambda cid: customer_options[cid],
            index=list(customer_options.keys()).index(st.session_state.active_customer_id)
            if st.session_state.active_customer_id in customer_options
            else 0,
            key="customer_selector",
            label_visibility="collapsed",
        )
        st.session_state.active_customer_id = selected_cid
        active_meta = next((c for c in customers if c["customer_id"] == selected_cid), None)
        if active_meta:
            st.markdown(
                f"""
                <div class="nx-user-card">
                    <div class="nx-avatar">{html.escape(_initials(active_meta['full_name']))}</div>
                    <div>
                        <div class="nx-user-name">{html.escape(active_meta['full_name'])} {status_badge(active_meta['tier'])}</div>
                        <div class="nx-user-meta">{html.escape(active_meta['customer_id'])} · {html.escape(active_meta['masked_email'])}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.divider()

        # AI Engine & Pipeline Pulse
        st.markdown("**AI Engine & Pipeline**")
        if settings.is_gemini_configured:
            st.success(f"Live Gemini Mode · `{settings.gemini_model}`")
        else:
            st.warning("Fallback Demo Mode · Rule-Based")

        p1, p2 = st.columns(2)
        with p1:
            st.metric("Pending", pending_count)
        with p2:
            st.metric("Approved", approved_count)

        st.caption("🔒 Mock refunds only · SQLite HITL enforced")

    # Route to selected page
    if selected_label == "Customer Support Chat":
        render_chat_page(st.session_state.active_customer_id)
    elif selected_label == "Order Information":
        render_orders_page(st.session_state.active_customer_id)
    elif selected_label == "Admin Approval Dashboard":
        render_admin_page()
    else:
        render_audit_page()


if __name__ == "__main__":
    main()
