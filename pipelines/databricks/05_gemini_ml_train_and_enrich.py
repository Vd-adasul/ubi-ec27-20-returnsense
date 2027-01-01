# Databricks notebook source

# ============================================================
# RETURNSENSE — 05_GEMINI_ML_TRAIN_AND_ENRICH
# Purpose: Train & benchmark TF-IDF (word + char_wb) models
#          (MultinomialNB, LogisticRegression, LinearSVC) on
#          synthetic_training_data, calibrate hierarchical
#          Logistic Regression (Main Cause + Specific Issue),
#          evaluate on real human-labelled reviews (AC-01),
#          log to model_registry & model_evaluation_runs, and
#          classify ALL usable reviews in Silver with 3-part
#          traceable evidence.
# ============================================================

from datetime import datetime, timezone
from uuid import uuid4
import json
import re
import unicodedata

import numpy as np
import pandas as pd
from scipy.sparse import hstack
from pyspark.sql import functions as F
from pyspark.sql.types import (
    StructType, StructField, StringType, DoubleType, BooleanType
)
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.svm import LinearSVC

CATALOG = "returnsense"
SILVER = "silver"
ML_SCHEMA = "ml_enriched"
MONITORING = "monitoring"

MODEL_NAME = "hierarchical_tfidf_logistic_regression"
MODEL_VERSION = "v1.0"
TAXONOMY_VERSION = "v1.0"
RUN_ID = str(uuid4())
RUN_AT = datetime.now(timezone.utc).isoformat()

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{ML_SCHEMA}")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{MONITORING}")

# ------------------------------------------------------------
# 1. TEXT NORMALIZATION & TF-IDF BUILDER
# ------------------------------------------------------------

def normalize_pt(text):
    if text is None or (isinstance(text, float) and np.isnan(text)):
        return ""
    s = str(text).lower().strip()
    s = re.sub(r"\s+", " ", s)
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))


def make_tfidf(min_df=2, max_word=25000, max_char=35000):
    return FeatureUnion([
        (
            "word",
            TfidfVectorizer(
                ngram_range=(1, 2),
                min_df=min_df,
                max_features=max_word,
                sublinear_tf=True,
            ),
        ),
        (
            "char_wb",
            TfidfVectorizer(
                analyzer="char_wb",
                ngram_range=(3, 5),
                min_df=min_df,
                max_features=max_char,
                sublinear_tf=True,
            ),
        ),
    ])


DISPLAY_CATEGORIES = {
    "gaming_pc", "computers", "computers_accessories", "electronics",
    "telephony", "fixed_telephony", "tablets_printing_image",
    "audio", "cine_photo", "consoles_games", "small_appliances",
}
HARDWARE_CATEGORIES = DISPLAY_CATEGORIES | {
    "home_appliances", "home_appliances_2", "air_conditioning",
    "small_appliances_home_oven_and_coffee",
    "portable_kitchen_appliances_and_food_preparers",
    "auto", "musical_instruments", "watches_gifts",
}


def apply_category_mask(probs, classes, cats):
    masked = probs.copy()
    disp_idx = classes.index("display_damage") if "display_damage" in classes else None
    hw_idx = classes.index("hardware_failure") if "hardware_failure" in classes else None
    for i, cat in enumerate(cats):
        if disp_idx is not None and cat not in DISPLAY_CATEGORIES:
            masked[i, disp_idx] = 0.0
        if hw_idx is not None and cat not in HARDWARE_CATEGORIES:
            masked[i, hw_idx] = 0.0
        s = masked[i].sum()
        if s > 0:
            masked[i] /= s
        else:
            masked[i] = probs[i]
    return masked


# ------------------------------------------------------------
# 2. LOAD SYNTHETIC TRAINING DATA
# ------------------------------------------------------------

synth = spark.table(f"{CATALOG}.{ML_SCHEMA}.synthetic_training_data").toPandas()
synth["text_norm"] = synth["review_text_combined"].apply(normalize_pt)

groups = synth["evidence_span_pt"].fillna("").apply(normalize_pt)
gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
tr_idx, va_idx = next(gss.split(synth, synth["main_cause"], groups=groups))

