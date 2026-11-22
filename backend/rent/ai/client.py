"""AI entry point: `structured()` returns a validated Pydantic object.

It walks your provider chain (Settings > AI, ordered by priority): if Grok is out of
credits or a free tier answers 429, the next provider takes over and the first one
cools down. Everything works without any provider, just without AI features.
"""

from __future__ import annotations

import contextvars
import json
import logging
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from ..config import get_settings
from ..db import session_scope, utcnow
from ..models import AIProvider
from ..security import decrypt
from . import providers as P

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Claude: opt-in server-side fallback when a safety classifier declines.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

# which provider:model answered the last call in this task (stored on listings)
last_used: contextvars.ContextVar[str | None] = contextvars.ContextVar("last_used", default=None)


class AIUnavailable(RuntimeError):
    pass


@dataclass
class ProviderConfig:
    id: int
    kind: str
    name: str
    base_url: str
    api_key: str
    extract_model: str
    draft_model: str
    models_cache: list[dict[str, Any]]
    cooling: bool = False

    def model_for(self, task: str) -> str | None:
        chosen = self.extract_model if task == "extract" else self.draft_model
        if chosen:
            return chosen
        if self.kind == "anthropic":
            s = get_settings()
            return s.ai_extract_model if task == "extract" else s.ai_draft_model
        return P.auto_pick(self.kind, self.models_cache)


_cache: dict[int | None, tuple[float, list[ProviderConfig]]] = {}


def invalidate_cache() -> None:
    _cache.clear()


def _rows_to_chain(rows: list[AIProvider]) -> list[ProviderConfig]:
    now = utcnow()
    chain = []
    for r in rows:
        needs_key = P.CATALOG.get(r.kind, {}).get("needs_key", True)
        key = decrypt(r.api_key_enc)
        if needs_key and not key:
            continue
        chain.append(ProviderConfig(
            r.id, r.kind, r.name or P.CATALOG.get(r.kind, {}).get("label", r.kind), r.base_url, key,
            r.extract_model, r.draft_model, r.models_cache or [], cooling=bool(r.cooldown_until and r.cooldown_until > now)))
    return chain


def load_chain(user_id: int | None = None, include_cooling: bool = False) -> list[ProviderConfig]:
    """The user's own keys first (if any), then the app-level providers set by the admin."""
    if not get_settings().ai_enabled:
        return []
    cached = _cache.get(user_id)
    if cached is None or time.monotonic() - cached[0] > 5:
        with session_scope() as db:
            own = db.query(AIProvider).filter(AIProvider.enabled.is_(True), AIProvider.user_id == user_id) \
                .order_by(AIProvider.priority, AIProvider.id).all() if user_id is not None else []
            app = db.query(AIProvider).filter(AIProvider.enabled.is_(True), AIProvider.user_id.is_(None)) \
                .order_by(AIProvider.priority, AIProvider.id).all()
            chain = _rows_to_chain(own) + _rows_to_chain(app)
        if len(_cache) > 5000:
            _cache.clear()
        _cache[user_id] = (time.monotonic(), chain)
        cached = _cache[user_id]
    return [c for c in cached[1] if include_cooling or not c.cooling]


def ai_configured(user_id: int | None = None) -> bool:
    return bool(load_chain(user_id, include_cooling=True))


def _record(provider_id: int, *, ok: bool, usage: dict[str, int] | None = None, error: str | None = None,
            cooldown_s: float | None = None, models: list[dict] | None = None) -> None:
    with session_scope() as db:
        p = db.get(AIProvider, provider_id)
        if p is None:
            return
        p.calls += 1
        p.last_used_at = utcnow()
        if ok:
            p.input_tokens += (usage or {}).get("input", 0)
            p.output_tokens += (usage or {}).get("output", 0)
            p.last_error = None
            p.cooldown_until = None
        else:
            p.failures += 1
            p.last_error = (error or "")[:1000]
            if cooldown_s:
                p.cooldown_until = utcnow() + timedelta(seconds=cooldown_s)
        if models is not None:
            p.models_cache = models
    invalidate_cache()


async def _ensure_models(cfg: ProviderConfig) -> None:
    """Fetch the model list once so auto-pick has something to choose from."""
    if cfg.kind == "anthropic" or cfg.models_cache:
        return
    models = [m.to_dict() for m in await P.list_models(cfg.kind, cfg.base_url, cfg.api_key)]
    cfg.models_cache = models
    with session_scope() as db:
        row = db.get(AIProvider, cfg.id)
        if row:
            row.models_cache = models


async def _call_anthropic(cfg: ProviderConfig, model: str, system: str, user: str, output: type[T],
                          effort: str, max_tokens: int) -> tuple[T, dict[str, int]]:
    client = anthropic.AsyncAnthropic(api_key=cfg.api_key, max_retries=2)
    try:
        response = await client.beta.messages.parse(
            model=model, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": user}],
            output_format=output, output_config={"effort": effort},
            betas=[FALLBACK_BETA], fallbacks="default",
        )
    except anthropic.AuthenticationError as exc:
        raise P.AuthError("invalid Anthropic API key") from exc
    except anthropic.RateLimitError as exc:
        raise P.RateLimited("Anthropic rate limit", 60) from exc
    except anthropic.APIConnectionError as exc:
        raise P.ProviderError(f"network error: {exc}") from exc
    except anthropic.APIStatusError as exc:
        raise P.ProviderError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise P.ProviderError(f"no structured output (stop_reason={response.stop_reason})")
    usage = {"input": response.usage.input_tokens, "output": response.usage.output_tokens}
    return response.parsed_output, usage


