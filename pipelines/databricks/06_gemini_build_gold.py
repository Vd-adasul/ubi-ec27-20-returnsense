# Databricks notebook source

# ============================================================
# RETURNSENSE — 06_GEMINI_BUILD_GOLD
# Purpose: Build all 14 business-ready Gold tables from
#          returnsense.silver + returnsense.ml_enriched with
#          consistent filters, strict denominators, and
#          single-seller / single-category attribution rules.
# ============================================================

from pyspark.sql import functions as F
from pyspark.sql.window import Window

CATALOG = "returnsense"
SILVER = "silver"
ML = "ml_enriched"
GOLD = "gold"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{GOLD}")

# ------------------------------------------------------------
# 1. PARAMETERS (Databricks Job Widgets)
# ------------------------------------------------------------

for widget_name, default_value in [
    ("start_date", ""),
    ("end_date", ""),
    ("seller_id", ""),
]:
    try:
        dbutils.widgets.get(widget_name)
    except Exception:
        dbutils.widgets.text(widget_name, default_value)

START_DATE = dbutils.widgets.get("start_date").strip()
END_DATE = dbutils.widgets.get("end_date").strip()
SELLER_ID = dbutils.widgets.get("seller_id").strip()

# Minimum volume policy for seller risk indicators
MIN_ORDERS_FOR_RISK = 20
MIN_REVIEWS_FOR_RISK = 15

# ------------------------------------------------------------
# 2. LOAD SILVER + ML ENRICHED DATA
# ------------------------------------------------------------

orders = spark.table(f"{CATALOG}.{SILVER}.order_context")
reviews_silver = spark.table(f"{CATALOG}.{SILVER}.review_order_context")
ml_cls = spark.table(f"{CATALOG}.{ML}.review_classifications")
items = spark.table(f"{CATALOG}.{SILVER}.order_items")
products = spark.table(f"{CATALOG}.{SILVER}.products")
sellers = spark.table(f"{CATALOG}.{SILVER}.sellers")

# Combine Silver review context with ML predictions (1:1 on review_record_id)
reviews = reviews_silver.join(
    ml_cls.select(
        "review_record_id",
        "language_detected",
        "translation_status",
        "main_cause",
        "main_cause_confidence",
        "specific_issue",
        "specific_issue_confidence",
        "classification_status",
        "model_version",
    ),
    on="review_record_id",
    how="left",
)


def apply_filters(df):
    if START_DATE and "order_purchase_timestamp" in df.columns:
        df = df.filter(F.to_date("order_purchase_timestamp") >= F.to_date(F.lit(START_DATE)))
    if END_DATE and "order_purchase_timestamp" in df.columns:
        df = df.filter(F.to_date("order_purchase_timestamp") <= F.to_date(F.lit(END_DATE)))
    if SELLER_ID and "seller_id" in df.columns:
        df = df.filter(F.col("seller_id") == SELLER_ID)
    return df


def save_gold(df, table_name):
    target = f"{CATALOG}.{GOLD}.{table_name}"
    df.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(target)
    print(f"Saved: {target}")


orders_f = apply_filters(orders)
reviews_f = apply_filters(reviews)
eligible_order_ids = orders_f.select("order_id").distinct()
items_f = items.join(eligible_order_ids, on="order_id", how="inner")
if SELLER_ID:
    items_f = items_f.filter(F.col("seller_id") == SELLER_ID)

ACTIONABLE_CAUSES = ["logistics", "product_quality", "seller_behavior"]

# COMMAND ----------

# ------------------------------------------------------------
# 3. SELLER METRICS (gold.seller_metrics)
# ------------------------------------------------------------

seller_item_stats = (
    items_f.groupBy("seller_id")
    .agg(
        F.countDistinct("order_id").alias("total_orders"),
        F.count("*").alias("total_order_items"),
        F.countDistinct("product_id").alias("unique_products_sold"),
        F.sum("price").cast("decimal(14,2)").alias("total_item_value"),
        F.sum("freight_value").cast("decimal(14,2)").alias("total_freight_value"),
    )
    .withColumn(
        "avg_freight_per_item",
        F.when(F.col("total_order_items") > 0, (F.col("total_freight_value") / F.col("total_order_items")).cast("decimal(12,2)")),
    )
    .withColumn(
        "freight_to_item_value_ratio",
        F.when(F.col("total_item_value") > 0, F.round(F.col("total_freight_value") / F.col("total_item_value"), 4)),
    )
)

