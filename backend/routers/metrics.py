"""
ReturnSense API — Gold Metrics & Seller Drill-Down Router
"""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.auth import get_current_user
from backend.db import get_conn
from backend.schemas import PaginatedCategories, PaginatedSellers

router = APIRouter(tags=["Metrics & Analytics"])


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    return float(val)


@router.get("/metrics/categories", response_model=PaginatedCategories, summary="Category Performance Metrics (Paginated)")
def get_category_metrics(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = Query(None),
    sort_by: str = Query("low_review_rate", pattern="^(low_review_rate|late_delivery_rate|review_count|total_orders|category_name)$"),
    sort_dir: str = Query("desc", pattern="^(asc|desc)$"),
    _user: dict = Depends(get_current_user),
):
    where = "WHERE TRUE"
    params: list[Any] = []
    if search:
        where += " AND lower(category_name) LIKE lower(%s)"
        params.append(f"%{search.strip()}%")

    order_sql = f"ORDER BY {sort_by} {sort_dir.upper()} NULLS LAST"
    offset = (page - 1) * page_size

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM category_metrics {where}", params)
        total = cur.fetchone()[0]
        cur.execute(
            f"""
                SELECT category_name, product_count, total_items_sold, total_orders,
                       total_item_value, total_freight_value, review_count,
                       scored_review_count, avg_review_score, low_review_count,
                       low_review_rate, classified_complaint_count,
                       eligible_delivered_orders, late_orders, late_delivery_rate
                FROM category_metrics
                {where} {order_sql}
                LIMIT %s OFFSET %s
                """,
            [*params, page_size, offset],
        )
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]

    items = []
    for r in rows:
        d = dict(zip(cols, r))
        for k in ("total_item_value", "total_freight_value", "avg_review_score", "low_review_rate", "late_delivery_rate"):
            d[k] = _to_float(d[k])
        items.append(d)

    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/metrics/sellers", response_model=PaginatedSellers, summary="Seller Performance Metrics (Paginated)")
def get_sellers(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    risk_status: str | None = Query(None, pattern="^(insufficient_data|normal|attention_required)$"),
    state: str | None = Query(None, max_length=2),
    search: str | None = Query(None),
    sort_by: str = Query("low_review_rate", pattern="^(low_review_rate|late_delivery_rate|review_count|total_orders)$"),
    _user: dict = Depends(get_current_user),
):
    where = "WHERE TRUE"
    params: list[Any] = []
    if risk_status:
        where += " AND risk_status = %s"
        params.append(risk_status)
    if state:
        where += " AND upper(canonical_state) = upper(%s)"
        params.append(state.strip())
    if search:
        where += " AND (lower(seller_id) LIKE lower(%s) OR lower(coalesce(canonical_city,'')) LIKE lower(%s))"
        like = f"%{search.strip()}%"
        params.extend([like, like])

    offset = (page - 1) * page_size
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM sellers {where}", params)
        total = cur.fetchone()[0]
        cur.execute(
            f"""
                SELECT seller_id, canonical_city, canonical_state, total_orders,
                       review_count, scored_review_count, avg_review_score,
                       low_review_count, low_review_rate, eligible_delivered_orders,
                       late_orders, late_delivery_rate, risk_status
                FROM sellers
                {where}
                ORDER BY {sort_by} DESC NULLS LAST
                LIMIT %s OFFSET %s
                """,
            [*params, page_size, offset],
        )
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]

    items = []
    for r in rows:
        d = dict(zip(cols, r))
        for k in ("avg_review_score", "low_review_rate", "late_delivery_rate"):
            d[k] = _to_float(d[k])
        items.append(d)

    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/sellers/{seller_id}/metrics", summary="Seller Drill-Down Metrics, Causes & Evidence")
