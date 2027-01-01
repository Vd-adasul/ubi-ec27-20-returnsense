# Databricks notebook source

# ============================================================
# RETURNSENSE — 03_GEMINI_ML_PREPARE_REVIEWS
# Purpose: Create returnsense.ml_enriched schema, build
#          versioned taxonomy & category_issue_mapping tables,
#          run langdetect, and translate non-Portuguese reviews
#          into Brazilian Portuguese (pt-BR) with SHA-256 hash
#          caching while preserving original text.
# ============================================================

# Note: On Databricks Free Edition, outbound package downloads
# may be restricted. We try installing langdetect/argostranslate
# gracefully and record exact status rather than failing silently.

# COMMAND ----------

from datetime import datetime, timezone
import hashlib
import re
from pyspark.sql import functions as F
from pyspark.sql.types import StructType, StructField, StringType, DoubleType, BooleanType, IntegerType

CATALOG = "returnsense"
SILVER = "silver"
ML_SCHEMA = "ml_enriched"
TAXONOMY_VERSION = "v1.0"
RUN_AT = datetime.now(timezone.utc).isoformat()

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{ML_SCHEMA}")

# ------------------------------------------------------------
# 1. VERSIONED TAXONOMY TABLES
# ------------------------------------------------------------

main_causes_data = [
    ("logistics", "Delivery, shipping, tracking, carrier or transit-related dissatisfaction.", True, TAXONOMY_VERSION),
    ("product_quality", "Product is damaged, defective, incomplete, incorrect or materially below expectation.", True, TAXONOMY_VERSION),
    ("seller_behavior", "Seller-controlled listing, communication, service, packaging or order-handling problem.", True, TAXONOMY_VERSION),
    ("no_complaint", "Positive feedback or text that does not express an actionable complaint.", False, TAXONOMY_VERSION),
    ("unknown", "Insufficient evidence or an issue that cannot be mapped to the controlled taxonomy.", False, TAXONOMY_VERSION),
]
spark.createDataFrame(
    main_causes_data,
    ["main_cause_code", "definition", "is_actionable_complaint", "taxonomy_version"],
).write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(
    f"{CATALOG}.{ML_SCHEMA}.taxonomy_main_causes"
)

specific_issues_data = [
    # Logistics (6)
    ("logistics", "late_delivery", "Order arrived after the promised or estimated delivery date.", True),
    ("logistics", "non_delivery", "Customer states that the order never arrived.", True),
    ("logistics", "tracking_problem", "Tracking code or shipment status is missing, stuck or not updating.", True),
    ("logistics", "carrier_problem", "Customer explicitly reports a problem with the carrier or delivery service.", True),
    ("logistics", "delivery_location_issue", "Order delivered to wrong address/location/recipient or mishandled attempt.", True),
    ("logistics", "damaged_during_transit", "Customer explicitly attributes damage to shipping or transportation.", True),
    # Product quality (9)
    ("product_quality", "physical_damage", "Product arrived physically damaged, cracked, scratched or broken.", True),
    ("product_quality", "display_damage", "Screen, monitor or display arrived cracked, damaged or defective.", True),
    ("product_quality", "hardware_failure", "Hardware component fails, overheats, disconnects or behaves abnormally.", True),
    ("product_quality", "broken_component", "A physical component or part is broken.", True),
    ("product_quality", "missing_component", "A required part, accessory or component is missing.", True),
    ("product_quality", "wrong_product", "Item received is different from the item ordered.", True),
    ("product_quality", "not_as_described", "Product does not match stated features, specifications or condition.", True),
    ("product_quality", "poor_material_quality", "Materials or construction quality are poor or flimsy.", True),
    ("product_quality", "functional_failure", "Product does not perform its intended function.", True),
    # Seller behavior (6)
    ("seller_behavior", "inaccurate_listing", "Seller listing contains inaccurate, misleading or incomplete info.", True),
    ("seller_behavior", "seller_unresponsive", "Seller does not respond to customer messages or requests.", True),
    ("seller_behavior", "poor_customer_service", "Inadequate assistance, rude treatment or unresolved support.", True),
    ("seller_behavior", "inadequate_packaging", "Packaging insufficient and attributed to seller preparation.", True),
    ("seller_behavior", "incorrect_order_handling", "Seller mishandled, prepared or dispatched the order incorrectly.", True),
    ("seller_behavior", "documentation_issue", "Invoice, receipt or warranty documentation missing or incorrect.", True),
    # Special outcomes (3)
    ("no_complaint", "not_applicable", "Positive or non-complaint text.", False),
    ("unknown", "insufficient_evidence", "Text too vague, short or context-poor to classify.", False),
    ("unknown", "other_or_unmapped", "Complaint exists outside the v1.0 specific-issue taxonomy.", False),
]