seller_rev_stats = (
    reviews_f.filter(F.col("seller_id").isNotNull())
    .groupBy("seller_id")
    .agg(
        F.countDistinct("review_record_id").alias("review_count"),
        F.countDistinct(F.when(F.col("review_score").isNotNull(), F.col("review_record_id"))).alias("scored_review_count"),
        F.round(F.avg("review_score"), 3).alias("avg_review_score"),
        F.countDistinct(F.when(F.col("review_score").isin(1, 2), F.col("review_record_id"))).alias("low_review_count"),
        F.countDistinct(F.when(F.col("has_any_text") == True, F.col("review_record_id"))).alias("text_review_count"),
        F.countDistinct(F.when(F.col("main_cause").isin(*ACTIONABLE_CAUSES), F.col("review_record_id"))).alias("classified_complaint_count"),
        F.countDistinct(F.when(F.col("main_cause") == "logistics", F.col("review_record_id"))).alias("logistics_complaint_count"),
        F.countDistinct(F.when(F.col("main_cause") == "product_quality", F.col("review_record_id"))).alias("product_quality_complaint_count"),
        F.countDistinct(F.when(F.col("main_cause") == "seller_behavior", F.col("review_record_id"))).alias("seller_behavior_complaint_count"),
        F.countDistinct(F.when(F.col("main_cause") == "unknown", F.col("review_record_id"))).alias("unknown_classification_count"),
    )
)

seller_deliv_stats = (
    orders_f.filter(F.col("seller_id").isNotNull() & (F.col("delivery_eligible") == True))
    .groupBy("seller_id")
    .agg(
        F.countDistinct("order_id").alias("eligible_delivered_orders"),
        F.countDistinct(F.when(F.col("is_late_delivery") == True, F.col("order_id"))).alias("late_orders"),
        F.countDistinct(F.when(F.col("is_late_delivery") == False, F.col("order_id"))).alias("on_time_orders"),
        F.round(F.avg("delivery_variance_days"), 2).alias("avg_delivery_variance_days"),
        F.round(F.avg("late_delivery_days"), 2).alias("avg_late_delivery_days"),
    )
)

seller_base = sellers.select("seller_id").distinct()
if SELLER_ID:
    seller_base = seller_base.filter(F.col("seller_id") == SELLER_ID)

seller_metrics = (
    seller_base
    .join(seller_item_stats, on="seller_id", how="left")
    .join(seller_rev_stats, on="seller_id", how="left")
    .join(seller_deliv_stats, on="seller_id", how="left")
    .fillna(0, subset=[
        "total_orders", "total_order_items", "unique_products_sold",
        "review_count", "scored_review_count", "low_review_count",
        "text_review_count", "classified_complaint_count",
        "logistics_complaint_count", "product_quality_complaint_count",
        "seller_behavior_complaint_count", "unknown_classification_count",
        "eligible_delivered_orders", "late_orders", "on_time_orders",
    ])
    .withColumn("low_review_rate", F.when(F.col("scored_review_count") > 0, F.col("low_review_count") / F.col("scored_review_count")))
    .withColumn("late_delivery_rate", F.when(F.col("eligible_delivered_orders") > 0, F.col("late_orders") / F.col("eligible_delivered_orders")))
)
save_gold(seller_metrics, "seller_metrics")

# ------------------------------------------------------------
# 4. CATEGORY METRICS (gold.category_metrics)
# ------------------------------------------------------------

cat_base = (
    products.select(F.col("product_category_name_english").alias("category_name"))
    .filter(F.col("category_name").isNotNull())
    .distinct()
)