def get_seller_detail(
    seller_id: str,
    _user: dict = Depends(get_current_user),
):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM sellers WHERE seller_id = %s", (seller_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Seller '{seller_id}' not found.")
            cols = [d[0] for d in cur.description]
            seller = {
                k: (v.isoformat() if hasattr(v, "isoformat") else float(v) if hasattr(v, "quantize") else v)
                for k, v in zip(cols, row)
            }

            cur.execute(
                """
                SELECT main_cause, complaint_count, classified_complaint_count, cause_share_percent
                FROM seller_cause_summary WHERE seller_id = %s ORDER BY complaint_count DESC
                """,
                (seller_id,),
            )
            causes = [
                {"main_cause": r[0], "complaint_count": r[1], "classified_complaint_count": r[2], "cause_share_percent": _to_float(r[3])}
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT main_cause, specific_issue, issue_count, avg_confidence, high_confidence_count, issue_share
                FROM seller_issue_summary WHERE seller_id = %s ORDER BY issue_count DESC LIMIT 10
                """,
                (seller_id,),
            )
            issues = [
                {
                    "main_cause": r[0], "specific_issue": r[1], "issue_count": r[2],
                    "avg_confidence": _to_float(r[3]), "high_confidence_count": r[4], "issue_share": _to_float(r[5]),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT review_record_id, order_id, review_score, main_cause, specific_issue,
                       main_cause_confidence, evidence_text
                FROM review_causes
                WHERE seller_id = %s AND main_cause IN ('logistics', 'product_quality', 'seller_behavior')
                ORDER BY main_cause_confidence DESC NULLS LAST, review_score ASC
                LIMIT 10
                """,
                (seller_id,),
            )
            evidence = [
                {
                    "review_record_id": r[0], "order_id": r[1], "review_score": r[2],
                    "main_cause": r[3], "specific_issue": r[4],
                    "confidence": _to_float(r[5]), "evidence_text": r[6],
                }
                for r in cur.fetchall()
            ]

    return {
        "seller": seller,
        "cause_summary": causes,
        "top_issues": issues,
        "evidence_reviews": evidence,
    }


@router.get("/metrics/quality", summary="Databricks Pipeline Data Quality Results")
def get_quality_results(
    limit: int = Query(50, ge=1, le=200),
    _user: dict = Depends(get_current_user),
):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT run_id, check_name, source_table, checked_records, failed_records, status, details, checked_at
                FROM quality_results
                ORDER BY id DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
            cols = [d[0] for d in cur.description]
    return {"items": [dict(zip(cols, r)) for r in rows]}


