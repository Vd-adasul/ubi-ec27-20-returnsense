"""
ReturnSense — Databricks Live SQL Warehouse -> Local Parquet Cache -> PostgreSQL Sync
- Live Mode: if DATABRICKS_TOKEN is set in .env, queries returnsense.{silver,ml_enriched,gold,monitoring}
  directly from Databricks SQL Warehouse and caches snapshots as Parquet in pipelines/cache/.
- Offline Fallback Mode: if DATABRICKS_TOKEN is blank, loads from pipelines/cache/*.parquet.
- Idempotent PostgreSQL upsert/reload + demo user seeding.
- NEVER logs or prints secrets.
"""
import hashlib
import os
import sys
from pathlib import Path

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")

CACHE_DIR = REPO_ROOT / "pipelines" / "cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def hash_password(password: str) -> str:
    salt = "returnsense-local-salt-v1"
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000).hex()


QUERIES = {
    "sellers": """
        SELECT
            sm.seller_id,
            sl.canonical_city,
            sl.canonical_state,
            sl.canonical_zip_code,
            sl.latitude,
            sl.longitude,
            sl.geolocation_match_status,
            sm.total_orders,
            sm.total_order_items,
            sm.unique_products_sold,
            CAST(sm.total_item_value AS DOUBLE) AS total_item_value,
            CAST(sm.total_freight_value AS DOUBLE) AS total_freight_value,
            CAST(sm.freight_to_item_value_ratio AS DOUBLE) AS freight_to_item_value_ratio,
            sm.review_count,
            sm.scored_review_count,
            CAST(sm.avg_review_score AS DOUBLE) AS avg_review_score,
            sm.low_review_count,
            CAST(sm.low_review_rate AS DOUBLE) AS low_review_rate,
            sm.eligible_delivered_orders,
            sm.late_orders,
            CAST(sm.late_delivery_rate AS DOUBLE) AS late_delivery_rate,
            CAST(sm.avg_delivery_variance_days AS DOUBLE) AS avg_delivery_variance_days,
            sm.logistics_complaint_count,
            sm.product_quality_complaint_count,
            sm.seller_behavior_complaint_count,
            sm.unknown_classification_count,
            sr.risk_status
        FROM returnsense.gold.seller_metrics sm
        LEFT JOIN returnsense.silver.seller_location_standardized sl ON sm.seller_id = sl.seller_id
        LEFT JOIN returnsense.gold.seller_risk_indicators sr ON sm.seller_id = sr.seller_id
    """,
    "category_metrics": """
        SELECT
            category_name,
            product_count,
            total_items_sold,
            total_orders,
            CAST(total_item_value AS DOUBLE) AS total_item_value,
            CAST(total_freight_value AS DOUBLE) AS total_freight_value,
            CAST(freight_share AS DOUBLE) AS freight_share,
            review_count,
            scored_review_count,
            CAST(avg_review_score AS DOUBLE) AS avg_review_score,
            low_review_count,
            CAST(low_review_rate AS DOUBLE) AS low_review_rate,
            classified_complaint_count,
            eligible_delivered_orders,
            late_orders,
            CAST(late_delivery_rate AS DOUBLE) AS late_delivery_rate
        FROM returnsense.gold.category_metrics
    """,
    "products": """
        SELECT
            product_id,
            category_name,
            item_count,
            order_count,
            CAST(total_product_value AS DOUBLE) AS total_product_value,
            CAST(total_freight_value AS DOUBLE) AS total_freight_value,
            CAST(avg_product_price AS DOUBLE) AS avg_product_price,
            CAST(avg_freight_per_item AS DOUBLE) AS avg_freight_per_item
        FROM returnsense.gold.product_metrics
    """,
    "seller_cause_summary": """
        SELECT
            seller_id,
            main_cause,
            complaint_count,
            classified_complaint_count,
            CAST(cause_share AS DOUBLE) AS cause_share,
            CAST(cause_share_percent AS DOUBLE) AS cause_share_percent
        FROM returnsense.gold.seller_cause_summary
    """,
    "category_cause_summary": """
        SELECT
            category_name,
            main_cause,
            complaint_count,
            classified_complaint_count,
            CAST(cause_share AS DOUBLE) AS cause_share,
            CAST(cause_share_percent AS DOUBLE) AS cause_share_percent
        FROM returnsense.gold.category_cause_summary
    """,
    "seller_issue_summary": """
        SELECT
            seller_id,
            main_cause,
            specific_issue,
            issue_count,
            CAST(avg_confidence AS DOUBLE) AS avg_confidence,
            high_confidence_count,
            total_entity_complaints,
            CAST(issue_share AS DOUBLE) AS issue_share
        FROM returnsense.gold.seller_issue_summary
    """,
    "category_issue_mapping": """
        SELECT
            product_category,
            main_cause_code,
            specific_issue_code,
            is_applicable
        FROM returnsense.ml_enriched.category_issue_mapping
        WHERE is_applicable = TRUE
    """,
    "review_causes": """
        SELECT
            rc.review_record_id,
            rc.order_id,
            rc.seller_id,
            rc.category_name,
            rc.review_score,
            mc.language_detected,
            mc.translation_status,
            rc.review_text_combined AS original_text,
            mc.translated_text_pt,
            mc.main_cause,
            CAST(mc.main_cause_confidence AS DOUBLE) AS main_cause_confidence,
            mc.specific_issue,
            CAST(mc.specific_issue_confidence AS DOUBLE) AS specific_issue_confidence,
            mc.classification_status,
            mc.evidence_text_original AS evidence_text,
            mc.model_explanation_terms,
            mc.is_low_review,
            mc.model_version,
            CAST(rc.review_creation_date AS STRING) AS review_creation_date
        FROM returnsense.silver.review_order_context rc
        INNER JOIN returnsense.ml_enriched.review_classifications mc
            ON rc.review_record_id = mc.review_record_id
        WHERE rc.has_any_text = TRUE
    """,
    "order_metrics": """
        SELECT
            oc.order_id,
            oc.seller_id,
            oc.category_name,
            oc.order_status,
            CAST(oc.order_purchase_timestamp AS STRING) AS order_purchase_timestamp,
            oc.delivery_eligible,
            oc.is_late_delivery,
            CAST(oc.delivery_variance_days AS DOUBLE) AS delivery_variance_days,
            CAST(oc.late_delivery_days AS DOUBLE) AS late_delivery_days,
            oc.item_count,
            CAST(oc.item_value AS DOUBLE) AS item_value,
            CAST(oc.freight_value AS DOUBLE) AS freight_value,
            oc.seller_attribution_status,
            oc.category_attribution_status
        FROM returnsense.silver.order_context oc
    """,
    "seller_product_edges": """
        SELECT DISTINCT seller_id, product_id
        FROM returnsense.silver.order_items
        WHERE seller_id IS NOT NULL AND product_id IS NOT NULL
    """,
    "quality_results": """
        SELECT run_id, check_name, source_table, checked_records, failed_records, status, details, checked_at
        FROM returnsense.monitoring.quality_results
    """,
}


