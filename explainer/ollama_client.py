"""Minimal Ollama HTTP client (standard library only).

The model runs locally, so trace data never leaves the machine.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("KTD_MODEL", "qwen2.5:7b")


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, model: str = DEFAULT_MODEL, host: str = DEFAULT_HOST, timeout: float = 300.0):
        if not host.startswith("http"):
            host = "http://" + host
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout

    def _post(self, path: str, payload: dict) -> dict:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.host + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise OllamaError(f"cannot reach Ollama at {self.host}: {exc}") from exc

    def available(self) -> bool:
        try:
            with urllib.request.urlopen(self.host + "/api/version", timeout=3) as resp:
                return resp.status == 200
        except (urllib.error.URLError, OSError):
            return False

    def chat_json(self, system: str, user: str, schema: dict, temperature: float = 0.0) -> dict:
        """Ask the model for a reply that follows `schema` (Ollama structured outputs)."""
        reply = self._post("/api/chat", {
            "model": self.model,
            "stream": False,
            "format": schema,
            "options": {"temperature": temperature},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        })
        content = reply.get("message", {}).get("content", "")
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise OllamaError(f"model returned invalid JSON: {content[:200]!r}") from exc
