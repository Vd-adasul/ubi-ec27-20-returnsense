# ReturnSense — Submission & Live Demo Guide

**Assignment ID:** `UBI-EC27-20` · **Candidate:** Vidhyadhar Adasul (NIT-KKR, Pune)  
**Programme:** UsefulBI Corporation Pre-Onboarding Engineering Challenge 2027  
**Submission Deadline:** 2nd January 2027  
**Repository:** https://github.com/Vd-adasul/ubi-ec27-20-returnsense

---

## 1. Final 3-Deliverable Submission Checklist

Verify each deliverable before submitting to UsefulBI:

### Deliverable 1 — Source Code (GitHub Repository)
- [x] Repo URL: `https://github.com/Vd-adasul/ubi-ec27-20-returnsense`
- [x] Make sure repo is **public** (with no secrets) OR invite assigned UsefulBI reviewers if private.
- [x] Clean folder structure: `frontend/`, `backend/`, `pipelines/`, `ai/`, `infra/`, `docs/`, `tests/`, `.github/workflows/`.
- [x] `.env.example` committed with dummy values only; `.env` ignored in `.gitignore`.
- [x] `Dockerfile` per service (`backend/Dockerfile`, `frontend/Dockerfile`, `pipelines/Dockerfile`) and `docker-compose.yml` with all 5 services (`postgres`, `neo4j`, `pipeline`, `backend`, `frontend`).
- [x] GitHub Actions CI (`.github/workflows/ci.yml`) passing on final commit (check the **Actions** tab on GitHub for green checks).
- [x] `README.md` complete with all 13 template sections, `docs/architecture.png`, and `docs/screenshots/*.png`.
- [x] Significant AI assistance disclosed in `README.md` §12 (per `Student_Guidelines.pdf` §4).

### Deliverable 2 — Project Presentation (`.pptx`, 8–12 slides)
- [x] File: `docs/ReturnSense_Project_Presentation.pptx` (12 slides matching `Project_Presentation_Template.pptx`).
- [x] Includes real architecture diagram (`Slide 5`) and real Case File UI screenshots (`Slide 9`).
- [x] Clearly separates **Measured** metrics vs **Estimated** business impact (`Slide 10`).

### Deliverable 3 — Technical Runbook (`.docx`)
- [x] File: `docs/ReturnSense_Technical_Runbook.docx` (all 18 required sections matching `Technical_Runbook_Template.docx`).
- [x] Includes embedded architecture diagram, 3 ADRs, full DB schema, API table, Medallion pipeline design, RAG evaluation (`16` questions / `4` unanswerable), agent tool-calling loop, security/RBAC, troubleshooting table, and `AC-01`–`AC-14` verification table.

---

## 2. Acceptance Criteria (`AC-01`–`AC-14`) Quick Verification

| ID | Criterion | Verified Result / How to Prove |
|---|---|---|
| **AC-01** | ≥ 70% cause agreement on 80 labelled reviews | Primary Calibrated Hierarchical LR: **72.50% (58/80)**, Macro F1 **0.703**; Linear SVM: **76.25% (61/80)** |
| **AC-02** | Gold metrics reconcile to raw counts (0 diff) | Verified in `pipelines/databricks/07_gemini_final_validation.py` |
| **AC-03** | Notices cite ≥ 3 reviews | Enforced in `ai/agent/seller_agent.py` (`limit=6`, unit-tested in `test_unit_ci.py`) |
| **AC-04** | HTTP 403 for non-approver + 100% `audit_log` | Verified in `tests/test_unit_ci.py::test_notices_rbac_approve_reject_and_audit` and live UI |
| **AC-05** | Dashboard under 3 seconds | `X-Response-Time-Ms` header logged on every FastAPI response; verified `< 3s` in `test_backend_api.py` |
| **AC-06** | Pipeline re-run produces 0 duplicates | Idempotent overwrite/upsert verified in `06_gemini_build_gold.py` & `pipelines/sync_data.py` |
| **AC-07** | `docker compose up` from clean clone | `cp .env.example .env && docker compose up --build -d` (`docker compose config -q` passed) |
| **AC-08** | GitHub Actions CI green on final commit | `ruff check`, `py_compile`, `pytest` coverage gate, Vite build, 3 Docker image builds |
| **AC-09** | Backend coverage ≥ 60% | **`81.00%`** backend line coverage (`12 passed` in `tests/test_unit_ci.py`) |
| **AC-10** | Swagger UI `/docs` lists all endpoints | Verified at `http://localhost:8000/docs` |
| **AC-11** | 401 unauthenticated / 403 wrong role | Verified in `test_unit_ci.py` & live API |
| **AC-12** | ≥ 15 RAG Qs (≥ 3 unanswerable), all declined | **16 Qs (4 unanswerable)**: **100% hit rate (12/12)**, **100% refusal rate (4/4)** in `docs/rag_evaluation_report.json` |
| **AC-13** | Each agent run stores viewable tool trace | Stored in `notices.agent_trace_json`, viewable under **"How this was drafted"** on `/notices/:id` |
| **AC-14** | No secrets in Git history | `.env` ignored; `.env.example` contains dummy placeholders only |

### One-shot local proof commands
```powershell
cd c:\UsefulBI\assignment\ubi-ec27-20-returnsense
# 1. Lint
..\.venv\Scripts\python.exe -m ruff check backend ai tests
# 2. Offline CI unit tests + coverage
..\.venv\Scripts\python.exe -m pytest tests/test_unit_ci.py --cov=backend --cov-report=term-missing --cov-fail-under=60
# 3. Validate Docker Compose
docker compose config -q
# 4. Verify no secrets tracked
git ls-files | Select-String -Pattern "^\.env$"
```

