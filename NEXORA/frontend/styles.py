"""Startup-grade design system, CSS tokens, and reusable UI components for NEXORA."""

from __future__ import annotations

import html

import streamlit as st

CUSTOM_CSS = """
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }
    code, pre, .nx-mono {
        font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace !important;
    }

    /* Hide noisy Streamlit deploy/menu chrome while keeping sidebar toggle */
    #MainMenu { visibility: hidden; }
    footer { visibility: hidden; }
    [data-testid="stDeployButton"] { display: none; }

    /* Container layout */
    .block-container {
        padding-top: 1.35rem;
        padding-bottom: 3.5rem;
        max-width: 1220px;
    }

    /* Sidebar polish */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0F172A 0%, #111827 100%);
        border-right: 1px solid rgba(148, 163, 184, 0.14);
    }
    [data-testid="stSidebar"] * {
        color: #E2E8F0;
    }
    [data-testid="stSidebar"] .stSelectbox label,
    [data-testid="stSidebar"] .stRadio label {
        color: #CBD5E1 !important;
    }
    [data-testid="stSidebar"] [data-baseweb="select"] > div {
        background-color: rgba(30, 41, 59, 0.85) !important;
        border-color: rgba(148, 163, 184, 0.25) !important;
        border-radius: 10px !important;
    }
    [data-testid="stSidebar"] hr {
        border-color: rgba(148, 163, 184, 0.16) !important;
    }

    /* Brand mark */
    .nx-brand-wrap {
        display: flex;
        align-items: center;
        gap: 0.65rem;
        padding: 0.25rem 0 0.75rem 0;
    }
    .nx-brand-logo {
        width: 38px;
        height: 38px;
        border-radius: 11px;
        background: linear-gradient(135deg, #14B8A6 0%, #0EA5E9 100%);
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        font-size: 1.05rem;
        color: #0F172A !important;
        box-shadow: 0 6px 18px rgba(20, 184, 166, 0.35);
    }
    .nx-brand-title {
        font-size: 1.12rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        color: #FFFFFF !important;
        line-height: 1.15;
    }
    .nx-brand-sub {
        font-size: 0.72rem;
        color: #94A3B8 !important;
        letter-spacing: 0.02em;
    }

    /* Sidebar customer card */
    .nx-user-card {
        background: rgba(30, 41, 59, 0.75);
        border: 1px solid rgba(148, 163, 184, 0.2);
        border-radius: 12px;
        padding: 0.7rem 0.85rem;
        margin: 0.45rem 0 0.25rem 0;
        display: flex;
        align-items: center;
        gap: 0.65rem;
    }
    .nx-avatar {
        width: 34px;
        height: 34px;
        border-radius: 999px;
        background: linear-gradient(135deg, #0D9488, #2563EB);
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 700;
        font-size: 0.82rem;
        color: #FFFFFF !important;
        flex-shrink: 0;
    }
    .nx-user-name {
        font-size: 0.86rem;
        font-weight: 700;
        color: #F8FAFC !important;
        line-height: 1.2;
    }
    .nx-user-meta {
        font-size: 0.73rem;
        color: #94A3B8 !important;
        margin-top: 0.1rem;
    }

    /* Hero banner */
    .nx-hero {
        background: linear-gradient(125deg, #0F172A 0%, #1E293B 52%, #0F766E 100%);
        color: #F8FAFC;
        padding: 1.4rem 1.75rem;
        border-radius: 18px;
        margin-bottom: 1.15rem;
        border: 1px solid rgba(255, 255, 255, 0.09);
        box-shadow: 0 14px 34px rgba(15, 23, 42, 0.14);
        position: relative;
        overflow: hidden;
    }
    .nx-hero-eyebrow {
        display: inline-block;
        font-size: 0.7rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
        color: #5EEAD4;
        background: rgba(20, 184, 166, 0.14);
        border: 1px solid rgba(94, 234, 212, 0.25);
        padding: 0.18rem 0.55rem;
        border-radius: 999px;
        margin-bottom: 0.5rem;
    }
    .nx-hero h1 {
        color: #FFFFFF;
        font-size: 1.65rem;
        font-weight: 800;
        margin: 0 0 0.25rem 0;
        letter-spacing: -0.025em;
    }
    .nx-hero p {
        color: #CBD5E1;
        margin: 0;
        font-size: 0.93rem;
        max-width: 780px;
    }

    /* Status pill badges */
    .nx-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.3rem;
        padding: 0.22rem 0.65rem;
        border-radius: 999px;
        font-size: 0.71rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        vertical-align: middle;
        line-height: 1.25;
    }
    .nx-badge-pending { background: #FEF3C7; color: #92400E; border: 1px solid #FCD34D; }
    .nx-badge-approved { background: #DBEAFE; color: #1E40AF; border: 1px solid #93C5FD; }
    .nx-badge-executed { background: #D1FAE5; color: #065F46; border: 1px solid #6EE7B7; }
    .nx-badge-rejected { background: #FEE2E2; color: #991B1B; border: 1px solid #FCA5A5; }
    .nx-badge-delivered { background: #D1FAE5; color: #065F46; border: 1px solid #6EE7B7; }
    .nx-badge-shipped { background: #E0F2FE; color: #075985; border: 1px solid #7DD3FC; }
    .nx-badge-processing { background: #F3E8FF; color: #6B21A8; border: 1px solid #D8B4FE; }
    .nx-badge-refunded { background: #CCFBF1; color: #115E59; border: 1px solid #5EEAD4; }
    .nx-badge-cancelled { background: #F1F5F9; color: #475569; border: 1px solid #CBD5E1; }
    .nx-badge-warning { background: #FFEDD5; color: #9A3412; border: 1px solid #FDBA74; }
    .nx-badge-gemini { background: #E0E7FF; color: #3730A3; border: 1px solid #A5B4FC; }
    .nx-badge-fallback { background: #F1F5F9; color: #334155; border: 1px solid #CBD5E1; }
    .nx-badge-vip { background: #FEF3C7; color: #92400E; border: 1px solid #F59E0B; }
    .nx-badge-plus { background: #E0E7FF; color: #3730A3; border: 1px solid #818CF8; }
    .nx-badge-standard { background: #E2E8F0; color: #334155; border: 1px solid #94A3B8; }

    /* KPI metric tiles */
    .nx-kpi {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 14px;
        padding: 1rem 1.15rem;
        box-shadow: 0 2px 10px rgba(15, 23, 42, 0.03);
        transition: transform 0.15s ease, box-shadow 0.15s ease;
        font-variant-numeric: tabular-nums;
    }
    .nx-kpi:hover {
        transform: translateY(-1px);
        box-shadow: 0 8px 20px rgba(15, 23, 42, 0.06);
    }
    .nx-kpi-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
    }
    .nx-kpi-label {
        font-size: 0.74rem;
        font-weight: 700;
        color: #64748B;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }
    .nx-kpi-icon {
        font-size: 1rem;
        opacity: 0.9;
    }
    .nx-kpi-value {
        font-size: 1.65rem;
        font-weight: 800;
        color: #0F172A;
        margin-top: 0.2rem;
        letter-spacing: -0.02em;
    }
    .nx-kpi-sub {
        font-size: 0.8rem;
        color: #64748B;
        margin-top: 0.12rem;
    }

    /* Security banner */
    .nx-sec-banner {
        background: linear-gradient(90deg, #F0FDFA 0%, #EFF6FF 100%);
        border: 1px solid #99F6E4;
        color: #134E4A;
        border-radius: 12px;
        padding: 0.7rem 1rem;
        font-size: 0.85rem;
        margin-bottom: 0.95rem;
    }

    /* Refund draft ticket card */
    .nx-ticket {
        background: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-left: 4px solid #0D9488;
        border-radius: 12px;
        padding: 0.9rem 1.05rem;
        margin: 0.55rem 0;
        box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05);
    }
    .nx-ticket-head {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 0.45rem;
    }

    /* 4-Stage HITL Progress Stepper */
    .nx-stepper {
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 0.4rem;
        margin: 0.6rem 0 0.25rem 0;
    }
    .nx-step {
        padding: 0.4rem 0.55rem;
        border-radius: 8px;
        font-size: 0.73rem;
        font-weight: 600;
        text-align: center;
        border: 1px solid #E2E8F0;
        background: #F8FAFC;
        color: #64748B;
    }
    .nx-step.done {
        background: #ECFDF5;
        border-color: #6EE7B7;
        color: #065F46;
    }
    .nx-step.active {
        background: #EFF6FF;
        border-color: #60A5FA;
        color: #1E40AF;
        box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.12);
    }
    .nx-step.rejected {
        background: #FEF2F2;
        border-color: #FCA5A5;
        color: #991B1B;
    }

    /* Buttons polish */
    .stButton > button {
        border-radius: 10px !important;
        font-weight: 600 !important;
        transition: all 0.15s ease !important;
    }
    .stButton > button:hover {
        transform: translateY(-1px);
    }

    /* Dark mode fallback compatibility */
    @media (prefers-color-scheme: dark) {
        .nx-kpi, .nx-ticket {
            background: #1E293B;
            border-color: #334155;
            color: #F1F5F9;
        }
        .nx-kpi-value { color: #F8FAFC; }
        .nx-kpi-label, .nx-kpi-sub { color: #94A3B8; }
        .nx-sec-banner {
            background: rgba(15, 118, 110, 0.22);
            border-color: #14B8A6;
            color: #CCFBF1;
        }
        .nx-step {
            background: #0F172A;
            border-color: #334155;
            color: #94A3B8;
        }
        .nx-step.done { background: rgba(6, 95, 70, 0.35); color: #6EE7B7; border-color: #10B981; }
        .nx-step.active { background: rgba(30, 64, 175, 0.35); color: #93C5FD; border-color: #3B82F6; }
        .nx-step.rejected { background: rgba(153, 27, 27, 0.35); color: #FCA5A5; border-color: #EF4444; }
    }

    hr { margin: 1rem 0 !important; }
</style>
"""