def fetch_from_databricks() -> dict[str, pd.DataFrame]:
    from databricks import sql as dbsql

    host = os.getenv("DATABRICKS_HOST", "").strip().replace("https://", "").rstrip("/")
    http_path = os.getenv("DATABRICKS_HTTP_PATH", "").strip()
    token = os.getenv("DATABRICKS_TOKEN", "").strip()

    print(f"Connecting to Databricks SQL Warehouse: {host}")
    tables: dict[str, pd.DataFrame] = {}
    with dbsql.connect(server_hostname=host, http_path=http_path, access_token=token) as conn:
        with conn.cursor() as cur:
            for name, query in QUERIES.items():
                print(f"  Fetching {name}...", flush=True)
                cur.execute(query)
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
                df = pd.DataFrame(rows, columns=cols)
                df.to_parquet(CACHE_DIR / f"{name}.parquet", index=False)
                tables[name] = df
                print(f"    -> {len(df):,} rows cached to pipelines/cache/{name}.parquet")
    return tables


def load_from_cache() -> dict[str, pd.DataFrame]:
    print("DATABRICKS_TOKEN not set; loading from local Parquet cache...")
    tables: dict[str, pd.DataFrame] = {}
    for name in QUERIES:
        p = CACHE_DIR / f"{name}.parquet"
        if not p.exists():
            raise FileNotFoundError(f"Missing cache file: {p}. Run sync with Databricks first.")
        df = pd.read_parquet(p)
        tables[name] = df
        print(f"  Loaded {name}: {len(df):,} rows")
    return tables


