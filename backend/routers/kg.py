"""
ReturnSense API — Neo4j Knowledge Graph Router
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status

from ai.kg.kg_service import KnowledgeGraphService
from backend.auth import get_current_user

router = APIRouter(prefix="/kg", tags=["Knowledge Graph (Neo4j)"])


@router.get("/stats", summary="Knowledge Graph Node & Relationship Counts")
def kg_stats(_user: dict = Depends(get_current_user)):
    with KnowledgeGraphService() as kg:
        return kg.get_graph_stats()


@router.get("/sellers/{seller_id}", summary="Multi-Hop Seller Diagnosis Subgraph")
def kg_seller_subgraph(
    seller_id: str,
    limit_reviews: int = Query(5, ge=1, le=25),
    _user: dict = Depends(get_current_user),
):
    with KnowledgeGraphService() as kg:
        res = kg.get_seller_diagnosis_subgraph(seller_id, limit_reviews=limit_reviews)
    if not res.get("seller"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Seller '{seller_id}' not found in KG.")
    return res


@router.get("/categories/{category_name}", summary="Category Root Causes & At-Risk Sellers (KG)")
def kg_category_root_causes(
    category_name: str,
    limit_sellers: int = Query(5, ge=1, le=25),
    _user: dict = Depends(get_current_user),
):
    with KnowledgeGraphService() as kg:
        res = kg.get_category_root_causes(category_name, limit_sellers=limit_sellers)
    if not res.get("category"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Category '{category_name}' not found in KG.")
    return res
