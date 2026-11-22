"""AI providers (Grok, Groq, Gemini, OpenRouter, Cerebras, Mistral, Ollama, Claude).

scope=mine : your own keys (tried first for your drafts)
scope=app  : operator keys shared by everyone (admins only)
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ai
from ..ai import providers as P
from ..db import utcnow
from ..config import get_settings
from ..models import AIProvider, User
from ..netsafe import check_url
from ..security import decrypt, encrypt
from .deps import DB, USER

SCOPE = Query("mine", pattern="^(mine|app)$")
MAX_PROVIDERS = 12

router = APIRouter(prefix="/ai", tags=["ai"])

def scope_owner(scope: str, user: User) -> int | None:
    if scope == "app":
        if not user.is_admin:
            raise HTTPException(403, "Only admins manage the shared app-level providers.")
        return None
    return user.id


def get_provider(db: Session, provider_id: int, scope: str, user: User) -> AIProvider:
    owner = scope_owner(scope, user)
    p = db.get(AIProvider, provider_id)
    if p is None or p.user_id != owner:
        raise HTTPException(404, "provider not found")
    return p


def _check_endpoint(kind: str, base_url: str) -> None:
    """Custom endpoints on a shared server must be public (no SSRF to internal machines)."""
    if get_settings().local:
        return
    if kind == "ollama" and not base_url:
        raise HTTPException(400, "Ollama runs on your own computer: use the local edition, or give a public URL.")
    if base_url:
        check_url(base_url)



class ProviderIn(BaseModel):
    kind: str | None = None  # None = detect from the key
    name: str = ""
    api_key: str | None = None  # None = keep current; "" = remove
    base_url: str = ""
    enabled: bool = True
    priority: int | None = None
    extract_model: str = ""
    draft_model: str = ""


class ProviderOut(BaseModel):
    id: int
    kind: str
    label: str
    name: str
    base_url: str
    default_base_url: str
    key_hint: str
    has_key: bool
    enabled: bool
    priority: int
    extract_model: str
    draft_model: str
    auto_model: str | None
    calls: int
    failures: int
    input_tokens: int
    output_tokens: int
    last_used_at: datetime | None
    last_error: str | None
    cooling_until: datetime | None
    models: list[dict]
    free: str
    signup: str


def to_out(p: AIProvider) -> ProviderOut:
    cat = P.CATALOG.get(p.kind, {})
    key = decrypt(p.api_key_enc)
    return ProviderOut(
        id=p.id, kind=p.kind, label=cat.get("label", p.kind), name=p.name or cat.get("label", p.kind),
        base_url=p.base_url, default_base_url=cat.get("base_url", ""),
        key_hint=(key[:6] + "…" + key[-4:]) if len(key) > 12 else ("set" if key else ""),
        has_key=bool(key), enabled=p.enabled, priority=p.priority, extract_model=p.extract_model,
        draft_model=p.draft_model, auto_model=P.auto_pick(p.kind, p.models_cache or []) if p.kind != "anthropic" else None,
        calls=p.calls, failures=p.failures, input_tokens=p.input_tokens, output_tokens=p.output_tokens,
        last_used_at=p.last_used_at, last_error=p.last_error,
        cooling_until=p.cooldown_until if p.cooldown_until and p.cooldown_until > utcnow() else None,
        models=p.models_cache or [], free=cat.get("free", ""), signup=cat.get("signup", ""),
    )


@router.get("/catalog")
def catalog(user: User = USER):
    return {k: {kk: v[kk] for kk in ("label", "base_url", "signup", "free") if kk in v} | {"needs_key": v.get("needs_key", True)}
            for k, v in P.CATALOG.items()}


@router.post("/detect")
def detect(body: dict, user: User = USER):
    kind = P.detect_kind(body.get("api_key", ""))
    return {"kind": kind, "label": P.CATALOG[kind]["label"] if kind else None}


@router.get("/providers", response_model=list[ProviderOut])
def list_providers(scope: str = SCOPE, user: User = USER, db: Session = DB):
    owner = scope_owner(scope, user)
    q = select(AIProvider).where(AIProvider.user_id.is_(None) if owner is None else AIProvider.user_id == owner)
    return [to_out(p) for p in db.scalars(q.order_by(AIProvider.priority, AIProvider.id))]


@router.post("/providers", response_model=ProviderOut)
async def create_provider(body: ProviderIn, scope: str = SCOPE, user: User = USER, db: Session = DB):
    owner = scope_owner(scope, user)
    if (db.scalar(select(func.count(AIProvider.id)).where(AIProvider.user_id == owner)) or 0) >= MAX_PROVIDERS:
        raise HTTPException(400, f"At most {MAX_PROVIDERS} providers.")
    kind = body.kind or P.detect_kind(body.api_key or "")
    if not kind:
        raise HTTPException(400, "Can't tell which provider this key belongs to: pick the provider explicitly.")
    if kind not in P.CATALOG:
        raise HTTPException(400, f"unknown provider {kind}")
    if kind == "openai_compat" and not body.base_url:
        raise HTTPException(400, "base_url is required for a custom OpenAI-compatible provider")
    _check_endpoint(kind, body.base_url)
    priority = body.priority if body.priority is not None else (
        (db.scalar(select(func.max(AIProvider.priority)).where(AIProvider.user_id == owner)) or 0) + 10)
    p = AIProvider(user_id=owner, kind=kind, name=body.name, api_key_enc=encrypt(body.api_key or ""), base_url=body.base_url,
                   enabled=body.enabled, priority=priority, extract_model=body.extract_model, draft_model=body.draft_model)
    db.add(p)
    db.commit()
    await _refresh_models(db, p, quiet=True)
    ai.invalidate_cache()
    return to_out(p)


@router.put("/providers/{provider_id}", response_model=ProviderOut)
def update_provider(provider_id: int, body: ProviderIn, scope: str = SCOPE, user: User = USER, db: Session = DB):
    p = get_provider(db, provider_id, scope, user)
    _check_endpoint(p.kind, body.base_url)
    p.name, p.base_url, p.enabled = body.name, body.base_url, body.enabled
    p.extract_model, p.draft_model = body.extract_model, body.draft_model
    if body.priority is not None:
        p.priority = body.priority
    if body.api_key is not None:
        p.api_key_enc = encrypt(body.api_key)
        p.cooldown_until, p.last_error = None, None
    db.commit()
    ai.invalidate_cache()
    return to_out(p)


@router.delete("/providers/{provider_id}")
def delete_provider(provider_id: int, scope: str = SCOPE, user: User = USER, db: Session = DB):
    db.delete(get_provider(db, provider_id, scope, user))
    db.commit()
    ai.invalidate_cache()
    return {"ok": True}


@router.post("/providers/reorder", response_model=list[ProviderOut])
def reorder(ids: list[int], scope: str = SCOPE, user: User = USER, db: Session = DB):
    owner = scope_owner(scope, user)
    for i, pid in enumerate(ids):
        p = db.get(AIProvider, pid)
        if p and p.user_id == owner:
            p.priority = (i + 1) * 10
    db.commit()
    ai.invalidate_cache()
    return list_providers(scope, user, db)


async def _refresh_models(db: Session, p: AIProvider, quiet: bool = False) -> None:
    if p.kind == "anthropic":
        p.models_cache = [{"id": m} for m in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")]
        db.commit()
        return
    try:
        p.models_cache = [m.to_dict() for m in await P.list_models(p.kind, p.base_url, decrypt(p.api_key_enc))]
        p.last_error = None
    except P.ProviderError as exc:
        p.last_error = f"model list: {exc}"
        if not quiet:
            db.commit()
            raise HTTPException(400, str(exc)) from exc
    db.commit()


@router.post("/providers/{provider_id}/models", response_model=ProviderOut)
async def refresh_models(provider_id: int, scope: str = SCOPE, user: User = USER, db: Session = DB):
    p = get_provider(db, provider_id, scope, user)
    await _refresh_models(db, p)
    ai.invalidate_cache()
    return to_out(p)


@router.post("/providers/{provider_id}/test")
async def test(provider_id: int, scope: str = SCOPE, user: User = USER, db: Session = DB):
    p = get_provider(db, provider_id, scope, user)
    try:
        return await ai.test_provider(provider_id, p.user_id)
    except ai.AIUnavailable as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/providers/{provider_id}/reset")
def reset_cooldown(provider_id: int, scope: str = SCOPE, user: User = USER, db: Session = DB):
    p = get_provider(db, provider_id, scope, user)
    p.cooldown_until, p.last_error = None, None
    db.commit()
    ai.invalidate_cache()
    return to_out(p)
