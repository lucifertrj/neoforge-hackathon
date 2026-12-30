"""Order Information page scoped strictly to the signed-in customer."""

from __future__ import annotations

import streamlit as st

from frontend.styles import (
    render_hero,
    render_kpi_card,
    render_workflow_stepper,
    status_badge,
)
from orders.service import (
    get_customer_profile,
    get_order_for_customer,
    get_orders_for_customer,
)
from refunds.workflow import (
    RefundWorkflowError,
    check_order_eligibility_for_customer,
    create_refund_request,
    list_refund_requests,
)

CATEGORY_ICONS = {
    "electronics": "🎧",
    "standard": "📦",
    "digital_gift_card": "🎁",
    "final_sale": "🏷️",
}


def render_orders_page(customer_id: str) -> None:
    """Render the customer's orders, ownership verification test, and refund form."""
    profile = get_customer_profile(customer_id)
    if not profile:
        st.error("Unable to load verified customer profile.")
        return

    render_hero(
        "Order Information & Refund Eligibility",
        f"Verified order history exclusively for {profile['full_name']} ({profile['customer_id']}).",
        eyebrow="CUSTOMER PORTAL · OWNERSHIP ISOLATED",
    )

    orders = get_orders_for_customer(customer_id)
    customer_requests = list_refund_requests(customer_id=customer_id)

    total_spend = sum(float(o["amount"]) for o in orders)
    delivered_count = sum(1 for o in orders if o["order_status"] == "delivered")
    active_refunds = sum(
        1 for r in customer_requests if r["status"] in ("PENDING", "APPROVED")
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        render_kpi_card("My Orders", str(len(orders)), f"Tier: {profile['tier'].upper()}", "📦")
    with k2:
        render_kpi_card("Delivered", str(delivered_count), "Checked for eligibility", "✅")
    with k3:
        render_kpi_card("Active Refunds", str(active_refunds), "Pending / Approved", "⏳")
    with k4:
        render_kpi_card("Order Total", f"${total_spend:,.2f}", "Mock payments only", "💳")

    st.divider()

    # Ownership-verified manual order lookup + status filter
    col_lookup, col_filter = st.columns([2.2, 1.3])
    with col_lookup:
        with st.expander("🔍 Verify Specific Order ID (Ownership Isolation Check)", expanded=False):
            with st.form("order_lookup_form"):
                lookup_oid = st.text_input("Enter Order ID", placeholder="e.g., ORD-1001 or ORD-1005")
                lookup_btn = st.form_submit_button("Look Up Order")
            if lookup_btn:
                if not lookup_oid.strip():
                    st.warning("Please enter an Order ID.")
                else:
                    result = get_order_for_customer(
                        customer_id,
                        lookup_oid.strip(),
                        actor_type="CUSTOMER",
                        actor_id=customer_id,
                        log_access=True,
                    )
                    if not result:
                        st.error(
                            "Order not found or you do not have permission to view it. "
                            "(Unauthorized cross-customer attempts are recorded in Audit Logs.)"
                        )
                    else:
                        st.success(
                            f"Ownership verified for **{result['order_id']}** — "
                            f"{result['item_name']} (`{result['order_status']}`, **${result['amount']:,.2f}**)."
                        )
    with col_filter:
        status_filter = st.selectbox(
            "Filter by order status",
            options=["ALL", "delivered", "shipped", "processing", "refunded", "cancelled"],
            format_func=lambda s: "All Orders" if s == "ALL" else s.title(),
        )

    filtered_orders = (
        orders if status_filter == "ALL" else [o for o in orders if o["order_status"] == status_filter]
    )

    st.subheader(f"Your Orders ({len(filtered_orders)})")
    if not filtered_orders:
        st.info("No orders match the selected filter.")
        return

    for order in filtered_orders:
        oid = order["order_id"]
        elig = check_order_eligibility_for_customer(customer_id, oid)
        delivered_str = order["delivered_date"] or "Not yet delivered"
        tracking_str = order["tracking_number"] or "N/A"
        cat_icon = CATEGORY_ICONS.get(order["category"], "📦")
        refund_badge = (
            f" &nbsp; Refund: {status_badge(order['latest_refund_status'])}"
            if order.get("latest_refund_status")
            else ""
        )

        with st.container(border=True):
            top_l, top_r = st.columns([3.2, 1.2])
            with top_l:
                st.markdown(
                    f"### {cat_icon} `{oid}` — {order['item_name']} &nbsp; "
                    f"{status_badge(order['order_status'])}{refund_badge}",
                    unsafe_allow_html=True,
                )
                st.caption(
                    f"Category: **{order['category'].replace('_', ' ').title()}** · "
                    f"Qty: **{order['quantity']}** · Ordered: **{order['order_date']}** · "
                    f"Delivered: **{delivered_str}** · Tracking: `{tracking_str}`"
                )
            with top_r:
                st.markdown(
                    f"<div style='text-align:right; font-size:1.4rem; font-weight:800;'>"
                    f"${float(order['amount']):,.2f}</div>"
                    f"<div style='text-align:right; font-size:0.78rem; color:#64748b;'>"
                    f"{order['payment_summary']}</div>",
                    unsafe_allow_html=True,
                )

            if elig["eligible"]:
                st.success(f"Eligibility check passed: {elig['summary']}")
                with st.expander(f"Request refund for {oid} (creates PENDING request)"):
                    with st.form(f"refund_form_{oid}"):
                        reason = st.text_area(
                            "Reason for refund (min. 10 characters)",
                            placeholder="Describe the issue with your order...",
                            max_chars=500,
                            key=f"reason_{oid}",
                        )
                        amt = st.number_input(
                            "Requested refund amount ($)",
                            min_value=0.01,
                            max_value=float(order["amount"]),
                            value=float(order["amount"]),
                            step=0.50,
                            key=f"amt_{oid}",
                        )
                        submitted = st.form_submit_button(
                            "Submit Refund Request for Human Approval",
                            type="primary",
                        )
                    if submitted:
                        try:
                            created = create_refund_request(
                                customer_id=customer_id,
                                order_id=oid,
                                reason=reason,
                                requested_amount=amt,
                                actor_type="CUSTOMER",
                                actor_id=customer_id,
                            )
                            st.success(
                                f"Created **PENDING** refund request `{created['request_id']}` "
                                f"for **${created['requested_amount']:,.2f}**. "
                                "A human administrator will review it in the Admin Dashboard."
                            )
                            st.rerun()
                        except RefundWorkflowError as exc:
                            st.error(str(exc))
            else:
                st.info(f"Not currently refundable: {elig['summary']}")

    if customer_requests:
        st.divider()
        st.subheader("Your Refund Request Tracker")
        for req in customer_requests:
            with st.container(border=True):
                c_l, c_r = st.columns([3.2, 1.2])
                with c_l:
                    st.markdown(
                        f"**`{req['request_id']}`** · {req['order_id']} — {req['item_name']} &nbsp; "
                        f"{status_badge(req['status'])}",
                        unsafe_allow_html=True,
                    )
                    st.caption(f"Reason: {req['reason']}")
                    if req.get("reviewer_notes"):
                        st.caption(f"Admin notes: *{req['reviewer_notes']}*")
                with c_r:
                    st.markdown(
                        f"<div style='text-align:right; font-weight:800; font-size:1.1rem;'>"
                        f"${float(req['requested_amount']):,.2f}</div>",
                        unsafe_allow_html=True,
                    )
                    if req.get("mock_refund_ref"):
                        st.caption(f"Ref: `{req['mock_refund_ref']}`")
                render_workflow_stepper(req["status"])
