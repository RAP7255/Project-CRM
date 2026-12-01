"""Optional large-language-model access with a safe rules-only fallback.

The CRM never requires an external model. When ``AI_PROVIDER`` is set to an
OpenAI-compatible endpoint or Ollama, a small helper can improve explanations
and drafts. Every failure is swallowed so a slow or misconfigured provider can
never break a sales workflow.
"""

from __future__ import annotations

import json
import logging
from urllib import request

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class AIProvider:
    label = "unknown"

    def generate(self, system: str, prompt: str, *, temperature: float = 0.2, max_tokens: int = 400) -> str:
        raise NotImplementedError


class OpenAICompatibleProvider(AIProvider):
    """Works with OpenAI, Azure-compatible gateways, OpenRouter, vLLM, and LM Studio."""

    label = "openai-compatible"

    def __init__(self, base_url: str, api_key: str, model: str, timeout: int) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def generate(self, system: str, prompt: str, *, temperature: float = 0.2, max_tokens: int = 400) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        http_request = request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers=headers,
            method="POST",
        )
        with request.urlopen(http_request, timeout=self.timeout) as response:
            data = json.loads(response.read().decode())
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError("The model returned an empty response")
        return content.strip()


class OllamaProvider(AIProvider):
    label = "ollama"

    def __init__(self, base_url: str, model: str, timeout: int) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def generate(self, system: str, prompt: str, *, temperature: float = 0.2, max_tokens: int = 400) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        http_request = request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with request.urlopen(http_request, timeout=self.timeout) as response:
            data = json.loads(response.read().decode())
        content = data.get("message", {}).get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("The model returned an empty response")
        return content.strip()


def get_ai_provider() -> AIProvider | None:
    settings = get_settings()
    provider = (settings.ai_provider or "none").strip().lower()
    if provider in {"", "none", "off", "disabled", "rules"}:
        return None
    if not settings.ai_model:
        logger.warning("AI_PROVIDER is set but AI_MODEL is missing; using built-in rules")
        return None
    if provider in {"openai", "openai-compatible", "compatible"}:
        base_url = settings.ai_base_url or "https://api.openai.com/v1"
        return OpenAICompatibleProvider(base_url, settings.ai_api_key, settings.ai_model, settings.ai_timeout_seconds)
    if provider == "ollama":
        base_url = settings.ai_base_url or "http://127.0.0.1:11434"
        return OllamaProvider(base_url, settings.ai_model, settings.ai_timeout_seconds)
    logger.warning("Unknown AI_PROVIDER %r; using built-in rules", provider)
    return None


def generate_text(system: str, prompt: str, *, max_tokens: int = 400) -> tuple[str | None, str | None]:
    """Return ``(text, provider_label)`` or ``(None, None)`` when unavailable."""

    provider = get_ai_provider()
    if provider is None:
        return None, None
    try:
        return provider.generate(system, prompt, max_tokens=max_tokens), provider.label
    except Exception:  # noqa: BLE001 - a model outage must never break a workflow
        logger.warning("AI provider request failed; falling back to built-in rules", exc_info=True)
        return None, None


def extract_json(text: str) -> dict | None:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def generate_json(system: str, prompt: str, *, max_tokens: int = 500) -> tuple[dict | None, str | None]:
    text, provider = generate_text(system, prompt, max_tokens=max_tokens)
    if not text:
        return None, None
    return extract_json(text), provider
