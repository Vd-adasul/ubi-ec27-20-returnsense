# Databricks notebook source

# ============================================================
# RETURNSENSE — 04_GEMINI_ML_DATASETS_AND_LABELS
# Purpose: Load & validate synthetic_reviews_pt.csv into
#          returnsense.ml_enriched.synthetic_training_data,
#          import human-labelled real reviews (including the
#          80-review AC-01 holdout set), and verify strict
#          anti-leakage separation.
# ============================================================

import os
from pyspark.sql import functions as F

CATALOG = "returnsense"
ML_SCHEMA = "ml_enriched"
MONITORING = "monitoring"

VOLUME_DIR = "/Volumes/returnsense/raw/olist_raw"
SYNTH_CSV = f"{VOLUME_DIR}/synthetic_reviews_pt.csv"
HUMAN_LABELS_CSV = f"{VOLUME_DIR}/returnsense_review_labels_80_completed.csv"

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{ML_SCHEMA}")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{MONITORING}")

EXPECTED_SYNTH_COLS = [
    "synthetic_id", "review_comment_title", "review_comment_message",
    "review_text_combined", "product_category", "review_score",
    "main_cause", "specific_issue", "secondary_causes", "difficulty_type",
    "evidence_span_pt", "language", "is_synthetic", "taxonomy_version",
    "generator_seed",
]

ALLOWED_MAIN_CAUSES = ["logistics", "product_quality", "seller_behavior", "no_complaint", "unknown"]
ALLOWED_4_HUMAN = ["logistics", "product_quality", "seller_behavior", "unknown"]

# ------------------------------------------------------------
# 1. LOAD & VALIDATE SYNTHETIC TRAINING DATA
# ------------------------------------------------------------

if not os.path.exists(SYNTH_CSV):
    raise FileNotFoundError(
        f"Upload synthetic_reviews_pt.csv to {SYNTH_CSV} before running this notebook."
    )

synth_df = (
    spark.read
    .format("csv")
    .option("header", "true")
    .option("multiLine", "true")
    .option("escape", '"')
    .option("encoding", "UTF-8")
    .load(SYNTH_CSV)
)

# Strip BOM from first column if present
clean_cols = [c.replace("\ufeff", "").strip() for c in synth_df.columns]
synth_df = synth_df.toDF(*clean_cols)

missing_cols = [c for c in EXPECTED_SYNTH_COLS if c not in synth_df.columns]
if missing_cols:
    raise ValueError(f"Synthetic CSV missing required columns: {missing_cols}")

synth_df = (
    synth_df
    .select(*EXPECTED_SYNTH_COLS)
    .withColumn("review_score", F.col("review_score").cast("int"))
    .withColumn("is_synthetic", F.lower(F.col("is_synthetic")) == "true")
    .withColumn("generator_seed", F.col("generator_seed").cast("int"))
    .withColumn("_loaded_at", F.current_timestamp())
)

# Validate quotas, taxonomy & evidence integrity
total_synth = synth_df.count()
invalid_cause = synth_df.filter(~F.col("main_cause").isin(*ALLOWED_MAIN_CAUSES)).count()
bad_evidence = synth_df.filter(
    F.col("evidence_span_pt").isNull()
    | ~F.expr("instr(review_text_combined, evidence_span_pt) > 0")
).count()
non_synth_flag = synth_df.filter(F.col("is_synthetic") != True).count()

assert invalid_cause == 0, f"Found {invalid_cause} invalid main_cause rows"
assert non_synth_flag == 0, f"Found {non_synth_flag} rows with is_synthetic != true"

(
    synth_df.write
    .format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .saveAsTable(f"{CATALOG}.{ML_SCHEMA}.synthetic_training_data")
)

print(f"Loaded synthetic_training_data: {total_synth:,} rows | bad_evidence={bad_evidence}")
display(synth_df.groupBy("main_cause", "specific_issue").count().orderBy("main_cause", "specific_issue"))

# COMMAND ----------

# ------------------------------------------------------------
# 2. LOAD & VALIDATE HUMAN-LABELLED REAL REVIEWS (AC-01)
# ------------------------------------------------------------

if os.path.exists(HUMAN_LABELS_CSV):
    human_df = (
        spark.read
        .format("csv")
        .option("header", "true")
        .option("multiLine", "true")
        .option("escape", '"')
        .option("encoding", "UTF-8")
        .load(HUMAN_LABELS_CSV)
    )
    h_cols = [c.replace("\ufeff", "").strip() for c in human_df.columns]
    human_df = human_df.toDF(*h_cols)

    human_clean = (
        human_df
        .withColumn("review_score", F.col("review_score").cast("int"))
        .withColumn("human_label", F.lower(F.trim(F.col("human_label"))))
        .withColumn("label_source", F.lit("ac01_80_review_holdout"))
        .withColumn("_loaded_at", F.current_timestamp())
    )

    invalid_h = human_clean.filter(
        F.col("human_label").isNull() | ~F.col("human_label").isin(*ALLOWED_4_HUMAN)
    ).count()
    assert invalid_h == 0, f"Found {invalid_h} invalid human labels"

    # Anti-leakage check against synthetic_training_data
    synth_texts = synth_df.select(F.lower(F.trim("review_text_combined")).alias("txt"))
    overlap = (
        human_clean
        .filter(F.length(F.trim("review_comment_message")) >= 12)
        .select(F.lower(F.trim("review_comment_message")).alias("txt"))
        .join(synth_texts, on="txt", how="inner")
        .count()
    )
    assert overlap == 0, f"LEAKAGE DETECTED: {overlap} holdout reviews appear in synthetic data!"

    (
        human_clean.write
        .format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(f"{CATALOG}.{ML_SCHEMA}.review_human_labels")
    )

    # Also mirror to monitoring.review_labeling_sample for backward compatibility
    (
        human_clean.select(
            "review_record_id", "review_id", "order_id", "review_score",
            "review_comment_message", "human_label", "labeler_notes"
        ).write
        .format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(f"{CATALOG}.{MONITORING}.review_labeling_sample")
    )

    print(f"Loaded review_human_labels: {human_clean.count()} rows | leakage_overlap={overlap}")
    display(human_clean.groupBy("human_label").count().orderBy(F.desc("count")))
else:
    print(f"INFO: {HUMAN_LABELS_CSV} not found yet. Upload it to enable AC-01 evaluation.")

print("\n04_ML_DATASETS_AND_LABELS COMPLETED.")
