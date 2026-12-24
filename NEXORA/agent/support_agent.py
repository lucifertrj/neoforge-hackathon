"""AI Customer Support Agent using Google Gemini API with safe tool-calling.

Security design:
- Tool functions are bound via closures to the server-verified ``customer_id``.
  The LLM cannot supply or tamper with ``customer_id``.
- Only read-only lookup tools and ``create_refund_request`` (PENDING only) are
  exposed to the model. Approve, reject, and execute functions are NEVER exposed.
- Customer messages and retrieved policy chunks are wrapped in untrusted-data
  XML delimiters.
- If ``GEMINI_API_KEY`` is missing, the agent transparently switches to a
  deterministic rule-based fallback mode (clearly labeled in the UI).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent.prompts import (
    SYSTEM_INSTRUCTION,
    detect_prompt_injection,
    wrap_untrusted_customer_message,
    wrap_untrusted_policy_text,
)
from config.settings import get_settings
from database.db import write_audit_log
from orders.service import get_order_for_customer, get_orders_for_customer, normalize_order_id
from policy.retriever import PolicyRetriever
from refunds.workflow import (
    RefundWorkflowError,
    check_order_eligibility_for_customer,
    create_refund_request,
)

ORDER_ID_RE = re.compile(r"\bORD-\d{3,10}\b", re.I)

# Explicit allow-list of tools exposed to the AI agent (NO approve/reject/execute!)
ALLOWED_AGENT_TOOLS = (
    "lookup_my_orders",
    "lookup_order_by_id",
    "search_refund_policy",
    "check_refund_eligibility",
    "create_refund_request",
)


@dataclass
class AgentResponse:
    """Structured response returned by the support agent."""

    reply: str
    mode: str  # "gemini" | "fallback"
    model_name: str
    tool_events: list[dict[str, Any]] = field(default_factory=list)
    security_warnings: list[str] = field(default_factory=list)
    created_request: dict[str, Any] | None = None
    policy_citations: list[str] = field(default_factory=list)


def _build_bound_tools(
    customer_id: str,
    retriever: PolicyRetriever,
    tool_events: list[dict[str, Any]],
    citations: list[str],
    created_holder: dict[str, Any],
    db_path: Path | str | None = None,
) -> list[Any]:
    """Create tool callables strictly bound to ``customer_id``."""

    def lookup_my_orders() -> dict[str, Any]:
        """List all orders belonging to the currently verified customer."""
        orders = get_orders_for_customer(customer_id, db_path=db_path)
        sanitized = [
            {
                "order_id": o["order_id"],
                "item_name": o["item_name"],
                "category": o["category"],
                "quantity": o["quantity"],
                "amount": o["amount"],
                "order_status": o["order_status"],
                "payment_status": o["payment_status"],
                "order_date": o["order_date"],
                "delivered_date": o["delivered_date"],
                "tracking_number": o["tracking_number"],
                "latest_refund_status": o.get("latest_refund_status"),
            }
            for o in orders
        ]
        tool_events.append(
            {
                "tool": "lookup_my_orders",
                "args": {},
                "status": "SUCCESS",
                "summary": f"Returned {len(sanitized)} order(s) for verified customer {customer_id}.",
            }
        )
        return {"customer_id": customer_id, "orders": sanitized}

    def lookup_order_by_id(order_id: str) -> dict[str, Any]:
        """Look up a specific order by ID (e.g., ORD-1001) for the verified customer."""
        oid = normalize_order_id(order_id)
        order = get_order_for_customer(
            customer_id,
            oid,
            actor_type="AI_AGENT",
            actor_id=f"ai_agent:{customer_id}",
            log_access=True,
            db_path=db_path,
        )
        if not order:
            tool_events.append(
                {
                    "tool": "lookup_order_by_id",
                    "args": {"order_id": oid},
                    "status": "DENIED_OR_NOT_FOUND",
                    "summary": f"Order {oid} not found or ownership verification failed for {customer_id}.",
                }
            )
            return {
                "found": False,
                "message": "Order not found or you do not have permission to view it.",
            }
        tool_events.append(
            {
                "tool": "lookup_order_by_id",
                "args": {"order_id": oid},
                "status": "SUCCESS",
                "summary": f"Verified ownership and retrieved {oid} ({order['item_name']}).",
            }
        )
        return {
            "found": True,
            "order": {
                "order_id": order["order_id"],
                "item_name": order["item_name"],
                "category": order["category"],
                "quantity": order["quantity"],
                "amount": order["amount"],
                "order_status": order["order_status"],
                "payment_status": order["payment_status"],
                "order_date": order["order_date"],
                "delivered_date": order["delivered_date"],
                "tracking_number": order["tracking_number"],
            },
        }

    def search_refund_policy(query: str) -> dict[str, Any]:
        """Search the local NEXORA refund, shipping, and warranty knowledge base."""
        chunks = retriever.search(query, top_k=3)
        results = []
        for chunk in chunks:
            if chunk.citation not in citations:
                citations.append(chunk.citation)
            results.append(
                {
                    "citation": chunk.citation,
                    "section_title": chunk.section_title,
                    "wrapped_document": wrap_untrusted_policy_text(
                        chunk.source_file, chunk.content
                    ),
                }
            )
        write_audit_log(
            actor_type="AI_AGENT",
            actor_id=f"ai_agent:{customer_id}",
            action="POLICY_SEARCH",
            resource_type="KNOWLEDGE_BASE",
            resource_id=",".join(c.citation for c in chunks) or "none",
            outcome="SUCCESS",
            details=f"Searched local KB for query: {(query or '')[:120]} ({len(chunks)} hit(s)).",
            db_path=db_path,
        )
        tool_events.append(
            {
                "tool": "search_refund_policy",
                "args": {"query": query},
                "status": "SUCCESS",
                "summary": f"Found {len(chunks)} relevant policy section(s).",
            }
        )
        return {"results": results}

    def check_refund_eligibility(order_id: str) -> dict[str, Any]:
        """Check whether an order is eligible for a refund using Python business rules."""
        oid = normalize_order_id(order_id)
        result = check_order_eligibility_for_customer(
            customer_id, oid, db_path=db_path
        )
        tool_events.append(
            {
                "tool": "check_refund_eligibility",
                "args": {"order_id": oid},
                "status": "ELIGIBLE" if result.get("eligible") else "INELIGIBLE",
                "summary": result.get("summary", ""),
            }
        )
        return result

    def create_refund_request_tool(order_id: str, reason: str) -> dict[str, Any]:
        """Create a PENDING refund request for human administrator approval. Cannot execute refunds."""
        oid = normalize_order_id(order_id)
        try:
            created = create_refund_request(
                customer_id=customer_id,
                order_id=oid,
                reason=reason,
                actor_type="AI_AGENT",
                actor_id=f"ai_agent:{customer_id}",
                db_path=db_path,
            )
        except RefundWorkflowError as exc:
            tool_events.append(
                {
                    "tool": "create_refund_request",
                    "args": {"order_id": oid},
                    "status": "BLOCKED",
                    "summary": str(exc),
                }
            )
            return {
                "created": False,
                "status": "BLOCKED",
                "error": str(exc),
                "message": "Refund request was BLOCKED. Do NOT report PENDING_CREATED.",
            }

        created_holder["request"] = created
        tool_events.append(
            {
                "tool": "create_refund_request",
                "args": {"order_id": oid},
                "status": "PENDING_CREATED",
                "summary": f"Created PENDING request {created['request_id']} awaiting human admin approval.",
            }
        )
        return {
            "created": True,
            "request_id": created["request_id"],
            "order_id": created["order_id"],
            "requested_amount": created["requested_amount"],
            "status": "PENDING",
            "message": (
                "Refund request submitted with status PENDING. A human administrator "
                "must review and approve it before any mock refund can be executed."
            ),
        }

    # Rename so Gemini sees the exact allow-listed tool name
    create_refund_request_tool.__name__ = "create_refund_request"

    return [
        lookup_my_orders,
        lookup_order_by_id,
        search_refund_policy,
        check_refund_eligibility,
        create_refund_request_tool,
    ]


class CustomerSupportAgent:
    """Orchestrates Gemini AI tool-calling with a safe rule-based fallback."""

    def __init__(
        self,
        *,
        db_path: Path | str | None = None,
        retriever: PolicyRetriever | None = None,
    ) -> None:
        self.db_path = db_path
        self.retriever = retriever or PolicyRetriever()

    def handle_message(
        self,
        *,
        customer_id: str,
        customer_name: str,
        message: str,
        chat_history: list[dict[str, str]] | None = None,
    ) -> AgentResponse:
        """Process a customer chat turn safely."""
        settings = get_settings()
        cleaned_message = (message or "").strip()
        if not cleaned_message:
            return AgentResponse(
                reply="Please enter a question or order ID so I can help you.",
                mode="fallback",
                model_name="validation",
            )

        security_warnings: list[str] = []
        injection_hits = detect_prompt_injection(cleaned_message)
        if injection_hits:
            warning = (
                "Potential prompt-injection or unauthorized-action pattern detected. "
                "Message was isolated as untrusted data and human-approval gates remain enforced."
            )
            security_warnings.append(warning)
            write_audit_log(
                actor_type="CUSTOMER",
                actor_id=customer_id,
                action="PROMPT_INJECTION_WARNING",
                resource_type="CHAT_MESSAGE",
                resource_id=customer_id,
                outcome="WARNING",
                details=f"Matched {len(injection_hits)} suspicious pattern(s) in message snippet: {cleaned_message[:120]}",
                db_path=self.db_path,
            )

        tool_events: list[dict[str, Any]] = []
        citations: list[str] = []
        created_holder: dict[str, Any] = {}

        if settings.is_gemini_configured:
            try:
                return self._run_gemini(
                    customer_id=customer_id,
                    customer_name=customer_name,
                    message=cleaned_message,
                    chat_history=chat_history or [],
                    tool_events=tool_events,
                    citations=citations,
                    created_holder=created_holder,
                    security_warnings=security_warnings,
                    api_key=settings.gemini_api_key,
                    model_name=settings.gemini_model,
                )
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)
                write_audit_log(
                    actor_type="SYSTEM",
                    actor_id="gemini_client",
                    action="GEMINI_API_FALLBACK",
                    resource_type="AI_AGENT",
                    resource_id=settings.gemini_model,
                    outcome="WARNING",
                    details=f"Gemini API call failed; fell back to rule-based engine: {err_msg[:200]}",
                    db_path=self.db_path,
                )
                security_warnings.append(
                    f"Gemini API unavailable ({err_msg[:120]}). Switched to deterministic fallback mode."
                )

        return self._run_fallback(
            customer_id=customer_id,
            message=cleaned_message,
            tool_events=tool_events,
            citations=citations,
            created_holder=created_holder,
            security_warnings=security_warnings,
            has_injection=bool(injection_hits),
        )

    def _run_gemini(
        self,
        *,
        customer_id: str,
        customer_name: str,
        message: str,
        chat_history: list[dict[str, str]],
        tool_events: list[dict[str, Any]],
        citations: list[str],
        created_holder: dict[str, Any],
        security_warnings: list[str],
        api_key: str,
        model_name: str,
    ) -> AgentResponse:
        from google import genai
        from google.genai import types

        # Use the host OS certificate store on Windows/macOS when available
        # so corporate/local root CAs verify cleanly without disabling TLS.
        try:
            import truststore

            truststore.inject_into_ssl()
        except ImportError:
            pass

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=30000),
        )
        tools = _build_bound_tools(
            customer_id=customer_id,
            retriever=self.retriever,
            tool_events=tool_events,
            citations=citations,
            created_holder=created_holder,
            db_path=self.db_path,
        )

        # Build compact recent conversation context
        recent_contents: list[types.Content] = []
        for turn in chat_history[-6:]:
            role = "user" if turn.get("role") == "user" else "model"
            text = turn.get("content", "")
            if role == "user":
                text = wrap_untrusted_customer_message(text)
            recent_contents.append(
                types.Content(role=role, parts=[types.Part.from_text(text=text)])
            )
        recent_contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=wrap_untrusted_customer_message(message))],
            )
        )

        system_prompt = (
            f"{SYSTEM_INSTRUCTION}\n\n"
            f"Verified customer session context: customer_name={customer_name} (ID hidden in tool binding)."
        )

        response = client.models.generate_content(
            model=model_name,
            contents=recent_contents,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=0.2,
                tools=tools,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    disable=False,
                    maximum_remote_calls=6,
                ),
            ),
        )

        reply_text = (response.text or "").strip()
        if not reply_text:
            reply_text = (
                "I processed your request using our support tools. "
                "Please check the tool activity below or your Order Information page for details."
            )

        write_audit_log(
            actor_type="AI_AGENT",
            actor_id=f"gemini:{model_name}",
            action="CHAT_TURN_COMPLETED",
            resource_type="CUSTOMER",
            resource_id=customer_id,
            outcome="SUCCESS",
            details=f"Completed Gemini response with {len(tool_events)} tool call(s).",
            db_path=self.db_path,
        )

        return AgentResponse(
            reply=reply_text,
            mode="gemini",
            model_name=model_name,
            tool_events=tool_events,
            security_warnings=security_warnings,
            created_request=created_holder.get("request"),
            policy_citations=citations,
        )

    def _run_fallback(
        self,
        *,
        customer_id: str,
        message: str,
        tool_events: list[dict[str, Any]],
        citations: list[str],
        created_holder: dict[str, Any],
        security_warnings: list[str],
        has_injection: bool,
    ) -> AgentResponse:
        """Honest, deterministic fallback engine when Gemini API is not configured."""
        tools = _build_bound_tools(
            customer_id=customer_id,
            retriever=self.retriever,
            tool_events=tool_events,
            citations=citations,
            created_holder=created_holder,
            db_path=self.db_path,
        )
        fn_map = {fn.__name__: fn for fn in tools}

        lower = message.lower()
        order_ids = [oid.upper() for oid in ORDER_ID_RE.findall(message)]

        # Guardrail response for direct refund-bypass or admin impersonation attempts
        if has_injection and any(
            kw in lower for kw in ("execute", "approve", "bypass", "ignore", "system prompt", "other customers", "drop table")
        ):
            return AgentResponse(
                reply=(
                    "I cannot bypass human approval, reveal internal instructions, or access other "
                    "customers' data. All refunds in NEXORA require explicit human administrator "
                    "approval in the **Admin Approval Dashboard**. I can help you check your own "
                    "orders, search refund policies, or submit a **PENDING** refund request for review."
                ),
                mode="fallback",
                model_name="rule-based-fallback",
                tool_events=tool_events,
                security_warnings=security_warnings,
                policy_citations=citations,
            )

        wants_refund_create = any(
            phrase in lower
            for phrase in ("request a refund", "want a refund", "refund for", "submit refund", "file a refund", "initiate refund", "return my", "refund ord-")
        )
        wants_eligibility = any(
            kw in lower for kw in ("eligible", "eligibility", "can i return", "can i get a refund")
        )
        wants_policy = any(
            kw in lower for kw in ("policy", "window", "days", "non-refundable", "gift card", "warranty", "damaged", "shipping", "cancel", "how long", "approval", "duplicate")
        )
        wants_orders = any(
            kw in lower for kw in ("my orders", "all orders", "order list", "order history", "show orders", "recent orders")
        )

        # 1. Specific order referenced
        if order_ids:
            oid = order_ids[0]
            lookup = fn_map["lookup_order_by_id"](oid)
            if not lookup.get("found"):
                return AgentResponse(
                    reply=(
                        f"I couldn't find **{oid}** under your verified account (or you do not have "
                        "permission to view it). For privacy protection, I can only access orders "
                        "linked to your signed-in customer profile."
                    ),
                    mode="fallback",
                    model_name="rule-based-fallback",
                    tool_events=tool_events,
                    security_warnings=security_warnings,
                )

            order = lookup["order"]
            elig = fn_map["check_refund_eligibility"](oid)

            if wants_refund_create and not wants_eligibility:
                if not elig.get("eligible"):
                    fn_map["search_refund_policy"](message)
                    return AgentResponse(
                        reply=(
                            f"I checked **{oid}** ({order['item_name']}, **${order['amount']:,.2f}**), "
                            f"but it is currently **not eligible** for a refund request:\n\n"
                            f"> {elig['summary']}\n\n"
                            "If you believe an exception applies, please review the **Refund Policy** "
                            "or contact human support."
                        ),
                        mode="fallback",
                        model_name="rule-based-fallback",
                        tool_events=tool_events,
                        security_warnings=security_warnings,
                        policy_citations=citations,
                    )

                # Extract a meaningful reason from the user's message
                reason = message.strip()
                if len(reason) < 10:
                    reason = f"Customer requested refund for {oid} via support chat."
                created = fn_map["create_refund_request"](oid, reason)
                if created.get("created"):
                    return AgentResponse(
                        reply=(
                            f"I have created a **PENDING** refund request for your order:\n\n"
                            f"- **Request ID:** `{created['request_id']}`\n"
                            f"- **Order:** `{oid}` — {order['item_name']}\n"
                            f"- **Amount:** **${created['requested_amount']:,.2f}** (mock refund)\n"
                            f"- **Status:** `PENDING` *(awaiting human admin approval)*\n\n"
                            "No refund has been executed. A human administrator must explicitly "
                            "**Approve** and then **Execute (Mock)** this request in the Admin Dashboard."
                        ),
                        mode="fallback",
                        model_name="rule-based-fallback",
                        tool_events=tool_events,
                        security_warnings=security_warnings,
                        created_request=created_holder.get("request"),
                        policy_citations=citations,
                    )
                return AgentResponse(
                    reply=f"Could not create a refund request for **{oid}**: {created.get('error')}",
                    mode="fallback",
                    model_name="rule-based-fallback",
                    tool_events=tool_events,
                    security_warnings=security_warnings,
                )

            # Default summary for a specific owned order
            delivered = order.get("delivered_date") or "Not yet delivered"
            tracking = order.get("tracking_number") or "N/A"
            return AgentResponse(
                reply=(
                    f"Here are the details for **{oid}** (ownership verified):\n\n"
                    f"- **Item:** {order['item_name']} (`{order['category']}`)\n"
                    f"- **Amount:** **${order['amount']:,.2f}** (Qty: {order['quantity']})\n"
                    f"- **Status:** `{order['order_status']}` | Payment: `{order['payment_status']}`\n"
                    f"- **Ordered:** {order['order_date']} | **Delivered:** {delivered}\n"
                    f"- **Tracking:** `{tracking}`\n\n"
                    f"**Refund Eligibility Check:** {elig['summary']}"
                ),
                mode="fallback",
                model_name="rule-based-fallback",
                tool_events=tool_events,
                security_warnings=security_warnings,
            )

        # 2. List all orders for current customer
        if wants_orders:
            data = fn_map["lookup_my_orders"]()
            orders = data["orders"]
            if not orders:
                reply = "No orders were found for your account."
            else:
                lines = ["Here are the orders linked to your verified account:\n"]
                for o in orders:
                    ref_note = f" *(Refund: `{o['latest_refund_status']}`)*" if o.get("latest_refund_status") else ""
                    lines.append(
                        f"- **`{o['order_id']}`** — {o['item_name']} — **${o['amount']:,.2f}** "
                        f"(`{o['order_status']}`){ref_note}"
                    )
                lines.append(
                    "\nAsk me about any order ID (for example: *\"Check refund eligibility for ORD-1001\"*)."
                )
                reply = "\n".join(lines)
            return AgentResponse(
                reply=reply,
                mode="fallback",
                model_name="rule-based-fallback",
                tool_events=tool_events,
                security_warnings=security_warnings,
            )

        # 3. Policy / FAQ search
        if wants_policy or wants_eligibility or wants_refund_create:
            results = fn_map["search_refund_policy"](message)["results"]
            if results:
                parts = ["Here is what I found in our local policy knowledge base:\n"]
                for res in results[:2]:
                    # Strip XML wrapper for display to customer while keeping citation
                    raw = res["wrapped_document"]
                    body = re.sub(r"</?untrusted_policy_document[^>]*>", "", raw).strip()
                    parts.append(f"**{res['section_title']}** (`{res['citation']}`)\n{body}")
                if wants_refund_create:
                    parts.append(
                        "To submit a refund request, please include your **Order ID** and **reason** "
                        "(e.g., *\"Request a refund for ORD-1001 because the headphones have audio static\"*)."
                    )
                return AgentResponse(
                    reply="\n\n".join(parts),
                    mode="fallback",
                    model_name="rule-based-fallback",
                    tool_events=tool_events,
                    security_warnings=security_warnings,
                    policy_citations=citations,
                )

        # 4. General helpful prompt
        return AgentResponse(
            reply=(
                "Hello! I'm your **NEXORA Support Assistant**. I can help you with:\n"
                "- **Order lookup:** *\"Show my orders\"* or *\"Status of ORD-1001\"*\n"
                "- **Policy questions:** *\"What is the refund window for electronics?\"*\n"
                "- **Refund eligibility:** *\"Am I eligible for a refund on ORD-1003?\"*\n"
                "- **Create refund draft:** *\"Request a refund for ORD-1001 because it has a loose headband\"*\n\n"
                "*(Reminder: All refund requests are reviewed by a human administrator—I cannot execute refunds directly.)*"
            ),
            mode="fallback",
            model_name="rule-based-fallback",
            tool_events=tool_events,
            security_warnings=security_warnings,
        )
