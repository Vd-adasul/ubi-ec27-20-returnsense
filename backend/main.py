"""
ReturnSense — Production FastAPI Application
- Swagger UI at /docs with full request/response schemas (AC-10)
- Structured JSON request logging with request_id & response timing (AC-05)
- Consistent global exception schema
- Lifespan-managed PostgreSQL connection pool
- Health check verifying PostgreSQL, Neo4j, and Ollama
"""
import json
import logging
import time
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ai.kg.kg_service import KnowledgeGraphService
from ai.llm import OllamaClient
from backend.config import settings
from backend.db import close_pool, get_conn, init_pool
from backend.routers import auth, chat, kg, metrics, notices
from backend.schemas import HealthResponse

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("returnsense.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_pool()
    logger.info(json.dumps({"event": "startup", "service": "returnsense-api"}))
    yield
    close_pool()
    logger.info(json.dumps({"event": "shutdown", "service": "returnsense-api"}))


app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    description=(
        "ReturnSense: Product Returns Root-Cause Intelligence API. "
        "Integrates Databricks-synced Gold/Silver/ML tables in PostgreSQL + pgvector, "
        "Neo4j Knowledge Graph, Hybrid GraphRAG, and the tool-calling Seller Improvement Agent "
        "with Category Manager approval governance."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid4())
    request.state.request_id = request_id
    t0 = time.monotonic()
    response = await call_next(request)
    dur_ms = round((time.monotonic() - t0) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Response-Time-Ms"] = str(dur_ms)
    logger.info(json.dumps({
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status_code": response.status_code,
        "duration_ms": dur_ms,
    }))
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": f"HTTP_{exc.status_code}",
            "detail": exc.detail,
            "request_id": getattr(request.state, "request_id", None),
        },
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={
            "error": "VALIDATION_ERROR",
            "detail": exc.errors(),
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, _exc: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "error": "INTERNAL_SERVER_ERROR",
            "detail": "An unexpected error occurred.",
            "request_id": getattr(request.state, "request_id", None),
        },
    )


@app.get("/health", response_model=HealthResponse, tags=["Health"], summary="Service Health Check")
def health_check():
    pg_status = "ok"
    try:
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
    except Exception:
        pg_status = "error"

    neo_status = "ok"
    try:
        with KnowledgeGraphService() as kg_svc:
            kg_svc.get_graph_stats()
    except Exception:
        neo_status = "error"

    ollama = OllamaClient()
    ollama_status = "ok" if ollama.is_available() else "unavailable"

    overall = "ok" if (pg_status == "ok" and neo_status == "ok") else "degraded"
    return HealthResponse(
        status=overall,
        postgres=pg_status,
        neo4j=neo_status,
        ollama=ollama_status,
        ollama_model=ollama.model,
        ollama_think=ollama.think,
    )


app.include_router(auth.router)
app.include_router(metrics.router)
app.include_router(kg.router)
app.include_router(chat.router)
app.include_router(notices.router)