async def _call_openai_compat(cfg: ProviderConfig, model: str, system: str, user: str, output: type[T],
                              max_tokens: int) -> tuple[T, dict[str, int]]:
    schema = P.strict_schema(output.model_json_schema())
    last_err: Exception | None = None
    total = {"input": 0, "output": 0}
    for mode in ("json_schema", "json_object", "prompt"):
        try:
            text, usage = await P.chat_json(kind=cfg.kind, base_url=cfg.base_url, api_key=cfg.api_key, model=model,
                                            system=system, user=user, schema=schema, schema_name=output.__name__,
                                            mode=mode, max_tokens=max_tokens)
        except P.FormatUnsupported as exc:
            last_err = exc
            continue  # simpler JSON mode
        total = {k: total[k] + usage[k] for k in total}
        try:
            return output.model_validate_json(P.extract_json(text)), total
        except ValidationError as exc:
            last_err = P.ProviderError(f"invalid JSON from {model}: {str(exc)[:200]}")
            continue  # the next, more explicit mode often fixes it
        except json.JSONDecodeError as exc:
            last_err = P.ProviderError(f"not JSON from {model}: {exc}")
            continue
    raise last_err or P.ProviderError("no usable answer")


async def structured(
    *, task: str, system: str, user: str, output: type[T], effort: str = "low", max_tokens: int = 6000,
    user_id: int | None = None,
) -> T:
    """task: "extract" (many calls, fast/free model) or "draft" (few calls, better model).
    user_id: whose own keys to try first (None = app-level providers only)."""
    chain = load_chain(user_id)
    if not chain:
        if load_chain(user_id, include_cooling=True):
            raise AIUnavailable("All AI providers are cooling down after rate limits; retrying soon.")
        raise AIUnavailable("No AI provider configured: add a key (Grok, Groq, Gemini, OpenRouter…) in Settings > AI.")
    errors: list[str] = []
    for cfg in chain:
        try:
            model = cfg.model_for(task)
            if not model:  # auto-pick needs the provider's model list
                await _ensure_models(cfg)
                model = cfg.model_for(task)
            if not model:
                raise P.ProviderError("no usable model found (check Settings > AI)")
            if cfg.kind == "anthropic":
                obj, usage = await _call_anthropic(cfg, model, system, user, output, effort, max_tokens)
            else:
                obj, usage = await _call_openai_compat(cfg, model, system, user, output, max_tokens)
        except P.RateLimited as exc:
            _record(cfg.id, ok=False, error=str(exc), cooldown_s=exc.retry_after or 90)
            errors.append(f"{cfg.name}: {exc}")
            continue
        except P.AuthError as exc:
            _record(cfg.id, ok=False, error=str(exc), cooldown_s=3600)
            errors.append(f"{cfg.name}: {exc}")
            continue
        except P.ProviderError as exc:
            _record(cfg.id, ok=False, error=str(exc), cooldown_s=30)
            errors.append(f"{cfg.name}: {exc}")
            continue
        _record(cfg.id, ok=True, usage=usage)
        last_used.set(f"{cfg.kind}:{model}")
        return obj
    raise AIUnavailable(" | ".join(errors)[:1500])


async def test_provider(provider_id: int, user_id: int | None) -> dict[str, Any]:
    """Small real call through one provider (Settings > Test)."""

    class Ping(BaseModel):
        ok: bool
        city: str

    invalidate_cache()
    cfg = next((c for c in load_chain(user_id, include_cooling=True) if c.id == provider_id), None)
    if cfg is None:
        raise AIUnavailable("provider disabled or missing its API key")
    started = time.monotonic()
    try:
        if not cfg.model_for("extract"):
            await _ensure_models(cfg)
    except P.ProviderError as exc:
        _record(cfg.id, ok=False, error=str(exc))
        raise AIUnavailable(f"model list: {exc}") from exc
    model = cfg.model_for("extract")
    if not model:
        raise AIUnavailable("no usable model in the provider's list")
    try:
        if cfg.kind == "anthropic":
            obj, usage = await _call_anthropic(cfg, model, "Reply in JSON.", "Return ok=true and the capital of France.", Ping, "low", 2000)
        else:
            obj, usage = await _call_openai_compat(cfg, model, "Reply in JSON.", "Return ok=true and the capital of France.", Ping, 2000)
    except P.ProviderError as exc:
        _record(cfg.id, ok=False, error=str(exc))
        raise AIUnavailable(str(exc)) from exc
    _record(cfg.id, ok=True, usage=usage)
    return {"model": model, "answer": obj.model_dump(), "ms": int((time.monotonic() - started) * 1000), "usage": usage}