X_train = synth["text_norm"].iloc[tr_idx]
X_val = synth["text_norm"].iloc[va_idx]
cat_train = synth["product_category"].fillna("unknown_cat").iloc[tr_idx].values
cat_val = synth["product_category"].fillna("unknown_cat").iloc[va_idx].values
y_train_mc = synth["main_cause"].iloc[tr_idx]
y_val_mc = synth["main_cause"].iloc[va_idx]
y_train_si = synth["specific_issue"].iloc[tr_idx]
y_val_si = synth["specific_issue"].iloc[va_idx]

# ------------------------------------------------------------
# 3. BENCHMARK NB / LOGISTIC REGRESSION / LINEAR SVC
# ------------------------------------------------------------

benchmarks = []
candidates = {
    "MultinomialNB": MultinomialNB(alpha=0.5),
    "LogisticRegression": LogisticRegression(C=2.0, max_iter=2000, class_weight="balanced", random_state=42),
    "LinearSVC": LinearSVC(C=1.0, class_weight="balanced", random_state=42),
}

for name, clf in candidates.items():
    pipe = Pipeline([("tfidf", make_tfidf()), ("clf", clf)])
    pipe.fit(X_train, y_train_mc)
    vp = pipe.predict(X_val)
    benchmarks.append((
        name,
        float(accuracy_score(y_val_mc, vp)),
        float(f1_score(y_val_mc, vp, average="macro")),
    ))
    print(f"Benchmark {name:20s} | SynVal Acc={benchmarks[-1][1]:.2%} MacroF1={benchmarks[-1][2]:.4f}")

# ------------------------------------------------------------
# 4. TRAIN CALIBRATED HIERARCHICAL LOGISTIC REGRESSION
# ------------------------------------------------------------

tfidf_l1 = make_tfidf()
X_tr_vec = tfidf_l1.fit_transform(X_train)
X_val_vec = tfidf_l1.transform(X_val)

base_lr_l1 = LogisticRegression(C=2.0, max_iter=2000, class_weight="balanced", random_state=42)
cal_lr_l1 = CalibratedClassifierCV(base_lr_l1, method="sigmoid", cv=5)
cal_lr_l1.fit(X_tr_vec, y_train_mc)

# Also fit an uncalibrated LR for interpretable feature-token model evidence
explain_lr = LogisticRegression(C=2.0, max_iter=2000, class_weight="balanced", random_state=42)
explain_lr.fit(X_tr_vec, y_train_mc)
word_vocab = tfidf_l1.transformer_list[0][1].get_feature_names_out()
n_word_feats = len(word_vocab)

classes_l1 = list(cal_lr_l1.classes_)
val_probs = cal_lr_l1.predict_proba(X_val_vec)
val_conf = val_probs.max(axis=1)
abstain_threshold = min(0.35, round(float(np.quantile(val_conf, 0.05)), 2))
review_threshold = 0.55

# Level 2 per-parent specific-issue classifiers (dedicated TF-IDF + category OHE + masking)
l2_models = {}
for parent in ["logistics", "product_quality", "seller_behavior", "unknown"]:
    mask_tr = (y_train_mc == parent).values
    if mask_tr.sum() > 0 and y_train_si.iloc[mask_tr].nunique() >= 2:
        vec_p = make_tfidf(min_df=1, max_word=15000, max_char=25000)
        ohe_p = OneHotEncoder(handle_unknown="ignore")
        X_p_tr = hstack([
            vec_p.fit_transform(X_train.iloc[mask_tr]),
            ohe_p.fit_transform(cat_train[mask_tr].reshape(-1, 1)),
        ]).tocsr()
        clf_l2 = LogisticRegression(C=2.0, max_iter=2000, class_weight="balanced", random_state=42)
        clf_l2.fit(X_p_tr, y_train_si.iloc[mask_tr])
        l2_models[parent] = {
            "tfidf": vec_p,
            "ohe": ohe_p,
            "clf": clf_l2,
            "classes": list(clf_l2.classes_),
        }

print(f"Trained hierarchical LR | abstain_threshold={abstain_threshold} | review_threshold={review_threshold}")

# COMMAND ----------

