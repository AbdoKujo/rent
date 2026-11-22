"""Conversations with landlords / flatmates, after an application went out.

Where replies come from
* the platform's own messaging (Leboncoin, La Carte des Colocs): the browser extension reads the
  thread in YOUR browser and reports it (/api/ext/threads);
* e-mail (your mailbox, IMAP): a platform's "new message" notification (-> the extension re-reads the
  thread), or a landlord answering you directly by e-mail (PAP, Lokaviz...).

Only threads that belong to one of your applications are ever stored. The inbox lists a conversation
once the other side answered (has_reply), so it isn't full of messages nobody replied to.

Sending: a reply on a platform thread is a job for your browser extension (like applications);
an e-mail reply goes out through your own mailbox (SMTP).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from .app_settings import get_user_setting
from .db import utcnow
from .models import Applicant, Application, Conversation, ConversationMessage, Listing
from .pipeline.events import emit

THREAD_PLATFORMS = {"leboncoin", "lacartedescolocs"}  # messaging on the site; others answer by e-mail
INBOX_URLS = {
    "leboncoin": "https://www.leboncoin.fr/messages",
    "lacartedescolocs": "https://www.lacartedescolocs.fr/inbox/",
}
COVERAGE_DAYS = 45  # every application sent in this window is followed (thread found, re-read, answers collected)

# Text the PLATFORM writes in a thread (not the landlord): never an answer.
_NOTICE_IN = re.compile(r"message automatique|reponse automatique|vous avez partage votre profil locataire|"
                        r"vous pouvez modifier ou gerer les acces|ne (communiquez|payez|envoyez) jamais|conseils de securite|"
                        r"cette annonce (a ete supprimee|a ete desactivee|n est plus disponible)|vous a envoye une demande de")
_NOTICE_WHOLE = re.compile(r"^(a propos de (ce vendeur|cet annonceur|l annonceur)|membre depuis \w+ \d{4}|"
                           r"(derniere connexion|en ligne).{0,30}|repond (generalement|en moyenne).{0,40})$")
_WS = re.compile(r"\s+")


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return _WS.sub(" ", re.sub(r"[^\w\s]", " ", text.lower())).strip()


def clean_body(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()[:8000]


def is_platform_notice(body: str) -> bool:
    n = norm(body)
    return len(n) < 2 or bool(_NOTICE_IN.search(n) or _NOTICE_WHOLE.match(n))


def title_matches(title: str, text: str) -> bool:
    """A listing title matches a text even when the platform shortened it ("Studio meublé proche…")."""
    t, x = norm(title), norm(text)
    if len(t) < 10 or not x:
        return False
    if t in x or t[:24] in x or (len(x) >= 12 and x in t):
        return True
    words = [w for w in t.split(" ") if len(w) >= 4]
    return len(words) >= 3 and sum(1 for w in words if w in x) / len(words) >= 0.75


_M2 = re.compile(r"(\d+(?:[.,]\d+)?)\s*m(?:²|2)(?![a-z0-9])")
_ROOMS = re.compile(r"(\d+)\s*(?:rooms?|pieces?|chambres?|bedrooms?)(?![a-z])")
_PRICE = re.compile(r"(\d[\d\s.]*)\s*(?:€|eur)")


def facts_of(text: str) -> dict:
    """Surface, rooms and rent read in any language ("3 rooms · 63 m² 750€", "3 pièces de 63 m²")."""
    t = "".join(c for c in unicodedata.normalize("NFD", (text or "").lower()) if unicodedata.category(c) != "Mn")
    m2, rooms, price = _M2.search(t), _ROOMS.search(t), _PRICE.search(t)
    return {
        "surface": float(m2.group(1).replace(",", ".")) if m2 else None,
        "rooms": int(rooms.group(1)) if rooms else (1 if re.search(r"\bstudio\b", t) else None),
        "price": float(re.sub(r"[\s.]", "", price.group(1))) if price else None,
    }


def listing_facts(listing: Listing) -> dict:
    parsed = facts_of(listing.title or "")
    # the rooms of the title ("3 pièces") are what conversation pages show; the field can mean "your room"
    return {"surface": listing.surface or parsed["surface"], "rooms": parsed["rooms"] or listing.rooms, "price": listing.price}


def same_listing(listing: Listing, text: str) -> bool:
    """The text a page shows about a listing (title, rent) is this listing: same title, or same numbers."""
    if title_matches(listing.title, text):
        return True
    a, f = listing_facts(listing), facts_of(text)
    if not f["surface"] or not a["surface"] or abs(f["surface"] - a["surface"]) > 1.5:
        return False
    if f["rooms"] and a["rooms"] and f["rooms"] != a["rooms"]:
        return False
    return not (f["price"] and a["price"]) or abs(f["price"] - a["price"]) / a["price"] <= 0.05


def dedupe_key(direction: str, body: str, occurrence: int) -> str:
    raw = f"{direction}|{norm(body)[:240]}|{occurrence}"
    return hashlib.sha1(raw.encode()).hexdigest()


def thread_key(url: str) -> str:
    if not url:
        return ""
    u = urlsplit(url)
    return f"{u.netloc}{u.path}".rstrip("/").lower()[:255]


# ---------------------------------------------------------------------------- creation / matching


def for_application(db: Session, app: Application, thread_url: str | None = None) -> Conversation | None:
    """The conversation an application opens (created when it's sent). Crous bookings have none."""
    if app.channel == "crous_booking":
        return None
    listing = db.get(Listing, app.listing_id)
    conv = db.scalar(select(Conversation).where(Conversation.user_id == app.user_id, Conversation.application_id == app.id))
    if conv is None:
        key = thread_key(thread_url or "") or f"app:{app.id}"
        if db.scalar(select(Conversation.id).where(Conversation.user_id == app.user_id, Conversation.platform == listing.source,
                                                    Conversation.external_id == key)):
            key = f"app:{app.id}"
        conv = Conversation(
            user_id=app.user_id, application_id=app.id, listing_id=listing.id, platform=listing.source,
            channel="platform" if listing.source in THREAD_PLATFORMS else "email", external_id=key, url=thread_url or "",
            subject=app.subject or listing.title, auto_reply=bool(get_user_setting(db, app.user_id, "auto_reply_default")),
            last_message_at=app.sent_at or utcnow(),
        )
        db.add(conv)
        db.flush()
        if app.message.strip():
            add_messages(db, conv, [{"direction": "out", "body": app.message, "sent_at": app.sent_at}], source="application",
                         notify=False)
    elif thread_url and not conv.url:
        set_thread_url(db, conv, thread_url)
    return conv


def set_thread_url(db: Session, conv: Conversation, url: str) -> None:
    conv.url = url
    key = thread_key(url)
    clash = db.scalar(select(Conversation.id).where(Conversation.user_id == conv.user_id, Conversation.platform == conv.platform,
                                                     Conversation.external_id == key, Conversation.id != conv.id))
    if key and not clash:
        conv.external_id = key


def sent_applications(db: Session, user_id: int, platform: str | None = None, days: int = 45) -> list[tuple[Application, Listing]]:
    from datetime import timedelta

    q = (select(Application, Listing).join(Listing, Listing.id == Application.listing_id)
         .where(Application.user_id == user_id, Application.sent_at >= utcnow() - timedelta(days=days)))
    if platform:
        q = q.where(Listing.source == platform)
    return list(db.execute(q.order_by(Application.sent_at.desc())).all())


def find_conversation(db: Session, user_id: int, platform: str, *, url: str = "", ad_urls: list[str] | None = None,
                      titles: list[str] | None = None, conversation_id: int | None = None) -> Conversation | None:
    """Which of YOUR conversations is this thread? None = not about one of your applications (ignored)."""
    if conversation_id:
        conv = db.get(Conversation, conversation_id)
        return conv if conv and conv.user_id == user_id else None
    key = thread_key(url)
    if key:
        conv = db.scalar(select(Conversation).where(Conversation.user_id == user_id, Conversation.platform == platform,
                                                    (Conversation.external_id == key) | (Conversation.url == url)))
        if conv:
            return conv
    ads = [a for a in (ad_urls or []) if a]
    candidates = sent_applications(db, user_id, platform, days=COVERAGE_DAYS)
    # the listing link on the page is the proof; titles only when there's no link
    hits = [(app, listing) for app, listing in candidates
            if any((listing.source_id and listing.source_id in a) or thread_key(a) == thread_key(listing.url) for a in ads)]
    if not hits and not ads:
        hits = [(app, listing) for app, listing in candidates if any(title_matches(listing.title, t) for t in (titles or []))]
    if not hits:
        return None
    conv = for_application(db, hits[0][0])
    if conv and url and not conv.url:
        set_thread_url(db, conv, url)
    return conv


# ---------------------------------------------------------------------------- messages


def add_messages(db: Session, conv: Conversation, items: list[dict], *, source: str, notify: bool = True) -> list[ConversationMessage]:
    """Store what's new in a thread (re-reading a thread never duplicates). Returns the new messages."""
    existing = set(db.scalars(select(ConversationMessage.dedupe_key).where(ConversationMessage.conversation_id == conv.id)))
    # our own words, to recognise them if a page shows them on the wrong side
    ours = {norm(b)[:200] for b in db.scalars(select(ConversationMessage.body).where(
        ConversationMessage.conversation_id == conv.id, ConversationMessage.direction == "out"))}
    ours |= {norm(it.get("body", ""))[:200] for it in items if it.get("direction") == "out"}
    seen: dict[tuple[str, str], int] = defaultdict(int)
    new: list[ConversationMessage] = []
    now = utcnow()
    for it in items:
        body = clean_body(it.get("body", ""))
        direction = "out" if it.get("direction") == "out" else "in"
        if not body or (source == "platform" and is_platform_notice(body)):
            continue  # the platform talking ("message automatique", "profil locataire partagé"...), not them
        if direction == "in" and norm(body)[:200] in ours:
            continue  # one of our own messages read on the wrong side
        n = norm(body)[:240]
        occurrence = seen[(direction, n)]
        seen[(direction, n)] += 1
        key = (f"id:{it['external_id']}"[:80] if it.get("external_id") else dedupe_key(direction, body, occurrence))
        if key in existing:
            continue
        existing.add(key)
        sent_at = it.get("sent_at") if isinstance(it.get("sent_at"), datetime) else now
        m = ConversationMessage(conversation_id=conv.id, user_id=conv.user_id, direction=direction, body=body, source=source,
                                status="received" if direction == "in" else "sent", dedupe_key=key,
                                external_id=(it.get("external_id") or "")[:255], sent_at=sent_at)
        db.add(m)
        new.append(m)
        conv.last_message_at = max(conv.last_message_at or sent_at, sent_at)
        if direction == "in":
            conv.last_incoming_at = max(conv.last_incoming_at or sent_at, sent_at)
    db.flush()
    incoming = [m for m in new if m.direction == "in"]
    if incoming:
        announced = bool(conv.preview)  # an e-mail notification already told you
        conv.has_reply = True
        conv.preview = ""
        conv.unread = (conv.unread if announced else conv.unread + len(incoming)) or len(incoming)
        if notify and not announced:
            on_incoming(db, conv, incoming)
    return new


def on_incoming(db: Session, conv: Conversation, incoming: list[ConversationMessage]) -> None:
    from .apply.applier import _history
    from .config import get_settings

    listing = db.get(Listing, conv.listing_id) if conv.listing_id else None
    app = db.get(Application, conv.application_id) if conv.application_id else None
    if app and app.status in ("sent", "uncertain"):
        _history(app, "replied", "they answered")
    who = conv.counterpart or (listing.title[:50] if listing else conv.platform)
    last = incoming[-1]
    emit(db, type="conversation.reply", key=f"conversation.reply:{conv.id}:{last.id}", user_id=conv.user_id,
         listing_id=conv.listing_id,
         payload={"title": f"💬 Reply: {who}", "body": last.body[:300],
                  "url": f"{get_settings().app_url.rstrip('/')}/messages?c={conv.id}", "level": "match"})


def queue_reply(db: Session, conv: Conversation, body: str, *, ai_generated: bool = False, auto: bool = False) -> ConversationMessage:
    """Your answer: a job for your browser (platform thread) or an e-mail from your mailbox."""
    body = clean_body(body)
    if not body:
        raise ValueError("Empty message.")
    if conv.channel == "platform" and not conv.url:
        raise ValueError("rent doesn't know this thread's page yet: open the conversation once on the platform "
                         "(with the extension on), or answer there directly.")
    if conv.channel == "email" and not conv.counterpart_email:
        raise ValueError("No e-mail address to answer to: answer on the platform directly.")
    if conv.channel == "platform":  # the platform's reply box has a known limit: never sent cut, never refused
        from .apply.versions import label_of, platform_limit, weight

        limit, w = platform_limit(db, conv.platform), weight(body)
        if limit and w > limit:
            raise ValueError(f"Too long for {label_of(conv.platform)} ({w:,} / {limit:,} characters): shorten it.")
    # same key as when this message is later read back from the thread: no duplicate
    m = ConversationMessage(conversation_id=conv.id, user_id=conv.user_id, direction="out", body=body, source="app",
                            status="queued", dedupe_key=dedupe_key("out", body, _same_count(db, conv, body)),
                            ai_generated=ai_generated, auto=auto, sent_at=None)
    db.add(m)
    conv.last_message_at = utcnow()
    if auto:
        conv.auto_replies += 1
    db.flush()
    return m


def _same_count(db: Session, conv: Conversation, body: str) -> int:
    n = norm(body)[:240]
    return sum(1 for b in db.scalars(select(ConversationMessage.body).where(
        ConversationMessage.conversation_id == conv.id, ConversationMessage.direction == "out")) if norm(b)[:240] == n)


def thread_messages(db: Session, conv: Conversation) -> list[ConversationMessage]:
    return list(db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == conv.id)
                           .order_by(ConversationMessage.sent_at.is_(None), ConversationMessage.sent_at, ConversationMessage.id)))