@router.get("/metrics/overview", summary="Executive Marketplace Overview KPIs & Cause Mix")
def get_overview(_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT count(*) FROM order_metrics),
                    (SELECT count(*) FROM review_causes),
                    (SELECT count(*) FROM review_causes WHERE review_score IN (1, 2)),
                    (SELECT count(*) FROM order_metrics WHERE delivery_eligible = TRUE),
                    (SELECT count(*) FROM order_metrics WHERE delivery_eligible = TRUE AND is_late_delivery = TRUE),
                    (SELECT count(*) FROM sellers),
                    (SELECT count(*) FROM sellers WHERE risk_status = 'attention_required'),
                    (SELECT count(*) FROM category_metrics),
                    (SELECT count(*) FROM notices WHERE status = 'pending_approval'),
                    (SELECT count(*) FROM notices WHERE status = 'issued')
                """
            )
            (
                total_orders, total_reviews, low_reviews,
                eligible_orders, late_orders, total_sellers,
                sellers_at_risk, total_categories,
                pending_notices, issued_notices,
            ) = cur.fetchone()

            cur.execute(
                """
                SELECT main_cause, sum(complaint_count) AS cnt
                FROM seller_cause_summary
                WHERE main_cause IN ('logistics', 'product_quality', 'seller_behavior')
                GROUP BY main_cause
                ORDER BY cnt DESC
                """
            )
            cause_rows = cur.fetchall()

    total_classified = sum(int(r[1]) for r in cause_rows) or 1
    cause_distribution = [
        {
            "main_cause": r[0],
            "count": int(r[1]),
            "share_percent": round(int(r[1]) * 100.0 / total_classified, 2),
        }
        for r in cause_rows
    ]

    return {
        "total_orders": int(total_orders or 0),
        "total_reviews": int(total_reviews or 0),
        "low_review_count": int(low_reviews or 0),
        "low_review_rate": round(low_reviews / total_reviews, 4) if total_reviews else 0.0,
        "eligible_delivered_orders": int(eligible_orders or 0),
        "late_orders": int(late_orders or 0),
        "late_delivery_rate": round(late_orders / eligible_orders, 4) if eligible_orders else 0.0,
        "total_sellers": int(total_sellers or 0),
        "sellers_at_risk": int(sellers_at_risk or 0),
        "total_categories": int(total_categories or 0),
        "pending_notices": int(pending_notices or 0),
        "issued_notices": int(issued_notices or 0),
        "cause_distribution": cause_distribution,
    }


@router.get("/metrics/delay-correlation", summary="FR-G01: Delivery Delay Days vs Review Score Correlation")
def get_delay_correlation(_user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH joined AS (
                    SELECT om.delivery_variance_days::double precision AS dvar,
                           rc.review_score::double precision AS score
                    FROM order_metrics om
                    JOIN review_causes rc ON rc.order_id = om.order_id
                    WHERE om.delivery_eligible = TRUE
                      AND om.delivery_variance_days IS NOT NULL
                ),
                bucketed AS (
                    SELECT
                        CASE
                            WHEN dvar <= -5 THEN '<= -5 days (early)'
                            WHEN dvar <= 0  THEN '-4 to 0 days (on time)'
                            WHEN dvar <= 3  THEN '1 to 3 days late'
                            WHEN dvar <= 7  THEN '4 to 7 days late'
                            WHEN dvar <= 14 THEN '8 to 14 days late'
                            ELSE '15+ days late'
                        END AS bucket,
                        CASE
                            WHEN dvar <= -5 THEN 1
                            WHEN dvar <= 0  THEN 2
                            WHEN dvar <= 3  THEN 3
                            WHEN dvar <= 7  THEN 4
                            WHEN dvar <= 14 THEN 5
                            ELSE 6
                        END AS sort_order,
                        score
                    FROM joined
                )
                SELECT
                    bucket,
                    count(*) AS order_count,
                    round(avg(score)::numeric, 3) AS avg_review_score,
                    round((sum(CASE WHEN score <= 2 THEN 1 ELSE 0 END)::numeric / count(*)), 4) AS low_review_rate
                FROM bucketed
                GROUP BY bucket, sort_order
                ORDER BY sort_order
                """
            )
            buckets = [
                {
                    "bucket": r[0],
                    "order_count": int(r[1]),
                    "avg_review_score": _to_float(r[2]),
                    "low_review_rate": _to_float(r[3]),
                }
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT corr(om.delivery_variance_days::double precision, rc.review_score::double precision)
                FROM order_metrics om
                JOIN review_causes rc ON rc.order_id = om.order_id
                WHERE om.delivery_eligible = TRUE
                  AND om.delivery_variance_days IS NOT NULL
                """
            )
            pearson_r = cur.fetchone()[0]

    return {
        "pearson_r": round(float(pearson_r), 4) if pearson_r is not None else None,
        "buckets": buckets,
    }


@router.get("/sellers/{seller_id}/trend", summary="FR-G02: Monthly Seller Performance Trend")
def get_seller_trend(seller_id: str, _user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM sellers WHERE seller_id = %s", (seller_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Seller '{seller_id}' not found.")

            cur.execute(
                """
                WITH monthly_orders AS (
                    SELECT
                        to_char(order_purchase_timestamp, 'YYYY-MM') AS month,
                        count(*) AS orders,
                        sum(CASE WHEN delivery_eligible THEN 1 ELSE 0 END) AS eligible_orders,
                        sum(CASE WHEN delivery_eligible AND is_late_delivery THEN 1 ELSE 0 END) AS late_orders
                    FROM order_metrics
                    WHERE seller_id = %s AND order_purchase_timestamp IS NOT NULL
                    GROUP BY 1
                ),
                monthly_reviews AS (
                    SELECT
                        to_char(review_creation_date, 'YYYY-MM') AS month,
                        count(*) AS reviews,
                        sum(CASE WHEN review_score IN (1, 2) THEN 1 ELSE 0 END) AS low_reviews,
                        round(avg(review_score)::numeric, 3) AS avg_review_score
                    FROM review_causes
                    WHERE seller_id = %s AND review_creation_date IS NOT NULL
                    GROUP BY 1
                )
                SELECT
                    COALESCE(o.month, r.month) AS month,
                    COALESCE(o.orders, 0) AS orders,
                    COALESCE(o.eligible_orders, 0) AS eligible_orders,
                    COALESCE(o.late_orders, 0) AS late_orders,
                    CASE WHEN COALESCE(o.eligible_orders, 0) > 0
                         THEN round(o.late_orders::numeric / o.eligible_orders, 4) ELSE NULL END AS late_delivery_rate,
                    COALESCE(r.reviews, 0) AS reviews,
                    COALESCE(r.low_reviews, 0) AS low_reviews,
                    CASE WHEN COALESCE(r.reviews, 0) > 0
                         THEN round(r.low_reviews::numeric / r.reviews, 4) ELSE NULL END AS low_review_rate,
                    r.avg_review_score
                FROM monthly_orders o
                FULL OUTER JOIN monthly_reviews r ON o.month = r.month
                ORDER BY 1
                """,
                (seller_id, seller_id),
            )
            points = [
                {
                    "month": r[0],
                    "orders": int(r[1]),
                    "eligible_orders": int(r[2]),
                    "late_orders": int(r[3]),
                    "late_delivery_rate": _to_float(r[4]),
                    "reviews": int(r[5]),
                    "low_reviews": int(r[6]),
                    "low_review_rate": _to_float(r[7]),
                    "avg_review_score": _to_float(r[8]),
                }
                for r in cur.fetchall()
            ]
    return {"seller_id": seller_id, "points": points}


@router.get("/metrics/categories/{category_name}/benchmark", summary="FR-G03: Category Benchmark vs Marketplace Average")
def get_category_benchmark(category_name: str, _user: dict = Depends(get_current_user)):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM category_metrics WHERE category_name = %s", (category_name,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Category '{category_name}' not found.")
            cols = [d[0] for d in cur.description]
            category = {k: (float(v) if hasattr(v, "quantize") else v) for k, v in zip(cols, row)}

            cur.execute(
                """
                SELECT
                    round(avg(low_review_rate)::numeric, 4),
                    round(avg(late_delivery_rate)::numeric, 4),
                    round(avg(avg_review_score)::numeric, 3)
                FROM category_metrics
                WHERE scored_review_count >= 10
                """
            )
            mkt_lr, mkt_late, mkt_score = cur.fetchone()

            cur.execute(
                """
                SELECT main_cause, complaint_count, cause_share_percent
                FROM category_cause_summary
                WHERE category_name = %s
                ORDER BY complaint_count DESC
                """,
                (category_name,),
            )
            cause_mix = [
                {"main_cause": r[0], "complaint_count": int(r[1]), "cause_share_percent": _to_float(r[2])}
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT s.seller_id, s.canonical_city, s.canonical_state,
                       count(DISTINCT om.order_id) AS category_orders,
                       s.low_review_rate, s.late_delivery_rate, s.risk_status
                FROM order_metrics om
                JOIN sellers s ON s.seller_id = om.seller_id
                WHERE om.category_name = %s AND om.seller_id IS NOT NULL
                GROUP BY s.seller_id, s.canonical_city, s.canonical_state,
                         s.low_review_rate, s.late_delivery_rate, s.risk_status
                ORDER BY category_orders DESC
                LIMIT 10
                """,
                (category_name,),
            )
            top_sellers = [
                {
                    "seller_id": r[0],
                    "canonical_city": r[1],
                    "canonical_state": r[2],
                    "category_orders": int(r[3]),
                    "low_review_rate": _to_float(r[4]),
                    "late_delivery_rate": _to_float(r[5]),
                    "risk_status": r[6],
                }
                for r in cur.fetchall()
            ]

    return {
        "category": category,
        "marketplace_average": {
            "avg_low_review_rate": _to_float(mkt_lr),
            "avg_late_delivery_rate": _to_float(mkt_late),
            "avg_review_score": _to_float(mkt_score),
        },
        "cause_mix": cause_mix,
        "top_sellers": top_sellers,
    }


