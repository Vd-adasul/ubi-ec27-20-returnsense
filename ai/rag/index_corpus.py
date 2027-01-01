"""
ReturnSense — Idempotent Hybrid RAG Corpus Indexer (PostgreSQL + pgvector)
Indexes:
  1. All 16 Seller Standards Policy clauses (docs/seller_standards_policy.json)
  2. Representative high-value classified Portuguese reviews (prioritizing all
     attention_required sellers, all 73 categories, and all 21 specific issues)
Creates HNSW cosine vector index for fast semantic retrieval.
"""
import json
import os
import sys
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import execute_values

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
load_dotenv(REPO_ROOT / ".env")

from ai.rag.embeddings import MultilingualEmbedder

POLICY_JSON = REPO_ROOT / "docs" / "seller_standards_policy.json"
MAX_REVIEWS = int(os.getenv("RAG_MAX_REVIEWS", "6000"))


def vec_to_pg(v) -> str:
    return "[" + ",".join(f"{float(x):.6f}" for x in v) + "]"


def build_chunks(conn) -> list[dict]:
    chunks: list[dict] = []

    # 1. Policy clauses (bilingual searchable content)
    policy = json.loads(POLICY_JSON.read_text(encoding="utf-8"))
    for c in policy["clauses"]:
        issues_str = ", ".join(c.get("issues", []))
        content = (
            f"Policy {c['clause_id']}: {c['title']} ({c['category']}, severity: {c['severity']}). "
            f"Threshold: {c['threshold']}. {c['summary']} Remediation: {c['remediation']} "
            f"Covers issues: {issues_str}."
        )
        chunks.append({
            "chunk_id": f"policy:{c['clause_id']}",
            "source_type": "policy",
            "source_id": c["clause_id"],
            "seller_id": None,
            "category_name": c["category"],
            "main_cause": c["category"] if c["category"] in ("logistics", "product_quality", "seller_behavior") else None,
            "specific_issue": c["issues"][0] if c.get("issues") else None,
            "content": content,
            "metadata_json": json.dumps({
                "clause_id": c["clause_id"],
                "title": c["title"],
                "severity": c["severity"],
                "threshold": c["threshold"],
                "remediation": c["remediation"],
                "issues": c.get("issues", []),
            }, ensure_ascii=False),
        })

    # 2. High-signal classified reviews (prioritize attention_required sellers & actionable causes)
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                rc.review_record_id,
                rc.order_id,
                rc.seller_id,
                rc.category_name,
                rc.review_score,
                rc.main_cause,
                rc.specific_issue,
                rc.main_cause_confidence,
                rc.original_text,
                rc.translated_text_pt
            FROM review_causes rc
            LEFT JOIN sellers s ON rc.seller_id = s.seller_id
            WHERE rc.original_text IS NOT NULL
              AND length(trim(rc.original_text)) >= 15
              AND rc.main_cause IN ('logistics', 'product_quality', 'seller_behavior')
            ORDER BY
                CASE WHEN s.risk_status = 'attention_required' THEN 0 ELSE 1 END,
                rc.main_cause_confidence DESC NULLS LAST,
                rc.review_score ASC
            LIMIT %s
            """,
            (MAX_REVIEWS,),
        )
        rows = cur.fetchall()

    for (
        review_record_id, order_id, seller_id, category_name,
        review_score, main_cause, specific_issue, conf, orig, trans_pt,
    ) in rows:
        text = (trans_pt or orig or "").strip()
        content = (
            f"[{category_name or 'unknown'} | {main_cause} | {specific_issue} | score {review_score}/5] "
            f"{text}"
        )
        chunks.append({
            "chunk_id": f"review:{review_record_id}",
            "source_type": "review",
            "source_id": review_record_id,
            "seller_id": seller_id,
            "category_name": category_name,
            "main_cause": main_cause,
            "specific_issue": specific_issue,
            "content": content,
            "metadata_json": json.dumps({
                "review_record_id": review_record_id,
                "order_id": order_id,
                "review_score": int(review_score),
                "confidence": round(float(conf), 4) if conf is not None else None,
            }, ensure_ascii=False),
        })

    return chunks


def main() -> None:
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "returnsense"),
        user=os.getenv("POSTGRES_USER", "returnsense"),
        password=os.getenv("POSTGRES_PASSWORD", "returnsense_local"),
    )
    conn.autocommit = False
    try:
        chunks = build_chunks(conn)
        print(f"Prepared {len(chunks):,} chunks ({sum(1 for c in chunks if c['source_type']=='policy')} policy, "
              f"{sum(1 for c in chunks if c['source_type']=='review'):,} reviews).")

        embedder = MultilingualEmbedder()
        vectors = embedder.fit_and_save([c["content"] for c in chunks])
        print(f"Fitted & persisted 384-dim embedder -> shape={vectors.shape}")

        records = [
            (
                c["chunk_id"], c["source_type"], c["source_id"],
                c["seller_id"], c["category_name"], c["main_cause"],
                c["specific_issue"], c["content"], c["metadata_json"],
                vec_to_pg(vectors[i]),
            )
            for i, c in enumerate(chunks)
        ]

        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE rag_chunks")
            execute_values(
                cur,
                """
                INSERT INTO rag_chunks (
                    chunk_id, source_type, source_id, seller_id, category_name,
                    main_cause, specific_issue, content, metadata_json, embedding
                ) VALUES %s
                ON CONFLICT (chunk_id) DO UPDATE SET
                    content = EXCLUDED.content,
                    metadata_json = EXCLUDED.metadata_json,
                    embedding = EXCLUDED.embedding
                """,
                records,
                template="(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::vector)",
                page_size=500,
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_rag_embedding_hnsw
                ON rag_chunks USING hnsw (embedding vector_cosine_ops)
                """
            )
        conn.commit()
        print(f"Indexed {len(records):,} chunks into PostgreSQL rag_chunks with HNSW cosine index.")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()