# ---------------------------------------------------------------------------- help to answer


def primary_applicant(db: Session, user_id: int) -> Applicant | None:
    return db.scalars(select(Applicant).where(Applicant.user_id == user_id)
                      .order_by(Applicant.is_primary.desc(), Applicant.id)).first()


def quick_replies(db: Session, conv: Conversation) -> list[dict]:
    """Ready-made answers built from your Dossier and availability (no AI needed)."""
    me = primary_applicant(db, conv.user_id)
    name = me.first_name if me and me.first_name else ""
    availability = (get_user_setting(db, conv.user_id, "visit_availability") or "").strip()
    sign = f"\n\nBien cordialement,\n{name}" if name else "\n\nBien cordialement"
    out = []
    if availability:
        out.append({"label": "Propose a visit", "body": f"Bonjour,\n\nMerci beaucoup pour votre réponse ! Je serais ravi(e) de visiter le logement. "
                                                       f"Je suis disponible {availability}. Quel créneau vous conviendrait ?{sign}"})
    else:
        out.append({"label": "Propose a visit", "body": f"Bonjour,\n\nMerci beaucoup pour votre réponse ! Je serais ravi(e) de visiter le logement. "
                                                       f"Quelles seraient vos disponibilités ?{sign}"})
    out.append({"label": "Accept the time", "body": f"Bonjour,\n\nParfait, c'est noté pour la visite. Pourriez-vous me confirmer l'adresse exacte "
                                                   f"et un numéro pour vous joindre le jour même ?{sign}"})
    if me and me.dossierfacile_url:
        out.append({"label": "Send my dossier", "body": f"Bonjour,\n\nVoici mon dossier complet (DossierFacile) : {me.dossierfacile_url}\n"
                                                       f"N'hésitez pas si vous avez besoin d'autre chose.{sign}"})
    out.append({"label": "Thanks, no longer interested", "body": f"Bonjour,\n\nMerci pour votre retour. J'ai trouvé une autre solution, "
                                                                 f"je retire donc ma candidature. Bonne continuation !{sign}"})
    return out


