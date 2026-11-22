"""Durable event outbox. Saving the event and its deliveries happens in the same
DB transaction as the match, so a crash can't lose an alert or an application.
Consumers (notifications, applier) then process EventDelivery rows independently:
a failing ntfy push never blocks the applier, and vice versa.

Events belong to a user (user_id). System events (user_id None, e.g. a crawler
that stopped working) go to the admins' channels.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import Event, EventDelivery, NotificationChannel, SearchProfile, User


def channel_wants(channel: NotificationChannel, event_type: str, profile_id: int | None, score: int | None) -> bool:
    if not channel.enabled:
        return False
    if channel.event_types and event_type not in channel.event_types:
        return False
    if profile_id is not None and channel.profile_ids and profile_id not in channel.profile_ids:
        return False
    if score is not None and score < (channel.min_score or 0):
        return False
    return True


def emit(
    db: Session, *, type: str, key: str, payload: dict[str, Any] | None = None, user_id: int | None = None,
    listing_id: int | None = None, profile: SearchProfile | None = None,
    score: int | None = None, extra_consumers: list[str] | None = None,
) -> Event | None:
    """Create an event once (idempotent on `key`) with one delivery per consumer."""
    if user_id is None and profile is not None:
        user_id = profile.user_id
    if db.scalar(select(Event.id).where(Event.key == key)):
        return None
    event = Event(type=type, key=key, payload=payload or {}, listing_id=listing_id, user_id=user_id,
                  profile_id=profile.id if profile else None)
    if user_id is not None:
        owners = [user_id]
    else:  # system event: every admin
        owners = list(db.scalars(select(User.id).where(User.is_admin.is_(True), User.is_active.is_(True))))
    channels = db.scalars(select(NotificationChannel).where(NotificationChannel.user_id.in_(owners))).all() if owners else []
    consumers = [f"notify:{ch.id}" for ch in channels if channel_wants(ch, type, profile.id if profile else None, score)]
    consumers += extra_consumers or []
    event.deliveries = [EventDelivery(consumer=c) for c in dict.fromkeys(consumers)]
    try:
        with db.begin_nested():
            db.add(event)
            db.flush()
    except IntegrityError:  # concurrent insert of the same key
        return None
    return event