@router.get("/metrics/products", summary="FR-M04: Paginated Product Metrics Explorer")
def get_products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    category: str | None = Query(None),
    search: str | None = Query(None),
    sort_by: str = Query("item_count", pattern="^(item_count|order_count|total_product_value|avg_product_price)$"),
    _user: dict = Depends(get_current_user),
):
    where = "WHERE TRUE"
    params: list[Any] = []
    if category:
        where += " AND lower(category_name) = lower(%s)"
        params.append(category.strip())
    if search:
        where += " AND (lower(product_id) LIKE lower(%s) OR lower(coalesce(category_name,'')) LIKE lower(%s))"
        like = f"%{search.strip()}%"
        params.extend([like, like])

    offset = (page - 1) * page_size
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM products {where}", params)
        total = cur.fetchone()[0]
        cur.execute(
            f"""
                SELECT product_id, category_name, item_count, order_count,
                       total_product_value, total_freight_value,
                       avg_product_price, avg_freight_per_item
                FROM products
                {where}
                ORDER BY {sort_by} DESC NULLS LAST
                LIMIT %s OFFSET %s
                """,
            [*params, page_size, offset],
        )
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]

    items = []
    for r in rows:
        d = dict(zip(cols, r))
        for k in ("total_product_value", "total_freight_value", "avg_product_price", "avg_freight_per_item"):
            d[k] = _to_float(d[k])
        items.append(d)

    return {"total": total, "page": page, "page_size": page_size, "items": items}