spark.createDataFrame(
    [(mc, si, desc, is_c, TAXONOMY_VERSION) for mc, si, desc, is_c in specific_issues_data],
    ["main_cause_code", "specific_issue_code", "issue_description", "is_complaint_issue", "taxonomy_version"],
).write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(
    f"{CATALOG}.{ML_SCHEMA}.taxonomy_specific_issues"
)

# Category-to-issue compatibility reference table
categories_df = (
    spark.table(f"{CATALOG}.{SILVER}.products")
    .select(F.col("product_category_name_english").alias("product_category"))
    .filter(F.col("product_category").isNotNull())
    .distinct()
)
cat_list = [r["product_category"] for r in categories_df.collect()]

display_categories = {
    "gaming_pc", "computers", "computers_accessories", "electronics",
    "telephony", "fixed_telephony", "tablets_printing_image",
    "audio", "cine_photo", "consoles_games", "small_appliances",
}
hardware_categories = display_categories | {
    "home_appliances", "home_appliances_2", "air_conditioning",
    "small_appliances_home_oven_and_coffee", "portable_kitchen_appliances_and_food_preparers",
    "auto", "musical_instruments", "watches_gifts",
}

mapping_rows = []
for cat in sorted(cat_list):
    for mc, si, desc, is_c in specific_issues_data:
        if not is_c:
            continue
        applicable = True
        if si == "display_damage" and cat not in display_categories:
            applicable = False
        elif si == "hardware_failure" and cat not in hardware_categories:
            applicable = False
        mapping_rows.append((cat, mc, si, desc, applicable, "taxonomy_rule_v1", TAXONOMY_VERSION))

spark.createDataFrame(
    mapping_rows,
    ["product_category", "main_cause_code", "specific_issue_code", "issue_description", "is_applicable", "mapping_source", "mapping_version"],
).write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(
    f"{CATALOG}.{ML_SCHEMA}.category_issue_mapping"
)

print(f"Saved taxonomy tables & category_issue_mapping ({len(mapping_rows):,} rows across {len(cat_list)} categories).")

# COMMAND ----------

# ------------------------------------------------------------
# 2. LANGUAGE DETECTION (langdetect)
# ------------------------------------------------------------

try:
    from langdetect import detect_langs, DetectorFactory
    DetectorFactory.seed = 42
    LANGDETECT_AVAILABLE = True
    print("langdetect available.")
except ImportError:
    LANGDETECT_AVAILABLE = False
    print("langdetect not installed. Install with: %pip install langdetect")

try:
    import argostranslate.translate as argos_translate
    ARGOS_AVAILABLE = True
    print("argostranslate available.")
except ImportError:
    ARGOS_AVAILABLE = False
    print("argostranslate not installed. Non-pt rows will be marked 'translator_unavailable' (no silent overwrite).")

# Read usable review texts from Silver
reviews_src = (
    spark.table(f"{CATALOG}.{SILVER}.review_order_context")
    .select(
        "review_record_id",
        "order_id",
        "review_text_combined",
        "has_any_text",
        "review_text_quality",
        "review_text_length",
    )
    .toPandas()
)

def detect_language_safe(text, quality):
    if text is None or not str(text).strip() or quality in ("empty", "non_text"):
        return "und", 0.0, "skipped_empty_or_non_text"
    cleaned = str(text).strip()
    if len(cleaned) < 8 or not re.search(r"[A-Za-zÀ-ÿ]{3,}", cleaned):
        return "und", 0.0, "insufficient_text"
    if not LANGDETECT_AVAILABLE:
        # Conservative heuristic fallback when langdetect package is absent
        return "pt", 0.50, "heuristic_default_pt_no_langdetect"
    try:
        candidates = detect_langs(cleaned)
        if not candidates:
            return "und", 0.0, "no_candidate"
        top = candidates[0]
        return str(top.lang), float(top.prob), "langdetect_ok"
    except Exception:
        return "und", 0.0, "langdetect_error"