# ------------------------------------------------------------
# 5. EVALUATE ON HUMAN-LABELLED REAL REVIEWS (AC-01)
# ------------------------------------------------------------

real_labels_4 = ["logistics", "product_quality", "seller_behavior", "unknown"]
human_table = f"{CATALOG}.{ML_SCHEMA}.review_human_labels"

ac01_agreement = None
ac01_macro_f1 = None
ac01_status = "NO_HUMAN_LABELS"
human_count = 0

if spark.catalog.tableExists(human_table):
    human_pdf = spark.table(human_table).toPandas()
    human_count = len(human_pdf)
    human_pdf["text_norm"] = human_pdf["review_comment_message"].apply(normalize_pt)
    X_h = tfidf_l1.transform(human_pdf["text_norm"])
    probs_h = cal_lr_l1.predict_proba(X_h)
    preds_raw = [classes_l1[i] for i in probs_h.argmax(axis=1)]
    confs_h = probs_h.max(axis=1)

    preds_4 = []
    for p, c in zip(preds_raw, confs_h):
        if c < abstain_threshold or p == "no_complaint":
            preds_4.append("unknown")
        else:
            preds_4.append(p)

    y_h = human_pdf["human_label"].str.strip().str.lower().values
    ac01_agreement = float(accuracy_score(y_h, preds_4))
    ac01_macro_f1 = float(f1_score(y_h, preds_4, labels=real_labels_4, average="macro", zero_division=0))
    ac01_correct = int((np.array(preds_4) == y_h).sum())
    ac01_status = "PASS" if (human_count >= 80 and ac01_agreement >= 0.70) else "NOT_MET"

    print(f"AC-01 Evaluation: {ac01_correct}/{human_count} = {ac01_agreement:.2%} | MacroF1={ac01_macro_f1:.4f} | Status={ac01_status}")

    eval_df = spark.createDataFrame(
        [(
            RUN_ID, MODEL_NAME, MODEL_VERSION, TAXONOMY_VERSION,
            human_count, ac01_correct, ac01_agreement, ac01_macro_f1,
            bool(human_count >= 80), bool(ac01_agreement >= 0.70), ac01_status, RUN_AT,
        )],
        [
            "run_id", "model_name", "model_version", "taxonomy_version",
            "label_count", "correct_count", "agreement", "macro_f1",
            "meets_80_review_minimum", "meets_70_percent_target", "status", "evaluated_at",
        ],
    )
    eval_df.write.format("delta").mode("append").saveAsTable(f"{CATALOG}.{ML_SCHEMA}.model_evaluation_runs")

    # Mirror to monitoring.classification_evaluations for compatibility
    eval_df.select(
        F.col("run_id").alias("evaluation_id"),
        "evaluated_at", "label_count", "correct_count", "agreement",
        "meets_80_review_minimum", "meets_70_percent_target", "status",
    ).write.format("delta").mode("append").saveAsTable(f"{CATALOG}.{MONITORING}.classification_evaluations")

# Register model metadata
reg_df = spark.createDataFrame(
    [(
        RUN_ID, MODEL_NAME, MODEL_VERSION, TAXONOMY_VERSION,
        json.dumps({"word_ngrams": [1, 2], "char_wb_ngrams": [3, 5], "C": 2.0, "calibration": "sigmoid"}),
        float(abstain_threshold), float(review_threshold),
        json.dumps([{"model": m, "syn_val_acc": a, "syn_val_macro_f1": f} for m, a, f in benchmarks]),
        RUN_AT,
    )],
    [
        "run_id", "model_name", "model_version", "taxonomy_version",
        "hyperparameters_json", "abstain_threshold", "review_threshold",
        "benchmark_summary_json", "registered_at",
    ],
)
reg_df.write.format("delta").mode("append").saveAsTable(f"{CATALOG}.{ML_SCHEMA}.model_registry")

# COMMAND ----------

# ------------------------------------------------------------
# 6. RUN INFERENCE ON ALL REVIEWS (NOT JUST 1-2 STARS)
# ------------------------------------------------------------