def mark_visit(db: Session, conv: Conversation, text: str, at: str | None = None) -> None:
    from .apply.applier import _history

    conv.status = "visit"
    conv.visit = {"at": at, "text": text[:300]}
    conv.auto_reply = False  # job done: a human takes it from here
    app = db.get(Application, conv.application_id) if conv.application_id else None
    if app and app.status not in ("viewing", "accepted"):
        _history(app, "viewing", f"visit: {text[:120]}")
    listing = db.get(Listing, conv.listing_id) if conv.listing_id else None
    from .config import get_settings

    emit(db, type="conversation.visit", key=f"conversation.visit:{conv.id}:{text[:60]}", user_id=conv.user_id, listing_id=conv.listing_id,
         payload={"title": f"🗓 Visit: {text[:90]}", "body": listing.title[:120] if listing else "",
                  "url": f"{get_settings().app_url.rstrip('/')}/messages?c={conv.id}", "level": "match"})


# ---------------------------------------------------------------------------- e-mail


def from_notification(db: Session, user_id: int, mail: dict) -> Conversation | None:
    """A platform's "you have a new message" e-mail: the thread must be re-read by the extension."""
    from .app_settings import set_user_setting

    platform = mail.get("platform")
    if not platform:
        return None
    conv = find_conversation(db, user_id, platform, ad_urls=mail.get("urls", []), titles=mail.get("titles", []))
    if conv is None:
        return None
    now = utcnow()
    conv.has_reply = True
    conv.preview = (mail.get("snippet") or mail.get("subject") or "")[:400]
    conv.unread += 1
    conv.last_incoming_at = conv.last_message_at = now
    conv.needs_sync = True
    set_user_setting(db, user_id, "ext_sync_requested", now.isoformat())
    return conv