def text_hash(text):
    norm = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()

lang_rows = []
trans_cache = {}
trans_rows = []

for row in reviews_src.itertuples(index=False):
    txt = row.review_text_combined
    lang, conf, det_status = detect_language_safe(txt, row.review_text_quality)
    lang_rows.append((row.review_record_id, row.order_id, lang, conf, det_status, RUN_AT))

    # Translation policy: keep Portuguese as-is; translate en/es/other if Argos package available
    if not txt or row.review_text_quality in ("empty", "non_text"):
        trans_rows.append((row.review_record_id, None, lang, "pt-BR", None, "skipped_empty", None, None, None, RUN_AT))
    elif lang == "pt":
        trans_rows.append((row.review_record_id, txt, lang, "pt-BR", txt, "kept_original_pt", None, None, None, RUN_AT))
    elif lang == "und":
        trans_rows.append((row.review_record_id, txt, lang, "pt-BR", txt, "untranslated_und", None, None, None, RUN_AT))
    else:
        key = (lang, text_hash(txt))
        if key in trans_cache:
            translated_txt, status, pkg_name, err = trans_cache[key]
        elif ARGOS_AVAILABLE:
            try:
                installed = argos_translate.get_installed_languages()
                src_l = next((l for l in installed if l.code == lang), None)
                tgt_l = next((l for l in installed if l.code.startswith("pt")), None)
                if src_l and tgt_l:
                    translation_obj = src_l.get_translation(tgt_l)
                    if translation_obj:
                        translated_txt = translation_obj.translate(txt)
                        status = "translated_argos"
                        pkg_name = f"argos_{lang}_to_pt"
                        err = None
                    else:
                        translated_txt, status, pkg_name, err = txt, "unsupported_pair", None, f"no_direct_model_{lang}_to_pt"
                else:
                    translated_txt, status, pkg_name, err = txt, "unsupported_pair", None, f"missing_lang_pack_{lang}_or_pt"
            except Exception as exc:
                translated_txt, status, pkg_name, err = txt, "translation_error", None, str(exc)[:200]
            trans_cache[key] = (translated_txt, status, pkg_name, err)
        else:
            translated_txt, status, pkg_name, err = txt, "translator_unavailable", None, "argostranslate_not_installed"
            trans_cache[key] = (translated_txt, status, pkg_name, err)

        trans_rows.append((
            row.review_record_id, txt, lang, "pt-BR", translated_txt,
            status, pkg_name, key[1], err, RUN_AT,
        ))

lang_schema = StructType([
    StructField("review_record_id", StringType(), False),
    StructField("order_id", StringType(), True),
    StructField("language_detected", StringType(), True),
    StructField("detection_confidence", DoubleType(), True),
    StructField("detection_status", StringType(), True),
    StructField("detected_at", StringType(), True),
])

trans_schema = StructType([
    StructField("review_record_id", StringType(), False),
    StructField("original_text", StringType(), True),
    StructField("source_language", StringType(), True),
    StructField("target_language", StringType(), True),
    StructField("translated_text_pt", StringType(), True),
    StructField("translation_status", StringType(), True),
    StructField("translation_model", StringType(), True),
    StructField("text_cache_hash", StringType(), True),
    StructField("translation_error", StringType(), True),
    StructField("translated_at", StringType(), True),
])

spark.createDataFrame(lang_rows, lang_schema).write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(
    f"{CATALOG}.{ML_SCHEMA}.review_language_detection"
)
spark.createDataFrame(trans_rows, trans_schema).write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(
    f"{CATALOG}.{ML_SCHEMA}.review_translation"
)

print("\nLanguage Detection Distribution:")
display(spark.table(f"{CATALOG}.{ML_SCHEMA}.review_language_detection").groupBy("language_detected", "detection_status").count().orderBy(F.desc("count")))

print("\nTranslation Status Distribution:")
display(spark.table(f"{CATALOG}.{ML_SCHEMA}.review_translation").groupBy("source_language", "translation_status").count().orderBy(F.desc("count")))

print("\n03_ML_PREPARE_REVIEWS COMPLETED.")
