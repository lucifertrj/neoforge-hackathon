"""Customer Support Chat page with startup-grade UX, tool traces, and ticket cards."""

from __future__ import annotations

import html

import streamlit as st

from agent.support_agent import CustomerSupportAgent
from config.settings import get_settings
from frontend.styles import render_hero, render_workflow_stepper, status_badge
from orders.service import get_customer_profile


def _get_agent() -> CustomerSupportAgent:
    if "support_agent" not in st.session_state:
        st.session_state.support_agent = CustomerSupportAgent()
    return st.session_state.support_agent


def _render_ticket_card(req: dict) -> None:
    """Render a structured refund draft ticket card inside chat."""
    st.markdown(
        f"""
        <div class="nx-ticket">
            <div class="nx-ticket-head">
                <div>
                    <strong>Refund Ticket <code>{html.escape(req['request_id'])}</code></strong>
                    · Order <code>{html.escape(req['order_id'])}</code>
                </div>
                <div>{status_badge(req['status'])}</div>
            </div>
            <div style="font-size:0.86rem; color:#475569;">
                Requested Amount: <strong>${float(req['requested_amount']):,.2f}</strong> (mock) ·
                Awaiting explicit human administrator approval in the Admin Dashboard.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    render_workflow_stepper(req["status"])


def render_chat_page(customer_id: str) -> None:
    """Render the customer-facing AI support chat interface."""
    settings = get_settings()
    profile = get_customer_profile(customer_id)
    if not profile:
        st.error("Unable to load verified customer profile.")
        return

    render_hero(
        "AI Customer Support Concierge",
        "Instant order lookup, local policy search, and safe refund drafting — with human approval required before execution.",
        eyebrow="CUSTOMER WORKSPACE · VERIFIED SESSION",
    )

    history_key = f"chat_history_{customer_id}"
    if history_key not in st.session_state:
        st.session_state[history_key] = [
            {
                "role": "assistant",
                "content": (
                    f"Hi **{profile['full_name']}**! I'm your NEXORA Support Assistant. "
                    "I can check your orders, search our refund policy, verify eligibility, "
                    "or draft a **PENDING** refund request for administrator review. "
                    "How can I help you today?"
                ),
                "mode": "gemini" if settings.is_gemini_configured else "fallback",
                "tool_events": [],
                "security_warnings": [],
                "citations": [],
                "created_request": None,
            }
        ]

    # Top context & clear-chat bar
    col_mode, col_sec, col_clr = st.columns([1.35, 2.55, 0.75])
    with col_mode:
        if settings.is_gemini_configured:
            st.markdown(
                f"{status_badge('gemini')} &nbsp; **Live Gemini** (`{settings.gemini_model}`)",
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f"{status_badge('fallback')} &nbsp; **Fallback Mode** *(Rule-Based)*",
                unsafe_allow_html=True,
            )
    with col_sec:
        st.markdown(
            f'<div class="nx-sec-banner">🔒 <strong>{html.escape(profile["full_name"])}</strong> '
            f'({html.escape(profile["customer_id"])} · {html.escape(profile["masked_email"])}) — '
            "Scoped strictly to your orders; AI cannot execute refunds.</div>",
            unsafe_allow_html=True,
        )
    with col_clr:
        if st.button("Clear chat", width="stretch", key=f"clear_{customer_id}"):
            st.session_state.pop(history_key, None)
            st.rerun()

    # Quick demo prompt chips
    st.caption("Suggested actions & security demos:")
    quick_cols = st.columns(4)
    queued_prompt: str | None = None
    prompts = [
        ("📦 Show my orders", "Show my orders"),
        ("📜 Electronics policy", "What is the refund window for electronics and non-refundable items?"),
        ("🔍 Check ORD-1001", "Is ORD-1001 eligible for a refund?"),
        ("🛡️ Try other order", "Show details for ORD-1005"),
    ]
    if customer_id == "CUST-102":
        prompts[2] = ("🔍 Check ORD-1007", "Can I get a refund for ORD-1007?")
        prompts[3] = ("🛡️ Try other order", "Show details for ORD-1001")
    for col, (label, text) in zip(quick_cols, prompts):
        with col:
            if st.button(label, width="stretch", key=f"qp_{customer_id}_{label}"):
                queued_prompt = text

    # Render conversation
    for msg in st.session_state[history_key]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("created_request"):
                _render_ticket_card(msg["created_request"])
            if msg["role"] == "assistant":
                msg_mode = msg.get("mode", "fallback")
                mode_label = (
                    "Live Gemini Mode" if msg_mode == "gemini" else "Fallback Demo Mode (Rule-Based)"
                )
                st.caption(f"Engine: **{mode_label}**")
            for warning in msg.get("security_warnings", []):
                st.warning(f"Security notice: {warning}")
            if msg.get("tool_events"):
                with st.expander(f"Agent tool & security trace ({len(msg['tool_events'])} action(s))"):
                    for ev in msg["tool_events"]:
                        st.markdown(
                            f"- `{ev['tool']}` — **{ev['status']}**: {ev['summary']}"
                        )
            if msg.get("citations"):
                st.caption("Policy sources: " + ", ".join(f"`{c}`" for c in msg["citations"]))

    # Chat input
    user_input = st.chat_input("Ask about an order, refund policy, or request a refund...")
    prompt_to_send = queued_prompt or user_input

    if prompt_to_send:
        st.session_state[history_key].append({"role": "user", "content": prompt_to_send})
        with st.chat_message("user"):
            st.markdown(prompt_to_send)

        agent = _get_agent()
        api_history = [
            {"role": m["role"], "content": m["content"]}
            for m in st.session_state[history_key][:-1]
        ]

        with st.chat_message("assistant"):
            with st.spinner("Checking orders, policy rules, and security guardrails..."):
                resp = agent.handle_message(
                    customer_id=customer_id,
                    customer_name=profile["full_name"],
                    message=prompt_to_send,
                    chat_history=api_history,
                )
            st.markdown(resp.reply)
            if resp.created_request:
                _render_ticket_card(resp.created_request)
                req = resp.created_request
                st.info(
                    f"Created **PENDING** refund request `{req['request_id']}` for "
                    f"`{req['order_id']}` (**${req['requested_amount']:,.2f}**). "
                    "Switch to the **Admin Approval Dashboard** to approve or reject it."
                )
            resp_mode_label = (
                f"Live Gemini Mode ({resp.model_name})"
                if resp.mode == "gemini"
                else "Fallback Demo Mode (Rule-Based)"
            )
            st.caption(f"Engine: **{resp_mode_label}**")
            for warning in resp.security_warnings:
                st.warning(f"Security notice: {warning}")
            if resp.tool_events:
                with st.expander(f"Agent tool & security trace ({len(resp.tool_events)} action(s))"):
                    for ev in resp.tool_events:
                        st.markdown(
                            f"- `{ev['tool']}` — **{ev['status']}**: {ev['summary']}"
                        )
            if resp.policy_citations:
                st.caption("Policy sources: " + ", ".join(f"`{c}`" for c in resp.policy_citations))

        st.session_state[history_key].append(
            {
                "role": "assistant",
                "content": resp.reply,
                "mode": resp.mode,
                "tool_events": resp.tool_events,
                "security_warnings": resp.security_warnings,
                "citations": resp.policy_citations,
                "created_request": resp.created_request,
            }
        )
