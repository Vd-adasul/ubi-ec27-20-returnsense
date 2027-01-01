"""
ReturnSense — Idempotent Neo4j Knowledge Graph Loader
Schema:
  Nodes: MainCause, SpecificIssue, PolicyClause, Category, Seller, Product, Order, Review
  Edges:
    (SpecificIssue)-[:BELONGS_TO]->(MainCause)
    (SpecificIssue)-[:GOVERNED_BY]->(PolicyClause)
    (SpecificIssue)-[:APPLIES_TO]->(Category)
    (Seller)-[:SELLS]->(Product)
    (Product)-[:IN_CATEGORY]->(Category)
    (Order)-[:FULFILLED_BY]->(Seller)
    (Review)-[:REVIEWS]->(Order)
    (Review)-[:HAS_MAIN_CAUSE]->(MainCause)
    (Review)-[:REPORTS_ISSUE]->(SpecificIssue)
"""
import json
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

CACHE_DIR = REPO_ROOT / "pipelines" / "cache"
POLICY_JSON = REPO_ROOT / "docs" / "seller_standards_policy.json"

CONSTRAINTS = [
    "CREATE CONSTRAINT mc_code IF NOT EXISTS FOR (n:MainCause) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT si_code IF NOT EXISTS FOR (n:SpecificIssue) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT pol_id IF NOT EXISTS FOR (n:PolicyClause) REQUIRE n.clause_id IS UNIQUE",
    "CREATE CONSTRAINT cat_name IF NOT EXISTS FOR (n:Category) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT seller_id IF NOT EXISTS FOR (n:Seller) REQUIRE n.seller_id IS UNIQUE",
    "CREATE CONSTRAINT product_id IF NOT EXISTS FOR (n:Product) REQUIRE n.product_id IS UNIQUE",
    "CREATE CONSTRAINT order_id IF NOT EXISTS FOR (n:Order) REQUIRE n.order_id IS UNIQUE",
    "CREATE CONSTRAINT review_id IF NOT EXISTS FOR (n:Review) REQUIRE n.review_record_id IS UNIQUE",
    "CREATE INDEX seller_risk IF NOT EXISTS FOR (n:Seller) ON (n.risk_status)",
    "CREATE INDEX review_cause IF NOT EXISTS FOR (n:Review) ON (n.main_cause)",
]


def batched(records: list[dict], size: int = 2000):
    for i in range(0, len(records), size):
        yield records[i : i + size]


def clean_records(df: pd.DataFrame) -> list[dict]:
    out = []
    for row in df.to_dict("records"):
        clean = {}
        for k, v in row.items():
            try:
                if pd.isna(v):
                    clean[k] = None
                    continue
            except (TypeError, ValueError):
                pass
            clean[k] = v.item() if hasattr(v, "item") else v
        out.append(clean)
    return out


def run_batch(session, cypher: str, rows: list[dict], label: str, batch_size: int = 2000):
    total = len(rows)
    for chunk in batched(rows, batch_size):
        session.run(cypher, rows=chunk)
    print(f"  Loaded {label}: {total:,}")


