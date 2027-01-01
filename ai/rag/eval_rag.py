"""
ReturnSense — RAG Evaluation Runner (AC-12)
Runs the 16-question evaluation set (12 answerable + 4 unanswerable),
checks retrieval hit rate, citation presence, and 100% refusal on unanswerable questions.
Saves results to docs/rag_evaluation_report.json.
"""
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))
load_dotenv(REPO_ROOT / ".env")

from ai.rag.rag_service import RAGService


@contextmanager
def get_conn():
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5432"),
        dbname=os.getenv("POSTGRES_DB", "returnsense"),
        user=os.getenv("POSTGRES_USER", "returnsense"),
        password=os.getenv("POSTGRES_PASSWORD", "returnsense_local"),
    )
    try:
        yield conn
    finally:
        conn.close()


def main() -> None:
    questions = json.loads((REPO_ROOT / "ai" / "rag" / "eval_questions.json").read_text(encoding="utf-8"))
    rag = RAGService(get_conn, kg_enabled=False)

    results = []
    answerable_hits = 0
    answerable_total = 0
    unanswerable_declined = 0
    unanswerable_total = 0

    for q in questions:
        # Use deterministic retrieval-grounded check for reproducible fast eval
        res = rag.answer(
            question=q["question"],
            top_k=5,
            category_name=q.get("category_name"),
            use_llm=False,
        )
        cids = [c["source_id"] for c in res["citations"]]
        if q["answerable"]:
            answerable_total += 1
            hit = res["grounded"] and len(cids) > 0
            if q.get("expected_clause"):
                hit = hit and (q["expected_clause"] in cids)
            if hit:
                answerable_hits += 1
            status = "HIT" if hit else "MISS"
        else:
            unanswerable_total += 1
            declined = not res["grounded"] and len(cids) == 0
            if declined:
                unanswerable_declined += 1
            status = "DECLINED_OK" if declined else "HALLUCINATED"

        results.append({
            "id": q["id"],
            "question": q["question"],
            "answerable": q["answerable"],
            "grounded": res["grounded"],
            "citation_ids": cids,
            "status": status,
        })
        print(f"[{status:11s}] {q['id']} | {q['question']} | cites={cids[:3]}")

    report = {
        "total_questions": len(questions),
        "answerable_total": answerable_total,
        "answerable_hits": answerable_hits,
        "retrieval_hit_rate": round(answerable_hits / max(1, answerable_total), 4),
        "unanswerable_total": unanswerable_total,
        "unanswerable_declined": unanswerable_declined,
        "unanswerable_refusal_rate": round(unanswerable_declined / max(1, unanswerable_total), 4),
        "ac12_status": "PASS" if (len(questions) >= 15 and unanswerable_total >= 3 and unanswerable_declined == unanswerable_total) else "FAIL",
        "results": results,
    }
    out_path = REPO_ROOT / "docs" / "rag_evaluation_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nAC-12 Status: {report['ac12_status']} | Hit Rate: {report['retrieval_hit_rate']:.1%} | Refusal Rate: {report['unanswerable_refusal_rate']:.1%}")
    print(f"Saved report: {out_path}")


if __name__ == "__main__":
    main()