cat_item_stats = (
    items_f.join(products.select("product_id", F.col("product_category_name_english").alias("category_name")), on="product_id", how="left")
    .filter(F.col("category_name").isNotNull())
    .groupBy("category_name")
    .agg(
        F.countDistinct("product_id").alias("product_count"),
        F.count("*").alias("total_items_sold"),
        F.countDistinct("order_id").alias("total_orders"),
        F.sum("price").cast("decimal(14,2)").alias("total_item_value"),
        F.sum("freight_value").cast("decimal(14,2)").alias("total_freight_value"),
    )
    .withColumn(
        "freight_share",
        F.when((F.col("total_item_value") + F.col("total_freight_value")) > 0,
               F.round(F.col("total_freight_value") / (F.col("total_item_value") + F.col("total_freight_value")), 4)),
    )
)

cat_rev_stats = (
    reviews_f.filter(F.col("category_name").isNotNull())
    .groupBy("category_name")
    .agg(
        F.countDistinct("review_record_id").alias("review_count"),
        F.countDistinct(F.when(F.col("review_score").isNotNull(), F.col("review_record_id"))).alias("scored_review_count"),
        F.round(F.avg("review_score"), 3).alias("avg_review_score"),
        F.countDistinct(F.when(F.col("review_score").isin(1, 2), F.col("review_record_id"))).alias("low_review_count"),
        F.countDistinct(F.when(F.col("main_cause").isin(*ACTIONABLE_CAUSES), F.col("review_record_id"))).alias("classified_complaint_count"),
    )
)

cat_deliv_stats = (
    orders_f.filter(F.col("category_name").isNotNull() & (F.col("delivery_eligible") == True))
    .groupBy("category_name")
    .agg(
        F.countDistinct("order_id").alias("eligible_delivered_orders"),
        F.countDistinct(F.when(F.col("is_late_delivery") == True, F.col("order_id"))).alias("late_orders"),
    )
)

category_metrics = (
    cat_base
    .join(cat_item_stats, on="category_name", how="left")
    .join(cat_rev_stats, on="category_name", how="left")
    .join(cat_deliv_stats, on="category_name", how="left")
    .fillna(0, subset=[
        "product_count", "total_items_sold", "total_orders",
        "review_count", "scored_review_count", "low_review_count",
        "classified_complaint_count", "eligible_delivered_orders", "late_orders",
    ])
    .withColumn("low_review_rate", F.when(F.col("scored_review_count") > 0, F.col("low_review_count") / F.col("scored_review_count")))
    .withColumn("late_delivery_rate", F.when(F.col("eligible_delivered_orders") > 0, F.col("late_orders") / F.col("eligible_delivered_orders")))
)
save_gold(category_metrics, "category_metrics")

# COMMAND ----------

# ------------------------------------------------------------
# 5. CAUSE & SPECIFIC-ISSUE SUMMARIES
#    Denominator = actionable classified complaints
#    (uses ALL usable reviews, not restricted to scores 1-2)
# ------------------------------------------------------------

def build_cause_summary(df, entity_col):
    c = (
        df.filter(F.col(entity_col).isNotNull() & F.col("main_cause").isin(*ACTIONABLE_CAUSES))
        .groupBy(entity_col, "main_cause")
        .agg(F.countDistinct("review_record_id").alias("complaint_count"))
    )
    w = Window.partitionBy(entity_col)
    return (
        c.withColumn("classified_complaint_count", F.sum("complaint_count").over(w))
         .withColumn("cause_share", F.col("complaint_count") / F.col("classified_complaint_count"))
         .withColumn("cause_share_percent", F.round(F.col("cause_share") * 100, 2))
         .withColumn("cause", F.col("main_cause"))
    )


def build_issue_summary(df, entity_col):
    c = (
        df.filter(F.col(entity_col).isNotNull() & F.col("main_cause").isin(*ACTIONABLE_CAUSES))
        .groupBy(entity_col, "main_cause", "specific_issue")
        .agg(
            F.countDistinct("review_record_id").alias("issue_count"),
            F.round(F.avg("specific_issue_confidence"), 3).alias("avg_confidence"),
            F.countDistinct(F.when(F.col("classification_status") == "accepted", F.col("review_record_id"))).alias("high_confidence_count"),
        )
    )
    w = Window.partitionBy(entity_col)
    return (
        c.withColumn("total_entity_complaints", F.sum("issue_count").over(w))
         .withColumn("issue_share", F.col("issue_count") / F.col("total_entity_complaints"))
    )


