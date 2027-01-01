"""
ReturnSense Backend — Pydantic v2 Request/Response Schemas (OpenAPI / Swagger UI)
"""
from typing import Any

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    error: str
    detail: Any
    request_id: str | None = None


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, examples=["manager@returnsense.local"])
    password: str = Field(..., min_length=4, examples=["manager123"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    email: str
    full_name: str


class UserResponse(BaseModel):
    email: str
    role: str
    full_name: str | None = None


class HealthResponse(BaseModel):
    status: str
    postgres: str
    neo4j: str
    ollama: str
    ollama_model: str
    ollama_think: bool


class CategoryMetricItem(BaseModel):
    category_name: str
    product_count: int
    total_items_sold: int
    total_orders: int
    total_item_value: float | None = None
    total_freight_value: float | None = None
    review_count: int
    scored_review_count: int
    avg_review_score: float | None = None
    low_review_count: int
    low_review_rate: float | None = None
    classified_complaint_count: int
    eligible_delivered_orders: int
    late_orders: int
    late_delivery_rate: float | None = None


class PaginatedCategories(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[CategoryMetricItem]


class SellerMetricItem(BaseModel):
    seller_id: str
    canonical_city: str | None = None
    canonical_state: str | None = None
    total_orders: int
    review_count: int
    scored_review_count: int
    avg_review_score: float | None = None
    low_review_count: int
    low_review_rate: float | None = None
    eligible_delivered_orders: int
    late_orders: int
    late_delivery_rate: float | None = None
    risk_status: str


class PaginatedSellers(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[SellerMetricItem]


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=3, examples=["What standard applies to late shipping?"])
    top_k: int = Field(default=5, ge=1, le=15)
    seller_id: str | None = None
    category_name: str | None = None
    source_type: str | None = Field(default=None, pattern="^(review|policy)$")
    main_cause: str | None = None
    use_llm: bool = True


class CitationItem(BaseModel):
    source_type: str
    source_id: str
    seller_id: str | None = None
    category_name: str | None = None
    main_cause: str | None = None
    specific_issue: str | None = None
    score: float
    snippet: str


class ChatResponse(BaseModel):
    answer: str
    grounded: bool
    citations: list[CitationItem]
    kg_context: dict[str, Any] | None = None
    model_used: str | None = None


class NoticeActionRequest(BaseModel):
    comment: str = Field(default="", max_length=1000, examples=["Reviewed supporting evidence; approved for simulated issuance."])


class NoticeDraftRequest(BaseModel):
    use_llm: bool = True


class NoticeResponse(BaseModel):
    notice_id: int
    seller_id: str
    status: str
    title: str
    summary: str
    notice_body: str
    citations: list[dict[str, Any]]
    policy_clauses: list[dict[str, Any]]
    agent_trace: list[dict[str, Any]]
    created_by: str | None = None
    reviewed_by: str | None = None
    review_comment: str | None = None
    created_at: str
    updated_at: str | None = None
