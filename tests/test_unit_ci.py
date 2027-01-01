"""
ReturnSense — Self-Contained Offline Unit Tests for CI (AC-08, AC-09, §13)
Runs with zero live PostgreSQL, Neo4j, or Ollama dependencies.
Covers:
  - Backend FastAPI routers, auth/RBAC (401/403/404/422), pagination & error schema
  - Seller Improvement Agent tool functions, real Ollama tool-calling loop & offline fallback
  - Pipeline utilities (`pipelines/sync_data.py`)
"""
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from ai.agent.seller_agent import SellerImprovementAgent
from backend.auth import create_access_token, hash_password, verify_password
from backend.main import app
from pipelines import sync_data


def _make_conn(fetchone_seq=None, fetchall_seq=None, description_seq=None):
    """Build a minimal context-managed psycopg2-like connection/cursor mock."""
    cur = MagicMock()
    cur.fetchone.side_effect = list(fetchone_seq) if fetchone_seq else [None]
    cur.fetchall.side_effect = list(fetchall_seq) if fetchall_seq else [[]]
    if description_seq:
        cur.description = [(c,) for c in description_seq]
    else:
        cur.description = []
    cur.__enter__.return_value = cur
    cur.__exit__.return_value = False

    conn = MagicMock()
    conn.cursor.return_value = cur
    conn.__enter__.return_value = conn
    conn.__exit__.return_value = False

    @contextmanager
    def _ctx():
        yield conn

    return _ctx, conn, cur


def _headers(role: str = "analyst", email: str = "analyst@returnsense.local") -> dict[str, str]:
    tok = create_access_token({"email": email, "role": role, "full_name": f"Test {role.title()}"})
    return {"Authorization": f"Bearer {tok}"}


# ---------------- Auth & Core API Tests ----------------

def test_password_hash_and_verify():
    pw = "secret-pass-123"
    h = hash_password(pw)
    assert h != pw
    assert verify_password(pw, h) is True
    assert verify_password("wrong", h) is False


def test_unauthenticated_and_invalid_token_return_401():
    with patch("backend.main.init_pool"), patch("backend.main.close_pool"):
        with TestClient(app) as client:
            assert client.get("/metrics/categories").status_code == 401
            assert client.get("/auth/me").status_code == 401
            assert client.get("/metrics/categories", headers={"Authorization": "Bearer bad.tok"}).status_code == 401
            r = client.get("/docs")
            assert r.status_code == 200
            assert "/metrics/categories" in client.get("/openapi.json").json()["paths"]


def test_validation_error_returns_consistent_schema():
    with patch("backend.main.init_pool"), patch("backend.main.close_pool"):
        with TestClient(app) as client:
            r = client.post("/auth/login", json={"email": "a@b.c"})
            assert r.status_code == 422
            body = r.json()
            assert body["error"] == "VALIDATION_ERROR"
            assert "request_id" in body


def test_auth_login_token_and_me():
    user = {"user_id": 1, "email": "manager@returnsense.local", "full_name": "Manager", "role": "approver"}
    with patch("backend.main.init_pool"), patch("backend.main.close_pool"), patch(
        "backend.routers.auth.authenticate_user", return_value=user
    ):
        with TestClient(app) as client:
            r1 = client.post("/auth/login", json={"email": user["email"], "password": "password123"})
            assert r1.status_code == 200
            tok = r1.json()["access_token"]
            assert r1.json()["role"] == "approver"

            r2 = client.post("/auth/token", data={"username": user["email"], "password": "password123"})
            assert r2.status_code == 200

            me = client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
            assert me.status_code == 200
            assert me.json()["email"] == user["email"]

    with patch("backend.main.init_pool"), patch("backend.main.close_pool"), patch(
        "backend.routers.auth.authenticate_user", return_value=None
    ):
        with TestClient(app) as client:
            assert client.post("/auth/login", json={"email": "x@y.z", "password": "wrong"}).status_code == 401
            assert client.post("/auth/token", data={"username": "x@y.z", "password": "wrong"}).status_code == 401


