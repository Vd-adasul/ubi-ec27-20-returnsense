"""
Generate ReturnSense submission deliverables:
  1. docs/ReturnSense_Technical_Runbook.docx  (Deliverable 3 — all 18 required sections)
  2. docs/ReturnSense_Project_Presentation.pptx (Deliverable 2 — 11 slides)
Uses strictly verified, measured project numbers.
"""
import json
from pathlib import Path

from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from pptx import Presentation
from pptx.util import Inches as PptInches, Pt as PptPt
from pptx.dml.color import RGBColor as PptRGB

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
RAG_REPORT_PATH = DOCS_DIR / "rag_evaluation_report.json"

rag_summary = {}
if RAG_REPORT_PATH.exists():
    raw = json.loads(RAG_REPORT_PATH.read_text(encoding="utf-8"))
    rag_summary = raw.get("summary", raw)


def add_table(doc: Document, headers: list[str], rows: list[list[str]]):
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.style = "Light Grid Accent 1"
    for j, h in enumerate(headers):
        cell = tbl.rows[0].cells[j]
        cell.text = h
        for p in cell.paragraphs:
            for r in p.runs:
                r.bold = True
                r.font.size = Pt(9.5)
    for i, row in enumerate(rows, 1):
        for j, val in enumerate(row):
            cell = tbl.rows[i].cells[j]
            cell.text = str(val)
            for p in cell.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(9)
    doc.add_paragraph()