def load_knowledge_graph() -> None:
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "neo4j_local_pass")

    policy_data = json.loads(POLICY_JSON.read_text(encoding="utf-8"))
    clauses = policy_data["clauses"]

    sellers_df = pd.read_parquet(CACHE_DIR / "sellers.parquet")
    cats_df = pd.read_parquet(CACHE_DIR / "category_metrics.parquet")
    prods_df = pd.read_parquet(CACHE_DIR / "products.parquet")
    reviews_df = pd.read_parquet(CACHE_DIR / "review_causes.parquet")
    orders_df = pd.read_parquet(CACHE_DIR / "order_metrics.parquet")
    sp_df = pd.read_parquet(CACHE_DIR / "seller_product_edges.parquet")
    cim_df = pd.read_parquet(CACHE_DIR / "category_issue_mapping.parquet")

    # Keep orders that have a classified text review to keep local Neo4j fast & compact
    reviewed_order_ids = set(reviews_df["order_id"].dropna().unique())
    orders_kg_df = orders_df[orders_df["order_id"].isin(reviewed_order_ids)].copy()

    driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        with driver.session() as session:
            print("Creating Neo4j constraints & indexes...")
            for stmt in CONSTRAINTS:
                session.run(stmt)

            # 1. MainCause nodes
            main_causes = [
                {"code": "logistics"},
                {"code": "product_quality"},
                {"code": "seller_behavior"},
                {"code": "no_complaint"},
                {"code": "unknown"},
            ]
            run_batch(
                session,
                "UNWIND $rows AS r MERGE (m:MainCause {code: r.code})",
                main_causes,
                "MainCause",
            )

            # 2. PolicyClause nodes + SpecificIssue -> PolicyClause
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MERGE (p:PolicyClause {clause_id: r.clause_id})
                SET p.title = r.title,
                    p.category = r.category,
                    p.severity = r.severity,
                    p.threshold = r.threshold,
                    p.summary = r.summary,
                    p.remediation = r.remediation
                """,
                clauses,
                "PolicyClause",
            )

            # 3. SpecificIssue nodes + BELONGS_TO MainCause + GOVERNED_BY PolicyClause
            issue_parent_rows = []
            issue_policy_rows = []
            for c in clauses:
                for issue_code in c.get("issues", []):
                    issue_parent_rows.append({"issue": issue_code, "parent": c["category"]})
                    issue_policy_rows.append({"issue": issue_code, "clause_id": c["clause_id"]})
            issue_parent_rows.extend([
                {"issue": "not_applicable", "parent": "no_complaint"},
                {"issue": "insufficient_evidence", "parent": "unknown"},
                {"issue": "other_or_unmapped", "parent": "unknown"},
            ])
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MERGE (i:SpecificIssue {code: r.issue})
                MERGE (m:MainCause {code: r.parent})
                MERGE (i)-[:BELONGS_TO]->(m)
                """,
                issue_parent_rows,
                "SpecificIssue->MainCause",
            )
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MATCH (i:SpecificIssue {code: r.issue})
                MATCH (p:PolicyClause {clause_id: r.clause_id})
                MERGE (i)-[:GOVERNED_BY]->(p)
                """,
                issue_policy_rows,
                "SpecificIssue->PolicyClause",
            )

            # 4. Category nodes + SpecificIssue->Category (APPLIES_TO)
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MERGE (c:Category {name: r.category_name})
                SET c.product_count = r.product_count,
                    c.total_orders = r.total_orders,
                    c.review_count = r.review_count,
                    c.low_review_rate = r.low_review_rate,
                    c.late_delivery_rate = r.late_delivery_rate,
                    c.avg_review_score = r.avg_review_score
                """,
                clean_records(cats_df),
                "Category",
            )
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MATCH (i:SpecificIssue {code: r.specific_issue_code})
                MATCH (c:Category {name: r.product_category})
                MERGE (i)-[:APPLIES_TO]->(c)
                """,
                clean_records(cim_df),
                "SpecificIssue->Category",
            )

            # 5. Seller nodes
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MERGE (s:Seller {seller_id: r.seller_id})
                SET s.canonical_city = r.canonical_city,
                    s.canonical_state = r.canonical_state,
                    s.total_orders = r.total_orders,
                    s.review_count = r.review_count,
                    s.low_review_rate = r.low_review_rate,
                    s.late_delivery_rate = r.late_delivery_rate,
                    s.avg_review_score = r.avg_review_score,
                    s.risk_status = coalesce(r.risk_status, 'insufficient_data')
                """,
                clean_records(sellers_df),
                "Seller",
            )

            # 6. Product nodes + IN_CATEGORY + Seller->SELLS->Product
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MERGE (p:Product {product_id: r.product_id})
                SET p.item_count = r.item_count,
                    p.order_count = r.order_count,
                    p.avg_product_price = r.avg_product_price,
                    p.avg_freight_per_item = r.avg_freight_per_item
                WITH p, r
                WHERE r.category_name IS NOT NULL
                MERGE (c:Category {name: r.category_name})
                MERGE (p)-[:IN_CATEGORY]->(c)
                """,
                clean_records(prods_df),
                "Product + IN_CATEGORY",
                batch_size=2500,
            )
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MATCH (s:Seller {seller_id: r.seller_id})
                MATCH (p:Product {product_id: r.product_id})
                MERGE (s)-[:SELLS]->(p)
                """,
                clean_records(sp_df),
                "Seller->SELLS->Product",
                batch_size=3000,
            )

            # 7. Order nodes + FULFILLED_BY Seller
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MERGE (o:Order {order_id: r.order_id})
                SET o.order_status = r.order_status,
                    o.purchase_date = r.order_purchase_timestamp,
                    o.delivery_eligible = r.delivery_eligible,
                    o.is_late_delivery = r.is_late_delivery,
                    o.delivery_variance_days = r.delivery_variance_days,
                    o.seller_attribution_status = r.seller_attribution_status
                WITH o, r
                WHERE r.seller_id IS NOT NULL
                MATCH (s:Seller {seller_id: r.seller_id})
                MERGE (o)-[:FULFILLED_BY]->(s)
                """,
                clean_records(orders_kg_df),
                "Order + FULFILLED_BY",
                batch_size=2500,
            )

            # 8. Review nodes + REVIEWS Order + HAS_MAIN_CAUSE + REPORTS_ISSUE
            run_batch(
                session,
                """
                UNWIND $rows AS r
                MERGE (rev:Review {review_record_id: r.review_record_id})
                SET rev.order_id = r.order_id,
                    rev.review_score = r.review_score,
                    rev.language = r.language_detected,
                    rev.text_pt = r.translated_text_pt,
                    rev.main_cause = r.main_cause,
                    rev.main_cause_confidence = r.main_cause_confidence,
                    rev.specific_issue = r.specific_issue,
                    rev.specific_issue_confidence = r.specific_issue_confidence,
                    rev.classification_status = r.classification_status,
                    rev.evidence_text = r.evidence_text
                WITH rev, r
                MATCH (o:Order {order_id: r.order_id})
                MERGE (rev)-[:REVIEWS]->(o)
                WITH rev, r
                MERGE (mc:MainCause {code: r.main_cause})
                MERGE (rev)-[hmc:HAS_MAIN_CAUSE]->(mc)
                SET hmc.confidence = r.main_cause_confidence
                WITH rev, r
                MERGE (si:SpecificIssue {code: r.specific_issue})
                MERGE (rev)-[ri:REPORTS_ISSUE]->(si)
                SET ri.confidence = r.specific_issue_confidence,
                    ri.evidence = r.evidence_text
                """,
                clean_records(reviews_df),
                "Review + edges",
                batch_size=1500,
            )

            print("Neo4j Knowledge Graph load completed!")
    finally:
        driver.close()


if __name__ == "__main__":
    load_knowledge_graph()
