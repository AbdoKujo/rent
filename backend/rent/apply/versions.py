"""Shorter versions of a template, and which one fits a platform's message box (regle.md §4, 18/11).

A template's body is its full version; `Template.versions` adds as many shorter ones as you want, each one
reserved or not for some platforms. What goes out must fit the platform's message box:

- the limit is known (measured: PAP's box takes 1 000 characters), learned from what the extension read on the
  page (shared by everyone, like listings), or unknown (= no limit);
- line breaks count 2: a form sends them as CR LF, and PAP's own counter counts them so;
- the choice: a version reserved for this platform, else the full text when it fits, else the longest other
  version that fits. None fits = nothing is sent, the reason says so. A text never gets cut;
- a text you edited by hand ("edited") is never replaced by a template version.

The extension checks the page again before every Send (content/platform.js `boxLimit`, `bestFit`): a limit
learned wrong here only changes which version the draft shows.
"""

from __future__ import annotations

import re
import secrets
from typing import Any

from sqlalchemy.orm import Session

from ..app_settings import get_setting, set_setting
from ..connectors import all_connectors, get_connector
from ..connectors.base import APPLY
from ..db import utcnow

# measured 18/11 on a public listing: <textarea maxlength="1000">, "… / 1000 caractères", "Ce message est trop long."
KNOWN_LIMITS: dict[str, int] = {"pap": 1000}
LIMIT_SOURCES = ("known", "page", "counter", "readback", "refusal")
FULL = "full"
EDITED = "edited"
MAX_VERSIONS = 6
_ID = re.compile(r"^[a-z0-9]{4,16}$")


def weight(text: str | None) -> int:
    """Length as a message box counts it: UTF-16 units (like `maxlength`), each line break counted 2."""
    t = (text or "").replace("\r\n", "\n")
    return len(t.encode("utf-16-le")) // 2 + t.count("\n")


def messaging_platforms() -> list[Any]:
    """Platforms where rent writes a message (Crous is a booking: no message, no versions)."""
    return [c for c in all_connectors() if APPLY in c.capabilities and c.name != "crous"]


def label_of(platform: str) -> str:
    try:
        return get_connector(platform).label
    except KeyError:
        return platform


# ---------------------------------------------------------------------------- limits


def platform_limits(db: Session) -> dict[str, dict]:
    """{platform: {"limit", "source", "at"}}: what the extension learned wins over what was measured."""
    out: dict[str, dict] = {p: {"limit": n, "source": "known", "at": None} for p, n in KNOWN_LIMITS.items()}
    for p, d in (get_setting(db, "platform_limits") or {}).items():
        if isinstance(d, dict) and isinstance(d.get("limit"), int):
            out[p] = d
    return out


def platform_limit(db: Session, platform: str, limits: dict | None = None) -> int | None:
    d = (limits if limits is not None else platform_limits(db)).get(platform)
    return d["limit"] if d else None


def learn_limit(db: Session, platform: str, limit: Any, source: str) -> bool:
    """The extension read a limit on the platform's page (or the platform refused a text as too long)."""
    if source not in LIMIT_SOURCES[1:] or not isinstance(limit, int) or isinstance(limit, bool) or not 20 <= limit <= 100_000:
        return False
    if platform not in {c.name for c in messaging_platforms()}:
        return False
    learned = dict(get_setting(db, "platform_limits") or {})
    if (learned.get(platform) or {}).get("limit") == limit:
        return False
    learned[platform] = {"limit": limit, "source": source, "at": utcnow().isoformat(timespec="seconds")}
    set_setting(db, "platform_limits", learned)
    return True


def too_long_text(platform: str, w: int, limit: int) -> str:
    return f"too long for {label_of(platform)} ({w:,} / {limit:,} characters): add a shorter version in Templates"


# ---------------------------------------------------------------------------- template versions


def clean_versions(raw: list[Any]) -> list[dict]:
    """What a template may store: ids kept (stats) or made, platforms that take a message, no empty body."""
    allowed = {c.name for c in messaging_platforms()}
    out: list[dict] = []
    seen: set[str] = set()
    for i, v in enumerate(raw or []):
        v = v if isinstance(v, dict) else v.model_dump()
        body = (v.get("body") or "").replace("\r\n", "\n").strip()
        if not body:
            continue
        vid = (v.get("id") or "").strip().lower()
        if not _ID.match(vid) or vid in seen or vid in (FULL, EDITED):
            vid = secrets.token_hex(4)
        seen.add(vid)
        platforms = sorted({p for p in (v.get("platforms") or []) if p in allowed})
        name = (v.get("name") or "").strip()[:40] or f"Short {len(out) + 1}"
        out.append({"id": vid, "name": name, "body": body, "platforms": platforms})
        if len(out) >= MAX_VERSIONS:
            break
    return out


def template_versions(template: Any) -> list[dict]:
    full = {"id": FULL, "name": "Full", "body": template.body or "", "platforms": []}
    return [full, *(v for v in (template.versions or []) if isinstance(v, dict) and v.get("body"))]


def fill(template: Any, values: dict[str, str], *, full_text: str | None = None) -> list[dict]:
    """Every version of the template filled with your facts and the listing: [{"version", "name", "platforms", "text", "weight"}]."""
    from .. import ai

    out = []
    for v in template_versions(template):
        text = full_text if (v["id"] == FULL and full_text is not None) else ai.render_template(v["body"], values)
        if text.strip():
            out.append({"version": v["id"], "name": v["name"], "platforms": list(v.get("platforms") or []), "text": text,
                        "weight": weight(text)})
    return out