def clean_val(v):
    if v is None:
        return None
    if isinstance(v, float) and pd.isna(v):
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    return v


def bulk_load_postgres(tables: dict[str, pd.DataFrame]) -> None:
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "returnsense"),
        user=os.getenv("POSTGRES_USER", "returnsense"),
        password=os.getenv("POSTGRES_PASSWORD", "returnsense_local"),
    )
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            # Seed demo users (idempotent)
            demo_users = [
                ("analyst@returnsense.local", "Marketplace Analyst", hash_password("analyst123"), "analyst"),
                ("manager@returnsense.local", "Category Manager", hash_password("manager123"), "approver"),
            ]
            execute_values(
                cur,
                """
                INSERT INTO users (email, full_name, password_hash, role)
                VALUES %s
                ON CONFLICT (email) DO UPDATE SET full_name = EXCLUDED.full_name, role = EXCLUDED.role
                """,
                demo_users,
            )

            # Truncate mirrored analytical tables cleanly in dependency order
            cur.execute(
                "TRUNCATE TABLE seller_issue_summary, seller_cause_summary, category_cause_summary, "
                "review_causes, order_metrics, products, category_metrics, quality_results RESTART IDENTITY CASCADE"
            )

            def insert_df(table_name: str, cols: list[str], df: pd.DataFrame, conflict_clause: str = ""):
                records = [tuple(clean_val(r[c]) for c in cols) for r in df.to_dict("records")]
                if not records:
                    return
                sql = f"INSERT INTO {table_name} ({', '.join(cols)}) VALUES %s {conflict_clause}"
                execute_values(cur, sql, records, page_size=2000)
                print(f"  PostgreSQL loaded {table_name}: {len(records):,} rows")

            sellers_cols = list(tables["sellers"].columns)
            # Ensure risk_status fallback
            s_df = tables["sellers"].copy()
            s_df["risk_status"] = s_df["risk_status"].fillna("insufficient_data")
            insert_df(
                "sellers",
                sellers_cols,
                s_df,
                conflict_clause=(
                    "ON CONFLICT (seller_id) DO UPDATE SET "
                    + ", ".join(f"{c} = EXCLUDED.{c}" for c in sellers_cols if c != "seller_id")
                ),
            )

            insert_df("category_metrics", list(tables["category_metrics"].columns), tables["category_metrics"])
            insert_df("products", list(tables["products"].columns), tables["products"])
            insert_df("order_metrics", list(tables["order_metrics"].columns), tables["order_metrics"])
            insert_df("review_causes", list(tables["review_causes"].columns), tables["review_causes"])
            insert_df("seller_cause_summary", list(tables["seller_cause_summary"].columns), tables["seller_cause_summary"])
            insert_df("category_cause_summary", list(tables["category_cause_summary"].columns), tables["category_cause_summary"])
            insert_df("seller_issue_summary", list(tables["seller_issue_summary"].columns), tables["seller_issue_summary"])
            insert_df("quality_results", list(tables["quality_results"].columns), tables["quality_results"])

        conn.commit()
        print("PostgreSQL sync committed cleanly.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def main() -> None:
    use_live = bool(os.getenv("DATABRICKS_TOKEN", "").strip()) and "--cache-only" not in sys.argv
    tables = fetch_from_databricks() if use_live else load_from_cache()
    if "--no-postgres" not in sys.argv:
        bulk_load_postgres(tables)
    print("SYNC COMPLETED.")


if __name__ == "__main__":
    main()