def inject_styles() -> None:
    """Inject NEXORA global CSS once per rerun."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def render_hero(title: str, subtitle: str, eyebrow: str = "NEXORA · HUMAN-IN-THE-LOOP AI") -> None:
    """Render a consistent top hero header with eyebrow pill."""
    st.markdown(
        f"""
        <div class="nx-hero">
            <div class="nx-hero-eyebrow">{html.escape(eyebrow)}</div>
            <h1>{html.escape(title)}</h1>
            <p>{html.escape(subtitle)}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def status_badge(status: str) -> str:
    """Return HTML pill badge for an order, refund, tier, or audit status."""
    s = (status or "").strip().lower()
    mapping = {
        "pending": "nx-badge-pending",
        "approved": "nx-badge-approved",
        "executed": "nx-badge-executed",
        "rejected": "nx-badge-rejected",
        "delivered": "nx-badge-delivered",
        "shipped": "nx-badge-shipped",
        "processing": "nx-badge-processing",
        "refunded": "nx-badge-refunded",
        "cancelled": "nx-badge-cancelled",
        "success": "nx-badge-executed",
        "denied": "nx-badge-rejected",
        "blocked": "nx-badge-rejected",
        "warning": "nx-badge-warning",
        "error": "nx-badge-rejected",
        "gemini": "nx-badge-gemini",
        "fallback": "nx-badge-fallback",
        "vip": "nx-badge-vip",
        "plus": "nx-badge-plus",
        "standard": "nx-badge-standard",
    }
    css_cls = mapping.get(s, "nx-badge-fallback")
    label = html.escape((status or "UNKNOWN").upper())
    return f'<span class="nx-badge {css_cls}">{label}</span>'


