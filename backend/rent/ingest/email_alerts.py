"""Import listings from the platforms' own e-mail alerts (IMAP, read-only).

Why both e-mail AND polling? Polling is fast but can break when a site changes;
e-mail alerts are slower but never break. Both feed the same pipeline, deduplicated
by (platform, listing id). Bonus health check: if an e-mail brings a listing the
poller never saw, the poller is missing things (shown on the Sources page).

The mailbox is never modified (BODY.PEEK, no flags). We remember the last UID seen.
Gmail: create an app password (Google account > Security > App passwords).
"""

from __future__ import annotations

import asyncio
import email
import imaplib
import logging
import re
from email.header import decode_header, make_header
from email.message import Message

import httpx

from ..app_settings import get_user_setting, set_user_setting

log = logging.getLogger(__name__)

SENDER_DOMAINS = ("pap.fr", "leboncoin.fr", "lacartedescolocs.fr", "lokaviz.fr", "lescrous.fr")

URL_PATTERNS = [
    re.compile(r"https?://(?:www\.)?pap\.fr/annonces/[a-z0-9-]+-r\d{6,}"),
    re.compile(r"https?://(?:www\.)?leboncoin\.fr/(?:ad/)?[a-z_]+/\d{8,}(?:\.htm)?"),
    re.compile(r"https?://(?:www\.)?lacartedescolocs\.fr/[a-z-]+/[a-z]{2}/[a-z0-9/-]+/a/[a-z0-9]+"),
    re.compile(r"https?://(?:www\.)?lokaviz\.fr/rechercher-un-logement/fiche-logement/[^\s\"'<>]+logement_id:\d+"),
    re.compile(r"https?://trouverunlogement\.lescrous\.fr/tools/\d+/accommodations/\d+"),
]
LINK_RE = re.compile(r"""https?://[^\s"'<>]+""")


def _decode(value: str | None) -> str:
    return str(make_header(decode_header(value))) if value else ""


def message_text(msg: Message) -> str:
    parts = []
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() in ("text/html", "text/plain"):
            payload = part.get_payload(decode=True) or b""
            parts.append(payload.decode(part.get_content_charset() or "utf-8", errors="replace"))
    return "\n".join(parts).replace("&amp;", "&")


def extract_listing_urls(text: str) -> list[str]:
    urls: list[str] = []
    for pat in URL_PATTERNS:
        for m in pat.finditer(text):
            u = m.group(0).split("?")[0].rstrip(".,)")
            if u not in urls:
                urls.append(u)
    return urls


def tracking_links(text: str) -> list[str]:
    """Links that are probably redirects to listings (click-tracking domains)."""
    out = []
    for u in LINK_RE.findall(text):
        if any(d in u for d in ("unsubscribe", "desinscription", ".png", ".jpg", ".gif", "facebook", "instagram")):
            continue
        if re.search(r"(click|track|links?|redirect|email|e\.)\.", u) or "/ls/click" in u or "mail" in u.split("/")[2]:
            out.append(u)
    return out[:30]


async def resolve_redirects(urls: list[str]) -> list[str]:
    found: list[str] = []
    async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
        for u in urls:
            try:
                r = await client.head(u)
                final = str(r.url)
            except Exception:
                continue
            for listing_url in extract_listing_urls(final):
                if listing_url not in found:
                    found.append(listing_url)
    return found


