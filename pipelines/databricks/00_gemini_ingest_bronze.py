# Databricks notebook source

# ============================================================
# RETURNSENSE — 00_INGEST_BRONZE
# Purpose: Ingest the 9 original Olist CSV files into Bronze
# ============================================================

from datetime import datetime, timezone
from pyspark.sql import functions as F

# ------------------------------------------------------------
# 1. PROJECT CONFIGURATION
# ------------------------------------------------------------

RAW_PATH = "/Volumes/returnsense/raw/olist_raw"
CATALOG = "returnsense"
BRONZE_SCHEMA = "bronze"

BATCH_ID = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

# ------------------------------------------------------------
# 2. CREATE BRONZE SCHEMA
# ------------------------------------------------------------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{BRONZE_SCHEMA}")

# ------------------------------------------------------------
# 3. MAP SOURCE CSV FILES TO BRONZE TABLE NAMES
# ------------------------------------------------------------

files = {
    "olist_orders_dataset.csv": "orders",
    "olist_customers_dataset.csv": "customers",
    "olist_order_items_dataset.csv": "order_items",
    "olist_order_payments_dataset.csv": "order_payments",
    "olist_order_reviews_dataset.csv": "order_reviews",
    "olist_products_dataset.csv": "products",
    "olist_sellers_dataset.csv": "sellers",
    "olist_geolocation_dataset.csv": "geolocation",
    "product_category_name_translation.csv": "category_translation"
}

# ------------------------------------------------------------
# 4. CHECK SOURCE FILES
# ------------------------------------------------------------

available_files = {
    item.name.rstrip("/")
    for item in dbutils.fs.ls(RAW_PATH)
}

missing_files = sorted(set(files.keys()) - available_files)

if missing_files:
    raise FileNotFoundError(
        f"Missing source files: {missing_files}"
    )

print("All 9 source files found.")

# ------------------------------------------------------------
# 5. INGEST EACH CSV INTO A BRONZE DELTA TABLE
# ------------------------------------------------------------

ingestion_results = []

for file_name, table_name in files.items():

    print(f"\nProcessing: {file_name}")

    # Reviews contain embedded newlines.
    # Other CSV files use standard line-based parsing.

    is_review_file = (
        file_name == "olist_order_reviews_dataset.csv"
    )

    df = (
        spark.read
        .format("csv")
        .option("header", "true")
        .option("inferSchema", "false")
        .option("mode", "FAILFAST")
        .option("encoding", "UTF-8")
        .option("multiLine", is_review_file)
        .option("escape", '"')
        .load(f"{RAW_PATH}/{file_name}")
    )

    # Add ingestion metadata without changing source columns.

    df = (
        df
        .withColumn("_source_file", F.lit(file_name))
        .withColumn("_batch_id", F.lit(BATCH_ID))
        .withColumn("_ingested_at", F.current_timestamp())
    )

    target_table = f"{CATALOG}.{BRONZE_SCHEMA}.{table_name}"

    # Static Olist snapshot: overwrite is intentional.
    # Original CSV files remain untouched.

    (
        df.write
        .format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(target_table)
    )

    row_count = spark.table(target_table).count()

    ingestion_results.append(
        (table_name, row_count, target_table)
    )

    print(f"Created: {target_table}")
    print(f"Rows: {row_count}")

# ------------------------------------------------------------
# 6. INGESTION SUMMARY
# ------------------------------------------------------------

summary_df = spark.createDataFrame(
    ingestion_results,
    ["table_name", "row_count", "table_location"]
)

display(summary_df)

print("\nBRONZE INGESTION COMPLETED.")
print(f"Batch ID: {BATCH_ID}")