def test_health_endpoint_ok():
    ctx, _, _ = _make_conn(fetchone_seq=[(1,)])
    fake_kg = MagicMock()
    fake_kg.__enter__.return_value = fake_kg
    fake_kg.__exit__.return_value = False
    fake_kg.get_graph_stats.return_value = {"nodes": 10}
    fake_ollama = MagicMock()
    fake_ollama.is_available.return_value = False
    fake_ollama.model = "qwen3:8b"
    fake_ollama.think = False

    with (
        patch("backend.main.init_pool"),
        patch("backend.main.close_pool"),
        patch("backend.main.get_conn", ctx),
        patch("backend.main.KnowledgeGraphService", return_value=fake_kg),
        patch("backend.main.OllamaClient", return_value=fake_ollama),
    ):
        with TestClient(app) as client:
            r = client.get("/health")
            assert r.status_code == 200
            assert r.json()["status"] == "ok"
            assert r.json()["ollama"] == "unavailable"


# ---------------- Metrics Endpoints ----------------

def test_metrics_categories_and_sellers_and_products():
    cat_cols = [
        "category_name", "product_count", "total_items_sold", "total_orders",
        "total_item_value", "total_freight_value", "review_count",
        "scored_review_count", "avg_review_score", "low_review_count",
        "low_review_rate", "classified_complaint_count",
        "eligible_delivered_orders", "late_orders", "late_delivery_rate",
    ]
    cat_row = ("furniture_decor", 10, 20, 15, Decimal("1000.0"), Decimal("80.0"), 12, 12, Decimal("3.2"), 4, Decimal("0.333"), 5, 14, 2, Decimal("0.143"))
    cat_ctx, _, _ = _make_conn(fetchone_seq=[(1,)], fetchall_seq=[[cat_row]], description_seq=cat_cols)

    seller_cols = [
        "seller_id", "canonical_city", "canonical_state", "total_orders",
        "review_count", "scored_review_count", "avg_review_score",
        "low_review_count", "low_review_rate", "eligible_delivered_orders",
        "late_orders", "late_delivery_rate", "risk_status",
    ]
    seller_row = ("s1", "sao paulo", "SP", 20, 19, 19, Decimal("1.5"), 15, Decimal("0.78"), 10, 5, Decimal("0.5"), "attention_required")
    seller_ctx, _, _ = _make_conn(fetchone_seq=[(1,)], fetchall_seq=[[seller_row]], description_seq=seller_cols)

    prod_cols = [
        "product_id", "category_name", "item_count", "order_count",
        "total_product_value", "total_freight_value", "avg_product_price", "avg_freight_per_item",
    ]
    prod_row = ("p1", "furniture_decor", 5, 4, Decimal("500.0"), Decimal("40.0"), Decimal("100.0"), Decimal("8.0"))
    prod_ctx, _, _ = _make_conn(fetchone_seq=[(1,)], fetchall_seq=[[prod_row]], description_seq=prod_cols)

    with patch("backend.main.init_pool"), patch("backend.main.close_pool"):
        with TestClient(app) as client:
            with patch("backend.routers.metrics.get_conn", cat_ctx):
                r = client.get("/metrics/categories?search=furn", headers=_headers())
                assert r.status_code == 200
                assert r.json()["items"][0]["category_name"] == "furniture_decor"

            with patch("backend.routers.metrics.get_conn", seller_ctx):
                r = client.get("/metrics/sellers?risk_status=attention_required&state=SP&search=s1", headers=_headers())
                assert r.status_code == 200
                assert r.json()["items"][0]["seller_id"] == "s1"

            with patch("backend.routers.metrics.get_conn", prod_ctx):
                r = client.get("/metrics/products?category=furniture_decor&search=p1", headers=_headers())
                assert r.status_code == 200
                assert r.json()["items"][0]["product_id"] == "p1"


