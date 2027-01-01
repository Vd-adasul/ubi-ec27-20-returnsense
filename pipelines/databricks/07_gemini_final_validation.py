# Databricks notebook source

# ============================================================
# RETURNSENSE — 07_GEMINI_FINAL_VALIDATION
# Purpose: End-to-end validation of Gold denominators,
#          raw-count reconciliation (AC-02), zero duplicates /
#          idempotency (AC-06), ML coverage & AC-01 status.
#          Logs to returnsense.monitoring.quality_results and
#          returnsense.monitoring.pipeline_runs.
# ============================================================

from datetime import datetime, timezone
from uuid import uuid4

from pyspark.sql import functions as F

CATALOG = "returnsense"
SILVER = "silver"
ML = "ml_enriched"
GOLD = "gold"
MONITORING = "monitoring"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{MONITORING}")

RUN_ID = str(uuid4())
CHECKED_AT = datetime.now(timezone.utc).isoformat()
results = []


def add_check(check_name, source_table, checked_records, failed_records, details=""):
    status = "PASS" if failed_records == 0 else "FAIL"
    results.append((
        RUN_ID, check_name, source_table,
        int(checked_records), int(failed_records),
        status, details, CHECKED_AT,
    ))
    print(f"[{status:4s}] {check_name} | table={source_table} | checked={checked_records:,} | failed={failed_records:,}")


# 1. Gold key uniqueness (AC-06 idempotency)
for tbl_name, keys in [
    ("seller_metrics", ["seller_id"]),
    ("category_metrics", ["category_name"]),
    ("seller_cause_summary", ["seller_id", "main_cause"]),
    ("seller_issue_summary", ["seller_id", "main_cause", "specific_issue"]),
    ("category_cause_summary", ["category_name", "main_cause"]),
    ("category_issue_summary", ["category_name", "main_cause", "specific_issue"]),
    ("monthly_seller_trend", ["seller_id", "month"]),
    ("monthly_category_trend", ["category_name", "month"]),
    ("product_metrics", ["product_id"]),
    ("seller_category_metrics", ["seller_id", "category_name"]),
    ("seller_risk_indicators", ["seller_id"]),
]:
    df = spark.table(f"{CATALOG}.{GOLD}.{tbl_name}")
    total = df.count()
    dups = total - df.select(*keys).distinct().count()
    add_check(f"Unique key {keys}", f"gold.{tbl_name}", total, dups, "No duplicate keys allowed.")

# 2. Gold rate bounds [0, 1]
for tbl_name in ["seller_metrics", "category_metrics"]:
    df = spark.table(f"{CATALOG}.{GOLD}.{tbl_name}")
    bad = df.filter(
        (F.col("low_review_rate").isNotNull() & ((F.col("low_review_rate") < 0) | (F.col("low_review_rate") > 1)))
        | (F.col("late_delivery_rate").isNotNull() & ((F.col("late_delivery_rate") < 0) | (F.col("late_delivery_rate") > 1)))
    ).count()
    add_check("Rates in [0, 1]", f"gold.{tbl_name}", df.count(), bad, "Rates must stay within [0, 1].")

# 3. Raw-count reconciliation (AC-02)
silver_rev_count = spark.table(f"{CATALOG}.{SILVER}.review_order_context").count()
ml_rev_count = spark.table(f"{CATALOG}.{ML}.review_classifications").count()
add_check(
    "ML classifications 1:1 with Silver reviews",
    "ml_enriched.review_classifications",
    ml_rev_count,
    abs(silver_rev_count - ml_rev_count),
    "Every Silver review must have exactly one ML classification record.",
)

single_seller_reviews = spark.table(f"{CATALOG}.{SILVER}.review_order_context").filter(F.col("seller_id").isNotNull()).count()
gold_seller_reviews = spark.table(f"{CATALOG}.{GOLD}.seller_metrics").agg(F.sum("review_count")).collect()[0][0] or 0
add_check(
    "Seller metrics review_count reconciles to single-seller Silver reviews",
    "gold.seller_metrics",
    single_seller_reviews,
    abs(int(single_seller_reviews) - int(gold_seller_reviews)),
    "AC-02 spot check: 0 difference expected.",
)

single_cat_reviews = spark.table(f"{CATALOG}.{SILVER}.review_order_context").filter(F.col("category_name").isNotNull()).count()
gold_cat_reviews = spark.table(f"{CATALOG}.{GOLD}.category_metrics").agg(F.sum("review_count")).collect()[0][0] or 0
add_check(
    "Category metrics review_count reconciles to single-category Silver reviews",
    "gold.category_metrics",
    single_cat_reviews,
    abs(int(single_cat_reviews) - int(gold_cat_reviews)),
    "AC-02 spot check: 0 difference expected.",
)

# 4. AC-01 status check
if spark.catalog.tableExists(f"{CATALOG}.{ML}.model_evaluation_runs"):
    latest_eval = (
        spark.table(f"{CATALOG}.{ML}.model_evaluation_runs")
        .orderBy(F.desc("evaluated_at"))
        .limit(1)
        .collect()
    )
    if latest_eval:
        ev = latest_eval[0]
        add_check(
            "AC-01 >= 70% agreement on >= 80 real reviews",
            "ml_enriched.model_evaluation_runs",
            int(ev["label_count"]),
            0 if ev["status"] == "PASS" else 1,
            f"Agreement={ev['agreement']:.2%}, MacroF1={ev['macro_f1']:.4f}",
        )

# 5. Persist results
qr_df = spark.createDataFrame(
    results,
    ["run_id", "check_name", "source_table", "checked_records", "failed_records", "status", "details", "checked_at"],
)
qr_df.write.format("delta").mode("append").saveAsTable(f"{CATALOG}.{MONITORING}.quality_results")

passed = sum(1 for r in results if r[5] == "PASS")
failed = len(results) - passed
overall = "PASS" if failed == 0 else "FAIL"

run_summary = spark.createDataFrame(
    [(RUN_ID, CHECKED_AT, len(results), passed, failed, overall)],
    ["run_id", "completed_at", "total_checks", "passed_checks", "failed_checks", "overall_status"],
)
run_summary.write.format("delta").mode("append").saveAsTable(f"{CATALOG}.{MONITORING}.pipeline_runs")

display(qr_df)
display(run_summary)
print(f"\n07_FINAL_VALIDATION COMPLETED | PASS={passed} | FAIL={failed} | OVERALL={overall}")
