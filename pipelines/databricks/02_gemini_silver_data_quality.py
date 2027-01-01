# Databricks notebook source

# ============================================================
# RETURNSENSE — 02_GEMINI_SILVER_DATA_QUALITY
# Purpose: Comprehensive Silver validation across all 9 base
#          tables, seller standardization, and context tables.
#          Covers schema, PKs, composite keys, nulls, FKs,
#          ranges, chronology, geography, joins, duplicates
#          and lineage.
# ============================================================

from datetime import datetime, timezone
from uuid import uuid4

from pyspark.sql import functions as F

CATALOG = "returnsense"
SILVER = "silver"
MONITORING = "monitoring"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{MONITORING}")

RUN_ID = str(uuid4())
CHECKED_AT = datetime.now(timezone.utc).isoformat()
results = []


def add_check(group, check_name, source_table, checked_records, failed_records, severity="ERROR", details=""):
    if failed_records == 0:
        status = "PASS"
    elif severity == "WARNING":
        status = "WARN"
    else:
        status = "FAIL"

    results.append((
        RUN_ID,
        group,
        check_name,
        source_table,
        int(checked_records),
        int(failed_records),
        severity,
        status,
        details,
        CHECKED_AT,
    ))
    print(f"[{status:4s}] ({group}) {check_name} | table={source_table} | checked={checked_records:,} | failed={failed_records:,}")


def tbl(name):
    return spark.table(f"{CATALOG}.{SILVER}.{name}")


customers = tbl("customers")
sellers = tbl("sellers")
geolocation = tbl("geolocation")
orders = tbl("orders")
items = tbl("order_items")
payments = tbl("order_payments")
pay_summary = tbl("order_payment_summary")
translation = tbl("category_translation")
products = tbl("products")
reviews = tbl("order_reviews")
seller_loc = tbl("seller_location_standardized")
order_ctx = tbl("order_context")
review_ctx = tbl("review_order_context")

# ------------------------------------------------------------
# 1. PRIMARY & COMPOSITE KEY UNIQUENESS
# ------------------------------------------------------------

for name, df, keys in [
    ("customers", customers, ["customer_id"]),
    ("sellers", sellers, ["seller_id"]),
    ("geolocation", geolocation, ["geolocation_zip_code_prefix"]),
    ("orders", orders, ["order_id"]),
    ("order_items", items, ["order_id", "order_item_id"]),
    ("order_payments", payments, ["order_id", "payment_sequential"]),
    ("order_payment_summary", pay_summary, ["order_id"]),
    ("category_translation", translation, ["product_category_name"]),
    ("products", products, ["product_id"]),
    ("order_reviews", reviews, ["review_record_id"]),
    ("seller_location_standardized", seller_loc, ["seller_id"]),
    ("order_context", order_ctx, ["order_id"]),
    ("review_order_context", review_ctx, ["review_record_id"]),
]:
    total = df.count()
    dups = total - df.select(*keys).distinct().count()
    add_check("Primary Keys", f"Unique key {keys}", f"silver.{name}", total, dups, "ERROR", f"Key columns {keys} must be unique.")

# ------------------------------------------------------------
# 2. REFERENTIAL INTEGRITY (FOREIGN KEYS)
# ------------------------------------------------------------

add_check(
    "Foreign Keys", "orders.customer_id -> customers", "silver.orders",
    orders.count(),
    orders.join(customers.select("customer_id"), on="customer_id", how="left_anti").count(),
)
add_check(
    "Foreign Keys", "order_items.order_id -> orders", "silver.order_items",
    items.count(),
    items.join(orders.select("order_id"), on="order_id", how="left_anti").count(),
)
add_check(
    "Foreign Keys", "order_items.product_id -> products", "silver.order_items",
    items.count(),
    items.join(products.select("product_id"), on="product_id", how="left_anti").count(),
)
add_check(
    "Foreign Keys", "order_items.seller_id -> sellers", "silver.order_items",
    items.count(),
    items.join(sellers.select("seller_id"), on="seller_id", how="left_anti").count(),
)
add_check(
    "Foreign Keys", "order_payments.order_id -> orders", "silver.order_payments",
    payments.count(),
    payments.join(orders.select("order_id"), on="order_id", how="left_anti").count(),
)
add_check(
    "Foreign Keys", "order_reviews.order_id -> orders", "silver.order_reviews",
    reviews.count(),
    reviews.join(orders.select("order_id"), on="order_id", how="left_anti").count(),
)
add_check(
    "Foreign Keys", "products category translation coverage", "silver.products",
    products.count(),
    products.filter(F.col("product_category_name").isNotNull() & F.col("product_category_name_english").isNull()).count(),
)

# ------------------------------------------------------------
# 3. NUMERICAL RANGES & BUSINESS RULES
# ------------------------------------------------------------