rev_ctx = spark.table(f"{CATALOG}.{SILVER}.review_order_context")
lang_df = spark.table(f"{CATALOG}.{ML_SCHEMA}.review_language_detection").select(
    "review_record_id", "language_detected"
)
trans_df = spark.table(f"{CATALOG}.{ML_SCHEMA}.review_translation").select(
    "review_record_id", "translated_text_pt", "translation_status"
)

full_pdf = (
    rev_ctx
    .join(lang_df, on="review_record_id", how="left")
    .join(trans_df, on="review_record_id", how="left")
    .select(
        "review_record_id", "order_id", "review_score",
        "review_text_combined", "review_text_quality",
        "language_detected", "translation_status", "translated_text_pt",
        "category_name", "is_late_delivery", "delivery_variance_days",
        "seller_attribution_status",
    )
    .toPandas()
)

# Predict only on usable text rows
usable_mask = full_pdf["review_text_quality"].isin(["usable", "short"]) & full_pdf["translated_text_pt"].notna()
usable_texts = full_pdf.loc[usable_mask, "translated_text_pt"].apply(normalize_pt)

mc_preds = np.full(len(full_pdf), "unknown", dtype=object)
mc_confs = np.zeros(len(full_pdf), dtype=float)
si_preds = np.full(len(full_pdf), "insufficient_evidence", dtype=object)
si_confs = np.zeros(len(full_pdf), dtype=float)
cls_status = np.full(len(full_pdf), "no_text", dtype=object)
secondary_out = np.full(len(full_pdf), "", dtype=object)
top_terms_out = np.full(len(full_pdf), "", dtype=object)

if len(usable_texts) > 0:
    X_u = tfidf_l1.transform(usable_texts)
    probs_u = cal_lr_l1.predict_proba(X_u)
    best_idx = probs_u.argmax(axis=1)
    best_conf = probs_u.max(axis=1)
    best_mc = np.array([classes_l1[i] for i in best_idx])

    # Extract secondary cause if second probability is meaningful (>= 0.20)
    sorted_idx = np.argsort(-probs_u, axis=1)
    sec_list = []
    for i in range(len(usable_texts)):
        p2_idx = sorted_idx[i, 1]
        if probs_u[i, p2_idx] >= 0.20 and classes_l1[p2_idx] not in ("no_complaint", "unknown"):
            sec_list.append(classes_l1[p2_idx])
        else:
            sec_list.append("")

    # Predict Level 2 specific_issue per parent (dedicated TF-IDF + category OHE + masking)
    si_u = np.full(len(usable_texts), "other_or_unmapped", dtype=object)
    si_c_u = np.zeros(len(usable_texts), dtype=float)
    usable_cats = full_pdf.loc[usable_mask, "category_name"].fillna("unknown_cat").values
    for parent, bundle_p in l2_models.items():
        pm = best_mc == parent
        if pm.any():
            X_p_u = hstack([
                bundle_p["tfidf"].transform(usable_texts.iloc[np.where(pm)[0]]),
                bundle_p["ohe"].transform(usable_cats[pm].reshape(-1, 1)),
            ]).tocsr()
            p2 = bundle_p["clf"].predict_proba(X_p_u)
            classes_p = bundle_p["classes"]
            if parent == "product_quality":
                p2 = apply_category_mask(p2, classes_p, usable_cats[pm])
            c2_idx = p2.argmax(axis=1)
            si_u[pm] = np.array([classes_p[j] for j in c2_idx])
            si_c_u[pm] = p2.max(axis=1)
    nc_mask = best_mc == "no_complaint"
    si_u[nc_mask] = "not_applicable"
    si_c_u[nc_mask] = best_conf[nc_mask]

    # Top influential word tokens (model explanation evidence)
    explain_classes = list(explain_lr.classes_)
    coef_mat = explain_lr.coef_
    X_u_word = X_u[:, :n_word_feats]
    terms_list = []
    for i in range(len(usable_texts)):
        cls_name = best_mc[i]
        if cls_name in explain_classes:
            ci = explain_classes.index(cls_name)
            row_slice = X_u_word.getrow(i)
            if row_slice.nnz > 0:
                scores = row_slice.data * coef_mat[ci, row_slice.indices]
                top_k = row_slice.indices[np.argsort(-scores)[:3]]
                terms_list.append(", ".join(str(word_vocab[k]) for k in top_k))
            else:
                terms_list.append("")
        else:
            terms_list.append("")

    # Apply confidence thresholds
    status_u = []
    final_mc_u = []
    for mc, conf in zip(best_mc, best_conf):
        if conf < abstain_threshold:
            final_mc_u.append("unknown")
            status_u.append("abstained_unknown")
        elif conf < review_threshold:
            final_mc_u.append(mc)
            status_u.append("needs_review")
        else:
            final_mc_u.append(mc)
            status_u.append("accepted")

    u_pos = np.where(usable_mask.values)[0]
    mc_preds[u_pos] = final_mc_u
    mc_confs[u_pos] = np.round(best_conf, 4)
    si_preds[u_pos] = np.where(np.array(status_u) == "abstained_unknown", "insufficient_evidence", si_u)
    si_confs[u_pos] = np.round(si_c_u, 4)
    cls_status[u_pos] = status_u
    secondary_out[u_pos] = sec_list
    top_terms_out[u_pos] = terms_list