def from_direct_email(db: Session, user_id: int, mail: dict) -> Conversation | None:
    """Someone answered you by e-mail. Stored only if it's clearly about one of your applications."""
    sender = (mail.get("from_addr") or "").lower()
    if not sender or not mail.get("body"):
        return None
    conv = db.scalar(select(Conversation).where(Conversation.user_id == user_id, Conversation.channel == "email",
                                                Conversation.counterpart_email == sender, Conversation.status != "closed")
                     .order_by(Conversation.last_message_at.desc()))
    if conv is None:
        haystack = norm(" ".join([mail.get("subject", ""), mail.get("quoted", ""), " ".join(mail.get("titles", []))]))
        raw = " ".join([mail.get("subject", ""), mail.get("quoted", ""), " ".join(mail.get("urls", []))])
        for app, listing in sent_applications(db, user_id):
            ours = norm(app.message)
            by_quote = len(ours) >= 40 and ours[10:70] in haystack
            by_ref = bool(listing.source_id) and len(listing.source_id) >= 6 and listing.source_id in raw
            lt = norm(listing.title)
            by_title = len(lt) >= 12 and lt in haystack
            if by_quote or by_ref or by_title:
                conv = for_application(db, app)
                break
        if conv is None:
            return None
        if conv.channel == "platform" and not conv.url:
            conv.channel = "email"
    conv.counterpart_email = conv.counterpart_email or sender
    conv.counterpart = conv.counterpart or (mail.get("from_name") or "")[:160]
    conv.subject = mail.get("subject") or conv.subject
    add_messages(db, conv, [{"direction": "in", "body": mail["body"], "external_id": mail.get("message_id", "")}], source="email")
    return conv


