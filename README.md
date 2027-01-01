# ReturnSense: Product Returns Root-Cause Intelligence

> UsefulBI Pre-Onboarding Engineering Challenge 2027 · Assignment ID: `UBI-EC27-20` · Candidate: **Vidhyadhar Adasul** (NIT-KKR, Pune)

## 1. Overview

Category teams see high return and low-review rates without knowing whether dissatisfaction is driven by **logistics**, **product quality**, or **seller behavior**, because reasons are buried inside Portuguese review comments. **ReturnSense** turns Olist order, delivery, and review data into attributed root-cause analytics, a **Hybrid GraphRAG** evidence assistant with citations, and a tool-calling **Seller Improvement Agent** that drafts formal improvement notices behind mandatory **Category Manager approval** and an immutable audit log.

## 2. Architecture

![ReturnSense Three-Tier Architecture](docs/architecture.png)

| Tier | Technology | Folder |
|---|---|---|
| Presentation | React 19, Vite, TypeScript, Recharts, Lucide ("Case File" UI) | `frontend/` |
| Application | FastAPI, PostgreSQL 16 (`pgvector`), Neo4j 5.26, JWT OAuth2 | `backend/`, `infra/` |
| Data & AI | Databricks Delta (PySpark / Spark SQL), pandas/Parquet sync, Ollama (`qwen3:8b`, `think=False`), `paraphrase-multilingual-MiniLM-L12-v2`, tool-calling agent | `pipelines/`, `ai/` |
| DevOps | Docker, Docker Compose (5 services), GitHub Actions CI, `ruff`, `pytest` | `.github/workflows/`, `docker-compose.yml` |

## 3. Features

### Must-have (Mandatory)
- [x] **FR-M01** – Ingest Olist orders, items, sellers, products, and reviews (`pipelines/databricks/00_gemini_ingest_bronze.py`)
- [x] **FR-M02** – Classify Portuguese review comments into root-cause categories & specific issues (`03..05_gemini_ml_*.py`)
- [x] **FR-M03** – Gold metrics: low-review rate, late delivery rate, and cause mix by category and seller (`06_gemini_build_gold.py`)
- [x] **FR-M04** – Dashboard with drill-down to sellers and products (`/dashboard`, `/sellers`, `/products`)
- [x] **FR-M05** – Hybrid GraphRAG over review comments and Seller Standards Policy (`POST /chat`, `/chat`)
- [x] **FR-M06** – Tool-calling Seller Improvement Agent drafting uniform notices (`POST /notices/{seller_id}/draft`)
- [x] **FR-M07** – Category Manager approval gate before a notice is `issued` + immutable `audit_log` (`/notices`)

### Good-to-have
- [x] **FR-G01** – Correlation of delivery delay days with review score (`GET /metrics/delay-correlation`)
- [x] **FR-G02** – Monthly seller performance trend (`GET /sellers/{id}/trend`)
- [x] **FR-G03** – Category benchmark vs marketplace average (`GET /metrics/categories/{name}/benchmark`)

### Optional Stretch Goals
- [x] **FR-S01** – Review topic clusters & TF-IDF explanation tokens (`GET /metrics/topics`, `/topics`)
- [x] **FR-S02** – Seller self-service scorecard & remediation checklist (`GET /sellers/{id}/self-service`, `/seller-portal`)

## 4. Datasets

| Dataset | Source URL | Licence | Downloaded on | Volume |
|---|---|---|---|---|
| Brazilian E-Commerce Public Dataset by Olist | https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce | CC BY-NC-SA 4.0 (anonymised, no PII) | Dec 2026 | ~99,441 orders, 112,650 items, 99,224 reviews (42,687 with text), 3,095 sellers, 32,951 products, 73 categories |
| ReturnSense Seller Standards Policy | `docs/seller_standards_policy.json` & `.md` | Project-authored | Dec 2026 | 14 policy clauses across `POL-LOG`, `POL-PQ`, `POL-SB`, `POL-GOV` |

Raw CSVs and large Parquet caches are excluded from Git via `.gitignore`.
ML training data is generated reproducibly inside Databricks notebook `04_gemini_ml_datasets_and_labels.py` (5,000 synthetic rows, 80 held-out labelled real Olist reviews).

## 5. Prerequisites

- Docker and Docker Compose (with 8 GB+ RAM recommended)
- Local Python 3.12+ (for local tests / lint) and Node 22+ (for frontend dev)
- Optional: Ollama with `qwen3:8b` (`ollama pull qwen3:8b`) — deterministic fallbacks work fully offline
- Optional: Databricks Free Edition workspace for re-running the Medallion notebooks (local Parquet cache sync works without credentials)

## 6. Configuration

Copy `.env.example` to `.env` and set local values. **Never commit `.env`.**

| Variable | Purpose |
|---|---|
| `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | PostgreSQL 16 + `pgvector` connection |
| `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` | Neo4j 5.26 Knowledge Graph connection |
| `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_EXPIRE_MINUTES` | JWT signing and token TTL |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_THINK` | Local LLM runtime (`qwen3:8b`, `think=false` by default) |
| `DATABRICKS_HOST`, `DATABRICKS_HTTP_PATH`, `DATABRICKS_TOKEN` | Optional live Databricks SQL Warehouse sync |
| `VITE_API_BASE_URL` | Frontend API base URL (never hard-coded) |

## 7. Run Locally

```bash
cp .env.example .env
docker compose up --build -d
```

- **Frontend UI (Case File SPA):** http://localhost:5173
- **FastAPI Swagger UI:** http://localhost:8000/docs
- **Health Check:** http://localhost:8000/health
- **Neo4j Browser:** http://localhost:7474

