"""LLM providers: Grok (xAI), Groq, Gemini, OpenRouter, Cerebras, Mistral, Ollama, Claude.

All except Claude speak the OpenAI "chat/completions" dialect, so one small httpx
client covers them. Model names change every few months, so we never hard-code
them: we read each provider's /models list and auto-pick with preference patterns
(you can still pick a model by hand in Settings).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

CATALOG: dict[str, dict[str, Any]] = {
    "xai": {
        "label": "Grok (xAI)", "base_url": "https://api.x.ai/v1", "key_prefixes": ["xai-"],
        "signup": "https://console.x.ai", "env": ["XAI_API_KEY", "GROK_API_KEY"],
        "free": "Paid per token (cheap 'fast' models); new accounts sometimes get free credits.",
        "prefer": [r"grok-[\d.]+-fast-non-reasoning", r"grok-[\d.]+-fast", r"grok-[\d.]+-mini", r"grok-[\d.]+$", r"grok"],
    },
    "groq": {
        "label": "Groq (free tier)", "base_url": "https://api.groq.com/openai/v1", "key_prefixes": ["gsk_"],
        "signup": "https://console.groq.com/keys", "env": ["GROQ_API_KEY"],
        "free": "Free tier, no card. ~30 requests/min and a daily cap per model (see console limits page).",
        "prefer": [r"gpt-oss-120b", r"llama-3\.3-70b", r"qwen3?.*(32b|27b|235b)", r"llama-4", r"kimi", r"gpt-oss", r"llama"],
    },
    "gemini": {
        "label": "Google Gemini (free tier)", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "key_prefixes": ["AIza"], "signup": "https://aistudio.google.com/apikey", "env": ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "free": "Free tier on Flash / Flash-Lite models, no card. Free-tier prompts may be used by Google to improve products.",
        "prefer": [r"gemini-[\d.]+-flash$", r"gemini-[\d.]+-flash-latest", r"gemini-flash-latest", r"gemini-[\d.]+-flash-lite$", r"gemini-.*flash"],
    },
    "openrouter": {
        "label": "OpenRouter (free models)", "base_url": "https://openrouter.ai/api/v1", "key_prefixes": ["sk-or-"],
        "signup": "https://openrouter.ai/keys", "env": ["OPENROUTER_API_KEY"],
        "free": "Models ending in ':free' cost $0: 20 requests/min, 50/day (1000/day after a one-time credit purchase).",
        "prefer": [r"gemma-4-31b.*:free", r"nemotron.*super.*:free", r"gemma.*:free", r"llama.*70b.*:free", r":free$", r"^openrouter/free$"],
        "free_only": True,
    },
    "cerebras": {
        "label": "Cerebras (free tier)", "base_url": "https://api.cerebras.ai/v1", "key_prefixes": ["csk-"],
        "signup": "https://cloud.cerebras.ai", "env": ["CEREBRAS_API_KEY"],
        "free": "Free tier, very fast, ~1M tokens/day, small context on free plan.",
        "prefer": [r"gpt-oss-120b", r"qwen-3-235b", r"llama-3\.3-70b", r"qwen", r"llama"],
    },
    "mistral": {
        "label": "Mistral (free 'Experiment' plan)", "base_url": "https://api.mistral.ai/v1", "key_prefixes": [],
        "signup": "https://console.mistral.ai/api-keys", "env": ["MISTRAL_API_KEY"],
        "free": "Free plan (phone verification), low requests/second. Requests may be used for training unless you opt out.",
        "prefer": [r"^mistral-small-latest$", r"^mistral-medium-latest$", r"^mistral-large-latest$", r"mistral-small", r"mistral"],
    },
    "ollama": {
        "label": "Ollama (local, free, offline)", "base_url": "http://localhost:11434/v1", "key_prefixes": [],
        "signup": "https://ollama.com/download", "env": [], "needs_key": False,
        "free": "Runs on your computer: free and private, slower, quality depends on the model you pulled.",
        "prefer": [r"qwen3", r"qwen2\.5", r"llama3", r"mistral", r"gemma"],
    },
    "anthropic": {
        "label": "Claude (Anthropic)", "base_url": "", "key_prefixes": ["sk-ant-"],
        "signup": "https://console.anthropic.com", "env": ["ANTHROPIC_API_KEY"], "native": True,
        "free": "Paid per token.",
        "prefer": [r"claude-opus-5-5", r"claude-sonnet-5-5", r"claude-haiku-5-5"],
    },
    "openai_compat": {
        "label": "Other OpenAI-compatible API", "base_url": "", "key_prefixes": [], "env": [],
        "signup": "", "free": "Any server speaking /v1/chat/completions (LM Studio, vLLM, Together...).",
        "prefer": [r".*"],
    },
}

NOT_CHAT = re.compile(
    r"embed|whisper|tts|audio|transcri|image|imagen|veo|guard|moderation|rerank|realtime|search|aqa|"
    r"computer-use|learnlm|-vision-preview|dall|sora|playai|orpheus|prompt-guard|safeguard", re.I,
)


class ProviderError(Exception):
    """Generic failure: try the next provider."""


class AuthError(ProviderError):
    pass


class RateLimited(ProviderError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class FormatUnsupported(ProviderError):
    """The provider rejected response_format: retry with a simpler JSON mode."""


def detect_kind(api_key: str) -> str | None:
    key = (api_key or "").strip()
    for kind, info in CATALOG.items():
        if any(key.startswith(p) for p in info.get("key_prefixes", [])):
            return kind
    return None


def base_url_for(kind: str, custom: str = "") -> str:
    return (custom or CATALOG.get(kind, {}).get("base_url") or "").rstrip("/")


@dataclass
class ModelInfo:
    id: str
    free: bool | None = None
    json_schema: bool | None = None
    context: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "free": self.free, "json_schema": self.json_schema, "context": self.context}


async def list_models(kind: str, base_url: str, api_key: str) -> list[ModelInfo]:
    url = f"{base_url_for(kind, base_url)}/models"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.get(url, headers=headers)
    _raise_for_status(r)
    data = r.json()
    items = data.get("data") if isinstance(data, dict) else data
    out: list[ModelInfo] = []
    for m in items or []:
        mid = m.get("id") or m.get("name") or ""
        mid = mid.removeprefix("models/")  # Gemini sometimes returns "models/gemini-..."
        if not mid or NOT_CHAT.search(mid):
            continue
        info = ModelInfo(id=mid, context=m.get("context_length") or m.get("context_window"))
        if kind == "openrouter":
            pricing = m.get("pricing") or {}
            info.free = mid.endswith(":free") or mid == "openrouter/free" or (
                str(pricing.get("prompt", "1")) in ("0", "0.0") and str(pricing.get("completion", "1")) in ("0", "0.0"))
            sp = m.get("supported_parameters") or []
            info.json_schema = "structured_outputs" in sp or "response_format" in sp
        out.append(info)
    return sorted(out, key=lambda x: x.id)


def auto_pick(kind: str, models: list[dict[str, Any]] | list[ModelInfo]) -> str | None:
    infos = [m if isinstance(m, ModelInfo) else ModelInfo(**m) for m in models]
    cat = CATALOG.get(kind, {})
    if cat.get("free_only"):
        infos = [m for m in infos if m.free]
        infos.sort(key=lambda m: (m.json_schema is False,))  # structured-output capable first
    for pattern in cat.get("prefer", []):
        rx = re.compile(pattern, re.I)
        for m in infos:
            if rx.search(m.id):
                return m.id
    return infos[0].id if infos else None


# ---------------------------------------------------------------------------- calls


def _raise_for_status(r: httpx.Response) -> None:
    if r.status_code < 400:
        return
    text = r.text[:500]
    low = text.lower()
    if r.status_code == 429 or (r.status_code in (400, 403) and ("rate limit" in low or "quota" in low)):
        retry = r.headers.get("retry-after")
        try:
            retry_s = float(retry) if retry else None
        except ValueError:
            retry_s = None
        raise RateLimited(f"rate limited (HTTP {r.status_code}): {text[:200]}", retry_s)
    if r.status_code in (401, 403) or "api key" in low or "api_key" in low or "unauthorized" in low:
        raise AuthError(f"bad API key (HTTP {r.status_code}): {text[:200]}")
    if r.status_code in (400, 422) and any(w in low for w in ("response_format", "json_schema", "structured", "schema")):
        raise FormatUnsupported(f"response_format rejected: {text[:200]}")
    raise ProviderError(f"HTTP {r.status_code}: {text[:300]}")


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """OpenAI strict mode: every object closed, every property required, $defs inlined."""
    defs = schema.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"].split("/")[-1]
                return walk(dict(defs[ref]))
            node = {k: walk(v) for k, v in node.items() if k not in ("default", "title")}
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"].keys())
            return node
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)


def extract_json(text: str) -> str:
    """Models sometimes wrap JSON in ```json fences or add a sentence: keep the object."""
    text = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fence:
        return fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


async def chat_json(
    *, kind: str, base_url: str, api_key: str, model: str, system: str, user: str,
    schema: dict[str, Any], schema_name: str, mode: str, max_tokens: int = 6000,
) -> tuple[str, dict[str, int]]:
    """One OpenAI-compatible call. mode: json_schema | json_object | prompt."""
    instructions = system
    if mode != "json_schema":
        instructions += (
            "\n\nAnswer with ONLY one JSON object (no prose, no markdown) that validates against "
            f"this JSON Schema:\n{json.dumps(schema, ensure_ascii=False)}"
        )
    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": user}],
        "max_tokens": max_tokens,
    }
    if mode == "json_schema":
        payload["response_format"] = {"type": "json_schema", "json_schema": {"name": schema_name, "schema": schema, "strict": True}}
    elif mode == "json_object":
        payload["response_format"] = {"type": "json_object"}
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    if kind == "openrouter":
        headers.update({"HTTP-Referer": "http://localhost:5173", "X-Title": "rent (Paris rental hunter)"})
    url = f"{base_url_for(kind, base_url)}/chat/completions"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10)) as client:
            r = await client.post(url, json=payload, headers=headers)
            if r.status_code == 400 and "max_tokens" in r.text and "max_completion_tokens" in r.text:
                payload["max_completion_tokens"] = payload.pop("max_tokens")
                r = await client.post(url, json=payload, headers=headers)
    except httpx.TimeoutException as exc:
        raise ProviderError(f"timeout after 120 s ({model})") from exc
    except httpx.HTTPError as exc:
        raise ProviderError(f"network error: {exc}") from exc
    _raise_for_status(r)
    body = r.json()
    try:
        choice = body["choices"][0]
        content = choice["message"].get("content") or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"unexpected response: {str(body)[:300]}") from exc
    if isinstance(content, list):  # some providers return content parts
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    if not content.strip():
        raise ProviderError(f"empty answer (finish_reason={choice.get('finish_reason')})")
    usage = body.get("usage") or {}
    return content, {"input": int(usage.get("prompt_tokens") or 0), "output": int(usage.get("completion_tokens") or 0)}