async def send_email_reply(db: Session, m: ConversationMessage) -> None:
    import asyncio

    from .ingest.mail_send import send_reply
    from .security import decrypt_json

    conv = db.get(Conversation, m.conversation_id)
    config = decrypt_json(get_user_setting(db, conv.user_id, "imap") or "", None)
    if not config or not config.get("user"):
        m.status, m.error = "failed", "Set up your mailbox in Settings to answer by e-mail."
        return
    last_in = db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == conv.id,
                                                           ConversationMessage.direction == "in")
                         .order_by(ConversationMessage.id.desc()).limit(1)).first()
    me = primary_applicant(db, conv.user_id)
    name = " ".join(x for x in [me.first_name, me.last_name] if x) if me else ""
    m.status, m.attempts = "sending", m.attempts + 1
    try:
        msg_id = await asyncio.to_thread(send_reply, config, to=conv.counterpart_email, subject=conv.subject or "Votre annonce",
                                         body=m.body, from_name=name, in_reply_to=last_in.external_id if last_in else "")
    except Exception as exc:  # noqa: BLE001 - wrong password, server refused...
        m.status, m.error = ("queued" if m.attempts < 3 else "failed"), f"{type(exc).__name__}: {exc}"[:400]
        return
    m.status, m.sent_at, m.error, m.external_id = "sent", utcnow(), None, msg_id[:255]


