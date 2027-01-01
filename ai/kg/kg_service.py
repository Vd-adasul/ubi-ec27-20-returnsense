"""
ReturnSense — Knowledge Graph Query Service (Neo4j Cypher)
Used by FastAPI, RAG service, and Seller Improvement Agent for
deterministic multi-hop root-cause & policy evidence retrieval.
"""
import os

from neo4j import GraphDatabase


class KnowledgeGraphService:
    def __init__(self, uri: str | None = None, user: str | None = None, password: str | None = None):
        self.uri = uri or os.getenv("NEO4J_URI", "bolt://localhost:7687")
        self.user = user or os.getenv("NEO4J_USER", "neo4j")
        self.password = password or os.getenv("NEO4J_PASSWORD", "neo4j_local_pass")
        self._driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))

    def close(self) -> None:
        self._driver.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def get_graph_stats(self) -> dict:
        with self._driver.session() as session:
            node_rows = session.run(
                "MATCH (n) RETURN labels(n)[0] AS label, count(*) AS cnt ORDER BY cnt DESC"
            ).data()
            edge_rows = session.run(
                "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(*) AS cnt ORDER BY cnt DESC"
            ).data()
        return {
            "nodes": {r["label"]: r["cnt"] for r in node_rows},
            "relationships": {r["rel_type"]: r["cnt"] for r in edge_rows},
            "total_nodes": sum(r["cnt"] for r in node_rows),
            "total_relationships": sum(r["cnt"] for r in edge_rows),
        }

    def get_seller_diagnosis_subgraph(self, seller_id: str, limit_reviews: int = 10) -> dict:
        with self._driver.session() as session:
            seller = session.run(
                """
                MATCH (s:Seller {seller_id: $seller_id})
                RETURN s.seller_id AS seller_id, s.canonical_city AS city,
                       s.canonical_state AS state, s.total_orders AS total_orders,
                       s.review_count AS review_count, s.low_review_rate AS low_review_rate,
                       s.late_delivery_rate AS late_delivery_rate, s.risk_status AS risk_status
                """,
                seller_id=seller_id,
            ).single()

            top_issues = session.run(
                """
                MATCH (s:Seller {seller_id: $seller_id})<-[:FULFILLED_BY]-(o:Order)<-[:REVIEWS]-(r:Review)
                      -[:REPORTS_ISSUE]->(si:SpecificIssue)-[:BELONGS_TO]->(mc:MainCause)
                WHERE mc.code IN ['logistics', 'product_quality', 'seller_behavior']
                OPTIONAL MATCH (si)-[:GOVERNED_BY]->(p:PolicyClause)
                RETURN mc.code AS main_cause, si.code AS specific_issue,
                       count(DISTINCT r) AS review_count,
                       round(avg(r.specific_issue_confidence), 3) AS avg_confidence,
                       collect(DISTINCT p.clause_id) AS policy_clauses
                ORDER BY review_count DESC
                LIMIT 5
                """,
                seller_id=seller_id,
            ).data()

            evidence_reviews = session.run(
                """
                MATCH (s:Seller {seller_id: $seller_id})<-[:FULFILLED_BY]-(o:Order)<-[:REVIEWS]-(r:Review)
                      -[:REPORTS_ISSUE]->(si:SpecificIssue)-[:BELONGS_TO]->(mc:MainCause)
                WHERE mc.code IN ['logistics', 'product_quality', 'seller_behavior']
                RETURN r.review_record_id AS review_record_id,
                       r.order_id AS order_id,
                       r.review_score AS review_score,
                       mc.code AS main_cause,
                       si.code AS specific_issue,
                       r.main_cause_confidence AS confidence,
                       o.is_late_delivery AS is_late_delivery,
                       r.evidence_text AS evidence_text
                ORDER BY r.main_cause_confidence DESC
                LIMIT $limit
                """,
                seller_id=seller_id,
                limit=limit_reviews,
            ).data()

        return {
            "seller": dict(seller) if seller else None,
            "top_issues": top_issues,
            "evidence_reviews": evidence_reviews,
        }

    def get_category_root_causes(self, category_name: str, limit_sellers: int = 10) -> dict:
        with self._driver.session() as session:
            cat = session.run(
                """
                MATCH (c:Category {name: $cat})
                RETURN c.name AS category_name, c.total_orders AS total_orders,
                       c.review_count AS review_count, c.low_review_rate AS low_review_rate,
                       c.late_delivery_rate AS late_delivery_rate
                """,
                cat=category_name,
            ).single()

            issues = session.run(
                """
                MATCH (c:Category {name: $cat})<-[:IN_CATEGORY]-(p:Product)<-[:SELLS]-(s:Seller)
                      <-[:FULFILLED_BY]-(o:Order)<-[:REVIEWS]-(r:Review)
                      -[:REPORTS_ISSUE]->(si:SpecificIssue)-[:BELONGS_TO]->(mc:MainCause)
                WHERE mc.code IN ['logistics', 'product_quality', 'seller_behavior']
                RETURN mc.code AS main_cause, si.code AS specific_issue, count(DISTINCT r) AS count
                ORDER BY count DESC
                LIMIT 10
                """,
                cat=category_name,
            ).data()

            sellers = session.run(
                """
                MATCH (c:Category {name: $cat})<-[:IN_CATEGORY]-(:Product)<-[:SELLS]-(s:Seller)
                WITH DISTINCT s
                WHERE s.risk_status = 'attention_required'
                RETURN s.seller_id AS seller_id, s.canonical_state AS state,
                       s.total_orders AS total_orders, s.low_review_rate AS low_review_rate,
                       s.late_delivery_rate AS late_delivery_rate
                ORDER BY s.low_review_rate DESC
                LIMIT $limit
                """,
                cat=category_name,
                limit=limit_sellers,
            ).data()

        return {
            "category": dict(cat) if cat else None,
            "top_issues": issues,
            "at_risk_sellers": sellers,
        }

    def get_applicable_policies(self, specific_issues: list[str]) -> list[dict]:
        with self._driver.session() as session:
            return session.run(
                """
                MATCH (si:SpecificIssue)-[:GOVERNED_BY]->(p:PolicyClause)
                WHERE si.code IN $issues
                RETURN DISTINCT p.clause_id AS clause_id, p.title AS title,
                       p.severity AS severity, p.threshold AS threshold,
                       p.remediation AS remediation,
                       collect(DISTINCT si.code) AS covered_issues
                ORDER BY p.clause_id
                """,
                issues=specific_issues,
            ).data()
