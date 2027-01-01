"""
ReturnSense — Knowledge Graph Live Verification Script
Prints node/edge counts, sample multi-hop Seller Diagnosis subgraph,
Category root-cause query ('furniture_decor'), and policy mapping lookup.
"""
import json
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(REPO_ROOT / ".env")

import sys

sys.path.insert(0, str(REPO_ROOT))

from ai.kg.kg_service import KnowledgeGraphService


def main() -> None:
    with KnowledgeGraphService() as kg:
        stats = kg.get_graph_stats()
        print("=== KNOWLEDGE GRAPH STATS ===")
        print(json.dumps(stats, indent=2))

        print("\n=== CATEGORY ROOT CAUSES: furniture_decor ===")
        cat_res = kg.get_category_root_causes("furniture_decor", limit_sellers=5)
        print(json.dumps(cat_res, indent=2, ensure_ascii=False))

        if cat_res["at_risk_sellers"]:
            sample_seller = cat_res["at_risk_sellers"][0]["seller_id"]
            print(f"\n=== SELLER DIAGNOSIS SUBGRAPH: {sample_seller} ===")
            diag = kg.get_seller_diagnosis_subgraph(sample_seller, limit_reviews=5)
            print(json.dumps(diag, indent=2, ensure_ascii=False))

            issues = [i["specific_issue"] for i in diag["top_issues"]]
            if issues:
                print("\n=== APPLICABLE POLICY CLAUSES ===")
                print(json.dumps(kg.get_applicable_policies(issues), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
