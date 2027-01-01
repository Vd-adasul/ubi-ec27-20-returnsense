# ReturnSense — Product Returns Root-Cause Intelligence

**Assignment ID:** `UBI-EC27-20` · **Candidate:** Vidhyadhar Adasul (NIT-KKR, Pune)  
**Programme:** UsefulBI Corporation Pre-Onboarding Engineering Challenge 2027

ReturnSense analyzes the Olist Brazilian E-Commerce dataset across orders, delivery performance, and Portuguese customer reviews to attribute dissatisfaction to **Logistics**, **Product Quality**, or **Seller Behavior** — with **Hybrid GraphRAG** (PostgreSQL `pgvector` + Neo4j Knowledge Graph), a tool-calling **Seller Improvement Agent**, and mandatory **Category Manager approval** backed by an immutable audit trail.

---

## Architecture Overview

- **Data Engineering (Databricks Free Edition — Unity Catalog + Delta):** `Bronze → Silver (+ Seller Standardization) → ML Enrichment (TF-IDF + Calibrated Hierarchical LR) → Gold (14 tables) → Final Validation` in `pipelines/databricks/`.
- **Operational Data & Vector Store:** PostgreSQL 16 + `pgvector` (sellers, products, order_metrics, review_causes, category_metrics, summaries, notices, users, audit_log, RAG embeddings).
- **Knowledge Graph:** Neo4j 5.26 Community (multi-hop graph linking sellers, categories, issues, reviews, and Seller Standards Policy clauses).
- **AI Layer:** Hybrid GraphRAG (`/chat`) + tool-calling Seller Improvement Agent (`/notices/{seller_id}/draft`) using local Ollama (`qwen3:8b`, `think=False`) with full deterministic fallbacks when offline. Notice drafts use a **uniform Official Seller Improvement Notice Template**.
- **Backend API:** FastAPI + JWT OAuth2 + Role-Based Access Control (`analyst` vs `approver`) + OpenAPI/Swagger at `/docs`.
- **Frontend UI:** React 19 + Vite + TypeScript + Recharts + Lucide icons (`frontend/`).

---

## Feature Coverage

| Category | ID | Feature | Status |
|---|---|---|---|
| Mandatory | FR-M01 | Ingest Olist orders, items, sellers, products, reviews | Complete |
| Mandatory | FR-M02 | Classify Portuguese reviews into root causes | Complete |
| Mandatory | FR-M03 | Gold metrics: low-review, late-delivery, cause mix | Complete |
| Mandatory | FR-M04 | Dashboard + Seller & Product drill-down | Complete |
| Mandatory | FR-M05 | Hybrid GraphRAG over reviews & seller standards policy | Complete |
| Mandatory | FR-M06 | Seller Improvement Agent drafting uniform notices | Complete |
| Mandatory | FR-M07 | Category Manager approval gate + audit log | Complete |
| Good-to-Have | FR-G01 | Delivery delay days vs review score correlation | Complete |
| Good-to-Have | FR-G02 | Monthly seller performance trend chart | Complete |
| Good-to-Have | FR-G03 | Category benchmark vs marketplace average | Complete |
| Optional Stretch | FR-S01 | Review topic clusters (`/topics` + `/metrics/topics`) | Complete |
| Optional Stretch | FR-S02 | Seller self-service scorecard (`/seller-portal`) | Complete |

---

## Dataset Attribution

- **Dataset:** Brazilian E-Commerce Public Dataset by Olist (`olistbr/brazilian-ecommerce`)
- **Source:** https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
- **Licence:** CC BY-NC-SA 4.0 (public anonymized e-commerce dataset; no PII).
- **Volume:** ~99,441 orders, 112,650 order items, 99,224 reviews (42,687 with title or message), 3,095 sellers, 32,951 products across 73 categories.
- **Note:** Raw CSVs are excluded from Git via `.gitignore`. Upload them to `/Volumes/returnsense/raw/olist_raw/` when running Databricks notebooks.

---

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env` and set local passwords / JWT secret:
   ```bash
   cp .env.example .env
   ```
2. Start the full stack (PostgreSQL + pgvector, Neo4j, FastAPI backend, React frontend):
   ```bash
   docker compose up --build -d
   ```
3. Access the services:
   - **Frontend UI:** http://localhost:5173
   - **FastAPI Swagger Docs:** http://localhost:8000/docs
   - **Health Check:** http://localhost:8000/health
   - **Neo4j Browser:** http://localhost:7474

### Demo Accounts (RBAC)
| Role | Email | Password | Capabilities |
|---|---|---|---|
| Quality Analyst | `analyst@returnsense.local` | `analyst123` | View analytics, RAG chat, draft notices (cannot approve/reject: HTTP 403) |
| Category Manager (Approver) | `manager@returnsense.local` | `manager123` | All analyst actions + Approve/Issue & Reject notices + audit trail |

---

## Local Development & Verification

### Backend Tests (with coverage)
```bash
pytest tests/test_backend_api.py --cov=backend --cov=ai --cov-report=term-missing -v
```
- Latest run: **13 passed**, **79% line coverage** (exceeds AC-09 ≥ 60%).

### Frontend Production Build
```bash
cd frontend
npm install
npm run build
```

### Databricks Pipeline Run Order
Run notebooks in `pipelines/databricks/` sequentially:
`00_gemini_ingest_bronze.py` → `01_gemini_build_silver.py` → `02_gemini_silver_data_quality.py` → `03_gemini_ml_prepare_reviews.py` → `04_gemini_ml_datasets_and_labels.py` → `05_gemini_ml_train_and_enrich.py` → `06_gemini_build_gold.py` → `07_gemini_final_validation.py`.

---

## Measured Results Summary

- **AC-01 (Cause classification on 80 held-out real Olist reviews, honest zero-leakage synthetic training):**
  - Calibrated Hierarchical Logistic Regression (primary): **72.50% (58/80)**, Macro F1 **0.703** — **PASS** (≥ 70%)
  - Linear SVM (comparison): **76.25% (61/80)**, Macro F1 **0.756** — **PASS**
  - Template-grouped synthetic val accuracy: **91.46%** (primary LR)
- **AC-04 / AC-11 (RBAC & Audit):** Unauthenticated → HTTP `401`; Analyst approve/reject → HTTP `403`; Approver approve/reject → HTTP `200` + immutable `audit_log` entry; double-action → HTTP `409`.
- **AC-05 (Dashboard latency):** Verified `< 3.0s` in automated tests.
- **AC-09 (Test coverage):** **79%** line coverage across `backend` and `ai`.

---

## Repository Structure

```text
ubi-ec27-20-returnsense/
├── ai/                  # Hybrid GraphRAG, Neo4j KG service, Seller Improvement Agent, Ollama client
├── backend/             # FastAPI app, routers (auth, metrics, kg, chat, notices), Dockerfile
├── docs/                # Policy JSON/MD, RAG eval report, Technical Runbook (.docx), Presentation (.pptx)
├── frontend/            # React 19 + Vite + TypeScript SPA, Dockerfile, nginx.conf
├── infra/               # PostgreSQL 16 + pgvector init.sql schema
├── pipelines/           # Databricks notebooks (00..07) + local sync_data.py
├── tests/               # pytest backend API & acceptance-criteria suite
├── .github/workflows/   # GitHub Actions CI (lint, build, docker config)
├── docker-compose.yml   # Full-stack local orchestration
└── .env.example         # Environment configuration template (no secrets)
```
