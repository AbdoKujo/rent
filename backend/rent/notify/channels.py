"""Notification channels. Each one turns a rendered Message into a push somewhere.

  inapp   -> Notification row (the dashboard inbox; the future Telegram bot reads the API)
  ntfy    -> https://ntfy.sh push to your phone (free app, no account, no bot needed)
  webhook -> POST JSON (generic, Discord or Slack format)
  email   -> SMTP
Telegram will plug in here later as one more channel kind.
"""

from __future__ import annotations

import asyncio
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from typing import Any

import httpx
from sqlalchemy.orm import Session

from ..models import Notification, NotificationChannel
from ..security import decrypt_json

CHANNEL_KINDS = {
    "inapp": {"label": "Dashboard inbox", "fields": []},
    "ntfy": {"label": "ntfy push (phone)", "fields": ["server", "topic", "token"]},
    "webhook": {"label": "Webhook (Discord / Slack / JSON)", "fields": ["url", "format"]},
    "email": {"label": "E-mail (SMTP)", "fields": ["host", "port", "username", "password", "from_addr", "to_addr", "starttls"]},
}


@dataclass
class Message:
    title: str
    body: str
    url: str | None = None
    level: str = "info"  # info|match|warning|error
    listing_id: int | None = None
    event_id: int | None = None
    image: str | None = None
    tags: list[str] = field(default_factory=list)
    actions: list[dict[str, str]] = field(default_factory=list)  # [{"label", "url"}]


async def send(db: Session, channel: NotificationChannel, msg: Message) -> None:
    config: dict[str, Any] = decrypt_json(channel.config_enc, {}) or {}
    if channel.kind == "inapp":
        db.add(Notification(user_id=channel.user_id, event_id=msg.event_id, title=msg.title, body=msg.body, url=msg.url,
                            listing_id=msg.listing_id, level=msg.level))
        return
    if channel.kind == "ntfy":
        await _ntfy(config, msg)
    elif channel.kind == "webhook":
        await _webhook(config, msg)
    elif channel.kind == "email":
        await asyncio.to_thread(_email, config, msg)
    else:
        raise ValueError(f"unknown channel kind {channel.kind}")


async def _ntfy(config: dict, msg: Message) -> None:
    server = (config.get("server") or "https://ntfy.sh").rstrip("/")
    topic = config.get("topic")
    if not topic:
        raise ValueError("ntfy: topic missing")
    # JSON publishing (UTF-8 safe, unlike header-based publishing)
    payload: dict[str, Any] = {
        "topic": topic,
        "title": msg.title,
        "message": msg.body,
        "priority": 4 if msg.level == "match" else 3,
        "tags": msg.tags or (["house"] if msg.level == "match" else []),
    }
    if msg.url:
        payload["click"] = msg.url
    if msg.image:
        payload["attach"] = msg.image
    if msg.actions:
        payload["actions"] = [{"action": "view", "label": a["label"], "url": a["url"]} for a in msg.actions[:3]]
    headers = {"Authorization": f"Bearer {config['token']}"} if config.get("token") else {}
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(server, json=payload, headers=headers)
        r.raise_for_status()


async def _webhook(config: dict, msg: Message) -> None:
    url = config.get("url")
    if not url:
        raise ValueError("webhook: url missing")
    fmt = (config.get("format") or "json").lower()
    if fmt == "discord":
        payload: dict[str, Any] = {"embeds": [{"title": msg.title[:250], "description": msg.body[:4000],
                                               "url": msg.url, **({"image": {"url": msg.image}} if msg.image else {})}]}
    elif fmt == "slack":
        payload = {"text": f"*{msg.title}*\n{msg.body}\n{msg.url or ''}"}
    else:
        payload = {"title": msg.title, "body": msg.body, "url": msg.url, "level": msg.level,
                   "listing_id": msg.listing_id, "event_id": msg.event_id, "image": msg.image}
    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(url, json=payload)
        r.raise_for_status()


def _email(config: dict, msg: Message) -> None:
    em = EmailMessage()
    em["Subject"] = msg.title
    em["From"] = config.get("from_addr") or config.get("username")
    em["To"] = config.get("to_addr") or config.get("username")
    em.set_content(f"{msg.body}\n\n{msg.url or ''}")
    port = int(config.get("port") or 587)
    if port == 465:
        server: smtplib.SMTP = smtplib.SMTP_SSL(config["host"], port, timeout=20)
    else:
        server = smtplib.SMTP(config["host"], port, timeout=20)
        if str(config.get("starttls", "true")).lower() != "false":
            server.starttls()
    with server:
        if config.get("username"):
            server.login(config["username"], config.get("password", ""))
        server.send_message(em)