def fetch_new_messages(config: dict, last_uid: int) -> tuple[list[tuple[int, Message]], int]:
    out: list[tuple[int, Message]] = []
    with imaplib.IMAP4_SSL(config["host"], int(config.get("port") or 993), timeout=30) as imap:
        imap.login(config["user"], config["password"])
        imap.select(config.get("folder") or "INBOX", readonly=True)
        if last_uid == 0:  # first run: only look at the last 3 days
            typ, data = imap.uid("search", None, "SINCE", _imap_date_days_ago(3))
        else:
            typ, data = imap.uid("search", None, f"UID {last_uid + 1}:*")
        uids = [int(x) for x in (data[0] or b"").split() if int(x) > last_uid]
        max_uid = max([last_uid, *uids])
        for uid in uids[-200:]:
            typ, msg_data = imap.uid("fetch", str(uid), "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
            header = (msg_data[0][1] if msg_data and msg_data[0] else b"").decode(errors="replace")
            # platform e-mails, or what looks like someone answering about a flat (matched later
            # against YOUR applications; anything else is never stored)
            if not any(d in header.lower() for d in SENDER_DOMAINS) and not looks_like_reply(header):
                continue
            typ, msg_data = imap.uid("fetch", str(uid), "(BODY.PEEK[])")
            if msg_data and msg_data[0]:
                out.append((uid, email.message_from_bytes(msg_data[0][1])))
    return out, max_uid


def _imap_date_days_ago(days: int) -> str:
    from datetime import datetime, timedelta

    return (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")


REPLY_RE = re.compile(
    r"nouveau message|vous avez re[çc]u (un|une|\d+) (nouveau )?message|a r[ée]pondu|r[ée]ponse (à|a) votre|"
    r"new message|message de la part|vous a (envoy[ée]|écrit)|nouvelle r[ée]ponse", re.I)
ALERT_RE = re.compile(r"annonces?\b.{0,40}(correspond|nouvelle|alerte)|alerte|nouvelles? annonces?|vos recherches", re.I)
PLATFORM_BY_DOMAIN = {"leboncoin.fr": "leboncoin", "pap.fr": "pap", "lacartedescolocs.fr": "lacartedescolocs",
                      "lokaviz.fr": "lokaviz", "lescrous.fr": "crous", "messervices.etudiant.gouv.fr": "crous"}


def classify(subject: str, sender: str) -> str:
    """'reply' (someone answered you), 'alert' (new listings) or 'other'."""
    if REPLY_RE.search(subject) and not ALERT_RE.search(subject):
        return "reply"
    if ALERT_RE.search(subject) or "alert" in sender:
        return "alert"
    return "other"


def platform_of(sender: str) -> str | None:
    for domain, platform in PLATFORM_BY_DOMAIN.items():
        if domain in sender:
            return platform
    return None


def plain_text(html_or_text: str) -> str:
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_or_text, flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>|</p>|</div>|</tr>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    import html as html_lib

    t = html_lib.unescape(t)
    return re.sub(r"[ \t\xa0]+", " ", re.sub(r"\n\s*\n+", "\n", t)).strip()


def quoted_titles(subject: str, text: str) -> list[str]:
    """Listing titles are usually quoted in reply e-mails: « Studio 18 m² » / "Studio"."""
    found = re.findall(r"[«\"“]\s*([^»\"”]{6,120}?)\s*[»\"”]", f"{subject}\n{text[:3000]}")
    return [f.strip() for f in found]


REPLY_SUBJECT_RE = re.compile(r"^subject:\s*(?:=\?[^?]+\?[bq]\?)?\s*(re|r[ée]p|tr|fw|fwd|aw)\s*:", re.I | re.M)
HOUSING_RE = re.compile(r"annonce|logement|appartement|appart|studio|colocation|coloc|chambre|visite|location|loyer|candidature", re.I)


def looks_like_reply(header: str) -> bool:
    subject = _decode(next((ln.split(":", 1)[1] for ln in header.splitlines() if ln.lower().startswith("subject:")), ""))
    return bool(REPLY_SUBJECT_RE.search(header) or re.match(r"\s*(re|r[ée]p|tr|fwd?)\s*:", subject, re.I)) or bool(HOUSING_RE.search(subject))


QUOTE_START = re.compile(r"^(>|le .{4,120} a [ée]crit ?:|on .{4,120} wrote:|-{2,} ?(original|message d'origine)|de ?: .+@|from: .+@)", re.I)


def split_quote(text: str) -> tuple[str, str]:
    """(their new text, the quoted part of the e-mail they answer)."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if QUOTE_START.match(line.strip()):
            return "\n".join(lines[:i]).strip(), "\n".join(lines[i:])
    return text.strip(), ""


def plain_body(msg: Message) -> str:
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() == "text/plain" and not part.get_filename():
            payload = part.get_payload(decode=True) or b""
            return payload.decode(part.get_content_charset() or "utf-8", errors="replace")
    return plain_text(message_text(msg))


async def poll_mailbox(db, user_id: int, config: dict) -> list[dict]:
    """One user's new platform e-mails: [{"kind", "platform", "subject", "urls", "snippet", "titles"}]."""
    if not (config.get("host") and config.get("user") and config.get("password")):
        return []
    last_uid = int(get_user_setting(db, user_id, "imap_last_uid") or 0)
    messages, max_uid = await asyncio.to_thread(fetch_new_messages, config, last_uid)
    out: list[dict] = []
    from email.utils import parseaddr

    for _uid, msg in messages:
        subject = _decode(msg.get("Subject"))
        sender = _decode(msg.get("From")).lower()
        meta = {"message_id": (msg.get("Message-ID") or "").strip(), "in_reply_to": (msg.get("In-Reply-To") or "").strip(),
                "references": (msg.get("References") or "").strip(), "from_name": parseaddr(_decode(msg.get("From")))[0],
                "from_addr": parseaddr(_decode(msg.get("From")))[1].lower()}
        if platform_of(sender) is None:  # a person answering by e-mail (PAP, Lokaviz...)
            body, quoted = split_quote(plain_body(msg))
            out.append({"kind": "direct", "platform": None, "subject": subject, "urls": extract_listing_urls(quoted + body),
                        "body": body[:8000], "quoted": quoted[:6000], "snippet": body[:400], "titles": quoted_titles(subject, quoted),
                        **meta})
            continue
        raw = message_text(msg)
        kind = classify(subject, sender)
        urls = extract_listing_urls(raw)
        if not urls and kind == "alert":
            urls = await resolve_redirects(tracking_links(raw))
        text = plain_text(raw)
        body, quoted = split_quote(plain_body(msg))
        out.append({"kind": kind, "platform": platform_of(sender), "subject": subject, "urls": urls,
                    "snippet": text[:400], "titles": quoted_titles(subject, text), "body": body[:8000], "quoted": quoted[:6000],
                    **meta})
    set_user_setting(db, user_id, "imap_last_uid", max_uid)
    db.commit()
    return out
