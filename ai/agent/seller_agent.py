"""
ReturnSense — Production Tool-Calling Seller Improvement Agent
- Uses Ollama qwen3:8b (think=False) with native tool schemas + deterministic guardrails.
- Enforces MAX_STEPS=8, TIMEOUT_SEC=90, and draft-only status ('pending_approval').
- Stores full structured tool-call trace in `agent_trace_json` (AC-13).
- Ensures every drafted notice cites >= 3 supporting review records where available (AC-03).
"""
import json
import time
from pathlib import Path
from typing import Any

from ai.kg.kg_service import KnowledgeGraphService
from ai.llm import OllamaClient

REPO_ROOT = Path(__file__).resolve().parents[2]
POLICY_JSON = REPO_ROOT / "docs" / "seller_standards_policy.json"

MAX_STEPS = 8
TIMEOUT_SEC = 90.0

OFFICIAL_NOTICE_TEMPLATE = """OFFICIAL SELLER IMPROVEMENT NOTICE
STATUS: PENDING CATEGORY MANAGER APPROVAL (DRAFT ONLY — NOT YET ISSUED)
----------------------------------------------------------------------
Seller ID           : {seller_id}
Location            : {location}
Risk Classification : {risk_status}
Policy Reference    : {policy_ids}

1. PERFORMANCE SUMMARY
  - Total Orders             : {total_orders}
  - Average Review Score     : {avg_review_score}
  - Low-Review Rate (1-2★)   : {low_rate_pct} ({low_review_count}/{scored_review_count} scored reviews)
  - Late-Delivery Rate       : {late_rate_pct} ({late_orders}/{eligible_delivered_orders} eligible delivered orders)
  - Primary Complaint Drivers: {top_issue_names}

2. EXECUTIVE ASSESSMENT & ROOT-CAUSE DIAGNOSIS
{executive_assessment}

3. SUPPORTING CUSTOMER REVIEW EVIDENCE
{evidence_bullets}

4. APPLICABLE SELLER STANDARDS & CORRECTIVE ACTIONS
{action_bullets}

5. GOVERNANCE & RESPONSE TIMELINE
This document is an automated draft prepared by the ReturnSense Seller Improvement Agent
and carries no enforcement effect until formally approved and issued by a Category Manager
(POL-GOV-01 / POL-GOV-02). Upon issuance, the seller must submit a written corrective action
plan addressing each policy clause above within 5 business days. Follow-up performance will
be reviewed against the next monthly reporting window.
----------------------------------------------------------------------"""

