"""
ReturnSense API — Hybrid GraphRAG Chat Router (AC-12)
"""
from fastapi import APIRouter, Depends

from ai.rag.rag_service import RAGService
from backend.auth import get_current_user
from backend.db import get_conn
from backend.schemas import ChatRequest, ChatResponse

router = APIRouter(tags=["RAG Evidence Chat"])


@router.post("/chat", response_model=ChatResponse, summary="Ask Hybrid GraphRAG with Citations")
def chat(body: ChatRequest, _user: dict = Depends(get_current_user)):
    rag = RAGService(get_conn, kg_enabled=True)
    result = rag.answer(
        question=body.question,
        top_k=body.top_k,
        seller_id=body.seller_id,
        category_name=body.category_name,
        source_type=body.source_type,
        main_cause=body.main_cause,
        use_llm=body.use_llm,
    )
    return ChatResponse(**result)