def test_metrics_overview_delay_quality_topics():
    ov_ctx, _, _ = _make_conn(
        fetchone_seq=[(100, 90, 20, 80, 10, 25, 4, 12, 3, 2)],
        fetchall_seq=[[("logistics", 12), ("product_quality", 8)]],
    )
    dc_ctx, _, _ = _make_conn(
        fetchone_seq=[(Decimal("-0.35"),)],
        fetchall_seq=[[("1 to 3 days late", 10, Decimal("3.1"), Decimal("0.4"))]],
    )
    q_cols = ["run_id", "check_name", "source_table", "checked_records", "failed_records", "status", "details", "checked_at"]
    q_ctx, _, _ = _make_conn(
        fetchall_seq=[[("r1", "score_range", "reviews", 100, 0, "PASS", "", "2027-01-01")]],
        description_seq=q_cols,
    )
    t_ctx, _, _ = _make_conn(
        fetchall_seq=[
            [("logistics", "late_delivery", 10, Decimal("1.8"), Decimal("0.88"))],
            [("delay, late, slow",)],
            [("rev1", 1, "arrived very late", "furniture_decor")],
        ]
    )

    with patch("backend.main.init_pool"), patch("backend.main.close_pool"):
        with TestClient(app) as client:
            with patch("backend.routers.metrics.get_conn", ov_ctx):
                r = client.get("/metrics/overview", headers=_headers())
                assert r.status_code == 200
                assert r.json()["total_orders"] == 100
                assert len(r.json()["cause_distribution"]) == 2

            with patch("backend.routers.metrics.get_conn", dc_ctx):
                r = client.get("/metrics/delay-correlation", headers=_headers())
                assert r.status_code == 200
                assert r.json()["pearson_r"] == -0.35

            with patch("backend.routers.metrics.get_conn", q_ctx):
                r = client.get("/metrics/quality", headers=_headers())
                assert r.status_code == 200
                assert r.json()["items"][0]["status"] == "PASS"

            with patch("backend.routers.metrics.get_conn", t_ctx):
                r = client.get("/metrics/topics?main_cause=logistics", headers=_headers())
                assert r.status_code == 200
                assert r.json()["topics"][0]["specific_issue"] == "late_delivery"


# ---------------- Notices, RBAC (403), Chat & KG ----------------

def test_notices_rbac_approve_reject_and_audit():
    now = datetime.now(UTC)
    notice_cols = [
        "notice_id", "seller_id", "status", "title", "summary", "notice_body",
        "citations_json", "policy_clauses", "agent_trace_json",
        "created_by", "reviewed_by", "review_comment", "created_at", "updated_at",
    ]
    notice_row = (
        1, "s1", "pending_approval", "Title", "Summary", "Body",
        [], [], [], "analyst@returnsense.local", None, None, now, now,
    )
    issued_row = (
        1, "s1", "issued", "Title", "Summary", "Body",
        [], [], [], "analyst@returnsense.local", "manager@returnsense.local", "ok", now, now,
    )

    with patch("backend.main.init_pool"), patch("backend.main.close_pool"):
        with TestClient(app) as client:
            # Analyst gets HTTP 403 on approve & reject (AC-04 / AC-11)
            assert client.post("/notices/1/approve", headers=_headers("analyst"), json={}).status_code == 403
            assert client.post("/notices/1/reject", headers=_headers("analyst"), json={}).status_code == 403

            list_ctx, _, _ = _make_conn(fetchone_seq=[(1,)], fetchall_seq=[[notice_row]], description_seq=notice_cols)
            with patch("backend.routers.notices.get_conn", list_ctx):
                r = client.get("/notices?status=pending_approval&seller_id=s1", headers=_headers())
                assert r.status_code == 200
                assert r.json()["items"][0]["notice_id"] == 1

            approve_ctx, _, _ = _make_conn(
                fetchone_seq=[("pending_approval", "s1"), issued_row],
                description_seq=notice_cols,
            )
            with patch("backend.routers.notices.get_conn", approve_ctx):
                r = client.post(
                    "/notices/1/approve",
                    headers=_headers("approver", "manager@returnsense.local"),
                    json={"comment": "approved"},
                )
                assert r.status_code == 200
                assert r.json()["status"] == "issued"

            conflict_ctx, _, _ = _make_conn(fetchone_seq=[("issued", "s1")])
            with patch("backend.routers.notices.get_conn", conflict_ctx):
                r = client.post(
                    "/notices/1/reject",
                    headers=_headers("approver", "manager@returnsense.local"),
                    json={"comment": "too late"},
                )
                assert r.status_code == 409

            audit_cols = ["audit_id", "entity_type", "entity_id", "action", "actor_email", "actor_role", "details_json", "created_at"]
            audit_ctx, _, _ = _make_conn(
                fetchone_seq=[(1,)],
                fetchall_seq=[[(1, "notice", "1", "approved_issued", "manager@returnsense.local", "approver", {}, now)]],
                description_seq=audit_cols,
            )
            with patch("backend.routers.notices.get_conn", audit_ctx):
                r = client.get("/audit-log", headers=_headers())
                assert r.status_code == 200
                assert r.json()["items"][0]["action"] == "approved_issued"


