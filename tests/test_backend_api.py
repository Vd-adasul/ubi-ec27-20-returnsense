"""
ReturnSense — Production Backend API & Acceptance Criteria Test Suite
Covers:
  - AC-03: Notices cite >= 3 reviews
  - AC-04: Non-approver approve/reject returns HTTP 403; approver logs audit_log
  - AC-05: Dashboard endpoints respond under 3 seconds
  - AC-09: Backend automated test line coverage >= 60%
  - AC-10: Swagger UI (/docs) & OpenAPI (/openapi.json) list all endpoints
  - AC-11: Unauthenticated requests return HTTP 401; wrong role returns HTTP 403
  - AC-12: RAG declines out-of-corpus unanswerable questions & cites grounded answers
  - AC-13: Each agent run stores a structured tool-call trace
"""
import time

import pytest
from fastapi.testclient import TestClient

from backend.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def analyst_headers(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_login(client, 'analyst@returnsense.local', 'analyst123')}"}


@pytest.fixture(scope="module")
def approver_headers(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {_login(client, 'manager@returnsense.local', 'manager123')}"}


def test_health_endpoint(client: TestClient):
    r = client.get("/health")
    assert r.status_code == 200
    data = r.json()
    assert data["postgres"] == "ok"
    assert data["neo4j"] == "ok"
    assert data["ollama_think"] is False
    assert "X-Request-ID" in r.headers
    assert "X-Response-Time-Ms" in r.headers


def test_swagger_and_openapi(client: TestClient):
    assert client.get("/docs").status_code == 200
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    for expected in [
        "/health",
        "/auth/token",
        "/auth/login",
        "/metrics/categories",
        "/sellers/{seller_id}/metrics",
        "/chat",
        "/notices/{seller_id}/draft",
        "/notices/{notice_id}/approve",
        "/notices/{notice_id}/reject",
        "/kg/stats",
    ]:
        assert expected in paths, f"Missing OpenAPI path: {expected}"


def test_unauthenticated_returns_401(client: TestClient):
    assert client.get("/metrics/categories").status_code == 401
    assert client.get("/auth/me").status_code == 401
    assert client.post("/chat", json={"question": "test question"}).status_code == 401
    assert client.post("/notices/1/approve", json={}).status_code == 401


def test_oauth2_token_form_and_me(client: TestClient):
    r = client.post("/auth/token", data={"username": "analyst@returnsense.local", "password": "analyst123"})
    assert r.status_code == 200
    tok = r.json()["access_token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200
    assert me.json()["role"] == "analyst"


def test_invalid_login_returns_401(client: TestClient):
    assert client.post("/auth/login", json={"email": "manager@returnsense.local", "password": "wrong"}).status_code == 401


def test_categories_dashboard_under_3s(client: TestClient, analyst_headers: dict):
    t0 = time.monotonic()
    r = client.get("/metrics/categories?page=1&page_size=20&search=furniture", headers=analyst_headers)
    elapsed = time.monotonic() - t0
    assert r.status_code == 200
    assert elapsed < 3.0, f"AC-05 violated: took {elapsed:.2f}s"
    body = r.json()
    assert body["total"] >= 1
    assert len(body["items"]) >= 1


def test_sellers_list_and_detail(client: TestClient, analyst_headers: dict):
    r = client.get("/metrics/sellers?risk_status=attention_required&page_size=5", headers=analyst_headers)
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) >= 1
    seller_id = items[0]["seller_id"]

    d = client.get(f"/sellers/{seller_id}/metrics", headers=analyst_headers)
    assert d.status_code == 200
    assert d.json()["seller"]["seller_id"] == seller_id
    assert "cause_summary" in d.json()
    assert "top_issues" in d.json()

    assert client.get("/sellers/nonexistent-seller-id/metrics", headers=analyst_headers).status_code == 404


def test_quality_results_endpoint(client: TestClient, analyst_headers: dict):
    r = client.get("/metrics/quality?limit=20", headers=analyst_headers)
    assert r.status_code == 200
    assert len(r.json()["items"]) >= 1


def test_kg_endpoints(client: TestClient, analyst_headers: dict):
    stats = client.get("/kg/stats", headers=analyst_headers)
    assert stats.status_code == 200
    assert stats.json()["total_nodes"] > 100000

    cat = client.get("/kg/categories/furniture_decor?limit_sellers=3", headers=analyst_headers)
    assert cat.status_code == 200
    assert cat.json()["category"]["category_name"] == "furniture_decor"

    seller_id = cat.json()["at_risk_sellers"][0]["seller_id"]
    sg = client.get(f"/kg/sellers/{seller_id}?limit_reviews=3", headers=analyst_headers)
    assert sg.status_code == 200
    assert sg.json()["seller"]["seller_id"] == seller_id
    assert client.get("/kg/sellers/does-not-exist", headers=analyst_headers).status_code == 404


def test_rag_chat_grounded_and_refusal(client: TestClient, analyst_headers: dict):
    # Answerable policy question (deterministic mode for fast reliable test)
    r = client.post(
        "/chat",
        json={"question": "What standard applies to late shipping and delivery SLA?", "use_llm": False},
        headers=analyst_headers,
    )
    assert r.status_code == 200
    data = r.json()
    assert data["grounded"] is True
    assert len(data["citations"]) >= 1
    assert any(c["source_id"] == "POL-LOG-01" for c in data["citations"])

    # Unanswerable out-of-corpus question (AC-12)
    u = client.post(
        "/chat",
        json={"question": "What is the weather forecast in Tokyo tomorrow?", "use_llm": False},
        headers=analyst_headers,
    )
    assert u.status_code == 200
    assert u.json()["grounded"] is False
    assert u.json()["citations"] == []
    assert "not found" in u.json()["answer"].lower()


def test_notice_draft_rbac_approval_audit_flow(
    client: TestClient,
    analyst_headers: dict,
    approver_headers: dict,
):
    seller_id = "2a1348e9addc1af5aaa619b1a3679d6b"

    # 1. Draft notice via Seller Improvement Agent (use_llm=False for fast deterministic CI test)
    d = client.post(f"/notices/{seller_id}/draft", json={"use_llm": False}, headers=analyst_headers)
    assert d.status_code == 201, d.text
    notice = d.json()
    notice_id = notice["notice_id"]
    assert notice["status"] == "pending_approval"
    assert len(notice["citations"]) >= 3, "AC-03 requires >= 3 review citations"
    assert len(notice["agent_trace"]) >= 4, "AC-13 requires stored tool-call trace"
    for marker in [
        "OFFICIAL SELLER IMPROVEMENT NOTICE",
        "PENDING CATEGORY MANAGER APPROVAL",
        "1. PERFORMANCE SUMMARY",
        "2. EXECUTIVE ASSESSMENT & ROOT-CAUSE DIAGNOSIS",
        "3. SUPPORTING CUSTOMER REVIEW EVIDENCE",
        "4. APPLICABLE SELLER STANDARDS & CORRECTIVE ACTIONS",
        "5. GOVERNANCE & RESPONSE TIMELINE",
    ]:
        assert marker in notice["notice_body"], f"Missing official template marker: {marker}"

    # 2. Analyst cannot approve or reject -> HTTP 403 (AC-04 & AC-11)
    assert client.post(f"/notices/{notice_id}/approve", json={"comment": "try"}, headers=analyst_headers).status_code == 403
    assert client.post(f"/notices/{notice_id}/reject", json={"comment": "try"}, headers=analyst_headers).status_code == 403

    # 3. Approver can approve -> status='issued'
    a = client.post(f"/notices/{notice_id}/approve", json={"comment": "Approved in pytest"}, headers=approver_headers)
    assert a.status_code == 200
    assert a.json()["status"] == "issued"

    # 4. Double-approval rejected with HTTP 409
    assert client.post(f"/notices/{notice_id}/approve", json={"comment": "again"}, headers=approver_headers).status_code == 409

    # 5. Fetch list, single notice, and audit_log (AC-04)
    assert client.get(f"/notices?seller_id={seller_id}", headers=analyst_headers).status_code == 200
    assert client.get(f"/notices/{notice_id}", headers=analyst_headers).status_code == 200
    logs = client.get("/audit-log?page_size=20", headers=analyst_headers)
    assert logs.status_code == 200
    assert any(
        entry["entity_id"] == str(notice_id) and entry["action"] == "approved_issued"
        for entry in logs.json()["items"]
    )
    assert client.get("/notices/9999999", headers=analyst_headers).status_code == 404


def test_notice_reject_happy_path_and_audit(
    client: TestClient,
    analyst_headers: dict,
    approver_headers: dict,
):
    seller_id = "2a1348e9addc1af5aaa619b1a3679d6b"

    # 1. Draft a fresh notice
    d = client.post(f"/notices/{seller_id}/draft", json={"use_llm": False}, headers=analyst_headers)
    assert d.status_code == 201, d.text
    notice_id = d.json()["notice_id"]
    assert d.json()["status"] == "pending_approval"

    # 2. Approver rejects -> 200, status='rejected', review_comment persisted
    comment = "Insufficient trend window in pytest"
    rej = client.post(f"/notices/{notice_id}/reject", json={"comment": comment}, headers=approver_headers)
    assert rej.status_code == 200, rej.text
    assert rej.json()["status"] == "rejected"
    assert rej.json()["review_comment"] == comment

    # 3. Double-reject rejected with HTTP 409
    assert client.post(f"/notices/{notice_id}/reject", json={"comment": "again"}, headers=approver_headers).status_code == 409

    # 4. Audit log records 'rejected' action
    logs = client.get("/audit-log?page_size=20", headers=analyst_headers)
    assert logs.status_code == 200
    assert any(
        entry["entity_id"] == str(notice_id) and entry["action"] == "rejected"
        for entry in logs.json()["items"]
    )

    # 5. Non-existent notice returns HTTP 404
    assert client.post("/notices/9999999/reject", json={"comment": "missing"}, headers=approver_headers).status_code == 404


def test_extended_good_to_have_and_stretch_endpoints(client: TestClient, analyst_headers: dict):
    # Overview KPIs
    ov = client.get("/metrics/overview", headers=analyst_headers)
    assert ov.status_code == 200
    assert ov.json()["total_orders"] > 0
    assert ov.json()["total_reviews"] > 0

    # FR-G01: Delay correlation
    dc = client.get("/metrics/delay-correlation", headers=analyst_headers)
    assert dc.status_code == 200
    assert len(dc.json()["buckets"]) >= 4
    assert dc.json()["pearson_r"] is not None

    # FR-G02: Monthly seller trend
    seller_id = "2a1348e9addc1af5aaa619b1a3679d6b"
    tr = client.get(f"/sellers/{seller_id}/trend", headers=analyst_headers)
    assert tr.status_code == 200
    assert len(tr.json()["points"]) >= 1
    assert client.get("/sellers/nonexistent-id/trend", headers=analyst_headers).status_code == 404

    # FR-G03: Category benchmark
    bm = client.get("/metrics/categories/furniture_decor/benchmark", headers=analyst_headers)
    assert bm.status_code == 200
    assert bm.json()["category"]["category_name"] == "furniture_decor"
    assert client.get("/metrics/categories/no_such_cat/benchmark", headers=analyst_headers).status_code == 404

    # FR-M04: Products
    pr = client.get("/metrics/products?page=1&page_size=10", headers=analyst_headers)
    assert pr.status_code == 200
    assert pr.json()["total"] >= 1

    # FR-S01: Topics
    tp = client.get("/metrics/topics?main_cause=logistics", headers=analyst_headers)
    assert tp.status_code == 200
    assert tp.json()["total_topics"] >= 1

    # FR-S02: Seller self-service portal
    ss = client.get(f"/sellers/{seller_id}/self-service", headers=analyst_headers)
    assert ss.status_code == 200
    assert ss.json()["seller"]["seller_id"] == seller_id
    assert "improvement_checklist" in ss.json()
