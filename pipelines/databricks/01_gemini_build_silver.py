# Databricks notebook source

# ============================================================
# RETURNSENSE — 01_GEMINI_BUILD_SILVER
# Purpose: Clean, validate, standardize and relate all 9 Bronze
#          Olist datasets into returnsense.silver with audit
#          lineage, quarantine logging, and Seller
#          Standardization Policy. No ML predictions here.
# ============================================================

from datetime import datetime, timezone
from uuid import uuid4

from pyspark.sql import functions as F
from pyspark.sql import Window

# ------------------------------------------------------------
# 1. CONFIGURATION
# ------------------------------------------------------------

CATALOG = "returnsense"
BRONZE = "bronze"
SILVER = "silver"
MONITORING = "monitoring"

STANDARDIZATION_POLICY_VERSION = "v1.0"
RUN_ID = str(uuid4())
PROCESSED_AT = datetime.now(timezone.utc).isoformat()

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SILVER}")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{MONITORING}")

ALLOWED_ORDER_STATUSES = [
    "created", "approved", "invoiced", "processing",
    "shipped", "delivered", "unavailable", "canceled",
]

ALLOWED_PAYMENT_TYPES = [
    "credit_card", "boleto", "voucher", "debit_card", "not_defined",
]

VALID_BR_STATES = [
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA",
    "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN",
    "RS", "RO", "RR", "SC", "SP", "SE", "TO",
]

# ------------------------------------------------------------
# 2. COMMON CLEANING & AUDIT HELPERS
# ------------------------------------------------------------

def write_delta(df, schema, table_name, mode="overwrite"):
    target = f"{CATALOG}.{schema}.{table_name}"
    writer = df.write.format("delta").mode(mode)
    if mode == "overwrite":
        writer = writer.option("overwriteSchema", "true")
    writer.saveAsTable(target)
    print(f"Saved: {target}")


def read_bronze(table_name):
    return spark.table(f"{CATALOG}.{BRONZE}.{table_name}")


def clean_column_names(df):
    names = [c.replace("\ufeff", "").strip() for c in df.columns]
    if len(names) != len(set(names)):
        raise ValueError(f"Duplicate column names after normalization: {names}")
    return df.toDF(*names)