To re-run the idempotent data sync manually:
```bash
docker compose run --rm pipeline
```

### Demo Accounts (RBAC)

| Role | Email | Password | Permissions |
|---|---|---|---|
| Category Manager (`approver`) | `manager@returnsense.local` | `manager123` | Full access + Approve / Reject notices |
| Seller Quality Analyst (`analyst`) | `analyst@returnsense.local` | `analyst123` | Read dashboards, Evidence Chat, draft notices (approve/reject returns HTTP `403`) |

## 8. Tests and CI

```bash
# Offline unit tests + AC-09 coverage gate (>= 60%)
python -m pytest tests/test_unit_ci.py --cov=backend --cov-report=term-missing --cov-fail-under=60

# Full live-DB integration suite (requires running Postgres + Neo4j)
python -m pytest tests/test_backend_api.py -v

# Lint check
ruff check backend ai tests

# Frontend type-check & production build
cd frontend && npm run build
```

- **Measured offline CI result:** `12 passed`, **`81.00%` backend line coverage** (exceeds AC-09 ≥ 60%).
- **Ruff lint:** `All checks passed!` (0 errors).
- **CI Workflow:** `.github/workflows/ci.yml` runs `ruff`, `py_compile`, `pytest` coverage gate, Vite production build, and Docker image builds (`pipeline`, `backend`, `frontend`) on every push and pull request.

## 9. Deployment

- **Local clean-clone deployment (accepted primary target):** `cp .env.example .env && docker compose up --build -d`. All 5 services (`postgres`, `neo4j`, `pipeline`, `backend`, `frontend`) start from scratch; `infra/init.sql` initializes the schema and `pipeline` syncs data idempotently.
- **Databricks pipeline re-execution:** Import `pipelines/databricks/00..07*.py` into Databricks Free Edition, upload Olist CSVs to `/Volumes/returnsense/raw/olist_raw/`, and execute sequentially.
- **Optional cloud deployment:** Deploy `frontend/` build behind Nginx/CDN, `backend/` container on a container service with managed PostgreSQL (`pgvector`), and configure all secrets via environment variables.

## 10. RAG Evaluation Results (`AC-12`)

Measured via `ai/rag/eval_rag.py` over `ai/rag/eval_questions.json` (report stored in `docs/rag_evaluation_report.json`):

| Metric | Result |
|---|---|
| Questions (unanswerable) | **16 (4 unanswerable)** |
| Retrieval hit rate @5 | **100.0% (12 / 12)** |
| Unanswerable refusal rate | **100.0% (4 / 4 declined)** |
| AC-12 Gate | **PASS** |

Additional measured ML benchmark (`AC-01`, 80 held-out real Olist reviews, zero-leakage synthetic training):
- Calibrated Hierarchical Logistic Regression (primary): **72.50% (58/80)**, Macro F1 **0.703** — **PASS** (≥ 70%)
- Linear SVM (comparison): **76.25% (61/80)**, Macro F1 **0.756** — **PASS**

## 11. Screenshots

| Login (Case File split) | Dashboard (Desktop 1280px) |
|---|---|
| ![Login](docs/screenshots/01_login.png) | ![Dashboard](docs/screenshots/02_dashboard.png) |

| Seller Drill-down & KG | Evidence Chat |
|---|---|
| ![Sellers](docs/screenshots/03_sellers.png) | ![Evidence Chat](docs/screenshots/04_chat.png) |

| Notice Approval Letter | Mobile Dashboard (375px) |
|---|---|
| ![Notices](docs/screenshots/05_notices.png) | ![Mobile Dashboard](docs/screenshots/06_mobile_dashboard.png) |

## 12. Acknowledgements and AI Assistance

- **Dataset:** Brazilian E-Commerce Public Dataset by Olist (Kaggle, CC BY-NC-SA 4.0).
- **Open-source libraries & runtimes:** React, Vite, TypeScript, Recharts, Lucide, FastAPI, Pydantic, PostgreSQL, `pgvector`, Neo4j, scikit-learn, sentence-transformers (`paraphrase-multilingual-MiniLM-L12-v2`), Ollama (`qwen3:8b`), PySpark / Delta Lake.
- **AI coding assistance disclosure (per Student Guidelines §4):** Google Antigravity / Gemini coding assistants were used to scaffold and refine the Case File React UI, the structured `NoticeLetter` parser, the offline CI unit test suite (`tests/test_unit_ci.py`), the `pipelines/Dockerfile` runner, the Ollama `chat_with_tools` agent loop, and submission documentation generation scripts. All code, tests, metrics, and architectural choices were reviewed and verified locally.

## 13. Known Limitations

- **Simulated enforcement:** Notice issuance and seller suspension are simulated governance workflow states inside PostgreSQL (`notices` + `audit_log`); no external emails are dispatched.
- **2-role authentication:** Database RBAC supports `analyst` and `approver` login accounts. The Seller Self-Service view (`/seller-portal`) previews a partner scorecard for any `seller_id` using an authenticated session rather than a separate per-seller login.
- **Offline fallback prose:** When Ollama is unavailable, the RAG assistant and Seller Improvement Agent return grounded deterministic templates with verified citations rather than free-form generated prose.
- **Static historical dataset:** The Olist dataset covers historical Brazilian e-commerce orders (2016–2018); live streaming ingestion is out of scope.
- **Cross-service health latency:** `GET /health` probes Ollama synchronously with a 3s timeout, so response time reflects local Ollama availability.

---

For the complete submission checklist, `AC-01`–`AC-14` verification matrix, 15-minute live demo script, and reviewer Q&A prep, see [docs/SUBMISSION_GUIDE.md](docs/SUBMISSION_GUIDE.md).