add_check(
    "Numerical Ranges", "review_score in [1, 5]", "silver.order_reviews",
    reviews.count(),
    reviews.filter(F.col("review_score").isNull() | ~F.col("review_score").between(1, 5)).count(),
)
add_check(
    "Numerical Ranges", "order_items.price >= 0", "silver.order_items",
    items.count(),
    items.filter(F.col("price").isNotNull() & (F.col("price") < 0)).count(),
)
add_check(
    "Numerical Ranges", "order_items.freight_value >= 0", "silver.order_items",
    items.count(),
    items.filter(F.col("freight_value").isNotNull() & (F.col("freight_value") < 0)).count(),
)
add_check(
    "Numerical Ranges", "order_payments.payment_value >= 0", "silver.order_payments",
    payments.count(),
    payments.filter(F.col("payment_value").isNotNull() & (F.col("payment_value") < 0)).count(),
)
add_check(
    "Numerical Ranges", "late_delivery_days >= 0", "silver.orders",
    orders.count(),
    orders.filter(F.col("late_delivery_days").isNotNull() & (F.col("late_delivery_days") < 0)).count(),
)
add_check(
    "Date Chronology", "delivered_customer_date >= purchase_timestamp", "silver.orders",
    orders.count(),
    orders.filter(
        F.col("order_delivered_customer_date").isNotNull()
        & F.col("order_purchase_timestamp").isNotNull()
        & (F.col("order_delivered_customer_date") < F.col("order_purchase_timestamp"))
    ).count(),
    severity="WARNING",
)
add_check(
    "Business Rules", "delivered orders missing delivery dates", "silver.orders",
    orders.count(),
    orders.filter(F.col("delivery_status_quality") == "incomplete").count(),
    severity="WARNING",
)

# ------------------------------------------------------------
# 4. GEOGRAPHY & JOIN CARDINALITY
# ------------------------------------------------------------

add_check(
    "Geography", "Valid 5-digit seller zip prefixes", "silver.sellers",
    sellers.count(),
    sellers.filter(~F.col("seller_zip_code_prefix").rlike(r"^\d{5}$")).count(),
)
add_check(
    "Geography", "Sellers missing geolocation match", "silver.seller_location_standardized",
    seller_loc.count(),
    seller_loc.filter(F.col("geolocation_match_status") == "unmatched").count(),
    severity="WARNING",
)
add_check(
    "Join Integrity", "review_order_context == order_reviews count", "silver.review_order_context",
    review_ctx.count(),
    abs(review_ctx.count() - reviews.count()),
    details="Joining order context must not multiply or drop review records.",
)
add_check(
    "Join Integrity", "order_context == orders count", "silver.order_context",
    order_ctx.count(),
    abs(order_ctx.count() - orders.count()),
    details="Order context must remain strictly 1 row per order.",
)

# ------------------------------------------------------------
# 5. REVIEW TEXT PREPARATION & LINEAGE
# ------------------------------------------------------------

add_check(
    "Review Text", "No text lost when building review_text_combined", "silver.order_reviews",
    reviews.count(),
    reviews.filter(
        (F.col("review_comment_title_clean").isNotNull() | F.col("review_comment_message_clean").isNotNull())
        & F.col("review_text_combined").isNull()
    ).count(),
)
add_check(
    "Lineage", "All reviews retain _source_file and _batch_id", "silver.order_reviews",
    reviews.count(),
    reviews.filter(F.col("_source_file").isNull() | F.col("_batch_id").isNull()).count(),
)

# ------------------------------------------------------------
# 6. SAVE RESULTS & RUN SUMMARY
# ------------------------------------------------------------

dq_df = spark.createDataFrame(
    results,
    [
        "run_id", "validation_group", "check_name", "source_table",
        "checked_records", "failed_records", "severity", "status",
        "details", "checked_at",
    ],
)

(
    dq_df.write
    .format("delta")
    .mode("append")
    .saveAsTable(f"{CATALOG}.{MONITORING}.silver_quality_results")
)

passed = sum(1 for r in results if r[7] == "PASS")
warned = sum(1 for r in results if r[7] == "WARN")
failed = sum(1 for r in results if r[7] == "FAIL")
overall = "PASS" if failed == 0 else "FAIL"

print(f"\nSILVER DATA QUALITY SUMMARY | PASS={passed} | WARN={warned} | FAIL={failed} | OVERALL={overall}")

# Review text statistics (replaces manual summary)
review_stats = reviews.agg(
    F.count("*").alias("total_reviews"),
    F.sum(F.col("has_title").cast("int")).alias("with_title"),
    F.sum(F.col("has_message").cast("int")).alias("with_message"),
    F.sum((F.col("has_title") & F.col("has_message")).cast("int")).alias("with_both"),
    F.sum(F.col("has_any_text").cast("int")).alias("with_any_text"),
    F.sum((F.col("review_text_quality") == "usable").cast("int")).alias("usable_for_nlp"),
)
display(review_stats)
display(dq_df.orderBy("validation_group", "check_name"))
