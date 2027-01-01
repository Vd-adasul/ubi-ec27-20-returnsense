"""
ReturnSense — Production Ollama LLM Client
- Reads OLLAMA_BASE_URL, OLLAMA_MODEL (default: qwen3:8b), OLLAMA_THINK (default: false).
- Auto-maps `host.docker.internal` -> `localhost` when running outside Docker.
- Always passes `"think": False` when OLLAMA_THINK=false so qwen3 responds rapidly.
- Supports both standard chat completion and native tool calling.
"""
import os
from pathlib import Path
from typing import Any

import httpx


def resolve_ollama_url(raw_url: str | None = None) -> str:
    url = (raw_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
    in_docker = Path("/.dockerenv").exists()
    if not in_docker and "host.docker.internal" in url:
        url = url.replace("host.docker.internal", "localhost")
    return url


class OllamaClient:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        think: bool | None = None,
        timeout: float = 45.0,
    ):
        self.base_url = resolve_ollama_url(base_url)
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen3:8b")
        if think is None:
            self.think = os.getenv("OLLAMA_THINK", "false").strip().lower() in ("true", "1", "yes")
        else:
            self.think = think
        self.timeout = timeout

    def is_available(self) -> bool:
        try:
            with httpx.Client(timeout=3.0) as client:
                r = client.get(f"{self.base_url}/api/tags")
                return r.status_code == 200
        except Exception:
            return False

    def chat(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.1,
        max_tokens: int = 700,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": self.think,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(f"{self.base_url}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()
            return (data.get("message") or {}).get("content", "").strip()

    def chat_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.1,
        max_tokens: int = 700,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "think": self.think,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(f"{self.base_url}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()
            return data.get("message") or {}