# ---------------------------------------------------------------------------- auto-reply until a visit


async def auto_reply(db: Session, conv: Conversation) -> str:
    """Answer the latest message automatically when it's safe; hand over to you otherwise."""
    from . import ai
    from .ai.reply import plan_reply
    from .apply.applier import _history
    from .config import get_settings

    msgs = [m for m in thread_messages(db, conv) if m.status != "draft"]
    if not msgs or msgs[-1].direction != "in":
        return "nothing new"
    if conv.auto_checked_at and conv.last_incoming_at and conv.auto_checked_at >= conv.last_incoming_at:
        return "already handled"
    url = f"{get_settings().app_url.rstrip('/')}/messages?c={conv.id}"

    def hand_over(reason: str, draft: str = "") -> str:
        conv.auto_reply = False
        conv.auto_checked_at = conv.last_incoming_at
        if draft.strip():
            db.add(ConversationMessage(conversation_id=conv.id, user_id=conv.user_id, direction="out", body=clean_body(draft),
                                       source="app", status="draft", dedupe_key=f"draft:{utcnow():%Y%m%d%H%M%S%f}",
                                       ai_generated=True))
        emit(db, type="conversation.handover", key=f"conversation.handover:{conv.id}:{msgs[-1].id}", user_id=conv.user_id,
             listing_id=conv.listing_id, payload={"title": "👋 Your turn in a conversation", "body": reason[:300], "url": url,
                                                  "level": "warning"})
        return f"handed over: {reason}"

    limit = int(get_user_setting(db, conv.user_id, "auto_reply_max") or 4)
    if conv.auto_replies >= limit:
        return hand_over(f"Auto-reply already sent {limit} messages here: you take it from here.")
    if not ai.ai_configured(conv.user_id):
        return hand_over("Auto-reply needs an AI provider (Settings → Your AI providers).")
    me = primary_applicant(db, conv.user_id)
    from .apply.versions import platform_limit

    try:
        plan = await plan_reply(listing=db.get(Listing, conv.listing_id) if conv.listing_id else None, applicants=[me] if me else [],
                                messages=msgs, availability=get_user_setting(db, conv.user_id, "visit_availability") or "",
                                user_id=conv.user_id,
                                max_chars=platform_limit(db, conv.platform) if conv.channel == "platform" else None)
    except ai.AIUnavailable as exc:
        return f"AI unavailable, retrying later: {exc}"
    if plan.intent == "scam_suspected":
        return hand_over("⚠ This looks like a scam (money or documents asked before any visit). Nothing was sent.")
    if plan.intent == "rejection":
        conv.status, conv.auto_reply, conv.auto_checked_at = "closed", False, conv.last_incoming_at
        app = db.get(Application, conv.application_id) if conv.application_id else None
        if app and app.status not in ("rejected", "accepted"):
            _history(app, "rejected", "they chose someone else")
        if plan.reply.strip():
            queue_reply(db, conv, plan.reply, ai_generated=True, auto=True)
        return "rejected: conversation closed"
    if plan.handover:
        return hand_over(plan.handover_reason or "They asked something only you can answer.", plan.reply)
    conv.auto_checked_at = conv.last_incoming_at
    if not plan.reply.strip():
        return "nothing to answer"
    try:
        queue_reply(db, conv, plan.reply, ai_generated=True, auto=True)
    except ValueError as exc:
        return hand_over(str(exc), plan.reply)
    if plan.visit_agreed and plan.visit_text:
        mark_visit(db, conv, plan.visit_text, plan.visit_at)
        return f"visit agreed: {plan.visit_text}"
    return f"auto-replied ({plan.intent})"