@router.get("/metrics/topics", summary="FR-S01 (Optional Stretch): Review Topic Clusters & Evidence")
def get_topics(
    category: str | None = Query(None),
    main_cause: str | None = Query(None, pattern="^(logistics|product_quality|seller_behavior)$"),
    _user: dict = Depends(get_current_user),
):
    where = "WHERE main_cause IN ('logistics', 'product_quality', 'seller_behavior')"
    params: list[Any] = []
    if category:
        where += " AND lower(category_name) = lower(%s)"
        params.append(category.strip())
    if main_cause:
        where += " AND main_cause = %s"
        params.append(main_cause)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT main_cause, specific_issue,
                       count(*) AS review_count,
                       round(avg(review_score)::numeric, 2) AS avg_review_score,
                       round(avg(specific_issue_confidence)::numeric, 3) AS avg_confidence
                FROM review_causes
                {where}
                GROUP BY main_cause, specific_issue
                ORDER BY review_count DESC
                """,
                params,
            )
            topic_rows = cur.fetchall()

            topics = []
            for mc, si, cnt, avg_score, avg_conf in topic_rows:
                cur.execute(
                    f"""
                    SELECT model_explanation_terms
                    FROM review_causes
                    {where} AND main_cause = %s AND specific_issue = %s
                      AND model_explanation_terms IS NOT NULL AND model_explanation_terms <> ''
                    LIMIT 200
                    """,
                    [*params, mc, si],
                )
                term_counts: dict[str, int] = {}
                for (terms_str,) in cur.fetchall():
                    for tok in str(terms_str).split(","):
                        t = tok.strip().lower()
                        if len(t) >= 2:
                            term_counts[t] = term_counts.get(t, 0) + 1
                top_terms = [t for t, _ in sorted(term_counts.items(), key=lambda x: -x[1])[:6]]

                cur.execute(
                    f"""
                    SELECT review_record_id, review_score, evidence_text, category_name
                    FROM review_causes
                    {where} AND main_cause = %s AND specific_issue = %s
                      AND evidence_text IS NOT NULL
                    ORDER BY specific_issue_confidence DESC NULLS LAST, review_score ASC
                    LIMIT 3
                    """,
                    [*params, mc, si],
                )
                samples = [
                    {
                        "review_record_id": r[0],
                        "review_score": int(r[1]),
                        "evidence_text": r[2],
                        "category_name": r[3],
                    }
                    for r in cur.fetchall()
                ]
                topics.append({
                    "main_cause": mc,
                    "specific_issue": si,
                    "review_count": int(cnt),
                    "avg_review_score": _to_float(avg_score),
                    "avg_confidence": _to_float(avg_conf),
                    "top_terms": top_terms,
                    "sample_reviews": samples,
                })

    return {"total_topics": len(topics), "topics": topics}


@router.get("/sellers/{seller_id}/self-service", summary="FR-S02 (Optional Stretch): Seller Self-Service Scorecard")
def get_seller_self_service(seller_id: str, _user: dict = Depends(get_current_user)):
    detail = get_seller_detail(seller_id, _user)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
                SELECT
                    round(avg(low_review_rate)::numeric, 4),
                    round(avg(late_delivery_rate)::numeric, 4),
                    round(avg(avg_review_score)::numeric, 3)
                FROM sellers
                WHERE risk_status <> 'insufficient_data'
                """
        )
        mkt_lr, mkt_late, mkt_score = cur.fetchone()

        cur.execute(
            """
                SELECT notice_id, status, title, created_at, updated_at, review_comment
                FROM notices
                WHERE seller_id = %s
                ORDER BY created_at DESC
                LIMIT 10
                """,
            (seller_id,),
        )
        notices = [
            {
                "notice_id": r[0],
                "status": r[1],
                "title": r[2],
                "created_at": r[3].isoformat() if r[3] else None,
                "updated_at": r[4].isoformat() if r[4] else None,
                "review_comment": r[5],
            }
            for r in cur.fetchall()
        ]

    # Build actionable remediation checklist from top reported issues
    remediation_map = {
        "late_delivery": ("POL-LOG-01", "Audit carrier SLA and dispatch within 24h of order approval."),
        "non_delivery": ("POL-LOG-02", "Verify tracking handover and resolve lost-in-transit claims promptly."),
        "tracking_problem": ("POL-LOG-02", "Upload valid carrier tracking codes immediately after dispatch."),
        "carrier_problem": ("POL-LOG-01", "Switch failing lanes to higher-reliability delivery partners."),
        "damaged_during_transit": ("POL-LOG-03", "Add shock-absorbent protection and fragile labeling."),
        "physical_damage": ("POL-QLT-01", "Implement pre-dispatch visual inspection checklist."),
        "broken_component": ("POL-QLT-01", "Reinforce component fasteners and inspect QA batches."),
        "missing_component": ("POL-QLT-02", "Add pack-out item weight/count verification step."),
        "wrong_product": ("POL-QLT-02", "Enforce barcode scan confirmation before sealing parcels."),
        "poor_material_quality": ("POL-QLT-01", "Review supplier specifications and batch failure rates."),
        "functional_failure": ("POL-QLT-01", "Run functional spot checks on high-return SKUs."),
        "inaccurate_listing": ("POL-SEL-01", "Update titles, photos, and dimensions to match delivered items."),
        "seller_unresponsive": ("POL-SEL-02", "Respond to all customer messages within 24 business hours."),
        "poor_customer_service": ("POL-SEL-02", "Streamline exchange/refund handling under marketplace SLA."),
        "inadequate_packaging": ("POL-SEL-03", "Use protective cushioning and right-sized shipping cartons."),
        "documentation_issue": ("POL-SEL-04", "Include accurate invoice (nota fiscal) with every shipment."),
    }

    checklist = []
    for item in detail["top_issues"][:5]:
        issue = item["specific_issue"]
        clause, action = remediation_map.get(issue, ("POL-GOV-01", "Review evidence and submit a targeted improvement plan."))
        checklist.append({
            "specific_issue": issue,
            "main_cause": item["main_cause"],
            "issue_count": item["issue_count"],
            "policy_clause": clause,
            "recommended_action": action,
        })

    return {
        "seller": detail["seller"],
        "marketplace_average": {
            "avg_low_review_rate": _to_float(mkt_lr),
            "avg_late_delivery_rate": _to_float(mkt_late),
            "avg_review_score": _to_float(mkt_score),
        },
        "improvement_checklist": checklist,
        "evidence_reviews": detail["evidence_reviews"][:5],
        "notices": notices,
    }