def clean_string_columns(df, preserve_newlines_cols=None):
    preserve_newlines_cols = set(preserve_newlines_cols or [])
    audit_cols = {"_source_file", "_batch_id", "_ingested_at"}
    for name, dtype in df.dtypes:
        if dtype == "string" and name not in audit_cols:
            col = F.col(name)
            # Remove ASCII control characters except tab/newline/carriage return
            col = F.regexp_replace(col, r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", "")
            if name in preserve_newlines_cols:
                # Normalize CRLF/CR to LF and trim outer whitespace only
                col = F.trim(F.regexp_replace(col, r"\r\n|\r", "\n"))
            else:
                col = F.trim(col)
            df = df.withColumn(name, F.when(col == "", None).otherwise(col))
    return df


def normalize_geo_text(col_expr):
    """Normalized comparison key for city matching (accents stripped, lower, single-spaced)."""
    source_chars = "áàãâäéèêëíìîïóòôõöúùûüçñ"
    target_chars = "aaaaaeeeeiiiiooooouuuucn"
    return F.trim(
        F.regexp_replace(
            F.translate(F.lower(F.coalesce(col_expr, F.lit(""))), source_chars, target_chars),
            r"\s+",
            " ",
        )
    )


def add_quality_columns(df, reason_exprs, severe_exprs=None):
    """
    Attach _silver_processed_at, _silver_quality_status, _silver_quality_reasons.
    Records are NEVER silently deleted; severe issues mark 'quarantined'.
    """
    reasons_array = F.filter(F.array(*reason_exprs), lambda x: x.isNotNull())
    severe_array = (
        F.filter(F.array(*severe_exprs), lambda x: x.isNotNull())
        if severe_exprs
        else F.array().cast("array<string>")
    )
    all_reasons = F.array_union(severe_array, reasons_array)
    df = (
        df
        .withColumn("_silver_processed_at", F.current_timestamp())
        .withColumn("_silver_quality_reasons", all_reasons)
        .withColumn(
            "_silver_quality_status",
            F.when(F.size(severe_array) > 0, F.lit("quarantined"))
             .when(F.size(reasons_array) > 0, F.lit("warning"))
             .otherwise(F.lit("valid")),
        )
    )
    return df


rejected_batches = []


def collect_rejected(df, source_table, id_col, rule_name):
    rej = (
        df.filter(F.col("_silver_quality_status") == "quarantined")
        .select(
            F.lit(RUN_ID).alias("run_id"),
            F.lit(source_table).alias("source_table"),
            F.coalesce(F.col(id_col).cast("string"), F.lit("NULL_ID")).alias("record_id"),
            F.lit(rule_name).alias("validation_rule"),
            F.concat_ws("; ", F.col("_silver_quality_reasons")).alias("rejection_reason"),
            F.col("_silver_processed_at").alias("processed_at"),
            F.col("_source_file"),
            F.col("_batch_id"),
        )
    )
    rejected_batches.append(rej)


def clean_base(table_name, preserve_newlines_cols=None):
    df = read_bronze(table_name)
    df = clean_column_names(df)
    df = clean_string_columns(df, preserve_newlines_cols=preserve_newlines_cols)
    return df


# COMMAND ----------

# ------------------------------------------------------------
# 3. CUSTOMERS (silver.customers)
# ------------------------------------------------------------

customers_raw = clean_base("customers")

customers = (
    customers_raw
    .withColumn("customer_zip_code_prefix", F.lpad(F.col("customer_zip_code_prefix"), 5, "0"))
    .withColumn("customer_city_normalized", normalize_geo_text(F.col("customer_city")))
    .withColumn("customer_state", F.upper(F.col("customer_state")))
    .withColumn(
        "customer_geo_key",
        F.concat_ws("|", F.col("customer_zip_code_prefix"), F.col("customer_city_normalized"), F.col("customer_state")),
    )
)

customers_w = Window.partitionBy("customer_id")
customers = customers.withColumn("_pk_count", F.count("*").over(customers_w))

customers = add_quality_columns(
    customers,
    reason_exprs=[
        F.when(~F.col("customer_zip_code_prefix").rlike(r"^\d{5}$"), F.lit("invalid_zip_format")),
        F.when(F.col("customer_city").isNull(), F.lit("missing_city")),
        F.when(F.col("customer_state").isNull() | ~F.col("customer_state").isin(*VALID_BR_STATES), F.lit("invalid_state")),
    ],
    severe_exprs=[
        F.when(F.col("customer_id").isNull(), F.lit("missing_customer_id")),
        F.when(F.col("_pk_count") > 1, F.lit("duplicate_customer_id")),
    ],
).drop("_pk_count")

collect_rejected(customers, "silver.customers", "customer_id", "customer_pk_integrity")
write_delta(customers, SILVER, "customers")

# COMMAND ----------

# ------------------------------------------------------------
# 4. SELLERS (silver.sellers)
# ------------------------------------------------------------

sellers_raw = clean_base("sellers")

sellers = (
    sellers_raw
    .withColumn("seller_zip_code_prefix", F.lpad(F.col("seller_zip_code_prefix"), 5, "0"))
    .withColumn("seller_city_normalized", normalize_geo_text(F.col("seller_city")))
    .withColumn("seller_state", F.upper(F.col("seller_state")))
    .withColumn("canonical_seller_id", F.col("seller_id"))
)

sellers_w = Window.partitionBy("seller_id")
sellers = sellers.withColumn("_pk_count", F.count("*").over(sellers_w))

sellers = add_quality_columns(
    sellers,
    reason_exprs=[
        F.when(~F.col("seller_zip_code_prefix").rlike(r"^\d{5}$"), F.lit("invalid_zip_format")),
        F.when(F.col("seller_city").isNull(), F.lit("missing_city")),
        F.when(F.col("seller_state").isNull() | ~F.col("seller_state").isin(*VALID_BR_STATES), F.lit("invalid_state")),
    ],
    severe_exprs=[
        F.when(F.col("seller_id").isNull(), F.lit("missing_seller_id")),
        F.when(F.col("_pk_count") > 1, F.lit("duplicate_seller_id")),
    ],
).drop("_pk_count")

collect_rejected(sellers, "silver.sellers", "seller_id", "seller_pk_integrity")
write_delta(sellers, SILVER, "sellers")

# COMMAND ----------

# ------------------------------------------------------------
# 5. GEOLOCATION (silver.geolocation)
#    Deterministic consensus city/state (most frequent valid,
#    alphabetical tie-breaker) + median representative lat/lng
# ------------------------------------------------------------

geo_raw = clean_base("geolocation")

geo_parsed = (
    geo_raw
    .withColumn("geolocation_zip_code_prefix", F.lpad(F.col("geolocation_zip_code_prefix"), 5, "0"))
    .withColumn("lat_raw", F.col("geolocation_lat"))
    .withColumn("lng_raw", F.col("geolocation_lng"))
    .withColumn("geolocation_lat", F.col("geolocation_lat").cast("double"))
    .withColumn("geolocation_lng", F.col("geolocation_lng").cast("double"))
    .withColumn("geolocation_city_normalized", normalize_geo_text(F.col("geolocation_city")))
    .withColumn("geolocation_state", F.upper(F.col("geolocation_state")))
)

# Valid coordinate bounds (Brazil sits roughly lat [-34, 6], lng [-74, -28])
# Flag impossible global coords (|lat|>90 or |lng|>180) and extreme out-of-Brazil outliers
geo_valid = geo_parsed.withColumn(
    "is_valid_coord",
    F.col("geolocation_lat").isNotNull()
    & F.col("geolocation_lng").isNotNull()
    & F.col("geolocation_lat").between(-35.0, 6.0)
    & F.col("geolocation_lng").between(-75.0, -28.0),
)

# Consensus city/state per zip prefix: highest frequency, alphabetical tie-breaker
city_state_counts = (
    geo_valid
    .filter(F.col("geolocation_zip_code_prefix").isNotNull() & F.col("geolocation_city_normalized").isNotNull() & F.col("geolocation_state").isNotNull())
    .groupBy("geolocation_zip_code_prefix", "geolocation_city_normalized", "geolocation_state")
    .agg(F.count("*").alias("pair_count"))
)
w_consensus = Window.partitionBy("geolocation_zip_code_prefix").orderBy(
    F.desc("pair_count"),
    F.asc("geolocation_state"),
    F.asc("geolocation_city_normalized"),
)
consensus_loc = (
    city_state_counts
    .withColumn("rn", F.row_number().over(w_consensus))
    .filter(F.col("rn") == 1)
    .select(
        "geolocation_zip_code_prefix",
        F.col("geolocation_city_normalized").alias("city"),
        F.col("geolocation_state").alias("state"),
    )
)

geo_agg = (
    geo_valid
    .groupBy("geolocation_zip_code_prefix")
    .agg(
        F.count("*").alias("source_row_count"),
        F.sum(F.col("is_valid_coord").cast("int")).alias("valid_coord_count"),
        F.expr("percentile_approx(CASE WHEN is_valid_coord THEN geolocation_lat END, 0.5)").alias("latitude"),
        F.expr("percentile_approx(CASE WHEN is_valid_coord THEN geolocation_lng END, 0.5)").alias("longitude"),
        F.stddev(F.when(F.col("is_valid_coord"), F.col("geolocation_lat"))).alias("lat_spread"),
        F.stddev(F.when(F.col("is_valid_coord"), F.col("geolocation_lng"))).alias("lng_spread"),
        F.countDistinct("geolocation_city_normalized").alias("distinct_city_count"),
        F.countDistinct("geolocation_state").alias("distinct_state_count"),
        F.first("_source_file", ignorenulls=True).alias("_source_file"),
        F.first("_batch_id", ignorenulls=True).alias("_batch_id"),
        F.max("_ingested_at").alias("_ingested_at"),
    )
    .join(consensus_loc, on="geolocation_zip_code_prefix", how="left")
    .withColumn("has_multi_city_conflict", F.col("distinct_city_count") > 1)
    .withColumn("has_multi_state_conflict", F.col("distinct_state_count") > 1)
)

geolocation = add_quality_columns(
    geo_agg,
    reason_exprs=[
        F.when(F.col("valid_coord_count") == 0, F.lit("no_valid_brazil_coordinates")),
        F.when(F.col("has_multi_city_conflict"), F.lit("multiple_cities_for_zip")),
        F.when(F.col("has_multi_state_conflict"), F.lit("multiple_states_for_zip")),
    ],
    severe_exprs=[
        F.when(~F.col("geolocation_zip_code_prefix").rlike(r"^\d{5}$"), F.lit("invalid_zip_format")),
    ],
)

collect_rejected(geolocation, "silver.geolocation", "geolocation_zip_code_prefix", "geo_zip_integrity")
write_delta(geolocation, SILVER, "geolocation")

# COMMAND ----------

# ------------------------------------------------------------
# 6. ORDERS (silver.orders)
# ------------------------------------------------------------

orders_raw = clean_base("orders")

timestamp_cols = [
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
    "order_estimated_delivery_date",
]

orders = orders_raw.withColumn("order_status", F.lower(F.col("order_status")))

# Detect failed timestamp casts explicitly
cast_fail_exprs = []
raw_ts_cols = []
for col_name in timestamp_cols:
    raw_col = f"_{col_name}_raw"
    raw_ts_cols.append(raw_col)
    orders = orders.withColumn(raw_col, F.col(col_name))
    orders = orders.withColumn(col_name, F.to_timestamp(F.col(raw_col)))
    cast_fail_exprs.append(
        F.when(
            F.col(raw_col).isNotNull() & F.col(col_name).isNull(),
            F.lit(f"failed_timestamp_cast_{col_name}"),
        )
    )

orders = orders.withColumn(
    "delivery_eligible",
    (
        (F.col("order_status") == "delivered")
        & F.col("order_delivered_customer_date").isNotNull()
        & F.col("order_estimated_delivery_date").isNotNull()
    ),
)

orders = orders.withColumn(
    "is_late_delivery",
    F.when(
        F.col("delivery_eligible"),
        F.col("order_delivered_customer_date") > F.col("order_estimated_delivery_date"),
    ),
)

# Signed variance (negative = early, positive = late)
orders = orders.withColumn(
    "delivery_variance_days",
    F.when(
        F.col("delivery_eligible"),
        (
            F.unix_timestamp("order_delivered_customer_date")
            - F.unix_timestamp("order_estimated_delivery_date")
        ) / 86400.0,
    ),
)

# Non-negative late delivery days (early/on-time = 0.0)
orders = orders.withColumn(
    "late_delivery_days",
    F.when(
        F.col("delivery_eligible"),
        F.greatest(F.lit(0.0), F.col("delivery_variance_days")),
    ),
)

# Keep compatibility alias for downstream references
orders = orders.withColumn("delivery_delay_days", F.col("delivery_variance_days"))

orders = orders.withColumn(
    "delivery_status_quality",
    F.when(
        (F.col("order_status") == "delivered")
        & (F.col("order_delivered_customer_date").isNull() | F.col("order_estimated_delivery_date").isNull()),
        F.lit("incomplete"),
    )
    .when(
        (F.col("order_status") == "canceled") & F.col("order_delivered_customer_date").isNotNull(),
        F.lit("inconsistent"),
    )
    .when(
        F.col("order_delivered_customer_date").isNotNull()
        & F.col("order_purchase_timestamp").isNotNull()
        & (F.col("order_delivered_customer_date") < F.col("order_purchase_timestamp")),
        F.lit("inconsistent"),
    )
    .otherwise(F.lit("valid")),
)

orders_w = Window.partitionBy("order_id")
orders = orders.withColumn("_pk_count", F.count("*").over(orders_w))

orders = add_quality_columns(
    orders,
    reason_exprs=cast_fail_exprs + [
        F.when(~F.col("order_status").isin(*ALLOWED_ORDER_STATUSES), F.lit("unexpected_order_status")),
        F.when(F.col("delivery_status_quality") == "incomplete", F.lit("delivered_missing_delivery_dates")),
        F.when(F.col("delivery_status_quality") == "inconsistent", F.lit("inconsistent_order_chronology")),
        F.when(
            F.col("order_approved_at").isNotNull()
            & F.col("order_purchase_timestamp").isNotNull()
            & (F.col("order_approved_at") < F.col("order_purchase_timestamp")),
            F.lit("approved_before_purchase"),
        ),
    ],
    severe_exprs=[
        F.when(F.col("order_id").isNull(), F.lit("missing_order_id")),
        F.when(F.col("_pk_count") > 1, F.lit("duplicate_order_id")),
        F.when(F.col("customer_id").isNull(), F.lit("missing_customer_id")),
    ],
).drop("_pk_count", *raw_ts_cols)

collect_rejected(orders, "silver.orders", "order_id", "order_pk_integrity")
write_delta(orders, SILVER, "orders")

# COMMAND ----------

# ------------------------------------------------------------
# 7. ORDER ITEMS (silver.order_items)
# ------------------------------------------------------------

items_raw = clean_base("order_items")

items = (
    items_raw
    .withColumn("_price_raw", F.col("price"))
    .withColumn("_freight_raw", F.col("freight_value"))
    .withColumn("_ship_raw", F.col("shipping_limit_date"))
    .withColumn("order_item_id", F.col("order_item_id").cast("int"))
    .withColumn("price", F.col("price").cast("decimal(12,2)"))
    .withColumn("freight_value", F.col("freight_value").cast("decimal(12,2)"))
    .withColumn("shipping_limit_date", F.to_timestamp("shipping_limit_date"))
    .withColumn(
        "item_total",
        F.when(
            F.col("price").isNotNull() & F.col("freight_value").isNotNull(),
            (F.col("price") + F.col("freight_value")).cast("decimal(12,2)"),
        ),
    )
)

items_w = Window.partitionBy("order_id", "order_item_id")
items = items.withColumn("_pk_count", F.count("*").over(items_w))

items = add_quality_columns(
    items,
    reason_exprs=[
        F.when(F.col("_price_raw").isNotNull() & F.col("price").isNull(), F.lit("failed_price_cast")),
        F.when(F.col("_freight_raw").isNotNull() & F.col("freight_value").isNull(), F.lit("failed_freight_cast")),
        F.when(F.col("_ship_raw").isNotNull() & F.col("shipping_limit_date").isNull(), F.lit("failed_shipping_date_cast")),
        F.when(F.col("price") == 0, F.lit("zero_price_item")),
        F.when(F.col("freight_value") < 0, F.lit("negative_freight")),
    ],
    severe_exprs=[
        F.when(F.col("order_id").isNull() | F.col("order_item_id").isNull(), F.lit("missing_composite_key")),
        F.when(F.col("_pk_count") > 1, F.lit("duplicate_order_item_key")),
        F.when(F.col("product_id").isNull(), F.lit("missing_product_id")),
        F.when(F.col("seller_id").isNull(), F.lit("missing_seller_id")),
        F.when(F.col("price").isNotNull() & (F.col("price") < 0), F.lit("negative_price")),
    ],
).drop("_pk_count", "_price_raw", "_freight_raw", "_ship_raw")

collect_rejected(items, "silver.order_items", "order_id", "order_item_integrity")
write_delta(items, SILVER, "order_items")

# COMMAND ----------

# ------------------------------------------------------------
# 8. ORDER PAYMENTS & ORDER PAYMENT SUMMARY
# ------------------------------------------------------------

payments_raw = clean_base("order_payments")

payments = (
    payments_raw
    .withColumn("_pval_raw", F.col("payment_value"))
    .withColumn("payment_sequential", F.col("payment_sequential").cast("int"))
    .withColumn("payment_installments", F.col("payment_installments").cast("int"))
    .withColumn("payment_value", F.col("payment_value").cast("decimal(12,2)"))
    .withColumn("payment_type", F.lower(F.col("payment_type")))
)

pay_w = Window.partitionBy("order_id", "payment_sequential")
payments = payments.withColumn("_pk_count", F.count("*").over(pay_w))

payments = add_quality_columns(
    payments,
    reason_exprs=[
        F.when(F.col("_pval_raw").isNotNull() & F.col("payment_value").isNull(), F.lit("failed_payment_value_cast")),
        F.when(F.col("payment_type").isNull() | ~F.col("payment_type").isin(*ALLOWED_PAYMENT_TYPES), F.lit("unexpected_payment_type")),
        F.when(F.col("payment_installments").isNotNull() & (F.col("payment_installments") < 0), F.lit("negative_installments")),
        F.when(F.col("payment_value") == 0, F.lit("zero_payment_value")),
    ],
    severe_exprs=[
        F.when(F.col("order_id").isNull() | F.col("payment_sequential").isNull(), F.lit("missing_payment_key")),
        F.when(F.col("_pk_count") > 1, F.lit("duplicate_payment_key")),
        F.when(F.col("payment_value").isNotNull() & (F.col("payment_value") < 0), F.lit("negative_payment_value")),
    ],
).drop("_pk_count", "_pval_raw")

collect_rejected(payments, "silver.order_payments", "order_id", "payment_integrity")
write_delta(payments, SILVER, "order_payments")

order_payment_summary = (
    payments
    .groupBy("order_id")
    .agg(
        F.sum("payment_value").cast("decimal(12,2)").alias("total_payment_value"),
        F.count("*").alias("payment_record_count"),
        F.array_sort(F.collect_set("payment_type")).alias("payment_types_used"),
        F.max("payment_installments").alias("max_installments"),
        F.sum(F.when(F.col("payment_type") == "voucher", F.col("payment_value")).otherwise(F.lit(0))).cast("decimal(12,2)").alias("voucher_value"),
    )
    .withColumn("_silver_processed_at", F.current_timestamp())
)

write_delta(order_payment_summary, SILVER, "order_payment_summary")

# COMMAND ----------

# ------------------------------------------------------------
# 9. CATEGORY TRANSLATION (silver.category_translation)
# ------------------------------------------------------------

translation_raw = clean_base("category_translation")

translation = (
    translation_raw
    .select(
        F.lower(F.col("product_category_name")).alias("product_category_name"),
        F.lower(F.col("product_category_name_english")).alias("product_category_name_english"),
        F.col("_source_file"),
        F.col("_batch_id"),
        F.col("_ingested_at"),
    )
    .withColumn("translation_source", F.lit("provided_dataset"))
)

fallback_data = [
    ("pc_gamer", "gaming_pc", "manual_fallback", "manual_fallback", "manual_fallback"),
    (
        "portateis_cozinha_e_preparadores_de_alimentos",
        "portable_kitchen_appliances_and_food_preparers",
        "manual_fallback",
        "manual_fallback",
        "manual_fallback",
    ),
]
fallback = spark.createDataFrame(
    fallback_data,
    ["product_category_name", "product_category_name_english", "_source_file", "_batch_id", "translation_source"],
).withColumn("_ingested_at", F.current_timestamp())

translation = (
    translation
    .unionByName(fallback)
    .dropDuplicates(["product_category_name"])
    .withColumn(
        "translation_quality_status",
        F.when(F.col("product_category_name_english").isNull(), F.lit("missing_translation"))
         .otherwise(F.lit("valid")),
    )
    .withColumn("_silver_processed_at", F.current_timestamp())
)

write_delta(translation, SILVER, "category_translation")

# COMMAND ----------

# ------------------------------------------------------------
# 10. PRODUCTS (silver.products)
# ------------------------------------------------------------

products_raw = clean_base("products")

products = products_raw.withColumn("product_category_name", F.lower(F.col("product_category_name")))

# Canonical renamed length columns (preserving original raw names too)
if "product_name_lenght" in products.columns:
    products = products.withColumn("product_name_length", F.col("product_name_lenght").cast("int"))
if "product_description_lenght" in products.columns:
    products = products.withColumn("product_description_length", F.col("product_description_lenght").cast("int"))

for col_name in ["product_name_lenght", "product_description_lenght", "product_photos_qty",
                 "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"]:
    if col_name in products.columns:
        products = products.withColumn(col_name, F.col(col_name).cast("int"))

products = products.join(
    translation.select("product_category_name", "product_category_name_english", "translation_source"),
    on="product_category_name",
    how="left",
)

prod_w = Window.partitionBy("product_id")
products = products.withColumn("_pk_count", F.count("*").over(prod_w))

products = add_quality_columns(
    products,
    reason_exprs=[
        F.when(F.col("product_category_name").isNull(), F.lit("missing_category_name")),
        F.when(
            F.col("product_category_name").isNotNull() & F.col("product_category_name_english").isNull(),
            F.lit("unmapped_category_translation"),
        ),
        F.when(F.col("product_weight_g").isNull() | (F.col("product_weight_g") <= 0), F.lit("missing_or_zero_weight")),
        F.when(F.col("product_photos_qty").isNull() | (F.col("product_photos_qty") < 0), F.lit("invalid_photos_qty")),
    ],
    severe_exprs=[
        F.when(F.col("product_id").isNull(), F.lit("missing_product_id")),
        F.when(F.col("_pk_count") > 1, F.lit("duplicate_product_id")),
        F.when(
            (F.col("product_weight_g") < 0)
            | (F.col("product_length_cm") < 0)
            | (F.col("product_height_cm") < 0)
            | (F.col("product_width_cm") < 0),
            F.lit("negative_dimension"),
        ),
    ],
).drop("_pk_count")

collect_rejected(products, "silver.products", "product_id", "product_integrity")
write_delta(products, SILVER, "products")

# COMMAND ----------

# ------------------------------------------------------------
# 11. ORDER REVIEWS (silver.order_reviews)
#     Preserves original Portuguese title & message (accents
#     and punctuation intact). Combines title + message cleanly
#     for downstream ML Enrichment. No ML predictions here!
# ------------------------------------------------------------

reviews_raw = clean_base(
    "order_reviews",
    preserve_newlines_cols=["review_comment_title", "review_comment_message"],
)

reviews = (
    reviews_raw
    .withColumn("_score_raw", F.col("review_score"))
    .withColumn("review_score", F.col("review_score").cast("int"))
    .withColumn("review_creation_date", F.to_timestamp("review_creation_date"))
    .withColumn("review_answer_timestamp", F.to_timestamp("review_answer_timestamp"))
    .withColumn(
        "review_comment_title_clean",
        F.when(
            F.col("review_comment_title").isNotNull(),
            F.trim(F.regexp_replace(F.col("review_comment_title"), r"\s+", " ")),
        ),
    )
    .withColumn(
        "review_comment_message_clean",
        F.when(
            F.col("review_comment_message").isNotNull(),
            F.trim(F.regexp_replace(F.col("review_comment_message"), r"\s+", " ")),
        ),
    )
)

# Exact same combination rule used in synthetic training data:
# title + " " + message (omitting nulls), trimmed & whitespace-collapsed.
reviews = reviews.withColumn(
    "review_text_combined",
    F.when(
        F.col("review_comment_title_clean").isNotNull() & F.col("review_comment_message_clean").isNotNull(),
        F.concat_ws(" ", F.col("review_comment_title_clean"), F.col("review_comment_message_clean")),
    )
    .when(F.col("review_comment_title_clean").isNotNull(), F.col("review_comment_title_clean"))
    .when(F.col("review_comment_message_clean").isNotNull(), F.col("review_comment_message_clean"))
    .otherwise(F.lit(None).cast("string")),
)

reviews = (
    reviews
    .withColumn("has_title", F.col("review_comment_title_clean").isNotNull())
    .withColumn("has_message", F.col("review_comment_message_clean").isNotNull())
    .withColumn("has_any_text", F.col("review_text_combined").isNotNull())
    .withColumn(
        "review_text_length",
        F.when(F.col("has_any_text"), F.length(F.col("review_text_combined"))).otherwise(F.lit(0)),
    )
    .withColumn(
        "review_text_quality",
        F.when(~F.col("has_any_text"), F.lit("empty"))
         .when(~F.col("review_text_combined").rlike(r"[A-Za-zÀ-ÿ]"), F.lit("non_text"))
         .when(F.col("review_text_length") < 4, F.lit("short"))
         .otherwise(F.lit("usable")),
    )
)

# Deterministic unique record key (review_id is not unique in source Olist CSV)
review_key_cols = [
    "review_id", "order_id", "review_score",
    "review_comment_title", "review_comment_message",
    "review_creation_date", "review_answer_timestamp",
]
reviews = reviews.withColumn(
    "review_record_id",
    F.sha2(F.to_json(F.struct(*[F.col(c) for c in review_key_cols])), 256),
)

rev_w = Window.partitionBy("review_record_id")
reviews = reviews.withColumn("_pk_count", F.count("*").over(rev_w))

reviews = add_quality_columns(
    reviews,
    reason_exprs=[
        F.when(F.col("_score_raw").isNotNull() & F.col("review_score").isNull(), F.lit("failed_score_cast")),
        F.when(
            F.col("review_answer_timestamp").isNotNull()
            & F.col("review_creation_date").isNotNull()
            & (F.col("review_answer_timestamp") < F.col("review_creation_date")),
            F.lit("answer_before_creation"),
        ),
        F.when(F.col("review_text_quality") == "non_text", F.lit("non_text_comment")),
    ],
    severe_exprs=[
        F.when(F.col("order_id").isNull(), F.lit("missing_order_id")),
        F.when(F.col("review_score").isNull() | ~F.col("review_score").between(1, 5), F.lit("invalid_review_score")),
        F.when(F.col("_pk_count") > 1, F.lit("exact_duplicate_review_record")),
    ],
).drop("_pk_count", "_score_raw")

collect_rejected(reviews, "silver.order_reviews", "review_record_id", "review_integrity")
write_delta(reviews, SILVER, "order_reviews")

# COMMAND ----------

# ------------------------------------------------------------
# 12. SELLER STANDARDIZATION POLICY
#     (silver.seller_location_standardized + monitoring report)
# ------------------------------------------------------------

seller_loc = (
    sellers
    .join(
        geolocation.select(
            F.col("geolocation_zip_code_prefix").alias("geo_zip"),
            F.col("city").alias("geo_city"),
            F.col("state").alias("geo_state"),
            F.col("latitude"),
            F.col("longitude"),
            F.col("has_multi_city_conflict"),
            F.col("has_multi_state_conflict"),
        ),
        sellers["seller_zip_code_prefix"] == F.col("geo_zip"),
        how="left",
    )
    .select(
        F.col("seller_id"),
        F.col("canonical_seller_id"),
        F.col("seller_zip_code_prefix").alias("original_zip_code"),
        F.col("seller_zip_code_prefix").alias("canonical_zip_code"),
        F.col("seller_city").alias("original_city"),
        F.coalesce(F.col("seller_city_normalized"), F.col("geo_city")).alias("canonical_city"),
        F.col("seller_state").alias("original_state"),
        F.coalesce(F.col("seller_state"), F.col("geo_state")).alias("canonical_state"),
        F.col("latitude"),
        F.col("longitude"),
        F.when(F.col("geo_zip").isNull(), F.lit("unmatched"))
         .when(F.col("has_multi_state_conflict") == True, F.lit("matched_state_conflict"))
         .when(F.col("has_multi_city_conflict") == True, F.lit("matched_city_conflict"))
         .when(F.col("seller_state") != F.col("geo_state"), F.lit("matched_seller_state_mismatch"))
         .otherwise(F.lit("matched_clean"))
         .alias("geolocation_match_status"),
        F.when(
            F.col("seller_zip_code_prefix").isNull()
            | F.col("seller_city").isNull()
            | F.col("seller_state").isNull(),
            F.lit("incomplete"),
        )
         .when(F.col("geo_zip").isNull(), F.lit("warning_no_geo"))
         .when(F.col("seller_state") != F.col("geo_state"), F.lit("warning_conflict"))
         .otherwise(F.lit("valid"))
         .alias("location_quality_status"),
        F.lit(STANDARDIZATION_POLICY_VERSION).alias("standardization_policy_version"),
        F.current_timestamp().alias("_silver_processed_at"),
    )
)

write_delta(seller_loc, SILVER, "seller_location_standardized")

seller_std_report = (
    seller_loc
    .groupBy("geolocation_match_status", "location_quality_status", "standardization_policy_version")
    .agg(F.countDistinct("seller_id").alias("seller_count"))
    .withColumn("run_id", F.lit(RUN_ID))
    .withColumn("reported_at", F.lit(PROCESSED_AT))
)
write_delta(seller_std_report, MONITORING, "seller_standardization_report")

# COMMAND ----------

# ------------------------------------------------------------
# 13. SILVER RELATIONAL & CONTEXT TABLES
# ------------------------------------------------------------

# 13.1 Order Context (1 row per order)
item_context = (
    items
    .join(
        products.select("product_id", "product_category_name_english"),
        on="product_id",
        how="left",
    )
    .groupBy("order_id")
    .agg(
        F.array_sort(F.collect_set("seller_id")).alias("seller_ids"),
        F.array_sort(F.collect_set("product_category_name_english")).alias("category_names"),
        F.countDistinct("seller_id").alias("seller_count"),
        F.countDistinct("product_category_name_english").alias("category_count"),
        F.countDistinct("product_id").alias("product_count"),
        F.count("*").alias("item_count"),
        F.sum("price").cast("decimal(12,2)").alias("item_value"),
        F.sum("freight_value").cast("decimal(12,2)").alias("freight_value"),
    )
)

order_context = (
    orders
    .join(item_context, on="order_id", how="left")
    .join(order_payment_summary.select("order_id", "total_payment_value", "payment_record_count"), on="order_id", how="left")
    .withColumn(
        "seller_id",
        F.when(F.col("seller_count") == 1, F.element_at("seller_ids", 1)),
    )
    .withColumn(
        "category_name",
        F.when(F.col("category_count") == 1, F.element_at("category_names", 1)),
    )
    .withColumn(
        "seller_attribution_status",
        F.when(F.col("seller_count") == 1, F.lit("single_seller"))
         .when(F.col("seller_count") > 1, F.lit("ambiguous_multiple_sellers"))
         .otherwise(F.lit("no_item_context")),
    )
    .withColumn(
        "category_attribution_status",
        F.when(F.col("category_count") == 1, F.lit("single_category"))
         .when(F.col("category_count") > 1, F.lit("ambiguous_multiple_categories"))
         .otherwise(F.lit("no_category_context")),
    )
)
write_delta(order_context, SILVER, "order_context")

# 13.2 Review Order Context (1 row per review_record_id; main input to ML Enrichment)
context_cols = [
    "order_id", "seller_id", "seller_count", "category_name", "category_count",
    "order_purchase_timestamp", "order_delivered_customer_date",
    "order_estimated_delivery_date", "order_status",
    "delivery_eligible", "is_late_delivery", "delivery_variance_days",
    "late_delivery_days", "delivery_delay_days",
    "item_count", "item_value", "freight_value",
    "seller_attribution_status", "category_attribution_status",
]

review_order_context = (
    reviews
    .join(order_context.select(*context_cols), on="order_id", how="left")
    .withColumn(
        "order_join_status",
        F.when(F.col("order_purchase_timestamp").isNotNull(), F.lit("matched"))
         .otherwise(F.lit("unmatched")),
    )
)
write_delta(review_order_context, SILVER, "review_order_context")

# 13.3 Order Geography Context
order_geo_context = (
    orders.select("order_id", "customer_id", "order_status", "delivery_eligible", "is_late_delivery")
    .join(
        customers.select(
            "customer_id",
            F.col("customer_zip_code_prefix").alias("customer_zip_code"),
            F.col("customer_city_normalized").alias("customer_city"),
            F.col("customer_state"),
        ),
        on="customer_id",
        how="left",
    )
    .join(
        order_context.select("order_id", "seller_id", "seller_attribution_status"),
        on="order_id",
        how="left",
    )
    .join(
        seller_loc.select(
            F.col("seller_id").alias("_s_id"),
            F.col("canonical_city").alias("seller_city"),
            F.col("canonical_state").alias("seller_state"),
        ),
        on=F.col("seller_id") == F.col("_s_id"),
        how="left",
    )
    .drop("_s_id")
    .withColumn(
        "is_same_state",
        F.when(
            F.col("customer_state").isNotNull() & F.col("seller_state").isNotNull(),
            F.col("customer_state") == F.col("seller_state"),
        ),
    )
)
write_delta(order_geo_context, SILVER, "order_geography_context")

# 13.4 Seller Category Context
seller_category_context = (
    items
    .join(products.select("product_id", F.col("product_category_name_english").alias("category_name")), on="product_id", how="left")
    .groupBy("seller_id", "category_name")
    .agg(
        F.count("*").alias("item_count"),
        F.countDistinct("order_id").alias("order_count"),
        F.countDistinct("product_id").alias("product_count"),
        F.sum("price").cast("decimal(12,2)").alias("item_value"),
        F.sum("freight_value").cast("decimal(12,2)").alias("freight_value"),
    )
    .withColumn("_silver_processed_at", F.current_timestamp())
)
write_delta(seller_category_context, SILVER, "seller_category_context")

# COMMAND ----------

# ------------------------------------------------------------
# 14. SAVE QUARANTINE & SILVER PIPELINE RUN LOG
# ------------------------------------------------------------

from functools import reduce

quarantine_specs = [
    ("customers", "customer_id", "customer_pk_integrity"),
    ("sellers", "seller_id", "seller_pk_integrity"),
    ("geolocation", "geolocation_zip_code_prefix", "geo_zip_integrity"),
    ("orders", "order_id", "order_pk_integrity"),
    ("order_items", "order_id", "order_item_integrity"),
    ("order_payments", "order_id", "payment_integrity"),
    ("products", "product_id", "product_integrity"),
    ("order_reviews", "review_record_id", "review_integrity"),
]

fresh_rejected = [
    spark.table(f"{CATALOG}.{SILVER}.{tbl}")
    .filter(F.col("_silver_quality_status") == "quarantined")
    .select(
        F.lit(RUN_ID).alias("run_id"),
        F.lit(f"silver.{tbl}").alias("source_table"),
        F.coalesce(F.col(id_col).cast("string"), F.lit("NULL_ID")).alias("record_id"),
        F.lit(rule_name).alias("validation_rule"),
        F.concat_ws("; ", F.col("_silver_quality_reasons")).alias("rejection_reason"),
        F.col("_silver_processed_at").alias("processed_at"),
        F.col("_source_file"),
        F.col("_batch_id"),
    )
    for tbl, id_col, rule_name in quarantine_specs
]

all_rejected = reduce(lambda a, b: a.unionByName(b), fresh_rejected)
write_delta(all_rejected, MONITORING, "silver_rejected_records", mode="overwrite")
rejected_count = spark.table(f"{CATALOG}.{MONITORING}.silver_rejected_records").count()

silver_tables = [
    "customers", "sellers", "geolocation", "orders", "order_items",
    "order_payments", "order_payment_summary", "category_translation",
    "products", "order_reviews", "seller_location_standardized",
    "order_context", "review_order_context", "order_geography_context",
    "seller_category_context",
]

summary_rows = []
for tbl in silver_tables:
    cnt = spark.table(f"{CATALOG}.{SILVER}.{tbl}").count()
    summary_rows.append((RUN_ID, tbl, int(cnt), PROCESSED_AT))
    print(f"silver.{tbl}: {cnt:,} rows")

run_df = spark.createDataFrame(
    [(RUN_ID, "silver_build", PROCESSED_AT, len(silver_tables), int(rejected_count), "COMPLETED")],
    ["run_id", "stage", "completed_at", "tables_written", "quarantined_records", "status"],
)
write_delta(run_df, MONITORING, "silver_pipeline_runs", mode="append")

print(f"\nSILVER BUILD COMPLETED | Run ID: {RUN_ID} | Quarantined rows: {rejected_count}")