AGENT_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_seller_metrics",
            "description": "Retrieve seller KPIs, low-review rate, late-delivery rate, risk status, and complaint cause breakdown from PostgreSQL.",
            "parameters": {
                "type": "object",
                "properties": {"seller_id": {"type": "string"}},
                "required": ["seller_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_seller_kg_subgraph",
            "description": "Query the Neo4j Knowledge Graph for a seller's multi-hop root-cause issues, evidence reviews, and linked policy clauses.",
            "parameters": {
                "type": "object",
                "properties": {"seller_id": {"type": "string"}},
                "required": ["seller_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_reviews",
            "description": "Retrieve high-confidence review evidence records for a seller.",
            "parameters": {
                "type": "object",
                "properties": {
                    "seller_id": {"type": "string"},
                    "query": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["seller_id", "query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_standards",
            "description": "Retrieve Seller Standards Policy clauses applicable to the seller's reported issues.",
            "parameters": {
                "type": "object",
                "properties": {"issues": {"type": "array", "items": {"type": "string"}}},
                "required": ["issues"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_notice_draft",
            "description": "Persist a Seller Improvement Notice draft in PostgreSQL with status='pending_approval' (never 'issued').",
            "parameters": {
                "type": "object",
                "properties": {
                    "seller_id": {"type": "string"},
                    "title": {"type": "string"},
                    "summary": {"type": "string"},
                    "notice_body": {"type": "string"},
                },
                "required": ["seller_id", "title", "summary", "notice_body"],
            },
        },
    },
]


class SellerImprovementAgent:
    def __init__(self, get_conn_fn):
        self._get_conn = get_conn_fn
        self._llm = OllamaClient(timeout=40.0)
        self._policy_clauses = json.loads(POLICY_JSON.read_text(encoding="utf-8"))["clauses"]

    # ---------------- Tool Implementations ----------------

    def tool_get_seller_metrics(self, seller_id: str) -> dict[str, Any]:
        with self._get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT seller_id, canonical_city, canonical_state, total_orders,
                           review_count, scored_review_count, avg_review_score,
                           low_review_count, low_review_rate, eligible_delivered_orders,
                           late_orders, late_delivery_rate, risk_status
                    FROM sellers WHERE seller_id = %s
                    """,
                    (seller_id,),
                )
                row = cur.fetchone()
                if not row:
                    raise ValueError(f"Seller not found: {seller_id}")
                cols = [d[0] for d in cur.description]
                metrics = {k: (float(v) if hasattr(v, "quantize") else v) for k, v in zip(cols, row)}

                cur.execute(
                    """
                    SELECT main_cause, complaint_count, cause_share_percent
                    FROM seller_cause_summary WHERE seller_id = %s
                    ORDER BY complaint_count DESC
                    """,
                    (seller_id,),
                )
                metrics["cause_summary"] = [
                    {"main_cause": r[0], "count": r[1], "share_pct": float(r[2]) if r[2] is not None else 0.0}
                    for r in cur.fetchall()
                ]
                cur.execute(
                    """
                    SELECT main_cause, specific_issue, issue_count, avg_confidence
                    FROM seller_issue_summary WHERE seller_id = %s
                    ORDER BY issue_count DESC LIMIT 5
                    """,
                    (seller_id,),
                )
                metrics["top_issues"] = [
                    {"main_cause": r[0], "specific_issue": r[1], "count": r[2], "avg_confidence": float(r[3]) if r[3] is not None else None}
                    for r in cur.fetchall()
                ]
        return metrics

    def tool_get_seller_kg_subgraph(self, seller_id: str) -> dict[str, Any]:
        with KnowledgeGraphService() as kg:
            return kg.get_seller_diagnosis_subgraph(seller_id, limit_reviews=6)

    def tool_search_reviews(self, seller_id: str, query: str = "", limit: int = 6) -> list[dict[str, Any]]:
        with self._get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT review_record_id, order_id, review_score, main_cause,
                           specific_issue, main_cause_confidence, evidence_text,
                           translated_text_pt
                    FROM review_causes
                    WHERE seller_id = %s
                      AND main_cause IN ('logistics', 'product_quality', 'seller_behavior')
                      AND evidence_text IS NOT NULL
                    ORDER BY main_cause_confidence DESC NULLS LAST, review_score ASC
                    LIMIT %s
                    """,
                    (seller_id, limit),
                )
                rows = cur.fetchall()
        return [
            {
                "review_record_id": r[0],
                "order_id": r[1],
                "review_score": r[2],
                "main_cause": r[3],
                "specific_issue": r[4],
                "confidence": round(float(r[5]), 4) if r[5] is not None else None,
                "evidence_text": (r[6] or r[7] or "")[:240],
            }
            for r in rows
        ]

    def tool_search_standards(self, issues: list[str]) -> list[dict[str, Any]]:
        try:
            with KnowledgeGraphService() as kg:
                pols = kg.get_applicable_policies(issues)
                if pols:
                    return pols
        except Exception:
            pass
        # Fallback to JSON policy lookup
        issue_set = set(issues)
        matched = [c for c in self._policy_clauses if issue_set & set(c.get("issues", []))]
        if not matched:
            matched = [c for c in self._policy_clauses if c["clause_id"] in ("POL-GOV-01", "POL-GOV-02")]
        return [
            {
                "clause_id": c["clause_id"],
                "title": c["title"],
                "severity": c["severity"],
                "threshold": c["threshold"],
                "remediation": c["remediation"],
                "covered_issues": c.get("issues", []),
            }
            for c in matched
        ]

    def tool_save_notice_draft(
        self,
        seller_id: str,
        title: str,
        summary: str,
        notice_body: str,
        citations: list[dict[str, Any]],
        policy_clauses: list[dict[str, Any]],
        agent_trace: list[dict[str, Any]],
        created_by: str,
        actor_role: str,
    ) -> dict[str, Any]:
        # Hard governance guardrail: agent can NEVER create 'issued' notices (AC-04 / POL-GOV-02)
        with self._get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO notices (
                        seller_id, status, title, summary, notice_body,
                        citations_json, policy_clauses, agent_trace_json, created_by
                    ) VALUES (%s, 'pending_approval', %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s)
                    RETURNING notice_id, status, created_at
                    """,
                    (
                        seller_id, title, summary, notice_body,
                        json.dumps(citations, ensure_ascii=False),
                        json.dumps(policy_clauses, ensure_ascii=False),
                        json.dumps(agent_trace, ensure_ascii=False),
                        created_by,
                    ),
                )
                notice_id, status, created_at = cur.fetchone()
                cur.execute(
                    """
                    INSERT INTO audit_log (entity_type, entity_id, action, actor_email, actor_role, details_json)
                    VALUES ('notice', %s, 'draft_created', %s, %s, %s::jsonb)
                    """,
                    (
                        str(notice_id),
                        created_by,
                        actor_role,
                        json.dumps({"seller_id": seller_id, "citation_count": len(citations)}),
                    ),
                )
            conn.commit()
        return {
            "notice_id": notice_id,
            "seller_id": seller_id,
            "status": status,
            "created_at": created_at.isoformat(),
            "title": title,
            "summary": summary,
            "notice_body": notice_body,
            "citations": citations,
            "policy_clauses": policy_clauses,
            "agent_trace": agent_trace,
        }

    # ---------------- Official Uniform Template Renderer ----------------

    def _render_official_notice(
        self,
        seller_id: str,
        metrics: dict[str, Any],
        reviews: list[dict[str, Any]],
        policies: list[dict[str, Any]],
        executive_assessment: str,
    ) -> str:
        low_rate_pct = f"{(metrics.get('low_review_rate') or 0) * 100:.1f}%"
        late_rate_pct = f"{(metrics.get('late_delivery_rate') or 0) * 100:.1f}%"
        avg_score = metrics.get("avg_review_score")
        avg_score_str = f"{float(avg_score):.2f} / 5.00" if avg_score is not None else "N/A"
        location = f"{metrics.get('canonical_city') or 'N/A'}, {metrics.get('canonical_state') or 'N/A'}"
        top_issue_names = (
            ", ".join(f"{i['specific_issue']} ({i['count']})" for i in metrics.get("top_issues", [])[:3])
            or "N/A"
        )
        policy_ids = ", ".join(p["clause_id"] for p in policies) or "POL-GOV-01"

        ev_bullets = "\n".join(
            f"  - Review `{r['review_record_id']}` (score {r['review_score']}/5, "
            f"{r['main_cause']}/{r['specific_issue']}): \"{r['evidence_text']}\""
            for r in reviews[:5]
        ) or "  - No high-confidence review evidence records available."

        action_bullets = "\n".join(
            f"  - [{p['clause_id']}] {p['title']} (severity: {p.get('severity', 'standard')}): {p['remediation']}"
            for p in policies[:5]
        ) or "  - [POL-GOV-01] General Governance Review: Submit remediation plan pending Category Manager review."

        return OFFICIAL_NOTICE_TEMPLATE.format(
            seller_id=seller_id,
            location=location,
            risk_status=metrics.get("risk_status", "review"),
            policy_ids=policy_ids,
            total_orders=metrics.get("total_orders", 0),
            avg_review_score=avg_score_str,
            low_rate_pct=low_rate_pct,
            low_review_count=metrics.get("low_review_count", 0),
            scored_review_count=metrics.get("scored_review_count", 0),
            late_rate_pct=late_rate_pct,
            late_orders=metrics.get("late_orders", 0),
            eligible_delivered_orders=metrics.get("eligible_delivered_orders", 0),
            top_issue_names=top_issue_names,
            executive_assessment=executive_assessment.strip(),
            evidence_bullets=ev_bullets,
            action_bullets=action_bullets,
        )

    # ---------------- Orchestration ----------------

    def run(
        self,
        seller_id: str,
        created_by: str,
        actor_role: str = "analyst",
        use_llm: bool = True,
    ) -> dict[str, Any]:
        started = time.monotonic()
        trace: list[dict[str, Any]] = []
        step = 0

        def record_step(tool_name: str, inputs: dict[str, Any], fn) -> Any:
            nonlocal step
            if step >= MAX_STEPS:
                raise RuntimeError("Agent exceeded MAX_STEPS limit.")
            if (time.monotonic() - started) > TIMEOUT_SEC:
                raise TimeoutError("Agent exceeded TIMEOUT_SEC limit.")
            step += 1
            t0 = time.monotonic()
            try:
                out = fn()
                dur_ms = round((time.monotonic() - t0) * 1000, 1)
                summary = (
                    f"returned {len(out)} items" if isinstance(out, list)
                    else f"ok (keys={list(out.keys())[:5]})" if isinstance(out, dict)
                    else str(out)[:120]
                )
                trace.append({
                    "step": step,
                    "tool": tool_name,
                    "inputs": inputs,
                    "output_summary": summary,
                    "duration_ms": dur_ms,
                    "status": "ok",
                })
                return out
            except Exception as exc:
                dur_ms = round((time.monotonic() - t0) * 1000, 1)
                trace.append({
                    "step": step,
                    "tool": tool_name,
                    "inputs": inputs,
                    "output_summary": f"error: {str(exc)[:140]}",
                    "duration_ms": dur_ms,
                    "status": "error",
                })
                raise

        # Step 1-4: Bounded Ollama tool-calling loop (model chooses tools),
        # with deterministic backfill & offline fallback guaranteeing AC-03 / AC-04.
        metrics: dict[str, Any] | None = None
        kg_diag: dict[str, Any] | None = None
        reviews: list[dict[str, Any]] | None = None
        policies: list[dict[str, Any]] | None = None
        executive_assessment = ""

        # Reserve 1 step for save_notice_draft
        max_loop_steps = MAX_STEPS - 1

        if use_llm and self._llm.is_available():
            tool_messages: list[dict[str, Any]] = [
                {
                    "role": "system",
                    "content": (
                        "You are the ReturnSense Seller Improvement Agent. "
                        "Use the provided tools to investigate the seller before drafting an improvement notice. "
                        "Gather seller metrics, supporting review evidence, and applicable policy standards. "
                        "Once you have sufficient evidence, reply with ONLY a concise 3-4 sentence executive "
                        "assessment and prioritized remediation recommendation grounded strictly in the tool outputs. "
                        "Do NOT write headers, metrics tables, bullet lists of citations, or claim the notice is issued."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Investigate seller_id='{seller_id}' and prepare an evidence-backed "
                        "executive assessment for a draft improvement notice."
                    ),
                },
            ]
            # Expose diagnostic/retrieval tools inside the loop; persistence is gated by save_notice_draft below.
            loop_tools = [t for t in AGENT_TOOLS if t["function"]["name"] != "save_notice_draft"]

            for _ in range(4):
                if step >= max_loop_steps or (time.monotonic() - started) > TIMEOUT_SEC:
                    break
                try:
                    msg = self._llm.chat_with_tools(
                        messages=tool_messages,
                        tools=loop_tools,
                        temperature=0.1,
                        max_tokens=320,
                    )
                except Exception as exc:
                    trace.append({
                        "step": step + 1,
                        "tool": f"ollama_tool_loop({self._llm.model})",
                        "inputs": {"seller_id": seller_id},
                        "output_summary": f"fallback used: {str(exc)[:100]}",
                        "duration_ms": round((time.monotonic() - started) * 1000, 1),
                        "status": "fallback",
                    })
                    step += 1
                    break

                tool_calls = msg.get("tool_calls") or []
                if not tool_calls:
                    content = (msg.get("content") or "").strip()
                    if content:
                        executive_assessment = content
                        trace.append({
                            "step": step + 1,
                            "tool": f"ollama_executive_assessment({self._llm.model}, think={self._llm.think})",
                            "inputs": {"seller_id": seller_id, "citations": len(reviews or [])},
                            "output_summary": f"generated {len(executive_assessment)} chars",
                            "duration_ms": round((time.monotonic() - started) * 1000, 1),
                            "status": "ok",
                        })
                        step += 1
                    break

                tool_messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tool_calls})
                for tc in tool_calls:
                    if step >= max_loop_steps or (time.monotonic() - started) > TIMEOUT_SEC:
                        break
                    fn_info = tc.get("function") or {}
                    tname = fn_info.get("name", "")
                    raw_args = fn_info.get("arguments") or {}
                    if isinstance(raw_args, str):
                        try:
                            args = json.loads(raw_args)
                        except json.JSONDecodeError:
                            args = {}
                    else:
                        args = dict(raw_args)

                    try:
                        if tname == "get_seller_metrics":
                            metrics = record_step(
                                "get_seller_metrics",
                                {"seller_id": seller_id},
                                lambda: self.tool_get_seller_metrics(seller_id),
                            )
                            tool_out: Any = metrics
                        elif tname == "get_seller_kg_subgraph":
                            kg_diag = record_step(
                                "get_seller_kg_subgraph",
                                {"seller_id": seller_id},
                                lambda: self.tool_get_seller_kg_subgraph(seller_id),
                            )
                            tool_out = kg_diag
                        elif tname == "search_reviews":
                            q = str(args.get("query") or "top complaints")
                            lim = max(3, min(int(args.get("limit") or 6), 10))
                            reviews = record_step(
                                "search_reviews",
                                {"seller_id": seller_id, "query": q, "limit": lim},
                                lambda q=q, lim=lim: self.tool_search_reviews(seller_id, q, limit=lim),
                            )
                            tool_out = reviews
                        elif tname == "search_standards":
                            issues_arg = args.get("issues")
                            if not isinstance(issues_arg, list) or not issues_arg:
                                issues_arg = list({
                                    *(i["specific_issue"] for i in (metrics or {}).get("top_issues", [])),
                                    *(r["specific_issue"] for r in (reviews or []) if r.get("specific_issue")),
                                }) or ["late_delivery", "poor_material_quality"]
                            policies = record_step(
                                "search_standards",
                                {"issues": issues_arg},
                                lambda issues_arg=issues_arg: self.tool_search_standards(issues_arg),
                            )
                            tool_out = policies
                        else:
                            tool_out = {"error": f"Unknown or disallowed tool: {tname}"}
                    except Exception as exc:
                        tool_out = {"error": str(exc)[:200]}

                    tool_messages.append({
                        "role": "tool",
                        "name": tname,
                        "content": json.dumps(tool_out, default=str)[:3500],
                    })

        # Deterministic guardrails: ensure all required evidence tools ran (AC-03 / AC-04)
        if metrics is None:
            metrics = record_step(
                "get_seller_metrics",
                {"seller_id": seller_id},
                lambda: self.tool_get_seller_metrics(seller_id),
            )

        if kg_diag is None and step < max_loop_steps:
            try:
                kg_diag = record_step(
                    "get_seller_kg_subgraph",
                    {"seller_id": seller_id},
                    lambda: self.tool_get_seller_kg_subgraph(seller_id),
                )
            except Exception:
                kg_diag = None

        if reviews is None:
            reviews = record_step(
                "search_reviews",
                {"seller_id": seller_id, "query": "top complaints", "limit": 6},
                lambda: self.tool_search_reviews(seller_id, "top complaints", limit=6),
            )

        if policies is None:
            issue_codes = list({
                *(i["specific_issue"] for i in metrics.get("top_issues", [])),
                *(r["specific_issue"] for r in reviews if r.get("specific_issue")),
            }) or ["late_delivery", "poor_material_quality"]
            policies = record_step(
                "search_standards",
                {"issues": issue_codes},
                lambda: self.tool_search_standards(issue_codes),
            )

        low_rate_pct = f"{(metrics.get('low_review_rate') or 0) * 100:.1f}%"
        late_rate_pct = f"{(metrics.get('late_delivery_rate') or 0) * 100:.1f}%"
        top_issue_names = ", ".join(f"{i['specific_issue']} ({i['count']})" for i in metrics.get("top_issues", [])[:3]) or "N/A"
        policy_ids = ", ".join(p["clause_id"] for p in policies) or "POL-GOV-01"

        title = f"Seller Improvement Notice — {seller_id[:8]} ({metrics.get('risk_status', 'review')})"
        summary = (
            f"Seller in {metrics.get('canonical_city') or 'N/A'}, {metrics.get('canonical_state') or 'N/A'} "
            f"shows {low_rate_pct} low-review rate ({metrics.get('low_review_count', 0)}/{metrics.get('scored_review_count', 0)}) "
            f"and {late_rate_pct} late-delivery rate ({metrics.get('late_orders', 0)}/{metrics.get('eligible_delivered_orders', 0)}). "
            f"Top issues: {top_issue_names}."
        )

        # If Ollama was available but exited the tool loop without prose, synthesize the assessment directly.
        if not executive_assessment.strip() and use_llm and self._llm.is_available():
            try:
                rev_lines = "\n".join(
                    f"- [{r['review_record_id'][:10]}] ({r['main_cause']}/{r['specific_issue']}, score {r['review_score']}/5): {r['evidence_text']}"
                    for r in reviews[:5]
                )
                pol_lines = "\n".join(
                    f"- {p['clause_id']} ({p['title']}): {p['remediation']}"
                    for p in policies[:5]
                )
                executive_assessment = self._llm.chat(
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are the ReturnSense Seller Improvement Agent. Write ONLY a concise 3-4 sentence "
                                "Executive Assessment & prioritized remediation recommendation grounded strictly in the "
                                "provided metrics, reviews, and policy clauses. Do NOT write headers, metrics tables, "
                                "bullet lists of citations, or governance disclaimers — those are rendered in a fixed "
                                "official template. Do NOT claim the notice is already issued."
                            ),
                        },
                        {
                            "role": "user",
                            "content": (
                                f"Seller: {seller_id} | Risk: {metrics.get('risk_status')}\n"
                                f"Low-review rate: {low_rate_pct} | Late-delivery rate: {late_rate_pct}\n"
                                f"Top issues: {top_issue_names}\n\n"
                                f"Evidence Reviews:\n{rev_lines}\n\n"
                                f"Policy Clauses:\n{pol_lines}\n\n"
                                "Write only the 3-4 sentence executive assessment:"
                            ),
                        },
                    ],
                    temperature=0.1,
                    max_tokens=260,
                )
                trace.append({
                    "step": step + 1,
                    "tool": f"ollama_executive_assessment({self._llm.model}, think={self._llm.think})",
                    "inputs": {"seller_id": seller_id, "citations": len(reviews)},
                    "output_summary": f"generated {len(executive_assessment)} chars",
                    "duration_ms": round((time.monotonic() - started) * 1000, 1),
                    "status": "ok",
                })
                step += 1
            except Exception as exc:
                trace.append({
                    "step": step + 1,
                    "tool": f"ollama_executive_assessment({self._llm.model})",
                    "inputs": {"seller_id": seller_id},
                    "output_summary": f"fallback used: {str(exc)[:100]}",
                    "duration_ms": round((time.monotonic() - started) * 1000, 1),
                    "status": "fallback",
                })
                step += 1

        if not executive_assessment.strip():
            executive_assessment = (
                f"Seller `{seller_id}` is flagged as `{metrics.get('risk_status', 'review')}` with a "
                f"{low_rate_pct} low-review rate ({metrics.get('low_review_count', 0)}/{metrics.get('scored_review_count', 0)} scored reviews) "
                f"and a {late_rate_pct} late-delivery rate ({metrics.get('late_orders', 0)}/{metrics.get('eligible_delivered_orders', 0)} eligible deliveries). "
                f"Dissatisfaction is primarily driven by: {top_issue_names}. "
                f"Prioritize immediate corrective actions under {policy_ids} and submit supporting evidence "
                f"within 5 business days following Category Manager approval and issuance."
            )

        notice_body = self._render_official_notice(
            seller_id=seller_id,
            metrics=metrics,
            reviews=reviews,
            policies=policies,
            executive_assessment=executive_assessment,
        )

        # Step 6: Persist draft with status='pending_approval' + immutable audit_log entry
        saved = record_step(
            "save_notice_draft",
            {"seller_id": seller_id, "status": "pending_approval", "citation_count": len(reviews)},
            lambda: self.tool_save_notice_draft(
                seller_id=seller_id,
                title=title,
                summary=summary,
                notice_body=notice_body,
                citations=reviews,
                policy_clauses=policies,
                agent_trace=trace,
                created_by=created_by,
                actor_role=actor_role,
            ),
        )
        # Ensure persisted trace includes the save step itself
        with self._get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE notices SET agent_trace_json = %s::jsonb WHERE notice_id = %s",
                    (json.dumps(trace, ensure_ascii=False), saved["notice_id"]),
                )
            conn.commit()
        saved["agent_trace"] = trace
        return saved