def render_kpi_card(label: str, value: str, subtitle: str = "", icon: str = "") -> None:
    """Render a clean KPI card with optional icon."""
    sub_html = f'<div class="nx-kpi-sub">{html.escape(subtitle)}</div>' if subtitle else ""
    icon_html = f'<span class="nx-kpi-icon">{icon}</span>' if icon else ""
    st.markdown(
        f"""
        <div class="nx-kpi">
            <div class="nx-kpi-top">
                <div class="nx-kpi-label">{html.escape(label)}</div>
                {icon_html}
            </div>
            <div class="nx-kpi-value">{html.escape(value)}</div>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_workflow_stepper(status: str) -> None:
    """Render a 4-stage visual HITL workflow stepper for a refund request."""
    s = (status or "").strip().upper()
    if s == "PENDING":
        classes = ["done", "active", "", ""]
        labels = ["✓ 1. Requested", "⏳ 2. Human Review", "3. Approved", "4. Mock Executed"]
    elif s == "APPROVED":
        classes = ["done", "done", "active", ""]
        labels = ["✓ 1. Requested", "✓ 2. Reviewed", "✓ 3. Approved", "⚡ 4. Ready to Execute"]
    elif s == "EXECUTED":
        classes = ["done", "done", "done", "done"]
        labels = ["✓ 1. Requested", "✓ 2. Reviewed", "✓ 3. Approved", "✓ 4. Mock Executed"]
    elif s == "REJECTED":
        classes = ["done", "done", "rejected", ""]
        labels = ["✓ 1. Requested", "✓ 2. Reviewed", "✕ 3. Rejected", "— 4. Closed"]
    else:
        classes = ["", "", "", ""]
        labels = ["1. Requested", "2. Review", "3. Decision", "4. Executed"]

    steps_html = "".join(
        f'<div class="nx-step {cls}">{html.escape(lbl)}</div>'
        for cls, lbl in zip(classes, labels)
    )
    st.markdown(f'<div class="nx-stepper">{steps_html}</div>', unsafe_allow_html=True)
