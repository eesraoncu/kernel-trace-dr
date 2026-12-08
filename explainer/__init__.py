"""Plain-language explanations of detector findings, using a local LLM (Ollama)."""

from .explain import ask, default_client, explain_finding, explain_findings, validate_claims
from .ollama_client import OllamaClient, OllamaError

__all__ = [
    "ask",
    "default_client",
    "explain_finding",
    "explain_findings",
    "validate_claims",
    "OllamaClient",
    "OllamaError",
]