def _context(db: Session, app: Any) -> tuple[Any, Any, Any, list[Any]]:
    from ..models import Listing, SearchProfile, Template
    from .applier import pick_applicants

    template = db.get(Template, app.template_id) if app.template_id else None
    if template is not None and template.user_id != app.user_id:
        template = None
    listing = db.get(Listing, app.listing_id)
    profile = db.get(SearchProfile, app.profile_id) if app.profile_id else None
    return template, listing, profile, pick_applicants(db, app.user_id, profile)


def template_options(db: Session, app: Any) -> list[dict]:
    """The application's template, every version filled for its listing (AI text as the full one when it's the current text)."""
    from .. import ai

    template, listing, profile, applicants = _context(db, app)
    if template is None or listing is None:
        return []
    full_text = app.message if (app.ai_generated and app.version in (FULL, "")) else None
    return fill(template, ai.template_vars(listing, applicants, profile), full_text=full_text)


def own_text(app: Any) -> dict:
    return {"version": EDITED, "name": "Your text", "platforms": [], "text": app.message, "weight": weight(app.message)}


def options_for(db: Session, app: Any) -> list[dict]:
    """What the browser may put in the box for this application. Your own text is the only option once edited."""
    if app.channel != "platform_message":
        return []
    if app.version == EDITED:
        return [own_text(app)]
    opts = template_options(db, app)
    if app.message.strip() and not any(o["text"] == app.message for o in opts):
        return [own_text(app)]  # written or changed before versions existed: yours, never replaced
    return opts


def eligible(options: list[dict], platform: str) -> list[dict]:
    return [o for o in options if not o.get("platforms") or platform in o["platforms"]]


def best_fit(options: list[dict], platform: str, limit: int | None) -> dict | None:
    """Reserved for this platform first (the longest that fits), then the full text (or yours), then the longest other one."""
    def fits(o: dict) -> bool:
        return limit is None or o["weight"] <= limit

    reserved = [o for o in options if platform in (o.get("platforms") or []) and fits(o)]
    if reserved:
        return max(reserved, key=lambda o: o["weight"])
    main = [o for o in options if o["version"] in (FULL, EDITED) and fits(o)]
    if main:
        return main[0]
    others = [o for o in options if not o.get("platforms") and o["version"] not in (FULL, EDITED) and fits(o)]
    return max(others, key=lambda o: o["weight"]) if others else None


def apply_best(db: Session, app: Any, platform: str, limits: dict | None = None, *, keep_current: bool = True) -> str | None:
    """Put the version that fits in a draft (never over your own text). Returns why none fits, or None.

    keep_current: the text in place stays while it fits (a version you picked in the drawer is kept); a new
    draft (keep_current=False) starts from the best fit."""
    if app.channel != "platform_message":
        return None
    opts = options_for(db, app)
    if not opts:
        return None
    limit = platform_limit(db, platform, limits)
    current = next((o for o in opts if o["text"] == app.message), None)
    if keep_current and current and (limit is None or current["weight"] <= limit):
        app.version = app.version or current["version"]
        return None
    pick = best_fit(opts, platform, limit)
    if pick is None:
        shortest = min(o["weight"] for o in eligible(opts, platform) or opts)
        return too_long_text(platform, shortest, limit or 0)
    if pick["version"] != EDITED and (pick["text"] != app.message or app.version != pick["version"]):
        app.message, app.version = pick["text"], pick["version"]
    elif not app.version:
        app.version = pick["version"]
    return None


def fit_reason(db: Session, app: Any, platform: str, limits: dict | None = None) -> str | None:
    """Dry check (no change): why this application can't go out on this platform, or None."""
    if app.channel != "platform_message":
        return None
    limit = platform_limit(db, platform, limits)
    if limit is None or weight(app.message) <= limit:
        return None
    opts = options_for(db, app) or [own_text(app)]
    if best_fit(opts, platform, limit) is None:
        shortest = min(o["weight"] for o in eligible(opts, platform) or opts)
        return too_long_text(platform, shortest, limit)
    return None


def length_info(app: Any, platform: str, limits: dict) -> dict:
    """For the dashboard: the message as the platform counts it, against its limit."""
    limit = (limits.get(platform) or {}).get("limit")
    w = weight(app.message)
    return {"weight": w, "limit": limit, "over": bool(limit and w > limit), "platform_label": label_of(platform)}


def version_stats(db: Session, user_id: int) -> dict[int, dict[str, dict]]:
    """{template_id: {version: {"sent", "replies"}}}: which text gets answers."""
    from sqlalchemy import select

    from ..models import Application, Conversation

    rows = db.execute(
        select(Application.template_id, Application.version, Application.status, Application.result, Conversation.has_reply)
        .outerjoin(Conversation, Conversation.application_id == Application.id)
        .where(Application.user_id == user_id, Application.template_id.is_not(None), Application.version != "",
               Application.sent_at.is_not(None))).all()
    out: dict[int, dict[str, dict]] = {}
    for tid, version, status, result, has_reply in rows:
        if (result or {}).get("already_contacted"):
            continue  # nothing of ours went out
        s = out.setdefault(tid, {}).setdefault(version, {"sent": 0, "replies": 0})
        s["sent"] += 1
        if has_reply or status in ("replied", "viewing", "accepted"):
            s["replies"] += 1
    return out
