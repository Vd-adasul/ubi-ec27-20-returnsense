"""
ReturnSense Backend — Typed Configuration loaded from `.env` (never logs secrets).
"""
import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env")


class Settings:
    APP_TITLE: str = "ReturnSense API"
    APP_VERSION: str = "1.0.0"

    POSTGRES_HOST: str = os.getenv("POSTGRES_HOST", "localhost")
    POSTGRES_PORT: int = int(os.getenv("POSTGRES_PORT", "5432"))
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "returnsense")
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "returnsense")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "returnsense_local")

    NEO4J_URI: str = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    NEO4J_USER: str = os.getenv("NEO4J_USER", "neo4j")
    NEO4J_PASSWORD: str = os.getenv("NEO4J_PASSWORD", "neo4j_local_pass")

    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "dev-only-secret-change-in-env")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 120

    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen3:8b")
    OLLAMA_THINK: bool = os.getenv("OLLAMA_THINK", "false").strip().lower() in ("true", "1", "yes")


settings = Settings()