def test_chat_and_kg_routes():
    fake_rag = MagicMock()
    fake_rag.answer.return_value = {
        "answer": "Grounded test answer",
        "grounded": True,
        "citations": [
            {
                "source_type": "policy",
                "source_id": "POL-LOG-01",
                "score": 0.91,
                "snippet": "Late delivery SLA",
            }
        ],
        "kg_context": None,
        "model_used": "qwen3:8b",
    }
    fake_kg = MagicMock()
    fake_kg.__enter__.return_value = fake_kg
    fake_kg.__exit__.return_value = False
    fake_kg.get_graph_stats.return_value = {"Seller": 10}
    fake_kg.get_seller_diagnosis_subgraph.return_value = {"seller": {"seller_id": "s1"}}
    fake_kg.get_category_root_causes.return_value = {"category": None}

    with (
        patch("backend.main.init_pool"),
        patch("backend.main.close_pool"),
        patch("backend.routers.chat.RAGService", return_value=fake_rag),
        patch("backend.routers.kg.KnowledgeGraphService", return_value=fake_kg),
    ):
        with TestClient(app) as client:
            cr = client.post("/chat", headers=_headers(), json={"question": "Late shipping policy?"})
            assert cr.status_code == 200
            assert cr.json()["grounded"] is True

            assert client.get("/kg/stats", headers=_headers()).status_code == 200
            assert client.get("/kg/sellers/s1", headers=_headers()).status_code == 200
            assert client.get("/kg/categories/missing", headers=_headers()).status_code == 404


# ---------------- Seller Improvement Agent Tests ----------------