---

## 3. 15-Minute Live Demo Script

Keep two browser tabs ready: **App** (`http://localhost:5173`) and **Swagger** (`http://localhost:8000/docs`).

| Time | Screen / Action | What to Say / Highlight |
|---|---|---|
| **0:00–1:30** | **Problem & Architecture** (`Slide 2–5` or `README.md`) | Restate the business problem: Portuguese review text hides root causes of poor ratings. Walk through the 3 tiers: Databricks Medallion → PostgreSQL `pgvector` + Neo4j KG → React 19 Case File SPA. |
| **1:30–3:00** | **Login as Analyst** (`analyst@returnsense.local` / `analyst123`) | Point out the split Case File login with static stamp watermark, OAuth2 `POST /auth/token` + `GET /auth/me` role check, and wrong-password inline error. |
| **3:00–5:00** | **Dashboard (`/dashboard`)** | Show the hero KPIs (`low_review_rate`, `late_delivery_rate`), cause-mix arc draw-in, clicking a cause legend chip to filter categories, expanding the **Data quality** strip, expanding a category row to reveal its **marketplace benchmark** bars (`FR-G03`), and the **delay-correlation** chart (`FR-G01`). |
| **5:00–7:00** | **Sellers Drill-down (`/sellers`)** | Filter by `Attention`, click a flagged seller (e.g. `2a1348e9addc1af5aaa619b1a3679d6b`). Show the segmented cause bar + animated SVG connector thread to `EvidenceChip` items, monthly trend (`FR-G02`), and interactive **Neo4j Knowledge Graph** (click a review node to scroll straight to its evidence). |
| **7:00–8:30** | **Products, Topics & Seller Portal** | Briefly open `/products` (`FR-M04`), `/topics` (`FR-S01` TF-IDF clusters), and `/seller-portal/2a1348e9addc1af5aaa619b1a3679d6b` (`FR-S02` partner scorecard & checklist). |
| **8:30–10:30** | **Evidence Chat (`/chat`)** | Ask 1 grounded question (*"What standard applies to late shipping?"*) → show cited `EvidenceChip`s and **"Grounded"** label. Then ask 1 unanswerable question (*"What is the weather forecast in Mumbai tomorrow?"*) → show explicit refusal with `--attention` border (`AC-12`). |
| **10:30–12:00** | **Draft Notice & Analyst 403 Check (`/notices`)** | Show a notice rendered via `NoticeLetter` (formatted official letter, `View raw`, `Copy`, cited evidence chips, **"How this was drafted"** agent tool trace for `AC-13`). Note the sticky approval bar says *"Only approvers can issue or reject notices"* for `analyst`. |
| **12:00–13:30** | **Switch to Approver** (`manager@returnsense.local` / `manager123`) | Approve a `pending_approval` notice → trigger the rotating **`ISSUED`** stamp animation and live audit excerpt update. Open the **Audit ledger** tab to show the immutable timestamped entry (`AC-04`). |
| **13:30–15:00** | **Swagger, CI & Closing** | Flash `http://localhost:8000/docs` (`AC-10`), GitHub Actions green status (`AC-08`/`AC-09`), and summarize measured impact (`72.5%` LR / `76.25%` SVM, `100%` RAG hit/refusal, `81%` backend coverage) vs estimated operational benefit. |

---

## 4. Likely Reviewer Questions & Concise Answers

- **Why synthetic training data instead of training on the 80 real Olist reviews?**  
  To prevent data leakage (`AC-01`). All 80 human-labelled real Olist reviews are strictly held out as the evaluation test set; training used 5,000 zero-leakage synthetic Portuguese/English reviews, reaching `72.50%` (LR) and `76.25%` (SVM).
- **Why combine PostgreSQL `pgvector` with Neo4j?**  
  `pgvector` handles semantic similarity over multilingual review/policy chunks, while Neo4j handles deterministic multi-hop traversals (`Seller → Issue → Review → PolicyClause`) so every notice and diagnosis cites exact graph-linked policy rules.
- **How does the agent prevent runaway loops and unauthorized issuance?**  
  `SellerImprovementAgent.run()` caps iterations with `MAX_STEPS=8` and `TIMEOUT_SEC=90.0`, uses an Ollama `chat_with_tools` loop with deterministic backfill/fallback, and **hard-codes `status='pending_approval'`** inside `tool_save_notice_draft()`. Only `approver` JWTs can call `/notices/{id}/approve` or `/reject` (server returns HTTP `403` otherwise).
- **Why does the app still work if Ollama is offline?**  
  Both `RAGService` and `SellerImprovementAgent` detect Ollama availability cleanly and fall back to grounded deterministic synthesis over the exact retrieved citations and Gold metrics — zero paid API keys required.
- **How did you design the frontend?**  
  Using a focused "Case File" design system (`tokens.css` with 7 semantic tokens, zero literal hex colors outside tokens, Fraunces + IBM Plex Sans + IBM Plex Mono, shared `EvidenceChip` across Sellers/Chat/Notices, responsive at `375px` and `1280px`, and `prefers-reduced-motion` support).

---

## 5. Final Pre-Submit Check on GitHub

1. Open [https://github.com/Vd-adasul/ubi-ec27-20-returnsense/actions](https://github.com/Vd-adasul/ubi-ec27-20-returnsense/actions) and confirm all 3 CI jobs (`backend-lint-and-test`, `frontend-build`, `docker-build-check`) are **green**.
2. Upload `docs/ReturnSense_Project_Presentation.pptx` and `docs/ReturnSense_Technical_Runbook.docx` to the UsefulBI submission portal alongside your GitHub repository link.