save_gold(build_cause_summary(reviews_f, "seller_id"), "seller_cause_summary")
save_gold(build_issue_summary(reviews_f, "seller_id"), "seller_issue_summary")
save_gold(build_cause_summary(reviews_f, "category_name"), "category_cause_summary")
save_gold(build_issue_summary(reviews_f, "category_name"), "category_issue_summary")

# ------------------------------------------------------------
# 6. MONTHLY TRENDS (SELLER & CATEGORY)
# ------------------------------------------------------------

def build_monthly_trend(entity_col):
    m_rev = (
        reviews_f.filter(F.col(entity_col).isNotNull() & F.col("order_purchase_timestamp").isNotNull())
        .withColumn("month", F.date_format("order_purchase_timestamp", "yyyy-MM"))
        .groupBy(entity_col, "month")
        .agg(
            F.countDistinct("review_record_id").alias("review_count"),
            F.countDistinct(F.when(F.col("review_score").isNotNull(), F.col("review_record_id"))).alias("scored_reviews"),
            F.round(F.avg("review_score"), 3).alias("avg_review_score"),
            F.countDistinct(F.when(F.col("review_score").isin(1, 2), F.col("review_record_id"))).alias("low_reviews"),
            F.countDistinct(F.when(F.col("main_cause") == "logistics", F.col("review_record_id"))).alias("logistics_complaints"),
            F.countDistinct(F.when(F.col("main_cause") == "product_quality", F.col("review_record_id"))).alias("product_quality_complaints"),
            F.countDistinct(F.when(F.col("main_cause") == "seller_behavior", F.col("review_record_id"))).alias("seller_behavior_complaints"),
        )
        .withColumn("low_review_rate", F.when(F.col("scored_reviews") > 0, F.col("low_reviews") / F.col("scored_reviews")))
    )
    m_ord = (
        orders_f.filter(F.col(entity_col).isNotNull() & (F.col("delivery_eligible") == True))
        .withColumn("month", F.date_format("order_purchase_timestamp", "yyyy-MM"))
        .groupBy(entity_col, "month")
        .agg(
            F.countDistinct("order_id").alias("eligible_orders"),
            F.countDistinct(F.when(F.col("is_late_delivery") == True, F.col("order_id"))).alias("late_orders"),
        )
        .withColumn("late_delivery_rate", F.when(F.col("eligible_orders") > 0, F.col("late_orders") / F.col("eligible_orders")))
    )
    return m_rev.join(m_ord, on=[entity_col, "month"], how="full").fillna(0, subset=[
        "review_count", "scored_reviews", "low_reviews",
        "logistics_complaints", "product_quality_complaints",
        "seller_behavior_complaints", "eligible_orders", "late_orders",
    ])


save_gold(build_monthly_trend("seller_id"), "monthly_seller_trend")
save_gold(build_monthly_trend("category_name"), "monthly_category_trend")

# ------------------------------------------------------------
# 7. PRODUCT METRICS, SELLER-CATEGORY METRICS & VALUE MIX
# ------------------------------------------------------------

product_metrics = (
    items_f.join(products.select("product_id", F.col("product_category_name_english").alias("category_name")), on="product_id", how="left")
    .groupBy("product_id", "category_name")
    .agg(
        F.count("*").alias("item_count"),
        F.countDistinct("order_id").alias("order_count"),
        F.sum("price").cast("decimal(14,2)").alias("total_product_value"),
        F.sum("freight_value").cast("decimal(14,2)").alias("total_freight_value"),
        F.round(F.avg("price"), 2).alias("avg_product_price"),
        F.round(F.avg("freight_value"), 2).alias("avg_freight_per_item"),
    )
)
save_gold(product_metrics, "product_metrics")