def test_agent_tool_calling_loop_and_offline_fallback():
    ctx, _, _ = _make_conn()
    agent = SellerImprovementAgent(ctx)

    sample_metrics = {
        "seller_id": "s1",
        "canonical_city": "sao paulo",
        "canonical_state": "SP",
        "total_orders": 12,
        "avg_review_score": 1.8,
        "low_review_count": 9,
        "scored_review_count": 10,
        "low_review_rate": 0.9,
        "late_orders": 4,
        "eligible_delivered_orders": 8,
        "late_delivery_rate": 0.5,
        "risk_status": "attention_required",
        "top_issues": [{"main_cause": "logistics", "specific_issue": "late_delivery", "count": 4}],
    }
    sample_reviews = [
        {"review_record_id": f"r{i}", "order_id": f"o{i}", "review_score": 1, "main_cause": "logistics", "specific_issue": "late_delivery", "confidence": 0.92, "evidence_text": "Very late delivery"}
        for i in range(3)
    ]
    sample_policies = [
        {"clause_id": "POL-LOG-01", "title": "Delivery SLA", "severity": "high", "remediation": "Fix carrier SLA."}
    ]

    def fake_save(seller_id, title, summary, notice_body, citations, policy_clauses, agent_trace, created_by, actor_role):
        assert len(citations) >= 3
        assert "OFFICIAL SELLER IMPROVEMENT NOTICE" in notice_body
        return {
            "notice_id": 99,
            "seller_id": seller_id,
            "status": "pending_approval",
            "title": title,
            "summary": summary,
            "notice_body": notice_body,
            "citations": citations,
            "policy_clauses": policy_clauses,
            "agent_trace": agent_trace,
        }

    # Test 1: Live Ollama tool-calling loop where model chooses tools
    with (
        patch.object(agent._llm, "is_available", return_value=True),
        patch.object(
            agent._llm,
            "chat_with_tools",
            side_effect=[
                {"tool_calls": [{"function": {"name": "get_seller_metrics", "arguments": {"seller_id": "s1"}}}]},
                {"tool_calls": [{"function": {"name": "search_reviews", "arguments": {"seller_id": "s1", "query": "late", "limit": 5}}}]},
                {"tool_calls": [{"function": {"name": "search_standards", "arguments": {"issues": ["late_delivery"]}}}]},
                {"content": "Seller s1 shows severe late-delivery dissatisfaction requiring immediate SLA remediation."},
            ],
        ),
        patch.object(agent, "tool_get_seller_metrics", return_value=sample_metrics),
        patch.object(agent, "tool_get_seller_kg_subgraph", return_value={}),
        patch.object(agent, "tool_search_reviews", return_value=sample_reviews),
        patch.object(agent, "tool_search_standards", return_value=sample_policies),
        patch.object(agent, "tool_save_notice_draft", side_effect=fake_save),
    ):
        saved = agent.run("s1", created_by="analyst@returnsense.local", use_llm=True)
        assert saved["status"] == "pending_approval"
        assert len(saved["citations"]) == 3
        tool_names = [s["tool"] for s in saved["agent_trace"]]
        assert "get_seller_metrics" in tool_names
        assert "search_reviews" in tool_names
        assert "search_standards" in tool_names
        assert "save_notice_draft" in tool_names

    # Test 2: Offline fallback when Ollama is unavailable
    with (
        patch.object(agent._llm, "is_available", return_value=False),
        patch.object(agent, "tool_get_seller_metrics", return_value=sample_metrics),
        patch.object(agent, "tool_get_seller_kg_subgraph", return_value={}),
        patch.object(agent, "tool_search_reviews", return_value=sample_reviews),
        patch.object(agent, "tool_search_standards", return_value=sample_policies),
        patch.object(agent, "tool_save_notice_draft", side_effect=fake_save),
    ):
        saved = agent.run("s1", created_by="analyst@returnsense.local", use_llm=True)
        assert saved["status"] == "pending_approval"
        assert "attention_required" in saved["notice_body"]


def test_agent_policy_fallback_without_neo4j():
    ctx, _, _ = _make_conn()
    agent = SellerImprovementAgent(ctx)
    with patch("ai.agent.seller_agent.KnowledgeGraphService", side_effect=RuntimeError("neo4j down")):
        res = agent.tool_search_standards(["late_delivery"])
        assert len(res) >= 1
        assert "clause_id" in res[0]


# ---------------- Pipeline Utility Tests ----------------

def test_pipeline_sync_data_helpers():
    h = sync_data.hash_password("demo123")
    assert len(h) == 64
    assert sync_data.hash_password("demo123") == h
    for required_table in ("sellers", "category_metrics", "products", "seller_cause_summary", "category_cause_summary"):
        assert required_table in sync_data.QUERIES
        assert "SELECT" in sync_data.QUERIES[required_table]