# Assemble output tables
def extract_snippet(text):
    if not text or not str(text).strip():
        return None
    s = str(text).strip()
    return s[:180]

cls_pdf = pd.DataFrame({
    "review_record_id": full_pdf["review_record_id"].values,
    "language_detected": full_pdf["language_detected"].fillna("und").values,
    "translation_status": full_pdf["translation_status"].fillna("skipped_empty").values,
    "translated_text_pt": full_pdf["translated_text_pt"].values,
    "product_category": full_pdf["category_name"].values,
    "main_cause": mc_preds,
    "main_cause_confidence": mc_confs,
    "specific_issue": si_preds,
    "specific_issue_confidence": si_confs,
    "secondary_causes": secondary_out,
    "classification_status": cls_status,
    "evidence_text_original": [extract_snippet(t) for t in full_pdf["review_text_combined"].values],
    "evidence_text_translated": [extract_snippet(t) for t in full_pdf["translated_text_pt"].values],
    "model_explanation_terms": top_terms_out,
    "is_low_review": full_pdf["review_score"].isin([1, 2]).values,
    "model_name": MODEL_NAME,
    "model_version": MODEL_VERSION,
    "prediction_timestamp": RUN_AT,
})

spark.createDataFrame(cls_pdf).write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(
    f"{CATALOG}.{ML_SCHEMA}.review_classifications"
)

# Dedicated 3-part evidence table (customer text, operational, model)
ev_rows = []
for row in full_pdf.itertuples(index=False):
    if row.review_text_combined:
        ev_rows.append((
            row.review_record_id, row.order_id, "customer_text",
            extract_snippet(row.review_text_combined),
            extract_snippet(row.translated_text_pt),
            "silver.order_reviews.review_text_combined",
            "valid",
        ))
    if row.is_late_delivery is not None and not pd.isna(row.is_late_delivery):
        op_desc = f"is_late_delivery={bool(row.is_late_delivery)}, variance_days={round(float(row.delivery_variance_days), 2) if row.delivery_variance_days is not None and not pd.isna(row.delivery_variance_days) else 'NA'}"
        ev_rows.append((
            row.review_record_id, row.order_id, "operational",
            op_desc, op_desc,
            "silver.order_context",
            "valid",
        ))

ev_schema = StructType([
    StructField("review_record_id", StringType(), False),
    StructField("order_id", StringType(), True),
    StructField("evidence_type", StringType(), False),
    StructField("evidence_text_original", StringType(), True),
    StructField("evidence_text_translated", StringType(), True),
    StructField("evidence_source_column", StringType(), True),
    StructField("evidence_validity", StringType(), True),
])
spark.createDataFrame(ev_rows, ev_schema).write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable(
    f"{CATALOG}.{ML_SCHEMA}.review_evidence"
)

print("\nClassification Distribution:")
display(spark.table(f"{CATALOG}.{ML_SCHEMA}.review_classifications").groupBy("main_cause", "classification_status").count().orderBy(F.desc("count")))

print("\n05_ML_TRAIN_AND_ENRICH COMPLETED.")
