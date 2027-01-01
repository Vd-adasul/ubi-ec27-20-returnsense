-- ============================================================
-- ReturnSense — PostgreSQL 16 + pgvector Initialization Schema
-- Core required tables: sellers, products, order_metrics,
-- review_causes, notices, users, audit_log + analytics/RAG
-- ============================================================

CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Users (RBAC: analyst | approver)
CREATE TABLE IF NOT EXISTS users (
    user_id         SERIAL PRIMARY KEY,
    email           VARCHAR(255) UNIQUE NOT NULL,
    full_name       VARCHAR(255) NOT NULL,
    password_hash   TEXT NOT NULL,
    role            VARCHAR(32) NOT NULL CHECK (role IN ('analyst', 'approver')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Sellers (Gold seller_metrics + Silver standardization + Risk indicators)
CREATE TABLE IF NOT EXISTS sellers (
    seller_id                       VARCHAR(64) PRIMARY KEY,
    canonical_city                  VARCHAR(255),
    canonical_state                 VARCHAR(8),
    canonical_zip_code              VARCHAR(10),
    latitude                        DOUBLE PRECISION,
    longitude                       DOUBLE PRECISION,
    geolocation_match_status        VARCHAR(64),
    total_orders                    INTEGER NOT NULL DEFAULT 0 CHECK (total_orders >= 0),
    total_order_items               INTEGER NOT NULL DEFAULT 0 CHECK (total_order_items >= 0),
    unique_products_sold            INTEGER NOT NULL DEFAULT 0 CHECK (unique_products_sold >= 0),
    total_item_value                NUMERIC(14, 2) DEFAULT 0,
    total_freight_value             NUMERIC(14, 2) DEFAULT 0,
    freight_to_item_value_ratio     NUMERIC(10, 4),
    review_count                    INTEGER NOT NULL DEFAULT 0 CHECK (review_count >= 0),
    scored_review_count             INTEGER NOT NULL DEFAULT 0 CHECK (scored_review_count >= 0),
    avg_review_score                NUMERIC(5, 3),
    low_review_count                INTEGER NOT NULL DEFAULT 0 CHECK (low_review_count >= 0),
    low_review_rate                 NUMERIC(8, 5) CHECK (low_review_rate IS NULL OR (low_review_rate >= 0 AND low_review_rate <= 1)),
    eligible_delivered_orders       INTEGER NOT NULL DEFAULT 0 CHECK (eligible_delivered_orders >= 0),
    late_orders                     INTEGER NOT NULL DEFAULT 0 CHECK (late_orders >= 0),
    late_delivery_rate              NUMERIC(8, 5) CHECK (late_delivery_rate IS NULL OR (late_delivery_rate >= 0 AND late_delivery_rate <= 1)),
    avg_delivery_variance_days      NUMERIC(10, 2),
    logistics_complaint_count       INTEGER NOT NULL DEFAULT 0,
    product_quality_complaint_count INTEGER NOT NULL DEFAULT 0,
    seller_behavior_complaint_count INTEGER NOT NULL DEFAULT 0,
    unknown_classification_count    INTEGER NOT NULL DEFAULT 0,
    risk_status                     VARCHAR(32) NOT NULL DEFAULT 'insufficient_data'
        CHECK (risk_status IN ('insufficient_data', 'normal', 'attention_required')),
    updated_at                      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sellers_risk ON sellers (risk_status);
CREATE INDEX IF NOT EXISTS idx_sellers_state ON sellers (canonical_state);

-- 3. Products (Gold product_metrics)
CREATE TABLE IF NOT EXISTS products (
    product_id            VARCHAR(64) PRIMARY KEY,
    category_name         VARCHAR(128),
    item_count            INTEGER NOT NULL DEFAULT 0 CHECK (item_count >= 0),
    order_count           INTEGER NOT NULL DEFAULT 0 CHECK (order_count >= 0),
    total_product_value   NUMERIC(14, 2) DEFAULT 0,
    total_freight_value   NUMERIC(14, 2) DEFAULT 0,
    avg_product_price     NUMERIC(12, 2),
    avg_freight_per_item  NUMERIC(12, 2)
);
CREATE INDEX IF NOT EXISTS idx_products_category ON products (category_name);

-- 4. Order Metrics (Silver order_context key fields)
CREATE TABLE IF NOT EXISTS order_metrics (
    order_id                     VARCHAR(64) PRIMARY KEY,
    seller_id                    VARCHAR(64) REFERENCES sellers(seller_id) ON DELETE SET NULL,
    category_name                VARCHAR(128),
    order_status                 VARCHAR(32),
    order_purchase_timestamp     TIMESTAMPTZ,
    delivery_eligible            BOOLEAN NOT NULL DEFAULT FALSE,
    is_late_delivery             BOOLEAN,
    delivery_variance_days       NUMERIC(10, 2),
    late_delivery_days           NUMERIC(10, 2),
    item_count                   INTEGER,
    item_value                   NUMERIC(14, 2),
    freight_value                NUMERIC(14, 2),
    seller_attribution_status    VARCHAR(64),
    category_attribution_status  VARCHAR(64)
);
CREATE INDEX IF NOT EXISTS idx_order_metrics_seller ON order_metrics (seller_id);
CREATE INDEX IF NOT EXISTS idx_order_metrics_cat ON order_metrics (category_name);
CREATE INDEX IF NOT EXISTS idx_order_metrics_ts ON order_metrics (order_purchase_timestamp);

-- 5. Review Causes (ML Enrichment + Silver review context)
CREATE TABLE IF NOT EXISTS review_causes (
    review_record_id          VARCHAR(64) PRIMARY KEY,
    order_id                  VARCHAR(64),
    seller_id                 VARCHAR(64) REFERENCES sellers(seller_id) ON DELETE SET NULL,
    category_name             VARCHAR(128),
    review_score              INTEGER NOT NULL CHECK (review_score BETWEEN 1 AND 5),
    language_detected         VARCHAR(16),
    translation_status        VARCHAR(64),
    original_text             TEXT,
    translated_text_pt        TEXT,
    main_cause                VARCHAR(32) NOT NULL,
    main_cause_confidence     NUMERIC(6, 4),
    specific_issue            VARCHAR(64) NOT NULL,
    specific_issue_confidence NUMERIC(6, 4),
    classification_status     VARCHAR(32),
    evidence_text             TEXT,
    model_explanation_terms   TEXT,
    is_low_review             BOOLEAN NOT NULL DEFAULT FALSE,
    model_version             VARCHAR(32),
    review_creation_date      TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_rc_seller ON review_causes (seller_id);
CREATE INDEX IF NOT EXISTS idx_rc_category ON review_causes (category_name);
CREATE INDEX IF NOT EXISTS idx_rc_main_cause ON review_causes (main_cause);
CREATE INDEX IF NOT EXISTS idx_rc_issue ON review_causes (specific_issue);
CREATE INDEX IF NOT EXISTS idx_rc_score ON review_causes (review_score);

-- 6. Category Metrics (Gold category_metrics)
CREATE TABLE IF NOT EXISTS category_metrics (
    category_name               VARCHAR(128) PRIMARY KEY,
    product_count               INTEGER NOT NULL DEFAULT 0,
    total_items_sold            INTEGER NOT NULL DEFAULT 0,
    total_orders                INTEGER NOT NULL DEFAULT 0,
    total_item_value            NUMERIC(14, 2) DEFAULT 0,
    total_freight_value         NUMERIC(14, 2) DEFAULT 0,
    freight_share               NUMERIC(8, 4),
    review_count                INTEGER NOT NULL DEFAULT 0,
    scored_review_count         INTEGER NOT NULL DEFAULT 0,
    avg_review_score            NUMERIC(5, 3),
    low_review_count            INTEGER NOT NULL DEFAULT 0,
    low_review_rate             NUMERIC(8, 5) CHECK (low_review_rate IS NULL OR (low_review_rate >= 0 AND low_review_rate <= 1)),
    classified_complaint_count  INTEGER NOT NULL DEFAULT 0,
    eligible_delivered_orders   INTEGER NOT NULL DEFAULT 0,
    late_orders                 INTEGER NOT NULL DEFAULT 0,
    late_delivery_rate          NUMERIC(8, 5) CHECK (late_delivery_rate IS NULL OR (late_delivery_rate >= 0 AND late_delivery_rate <= 1))
);

-- 7. Cause & Issue Summaries (Gold)
CREATE TABLE IF NOT EXISTS seller_cause_summary (
    seller_id                   VARCHAR(64) NOT NULL REFERENCES sellers(seller_id) ON DELETE CASCADE,
    main_cause                  VARCHAR(32) NOT NULL,
    complaint_count             INTEGER NOT NULL,
    classified_complaint_count  INTEGER NOT NULL,
    cause_share                 NUMERIC(8, 5),
    cause_share_percent         NUMERIC(6, 2),
    PRIMARY KEY (seller_id, main_cause)
);

CREATE TABLE IF NOT EXISTS category_cause_summary (
    category_name               VARCHAR(128) NOT NULL,
    main_cause                  VARCHAR(32) NOT NULL,
    complaint_count             INTEGER NOT NULL,
    classified_complaint_count  INTEGER NOT NULL,
    cause_share                 NUMERIC(8, 5),
    cause_share_percent         NUMERIC(6, 2),
    PRIMARY KEY (category_name, main_cause)
);

CREATE TABLE IF NOT EXISTS seller_issue_summary (
    seller_id               VARCHAR(64) NOT NULL REFERENCES sellers(seller_id) ON DELETE CASCADE,
    main_cause              VARCHAR(32) NOT NULL,
    specific_issue          VARCHAR(64) NOT NULL,
    issue_count             INTEGER NOT NULL,
    avg_confidence          NUMERIC(6, 4),
    high_confidence_count   INTEGER NOT NULL DEFAULT 0,
    total_entity_complaints INTEGER NOT NULL,
    issue_share             NUMERIC(8, 5),
    PRIMARY KEY (seller_id, main_cause, specific_issue)
);

-- 8. Improvement Notices (Human-in-the-loop approval required)
CREATE TABLE IF NOT EXISTS notices (
    notice_id        SERIAL PRIMARY KEY,
    seller_id        VARCHAR(64) NOT NULL REFERENCES sellers(seller_id) ON DELETE CASCADE,
    status           VARCHAR(32) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'pending_approval', 'issued', 'rejected')),
    title            VARCHAR(255) NOT NULL,
    summary          TEXT NOT NULL,
    notice_body      TEXT NOT NULL,
    citations_json   JSONB NOT NULL DEFAULT '[]'::jsonb,
    policy_clauses   JSONB NOT NULL DEFAULT '[]'::jsonb,
    agent_trace_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_by       VARCHAR(255) NOT NULL,
    reviewed_by      VARCHAR(255),
    review_comment   TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_notices_seller ON notices (seller_id);
CREATE INDEX IF NOT EXISTS idx_notices_status ON notices (status);

-- 9. Immutable Audit Log
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id     SERIAL PRIMARY KEY,
    entity_type  VARCHAR(64) NOT NULL,
    entity_id    VARCHAR(64) NOT NULL,
    action       VARCHAR(64) NOT NULL,
    actor_email  VARCHAR(255) NOT NULL,
    actor_role   VARCHAR(32) NOT NULL,
    details_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_entity ON audit_log (entity_type, entity_id);

-- 10. Pipeline Data Quality Results
CREATE TABLE IF NOT EXISTS quality_results (
    id              SERIAL PRIMARY KEY,
    run_id          VARCHAR(64),
    check_name      TEXT,
    source_table    VARCHAR(128),
    checked_records INTEGER,
    failed_records  INTEGER,
    status          VARCHAR(16),
    details         TEXT,
    checked_at      TEXT
);

-- 11. RAG Chunks (pgvector — 384-dim paraphrase-multilingual-MiniLM-L12-v2)
CREATE TABLE IF NOT EXISTS rag_chunks (
    chunk_id     VARCHAR(128) PRIMARY KEY,
    source_type  VARCHAR(32) NOT NULL CHECK (source_type IN ('review', 'policy')),
    source_id    VARCHAR(128) NOT NULL,
    seller_id    VARCHAR(64),
    category_name VARCHAR(128),
    main_cause   VARCHAR(32),
    specific_issue VARCHAR(64),
    content      TEXT NOT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding    vector(384)
);
CREATE INDEX IF NOT EXISTS idx_rag_source_type ON rag_chunks (source_type);
CREATE INDEX IF NOT EXISTS idx_rag_seller ON rag_chunks (seller_id);
CREATE INDEX IF NOT EXISTS idx_rag_category ON rag_chunks (category_name);