sc_items = (
    items_f.join(products.select("product_id", F.col("product_category_name_english").alias("category_name")), on="product_id", how="left")
    .groupBy("seller_id", "category_name")
    .agg(
        F.count("*").alias("items_sold"),
        F.countDistinct("order_id").alias("orders"),
        F.sum("price").cast("decimal(14,2)").alias("item_value"),
        F.sum("freight_value").cast("decimal(14,2)").alias("freight_value"),
    )
    .withColumn("freight_to_item_value_ratio", F.when(F.col("item_value") > 0, F.round(F.col("freight_value") / F.col("item_value"), 4)))
)

sc_revs = (
    reviews_f.filter(F.col("seller_id").isNotNull() & F.col("category_name").isNotNull())
    .groupBy("seller_id", "category_name")
    .agg(
        F.countDistinct("review_record_id").alias("review_count"),
        F.countDistinct(F.when(F.col("review_score").isin(1, 2), F.col("review_record_id"))).alias("low_review_count"),
    )
)

seller_category_metrics = (
    sc_items.join(sc_revs, on=["seller_id", "category_name"], how="left")
    .fillna(0, subset=["review_count", "low_review_count"])
    .withColumn("low_review_rate", F.when(F.col("review_count") > 0, F.col("low_review_count") / F.col("review_count")))
)
save_gold(seller_category_metrics, "seller_category_metrics")

seller_category_value_mix = (
    sc_items
    .withColumn("total_item_plus_freight", (F.col("item_value") + F.col("freight_value")).cast("decimal(14,2)"))
    .withColumn("avg_item_value", F.when(F.col("items_sold") > 0, F.round(F.col("item_value") / F.col("items_sold"), 2)))
    .withColumn("avg_freight_value", F.when(F.col("items_sold") > 0, F.round(F.col("freight_value") / F.col("items_sold"), 2)))
    .withColumn("freight_pct_of_total", F.when(F.col("total_item_plus_freight") > 0, F.round(F.col("freight_value") / F.col("total_item_plus_freight") * 100, 2)))
)
save_gold(seller_category_value_mix, "seller_category_value_mix")

# ------------------------------------------------------------
# 8. SELLER RISK INDICATORS (with minimum-volume policy)
# ------------------------------------------------------------

seller_risk_indicators = (
    seller_metrics
    .withColumn(
        "has_sufficient_volume",
        (F.col("total_orders") >= MIN_ORDERS_FOR_RISK) & (F.col("scored_review_count") >= MIN_REVIEWS_FOR_RISK),
    )
    .withColumn("flag_high_low_review_rate", F.col("has_sufficient_volume") & (F.col("low_review_rate") >= 0.25))
    .withColumn("flag_high_late_delivery_rate", F.col("has_sufficient_volume") & (F.col("late_delivery_rate") >= 0.15))
    .withColumn("flag_high_freight_ratio", F.col("has_sufficient_volume") & (F.col("freight_to_item_value_ratio") >= 0.40))
    .withColumn(
        "risk_status",
        F.when(~F.col("has_sufficient_volume"), F.lit("insufficient_data"))
         .when(F.col("flag_high_low_review_rate") | F.col("flag_high_late_delivery_rate"), F.lit("attention_required"))
         .otherwise(F.lit("normal")),
    )
)
save_gold(seller_risk_indicators, "seller_risk_indicators")

# ------------------------------------------------------------
# 9. UNATTRIBUTED COVERAGE SUMMARIES
# ------------------------------------------------------------

unattributed_review_summary = (
    reviews_f
    .groupBy("seller_attribution_status", "category_attribution_status", "has_any_text")
    .agg(F.countDistinct("review_record_id").alias("review_count"))
)
save_gold(unattributed_review_summary, "unattributed_review_summary")

unattributed_delivery_summary = (
    orders_f
    .groupBy("seller_attribution_status", "category_attribution_status", "delivery_eligible")
    .agg(F.countDistinct("order_id").alias("order_count"))
)
save_gold(unattributed_delivery_summary, "unattributed_delivery_summary")

print("\n06_BUILD_GOLD COMPLETED — ALL 14 GOLD TABLES WRITTEN.")