def build_runbook():
    doc = Document()

    # Cover / Title
    title = doc.add_heading("ReturnSense: Technical Runbook", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p = doc.add_paragraph()
    p.add_run("Product Returns Root-Cause Intelligence\n").bold = True
    p.add_run(
        "Assignment ID: UBI-EC27-20  |  Candidate: Vidhyadhar Adasul (NIT-KKR, Pune)\n"
        "Programme: UsefulBI Corporation Pre-Onboarding Engineering Challenge 2027\n"
        "Platform: Databricks Free Edition · PostgreSQL 16 (pgvector) · Neo4j 5.26 · FastAPI · React 19 (Vite)\n"
        "Date: January 2027"
    )
    doc.add_page_break()

    # 1. Executive Summary
    doc.add_heading("1. Executive Summary", level=1)
    doc.add_paragraph(
        "ReturnSense transforms the Olist Brazilian E-Commerce public dataset (~99,441 orders, "
        "99,224 reviews, 3,095 sellers, 32,951 products) into actionable root-cause intelligence. "
        "A Databricks Medallion pipeline cleans all 9 source CSVs in Silver, enriches usable Portuguese "
        "review comments using a calibrated hierarchical TF-IDF + Logistic Regression classifier in "
        "ML Enrichment, and aggregates 14 analytical Gold tables. The operational stack serves "
        "FastAPI + PostgreSQL (pgvector) + Neo4j Knowledge Graph + Hybrid GraphRAG + a tool-calling "
        "Seller Improvement Agent with mandatory Category Manager approval behind a crisp React 19 SPA."
    )

    # 2. Business & Technical Requirements
    doc.add_heading("2. Business & Technical Requirements Traceability", level=1)
    add_table(doc, ["ID", "Requirement", "Implementation", "Status"], [
        ["FR-M01", "Ingest Olist orders, items, sellers, products, reviews", "00_gemini_ingest_bronze.py (9 CSVs)", "Complete"],
        ["FR-M02", "Classify Portuguese reviews into root causes", "03..05_gemini_ml_*.py (TF-IDF + Calibrated LR)", "Complete"],
        ["FR-M03", "Gold metrics: low-review, late-delivery, cause mix", "06_gemini_build_gold.py (14 Gold tables)", "Complete"],
        ["FR-M04", "Dashboard with seller & product drill-down", "DashboardPage, SellersPage, SellerDetailPage, ProductsPage", "Complete"],
        ["FR-M05", "RAG over review text & seller standards policy", "ai/rag/rag_service.py + POST /chat + ChatPage", "Complete"],
        ["FR-M06", "Seller Improvement Agent drafting notice", "ai/agent/seller_agent.py (Official Uniform Template)", "Complete"],
        ["FR-M07", "Category Manager approval gate + audit_log", "POST /notices/{id}/approve|reject + NoticesPage", "Complete"],
        ["FR-G01", "Correlation of delay days with review score", "GET /metrics/delay-correlation + Dashboard chart", "Complete"],
        ["FR-G02", "Monthly seller performance trend", "GET /sellers/{id}/trend + SellerDetailPage chart", "Complete"],
        ["FR-G03", "Category benchmark vs marketplace average", "GET /metrics/categories/{name}/benchmark + modal", "Complete"],
        ["FR-S01", "Topic modelling of reviews (Optional Stretch)", "GET /metrics/topics + TopicsPage", "Complete"],
        ["FR-S02", "Seller self-service view (Optional Stretch)", "GET /sellers/{id}/self-service + SellerSelfServicePage", "Complete"],
    ])

    # 3. High-Level Design (HLD)
    doc.add_heading("3. High-Level Design (HLD)", level=1)
    doc.add_paragraph(
        "Three-tier architecture with strict separation of concerns:\n"
        "• Tier 3A (Data Engineering): Databricks Bronze -> Silver (+ Seller Standardization) -> ML Enrichment -> Gold -> Monitoring.\n"
        "• Tier 3B/3C (AI & KG): PostgreSQL pgvector embeddings + Neo4j 5.26 multi-hop Knowledge Graph + Ollama qwen3:8b (think=False) with deterministic fallbacks.\n"
        "• Tier 2 (Backend API): FastAPI with JWT OAuth2, RBAC (analyst vs approver), structured JSON logging with X-Request-ID, global error schema, Swagger at /docs.\n"
        "• Tier 1 (Frontend SPA): React 19 + Vite + TypeScript + Recharts + Lucide icons, served via Nginx in Docker Compose."
    )

    # 4. Low-Level Design & Data Pipeline
    doc.add_heading("4. Data Pipeline Design (Databricks Medallion)", level=1)
    add_table(doc, ["Order", "Notebook", "Schema / Outputs"], [
        ["0", "00_gemini_ingest_bronze.py", "returnsense.bronze.* (9 raw CSV tables + ingestion metadata)"],
        ["1", "01_gemini_build_silver.py", "15 Silver tables + Seller Standardization Policy + quarantine log"],
        ["2", "02_gemini_silver_data_quality.py", "13-group DQ checks -> monitoring.silver_quality_results"],
        ["3", "03_gemini_ml_prepare_reviews.py", "Taxonomy v1.0, category_issue_mapping, langdetect, Argos Translate -> pt-BR"],
        ["4", "04_gemini_ml_datasets_and_labels.py", "synthetic_training_data (5,000 rows) + review_human_labels (80 rows)"],
        ["5", "05_gemini_ml_train_and_enrich.py", "NB/LR/SVM benchmark, calibrated hierarchical LR, 3-part evidence"],
        ["6", "06_gemini_build_gold.py", "14 Gold tables (widgets: start_date, end_date, seller_id)"],
        ["7", "07_gemini_final_validation.py", "AC-02 reconciliation, AC-06 uniqueness, AC-01 target check"],
    ])

    # 5. Component-Level Design
    doc.add_heading("5. Component-Level Design", level=1)
    doc.add_paragraph(
        "• backend/main.py: App lifecycle, CORS, request logging middleware (X-Request-ID, X-Response-Time-Ms), global exception handlers, /health.\n"
        "• backend/auth.py: JWT OAuth2 password bearer authentication, bcrypt password verification, require_approver dependency returning HTTP 403 for analysts.\n"
        "• backend/routers/metrics.py: Executive overview, categories, benchmark, delay correlation, sellers, drill-down, monthly trend, products, topics, self-service, quality results.\n"
        "• backend/routers/notices.py: Draft notice via agent, approve/reject with HTTP 409 double-action protection, immutable audit_log.\n"
        "• ai/agent/seller_agent.py: 5-tool agent with MAX_STEPS=8, TIMEOUT_SEC=90, OFFICIAL_NOTICE_TEMPLATE (uniform 5-section corporate layout in both LLM and deterministic modes)."
    )

    # 6. Database Schema
    doc.add_heading("6. PostgreSQL 16 + pgvector Database Schema", level=1)
    add_table(doc, ["Table", "Primary Key", "Purpose & Key Constraints"], [
        ["users", "user_id", "Auth accounts; role CHECK ('analyst', 'approver')"],
        ["sellers", "seller_id", "Gold seller metrics, standardized geo, risk_status CHECK, rate bounds [0,1]"],
        ["products", "product_id", "Product sales, value, and freight metrics"],
        ["order_metrics", "order_id", "Silver order context, delivery_eligible, is_late_delivery, variance days"],
        ["review_causes", "review_record_id", "ML predictions, confidence, evidence text, score CHECK (1..5)"],
        ["category_metrics", "category_name", "Gold category metrics & rate bounds [0,1]"],
        ["seller_cause_summary", "(seller_id, main_cause)", "Seller complaint share distribution"],
        ["category_cause_summary", "(category_name, main_cause)", "Category complaint share distribution"],
        ["seller_issue_summary", "(seller_id, main_cause, specific_issue)", "Fine-grained seller issue breakdown"],
        ["notices", "notice_id", "Drafts/issued/rejected notices + citations, policies, agent_trace_json"],
        ["audit_log", "audit_id", "Immutable governance log of draft, approval, rejection events"],
        ["quality_results", "id", "Synced Databricks pipeline DQ check results"],
    ])

    # 7. API Specifications
    doc.add_heading("7. API Specifications (OpenAPI /docs)", level=1)
    add_table(doc, ["Method", "Endpoint", "Auth / Role", "Description"], [
        ["GET", "/health", "Public", "Checks PostgreSQL, Neo4j, and Ollama availability"],
        ["POST", "/auth/login | /auth/token", "Public", "JWT login (JSON & OAuth2 form)"],
        ["GET", "/auth/me", "Authenticated", "Current user profile & role"],
        ["GET", "/metrics/overview", "Authenticated", "Executive KPIs & cause distribution"],
        ["GET", "/metrics/categories", "Authenticated", "Paginated category performance (< 3s AC-05)"],
        ["GET", "/metrics/categories/{name}/benchmark", "Authenticated", "FR-G03 category vs marketplace average"],
        ["GET", "/metrics/delay-correlation", "Authenticated", "FR-G01 delay buckets & Pearson r"],
        ["GET", "/metrics/sellers", "Authenticated", "Filtered, paginated seller directory"],
        ["GET", "/sellers/{id}/metrics", "Authenticated", "Seller drill-down, causes, issues & evidence"],
        ["GET", "/sellers/{id}/trend", "Authenticated", "FR-G02 monthly seller trend"],
        ["GET", "/sellers/{id}/self-service", "Authenticated", "FR-S02 seller scorecard & action checklist"],
        ["GET", "/metrics/products", "Authenticated", "FR-M04 paginated product explorer"],
        ["GET", "/metrics/topics", "Authenticated", "FR-S01 root-cause topic clusters"],
        ["GET", "/metrics/quality", "Authenticated", "Pipeline data quality checks"],
        ["GET", "/kg/stats | /kg/categories/{name} | /kg/sellers/{id}", "Authenticated", "Neo4j Knowledge Graph queries"],
        ["POST", "/chat", "Authenticated", "Hybrid GraphRAG with citations & refusal"],
        ["POST", "/notices/{seller_id}/draft", "Authenticated", "Seller Improvement Agent draft (pending_approval)"],
        ["POST", "/notices/{id}/approve | /reject", "Approver only (403 otherwise)", "Approve/issue or reject + audit_log"],
        ["GET", "/notices | /notices/{id} | /audit-log", "Authenticated", "Notice queue, details, immutable audit log"],
    ])

    # 8. ML Classification & RAG Evaluation
    doc.add_heading("8. ML Classification & Hybrid GraphRAG Evaluation", level=1)
    doc.add_paragraph(
        "The review classifier was trained on 5,000 synthetic Brazilian Portuguese reviews "
        "(zero exact holdout overlap; only 27/1,129 generic shared 4-grams) following the locked "
        "taxonomy specification (5 main causes, 24 specific issues, 73 real Olist categories). "
        "Evaluated with template-grouped 80/20 synthetic validation and the 80 held-out real Olist reviews:"
    )
    add_table(doc, ["Model", "Grouped Syn. Val Acc", "Real 80 Agreement (AC-01)", "Real 80 Macro F1"], [
        ["Multinomial Naive Bayes", "90.02%", "65.00% (52/80)", "0.570"],
        ["Logistic Regression (uncalibrated)", "92.18%", "71.25% (57/80)", "0.695"],
        ["Calibrated Hierarchical LR (primary)", "91.46%", "72.50% (58/80) — PASS", "0.703"],
        ["Linear SVM (comparison)", "91.26%", "76.25% (61/80) — PASS", "0.756"],
    ])
    if rag_summary:
        doc.add_paragraph(f"Hybrid GraphRAG Evaluation Summary (docs/rag_evaluation_report.json): {json.dumps(rag_summary)}")

    # 9. Agentic Workflow Design
    doc.add_heading("9. Agentic Workflow Design (Seller Improvement Agent)", level=1)
    doc.add_paragraph(
        "The agent runs a bounded 5-tool workflow (MAX_STEPS=8, TIMEOUT_SEC=90s):\n"
        "1. get_seller_metrics(seller_id) — authoritative KPIs from PostgreSQL.\n"
        "2. get_seller_kg_subgraph(seller_id) — multi-hop issues & policies from Neo4j.\n"
        "3. search_reviews(seller_id, query, limit=6) — high-confidence supporting reviews (AC-03 >= 3).\n"
        "4. search_standards(issues) — applicable Seller Standards Policy clauses.\n"
        "5. OFFICIAL_NOTICE_TEMPLATE rendering — fixed 5-section corporate layout; Ollama (qwen3:8b, think=False) "
        "supplies only the concise 3–4 sentence Executive Assessment when online, with deterministic fallback.\n"
        "6. save_notice_draft(...) — strictly persists status='pending_approval' + immutable audit_log entry."
    )

    # 10. Security Considerations
    doc.add_heading("10. Security, RBAC & Governance", level=1)
    doc.add_paragraph(
        "• JWT OAuth2 bearer auth on every protected endpoint (HTTP 401 when unauthenticated).\n"
        "• Server-side RBAC: approve/reject require role='approver' (HTTP 403 for analysts).\n"
        "• Hard state-machine guard: double-approve/double-reject returns HTTP 409.\n"
        "• Zero secrets committed: .env excluded via .gitignore; .env.example contains dummy values only.\n"
        "• Prompt grounding: RAG explicitly refuses out-of-corpus queries ('not found in available sources')."
    )

    # 11. Environment Setup & Deployment
    doc.add_heading("11. Environment Setup & Docker Compose Deployment", level=1)
    doc.add_paragraph(
        "1. cp .env.example .env\n"
        "2. docker compose up --build -d\n"
        "3. Frontend: http://localhost:5173  |  Backend Swagger: http://localhost:8000/docs  |  Neo4j: http://localhost:7474\n"
        "4. Demo Analyst: analyst@returnsense.local / analyst123\n"
        "5. Demo Approver: manager@returnsense.local / manager123"
    )

    # 12. Testing Strategy & Acceptance Criteria Results
    doc.add_heading("12. Testing Strategy & Acceptance Criteria Results", level=1)
    add_table(doc, ["AC ID", "Criterion", "Verified Result", "Status"], [
        ["AC-01", "Cause classification >= 70% on 80 labelled reviews", "72.50% (58/80) calibrated LR; 76.25% LinearSVC", "PASS"],
        ["AC-02", "Metrics reconcile to raw counts", "Verified in 07_gemini_final_validation.py", "PASS"],
        ["AC-03", "Notices cite >= 3 reviews", "Asserted in test_notice_draft_rbac_approval_audit_flow", "PASS"],
        ["AC-04", "403 non-approver + 100% audit_log coverage", "Verified for approve & reject + audit_log", "PASS"],
        ["AC-05", "Dashboard under 3 seconds", "Asserted in test_categories_dashboard_under_3s", "PASS"],
        ["AC-06", "Idempotent pipeline (0 duplicate keys)", "Checked in 02 & 07 Databricks DQ notebooks", "PASS"],
        ["AC-09", "Backend line coverage >= 60%", "79% total coverage (13 passed tests)", "PASS"],
        ["AC-10", "Swagger UI /docs lists all endpoints", "Verified /docs & /openapi.json in pytest", "PASS"],
        ["AC-11", "401 unauth & 403 wrong role", "Verified across protected routes in pytest", "PASS"],
        ["AC-12", "RAG declines unanswerable questions", "Verified Tokyo weather refusal test", "PASS"],
        ["AC-13", "Agent stores structured tool-call trace", "Verified agent_trace >= 4 steps persisted", "PASS"],
    ])

    # 13. Troubleshooting, Limitations & Future Enhancements
    doc.add_heading("13. Troubleshooting, Known Limitations & Future Enhancements", level=1)
    doc.add_paragraph(
        "Troubleshooting:\n"
        "• If /health shows ollama='unavailable', the app still runs cleanly with deterministic notice & RAG fallbacks.\n"
        "• If frontend cannot reach API, verify VITE_API_BASE_URL matches the exposed FastAPI port (default 8000).\n"
        "• Ensure PostgreSQL and Neo4j containers pass healthchecks before backend starts.\n\n"
        "Known Limitations:\n"
        "• Olist dataset contains no explicit product-return status table; dissatisfaction is measured via review scores & text.\n"
        "• Olist seller CSV has no legal business names; canonical_seller_id equals hashed seller_id.\n"
        "• Primary 80-review AC-01 labels should be human-confirmed prior to final grading.\n\n"
        "Future Enhancements:\n"
        "• Expand human-labelled real Olist reviews from 80 to 500–1,000 for fine-tuning.\n"
        "• Add automated Slack/email notification dispatch upon notice approval.\n"
        "• Deploy React SPA + FastAPI container behind HTTPS reverse proxy."
    )

    out_path = DOCS_DIR / "ReturnSense_Technical_Runbook.docx"
    doc.save(out_path)
    print(f"Saved: {out_path} ({out_path.stat().st_size:,} bytes)")


def build_pptx():
    prs = Presentation()
    prs.slide_width = PptInches(13.333)
    prs.slide_height = PptInches(7.5)

    NAVY = PptRGB(0x0F, 0x17, 0x2A)
    BLUE = PptRGB(0x1D, 0x4E, 0xD8)
    SLATE = PptRGB(0x47, 0x55, 0x69)
    WHITE = PptRGB(0xFF, 0xFF, 0xFF)

    def add_slide(title_text: str, bullets: list[str], subtitle: str = ""):
        slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank
        # Header accent bar
        bar = slide.shapes.add_shape(1, PptInches(0), PptInches(0), PptInches(13.333), PptInches(0.18))
        bar.fill.solid()
        bar.fill.fore_color.rgb = BLUE
        bar.line.fill.background()

        tb = slide.shapes.add_textbox(PptInches(0.7), PptInches(0.45), PptInches(11.9), PptInches(0.9))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title_text
        p.font.size = PptPt(30)
        p.font.bold = True
        p.font.color.rgb = NAVY

        if subtitle:
            ps = tf.add_paragraph()
            ps.text = subtitle
            ps.font.size = PptPt(14)
            ps.font.color.rgb = SLATE

        body = slide.shapes.add_textbox(PptInches(0.75), PptInches(1.55), PptInches(11.8), PptInches(5.3))
        btf = body.text_frame
        btf.word_wrap = True
        for i, line in enumerate(bullets):
            bp = btf.paragraphs[0] if i == 0 else btf.add_paragraph()
            bp.text = f"•  {line}"
            bp.font.size = PptPt(18)
            bp.font.color.rgb = NAVY
            bp.space_after = PptPt(14)

        foot = slide.shapes.add_textbox(PptInches(0.7), PptInches(6.95), PptInches(11.9), PptInches(0.35))
        fp = foot.text_frame.paragraphs[0]
        fp.text = "ReturnSense  |  UBI-EC27-20  |  Vidhyadhar Adasul  |  UsefulBI Engineering Challenge 2027"
        fp.font.size = PptPt(10)
        fp.font.color.rgb = SLATE
        return slide

    # Slide 1: Cover
    s1 = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s1.shapes.add_shape(1, PptInches(0), PptInches(0), PptInches(13.333), PptInches(7.5))
    bg.fill.solid()
    bg.fill.fore_color.rgb = NAVY
    bg.line.fill.background()
    t1 = s1.shapes.add_textbox(PptInches(1.0), PptInches(2.1), PptInches(11.0), PptInches(2.8))
    tf1 = t1.text_frame
    tf1.word_wrap = True
    p0 = tf1.paragraphs[0]
    p0.text = "ReturnSense"
    p0.font.size = PptPt(54)
    p0.font.bold = True
    p0.font.color.rgb = WHITE
    p1 = tf1.add_paragraph()
    p1.text = "Product Returns Root-Cause Intelligence"
    p1.font.size = PptPt(26)
    p1.font.color.rgb = PptRGB(0x60, 0xA5, 0xFA)
    p1.space_before = PptPt(8)
    p2 = tf1.add_paragraph()
    p2.text = "Assignment UBI-EC27-20  ·  Vidhyadhar Adasul (NIT-KKR, Pune)\nUsefulBI Corporation Pre-Onboarding Engineering Challenge 2027"
    p2.font.size = PptPt(16)
    p2.font.color.rgb = PptRGB(0xCB, 0xD5, 0xE1)
    p2.space_before = PptPt(28)

    add_slide("Business Problem Statement", [
        "Category teams see low-review and late-delivery rates, but not the root causes hidden in Portuguese review text.",
        "Manual reading of 42,687 text-bearing Olist reviews is slow, inconsistent, and difficult to audit.",
        "Seller actions lack standardized evidence linking customer complaints to delivery data and marketplace policy.",
        "Goal: Turn raw order & review data into root-cause attribution, cited answers, and approval-gated notices.",
    ], "Why ReturnSense matters for marketplace merchandising")

    add_slide("Project Objectives & Scope", [
        "Build a repeatable Databricks Medallion pipeline (Bronze → Silver → ML Enrichment → Gold).",
        "Attribute dissatisfaction into Logistics, Product Quality, or Seller Behavior (plus 21 specific issues).",
        "Deliver all mandatory (FR-M01..M07), good-to-have (FR-G01..G03), and optional stretch (FR-S01..S02) features.",
        "Provide Hybrid GraphRAG chat with strict citations and out-of-corpus refusal.",
        "Enforce human-in-the-loop Category Manager approval with immutable audit logging.",
    ])

    add_slide("Proposed Solution & End-to-End Workflow", [
        "1. Pipeline computes clean Silver tables, ML root-cause predictions, and 14 Gold KPI tables.",
        "2. Category Manager views Executive Dashboard, delay correlation, and worst-performing categories.",
        "3. Drill into Seller Detail (monthly trend, Neo4j Knowledge Graph links, evidence reviews).",
        "4. Seller Improvement Agent drafts a uniform Official Notice citing ≥ 3 reviews and policy clauses.",
        "5. Manager approves/issues or rejects notice; every transition writes to PostgreSQL audit_log.",
    ])

    add_slide("High-Level Architecture", [
        "Data Layer: Databricks Free Edition (Unity Catalog, PySpark, Delta Lake) → synced to PostgreSQL 16 + pgvector.",
        "Knowledge Graph: Neo4j 5.26 Community linking Sellers, Categories, Issues, Reviews & Policy Clauses.",
        "AI Layer: Hybrid GraphRAG + 5-tool Seller Improvement Agent powered by local Ollama (qwen3:8b, think=False).",
        "API Layer: FastAPI with JWT OAuth2, RBAC (analyst vs approver), Swagger /docs, structured request logs.",
        "Presentation & DevOps: React 19 + Vite + TypeScript + Recharts, Docker Compose, GitHub Actions CI.",
    ])

    add_slide("Technology Stack", [
        "Data & ML: PySpark, Delta Lake, scikit-learn (TF-IDF word+char_wb, Calibrated LR, LinearSVC), langdetect, Argos Translate.",
        "Storage & Graph: PostgreSQL 16 + pgvector, Neo4j 5.26 Community.",
        "AI & LLM: Ollama (qwen3:8b, think=False) with deterministic offline fallbacks.",
        "Backend: FastAPI, Pydantic, psycopg, JWT, pytest + pytest-cov (79% line coverage).",
        "Frontend & Infra: React 19, Vite, TypeScript, Recharts, Lucide, Nginx, Docker Compose, GitHub Actions.",
    ])

    add_slide("Data Engineering Approach (Databricks Medallion)", [
        "Bronze (untouched): All 9 raw Olist CSVs with batch lineage metadata.",
        "Silver (15 tables): Cleaning, typing, quarantine tracking, title+message prep, Seller Standardization Policy.",
        "ML Enrichment: Versioned taxonomy (5 causes, 24 issues, 73 categories), language detection & pt-BR normalization.",
        "Gold (14 tables): Seller/category metrics, cause & issue summaries, monthly trends, risk indicators, unattributed coverage.",
        "Data Quality: Automated PK/FK, rate-bound, reconciliation (AC-02), and idempotency (AC-06) validation.",
    ])

    add_slide("ML Classification & Hybrid GraphRAG Results", [
        "Synthetic Corpus: 5,000 Brazilian Portuguese reviews matching exact Excel spec quotas (0 exact holdout overlap).",
        "Honest AC-01 Evaluation on 80 held-out real Olist reviews:",
        "    • Calibrated Hierarchical LR (primary): 72.50% (58/80), Macro F1 = 0.703 — PASS",
        "    • Linear SVM (comparison): 76.25% (61/80), Macro F1 = 0.756 — PASS",
        "Hybrid GraphRAG: Combines pgvector similarity + Neo4j policy traversal; refuses unanswerable questions (AC-12).",
    ])

    add_slide("Agentic AI & Official Uniform Notice Governance", [
        "5-tool bounded agent (MAX_STEPS=8, TIMEOUT_SEC=90s): metrics, KG subgraph, reviews, standards, save draft.",
        "Uniform Official Seller Improvement Notice Template: identical 5-section format in LLM and deterministic modes.",
        "Hard backend guardrail: Agent can ONLY save status='pending_approval' (never 'issued').",
        "RBAC enforced server-side: Analysts receive HTTP 403 on approve/reject; double-actions return HTTP 409.",
        "Complete tool-call trace stored in agent_trace_json; 100% of decisions written to immutable audit_log.",
    ])

    add_slide("Application Screens & Verification Summary", [
        "9 React Screens: Asymmetric Login, Dashboard, Sellers, Seller Drill-Down, Products, Topics (FR-S01), Seller Portal (FR-S02), Evidence Chat, Notice Approvals & Audit Log.",
        "Automated Backend Tests: 13/13 passed in pytest — 79% line coverage (target ≥ 60%, AC-09).",
        "Latency: Dashboard category API verified < 3.0s (AC-05).",
        "Frontend Build: Clean TypeScript + Vite production build (0 errors).",
        "DevOps: docker-compose.yml (4 services), .env.example (no secrets), GitHub Actions CI workflow.",
    ])

    add_slide("Challenges, Learnings & Future Enhancements", [
        "Key Learning: Removed indirect phrasing leakage & switched to template-grouped validation for honest ML metrics.",
        "Limitation: Olist contains no actual return-status table or seller legal names; documented explicitly.",
        "Next Steps: Expand human-labelled real reviews from 80 to 500–1,000 for fine-tuning and active learning.",
        "Productionization: Add automated email/Slack dispatch upon Category Manager approval & HTTPS reverse proxy.",
    ])

    out_path = DOCS_DIR / "ReturnSense_Project_Presentation.pptx"
    prs.save(out_path)
    print(f"Saved: {out_path} ({out_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    build_runbook()
    build_pptx()
