"""ORM models.

The core flow:
    connector.discover() -> Listing (upsert) -> Match (per SearchProfile)
      -> Event("listing.matched")  (durable outbox)
          -> EventDelivery per consumer ("notify:<channel_id>", "applier")
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, utcnow

# ---------------------------------------------------------------------------
# Users & auth (multi-user hosting)
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)  # stored lower-case
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(120), default="")
    is_admin: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(default=None)
    failed_logins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(default=None)


class AuthSession(Base):
    """Browser session: opaque random token in an httpOnly cookie, only its hash is stored."""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime] = mapped_column()
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    revoked: Mapped[bool] = mapped_column(default=False)


class ApiToken(Base):
    """Long-lived token for the browser extension (and later the Telegram bot)."""

    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16), default="extension")  # extension | api
    name: Mapped[str] = mapped_column(String(120), default="")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(12), default="")
    meta: Mapped[dict] = mapped_column(default=dict)  # browser, extension version...
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(default=None)
    revoked_at: Mapped[datetime | None] = mapped_column(default=None)


class PairingCode(Base):
    """Short one-time code to link a browser extension to an account."""

    __tablename__ = "pairing_codes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column()
    used_at: Mapped[datetime | None] = mapped_column(default=None)


class UserSetting(Base):
    __tablename__ = "user_settings"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_user_setting"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))
    value: Mapped[Any] = mapped_column(JSON, nullable=True, default=None)


class UserListing(Base):
    """What one user did with a (shared) listing, plus their personal commute times."""

    __tablename__ = "user_listings"
    __table_args__ = (UniqueConstraint("user_id", "listing_id", name="uq_user_listing"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="new")  # new|seen|favorite|hidden
    notes: Mapped[str] = mapped_column(Text, default="")
    commute: Mapped[dict | None] = mapped_column(JSON, default=None)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class PlatformConnection(Base):
    """Is the user logged in to Leboncoin/PAP/... in THEIR browser? Reported by the extension.
    No platform password ever reaches the server."""

    __tablename__ = "platform_connections"
    __table_args__ = (UniqueConstraint("user_id", "platform", name="uq_platform_connection"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(24), default="unknown")
    # unknown | connected | logged_out | captcha | blocked | error
    account_label: Mapped[str] = mapped_column(String(160), default="")
    has_saved_login: Mapped[bool] = mapped_column(default=False)  # credentials saved IN the extension
    last_checked_at: Mapped[datetime | None] = mapped_column(default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------------------
# Search side
# ---------------------------------------------------------------------------

PROFILE_KINDS = ("room_in_coloc", "solo_apartment", "group_apartment", "student_residence")
APPLY_MODES = ("off", "assisted", "auto")


class SearchProfile(Base):
    """One search: what you want + where to look + how to react."""

    __tablename__ = "search_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(32), default="solo_apartment")
    active: Mapped[bool] = mapped_column(default=True)

    # where
    city: Mapped[str] = mapped_column(String(80), default="Paris")
    postal_codes: Mapped[list] = mapped_column(default=list)  # empty = anywhere in city
    # Île-de-France communes picked on the map: [{"code","name","postal_codes","center":[lon,lat]}]
    communes: Mapped[list] = mapped_column(default=list)
    # zones drawn on the map: [{"name", "ring": [[lon,lat],...]}]
    zones: Mapped[list] = mapped_column(default=list)
    # named groups of areas with their own budget: [{"name","budget","postal_codes":[],"communes":[codes],"zones":[names]}]
    # an area in no sector uses the search budget; in several sectors the highest budget applies
    sectors: Mapped[list] = mapped_column(default=list)
    bbox: Mapped[dict | None] = mapped_column(JSON, default=None)  # lat_min/lat_max/lon_min/lon_max

    # hard requirements
    max_rent: Mapped[int | None] = mapped_column(default=None)  # total monthly, charges incl.
    max_rent_per_person: Mapped[int | None] = mapped_column(default=None)
    min_surface: Mapped[float | None] = mapped_column(default=None)
    min_rooms: Mapped[int | None] = mapped_column(default=None)
    min_bedrooms: Mapped[int | None] = mapped_column(default=None)
    people_count: Mapped[int] = mapped_column(default=1)
    furnished: Mapped[str] = mapped_column(String(8), default="any")  # any | yes | no
    move_in_by: Mapped[date | None] = mapped_column(Date, default=None)
    min_lease_months: Mapped[int | None] = mapped_column(default=None)
    include_keywords: Mapped[list] = mapped_column(default=list)
    exclude_keywords: Mapped[list] = mapped_column(default=list)
    criteria: Mapped[dict] = mapped_column(default=dict)  # every other requirement (see pipeline/criteria.py)

    # sources
    sources: Mapped[list] = mapped_column(default=list)  # connector names
    source_overrides: Mapped[dict] = mapped_column(default=dict)  # {"pap": {"url": "..."}}

    # reactions
    notify_min_score: Mapped[int] = mapped_column(default=50)
    apply_modes: Mapped[dict] = mapped_column(default=dict)  # {"crous": "auto", "pap": "assisted"}
    daily_apply_limit: Mapped[int] = mapped_column(default=20)
    auto_min_score: Mapped[int] = mapped_column(default=60)  # Auto sends from this score; below it, a draft
    # when Auto was armed: only listings first seen after this are sent by themselves (None = armed before this rule)
    auto_armed_at: Mapped[datetime | None] = mapped_column(default=None)
    auto_catchup_ids: Mapped[list] = mapped_column(default=list)  # older listings the user ticked when arming
    template_id: Mapped[int | None] = mapped_column(ForeignKey("templates.id", ondelete="SET NULL"))
    applicant_ids: Mapped[list] = mapped_column(default=list)  # people applying together

    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        UniqueConstraint("source", "source_id", name="uq_listing_source"),
        Index("ix_listing_first_seen", "first_seen_at"),
        Index("ix_listing_postal", "postal_code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[str] = mapped_column(String(64))
    url: Mapped[str] = mapped_column(Text)

    title: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    listing_type: Mapped[str] = mapped_column(String(24), default="apartment")

    price: Mapped[float | None] = mapped_column(default=None)  # monthly total (CC) when known
    charges: Mapped[float | None] = mapped_column(default=None)
    charges_included: Mapped[bool | None] = mapped_column(default=None)
    deposit: Mapped[float | None] = mapped_column(default=None)
    agency_fees: Mapped[float | None] = mapped_column(default=None)
    surface: Mapped[float | None] = mapped_column(default=None)
    rooms: Mapped[int | None] = mapped_column(default=None)
    bedrooms: Mapped[int | None] = mapped_column(default=None)
    furnished: Mapped[bool | None] = mapped_column(default=None)
    housemates: Mapped[int | None] = mapped_column(default=None)

    city: Mapped[str | None] = mapped_column(String(80), default=None)
    postal_code: Mapped[str | None] = mapped_column(String(10), default=None)
    address: Mapped[str | None] = mapped_column(Text, default=None)
    lat: Mapped[float | None] = mapped_column(default=None)
    lon: Mapped[float | None] = mapped_column(default=None)
    geo_precision: Mapped[str] = mapped_column(String(12), default="unknown")  # exact|street|area|unknown

    available_from: Mapped[date | None] = mapped_column(Date, default=None)
    available_to: Mapped[date | None] = mapped_column(Date, default=None)
    published_at: Mapped[datetime | None] = mapped_column(default=None)

    owner_type: Mapped[str | None] = mapped_column(String(16), default=None)  # private|pro|crous
    owner_name: Mapped[str | None] = mapped_column(String(120), default=None)
    phone: Mapped[str | None] = mapped_column(String(40), default=None)
    images: Mapped[list] = mapped_column(default=list)
    dpe: Mapped[str | None] = mapped_column(String(2), default=None)
    building_year: Mapped[int | None] = mapped_column(default=None)
    extra: Mapped[dict] = mapped_column(default=dict)
    raw: Mapped[Any] = mapped_column(JSON, nullable=True, default=None)

    # lifecycle
    first_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(default=utcnow)
    removed_at: Mapped[datetime | None] = mapped_column(default=None)
    first_seen_via: Mapped[str] = mapped_column(String(16), default="poll")  # poll|email|manual
    seen_via: Mapped[list] = mapped_column(default=list)
    price_history: Mapped[list] = mapped_column(default=list)  # [{"at": iso, "price": x}]

    # enrichment
    rent_control: Mapped[dict | None] = mapped_column(JSON, default=None)
    scam_score: Mapped[int] = mapped_column(default=0)
    scam_reasons: Mapped[list] = mapped_column(default=list)
    ai: Mapped[dict | None] = mapped_column(JSON, default=None)  # AI extraction result
    ai_status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|done|skipped|error
    ai_provider: Mapped[str | None] = mapped_column(String(64), default=None)  # "groq:llama-..." that answered
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id", ondelete="SET NULL"))
    # {"<place_id>": {"minutes", "km", "mode": "transit"|"estimate", "summary", "approx"}}
    commute: Mapped[dict | None] = mapped_column(JSON, default=None)

    # user state
    status: Mapped[str] = mapped_column(String(16), default="new")  # new|seen|favorite|hidden
    notes: Mapped[str] = mapped_column(Text, default="")

    matches: Mapped[list[Match]] = relationship(back_populates="listing", cascade="all, delete-orphan")


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("listing_id", "profile_id", name="uq_match"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"))
    profile_id: Mapped[int] = mapped_column(ForeignKey("search_profiles.id", ondelete="CASCADE"))
    score: Mapped[int] = mapped_column(default=0)
    passed: Mapped[bool] = mapped_column(default=False)  # all hard requirements OK
    reasons: Mapped[list] = mapped_column(default=list)  # [{"kind": "+"|"-"|"x"|"?", "text": ...}]
    verify: Mapped[bool] = mapped_column(default=False)  # something to check by hand: never auto-sent
    near: Mapped[bool] = mapped_column(default=False)  # failed one requirement by a hair ("Nearly")
    breakdown: Mapped[dict | None] = mapped_column(JSON, default=None)  # how the score was built
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    listing: Mapped[Listing] = relationship(back_populates="matches")
    profile: Mapped[SearchProfile] = relationship()


# ---------------------------------------------------------------------------
# Events (durable outbox) + notifications
# ---------------------------------------------------------------------------


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)  # NULL = admin/system event
    type: Mapped[str] = mapped_column(String(48))  # listing.matched | connector.unhealthy | ...
    key: Mapped[str] = mapped_column(String(160), unique=True)  # idempotency key
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"))
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("search_profiles.id", ondelete="CASCADE"))
    payload: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    deliveries: Mapped[list[EventDelivery]] = relationship(back_populates="event", cascade="all, delete-orphan")


class EventDelivery(Base):
    __tablename__ = "event_deliveries"
    __table_args__ = (
        UniqueConstraint("event_id", "consumer", name="uq_delivery"),
        Index("ix_delivery_status", "status", "next_attempt_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    consumer: Mapped[str] = mapped_column(String(48))  # "notify:3" | "applier"
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|done|failed|skipped
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    event: Mapped[Event] = relationship(back_populates="deliveries")


class NotificationChannel(Base):
    __tablename__ = "notification_channels"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    kind: Mapped[str] = mapped_column(String(16))  # inapp | ntfy | webhook | email
    name: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(default=True)
    config_enc: Mapped[str] = mapped_column(Text, default="")  # encrypted JSON
    profile_ids: Mapped[list] = mapped_column(default=list)  # empty = all profiles
    min_score: Mapped[int] = mapped_column(default=0)
    event_types: Mapped[list] = mapped_column(default=list)  # empty = all
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Notification(Base):
    """In-app inbox (what the dashboard / future Telegram bot reads)."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str | None] = mapped_column(Text, default=None)
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"))
    level: Mapped[str] = mapped_column(String(12), default="info")  # info|match|warning|error
    read_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


# ---------------------------------------------------------------------------
# Applying
# ---------------------------------------------------------------------------


class Applicant(Base):
    """A person in an application (you, or each roommate in a group search)."""

    __tablename__ = "applicants"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    first_name: Mapped[str] = mapped_column(String(80), default="")
    last_name: Mapped[str] = mapped_column(String(80), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    age: Mapped[int | None] = mapped_column(default=None)
    situation: Mapped[str] = mapped_column(String(32), default="student")  # student|employee|intern|...
    school_or_employer: Mapped[str] = mapped_column(String(160), default="")
    program_or_job: Mapped[str] = mapped_column(String(160), default="")
    monthly_income: Mapped[int | None] = mapped_column(default=None)
    guarantor_type: Mapped[str] = mapped_column(String(32), default="none")  # visale|parents|garantme|none|other
    guarantor_income: Mapped[int | None] = mapped_column(default=None)
    # several guarantors: [{"type": visale|parent|family|friend|employer|garantme|cautioneo|unkle|other,
    #   "name", "relation", "situation", "monthly_income", "dossierfacile_url"}]
    guarantors: Mapped[list] = mapped_column(default=list)
    dossierfacile_url: Mapped[str] = mapped_column(Text, default="")
    about: Mapped[str] = mapped_column(Text, default="")  # free text the AI may use
    languages: Mapped[list] = mapped_column(default=list)
    smoker: Mapped[bool | None] = mapped_column(default=None)
    pets: Mapped[bool | None] = mapped_column(default=None)
    is_primary: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    applicant_id: Mapped[int | None] = mapped_column(ForeignKey("applicants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(32), default="other")
    # id|payslip|student_card|tax_notice|guarantor|work_contract|school_certificate|link|other
    file_path: Mapped[str | None] = mapped_column(Text, default=None)
    url: Mapped[str | None] = mapped_column(Text, default=None)
    sha256: Mapped[str | None] = mapped_column(String(64), default=None)
    size: Mapped[int | None] = mapped_column(default=None)
    mime: Mapped[str | None] = mapped_column(String(80), default=None)
    sensitive: Mapped[bool] = mapped_column(default=True)  # never sent automatically
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Template(Base):
    __tablename__ = "templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(32), default="any")  # profile kind or "any"
    language: Mapped[str] = mapped_column(String(8), default="fr")
    subject: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    # shorter versions of the body, for message boxes with a length limit (PAP: 1 000 characters):
    # [{"id", "name", "body", "platforms": [] = any platform}]; see apply/versions.py
    versions: Mapped[list] = mapped_column(default=list)
    ai_personalize: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class Account(Base):
    """A connection to a platform (login session and/or stored credentials)."""

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(120), default="")
    username: Mapped[str] = mapped_column(String(160), default="")
    secret_enc: Mapped[str] = mapped_column(Text, default="")  # encrypted password (optional)
    session_enc: Mapped[str] = mapped_column(Text, default="")  # encrypted Playwright storage_state
    status: Mapped[str] = mapped_column(String(24), default="not_connected")
    # not_connected|connecting|connected|expired|verification_needed|blocked|error
    last_check_at: Mapped[datetime | None] = mapped_column(default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


APPLICATION_STATUSES = (
    "draft", "approved", "sending", "sent", "uncertain", "failed",
    "replied", "viewing", "rejected", "accepted", "withdrawn",
)


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_application_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    listing_id: Mapped[int] = mapped_column(ForeignKey("listings.id", ondelete="CASCADE"))
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("search_profiles.id", ondelete="SET NULL"))
    profile_name: Mapped[str] = mapped_column(String(120), default="")  # kept when the search is deleted
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    template_id: Mapped[int | None] = mapped_column(ForeignKey("templates.id", ondelete="SET NULL"))
    idempotency_key: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(12), default="assisted")  # manual|assisted|auto
    channel: Mapped[str] = mapped_column(String(24), default="platform_message")
    # platform_message | crous_booking | email | phone | manual
    status: Mapped[str] = mapped_column(String(16), default="draft")
    subject: Mapped[str] = mapped_column(Text, default="")
    message: Mapped[str] = mapped_column(Text, default="")
    # which version of the template `message` is: "full", a version id, "edited" (your own text: never
    # replaced by a template version), "" (before versions existed)
    version: Mapped[str] = mapped_column(String(24), default="")
    ai_generated: Mapped[bool] = mapped_column(default=False)
    ai_warnings: Mapped[list] = mapped_column(default=list)
    documents_shared: Mapped[list] = mapped_column(default=list)  # [{"id", "name", "sha256"}]
    attempts: Mapped[int] = mapped_column(default=0)
    # sending happens in the user's browser extension:
    # queued -> in_progress (claimed by a device) -> sent | uncertain | failed | needs_user
    queued_at: Mapped[datetime | None] = mapped_column(default=None)
    claimed_at: Mapped[datetime | None] = mapped_column(default=None)
    device_id: Mapped[int | None] = mapped_column(ForeignKey("api_tokens.id", ondelete="SET NULL"), default=None)
    dry_run: Mapped[bool] = mapped_column(default=False)
    progress: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text, default=None)
    result: Mapped[dict] = mapped_column(default=dict)  # connector output, screenshots...
    notes: Mapped[str] = mapped_column(Text, default="")
    history: Mapped[list] = mapped_column(default=list)  # [{"at", "status", "note"}]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(default=None)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    listing: Mapped[Listing] = relationship()


# ---------------------------------------------------------------------------
# Connector health + settings
# ---------------------------------------------------------------------------


class SourceState(Base):
    __tablename__ = "source_states"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    interval_seconds: Mapped[int] = mapped_column(default=300)
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    last_run_at: Mapped[datetime | None] = mapped_column(default=None)
    last_success_at: Mapped[datetime | None] = mapped_column(default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    last_error_kind: Mapped[str | None] = mapped_column(String(24), default=None)
    next_run_at: Mapped[datetime | None] = mapped_column(default=None)
    run_requested_at: Mapped[datetime | None] = mapped_column(default=None)
    unhealthy_notified: Mapped[bool] = mapped_column(default=False)
    cookies_enc: Mapped[str] = mapped_column(Text, default="")  # e.g. Anubis pass for Lokaviz
    # start of the last crawl that read every query down to what it already had (none cut short by an error):
    # the next crawl reads back to here (connectors.base.SearchQuery.since)
    caught_up_at: Mapped[datetime | None] = mapped_column(default=None)


class ConnectorRun(Base):
    __tablename__ = "connector_runs"
    __table_args__ = (Index("ix_run_source_started", "source", "started_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    trigger: Mapped[str] = mapped_column(String(16), default="schedule")  # schedule|manual|email
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    ok: Mapped[bool] = mapped_column(default=False)
    found: Mapped[int] = mapped_column(default=0)
    new: Mapped[int] = mapped_column(default=0)
    matched: Mapped[int] = mapped_column(default=0)
    duration_ms: Mapped[int | None] = mapped_column(default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    # Paris arrondissements the crawl asked for and the ones its answers came from ({"asked": [...], "seen": [...]}):
    # a platform that answers, but only for part of what it was asked, is a silent miss (worker.coverage_gap)
    coverage: Mapped[dict | None] = mapped_column(JSON, default=None)


class AIProvider(Base):
    """An LLM provider in the fallback chain (Grok, Groq, Gemini, OpenRouter, Claude...)."""

    __tablename__ = "ai_providers"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)  # NULL = app-level provider (set by the admin)
    kind: Mapped[str] = mapped_column(String(24))  # see ai/providers.py CATALOG
    name: Mapped[str] = mapped_column(String(80), default="")
    base_url: Mapped[str] = mapped_column(Text, default="")  # empty = catalog default
    api_key_enc: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(default=True)
    priority: Mapped[int] = mapped_column(default=100)  # lower = tried first
    extract_model: Mapped[str] = mapped_column(String(160), default="")  # empty = auto pick
    draft_model: Mapped[str] = mapped_column(String(160), default="")
    # usage / health
    calls: Mapped[int] = mapped_column(default=0)
    failures: Mapped[int] = mapped_column(default=0)
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    cooldown_until: Mapped[datetime | None] = mapped_column(default=None)  # after a 429
    models_cache: Mapped[list] = mapped_column(default=list)  # last /models result
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Place(Base):
    """A place you go often (school, work...). Commute time is computed to each."""

    __tablename__ = "places"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, default=None)
    name: Mapped[str] = mapped_column(String(80))
    address: Mapped[str] = mapped_column(Text, default="")
    lat: Mapped[float | None] = mapped_column(default=None)
    lon: Mapped[float | None] = mapped_column(default=None)
    max_minutes: Mapped[int | None] = mapped_column(default=None)  # hard limit (favourite places only)
    weight: Mapped[int] = mapped_column(default=1)  # legacy (replaced by visits_per_week / favorite)
    visits_per_week: Mapped[float] = mapped_column(default=5)
    band: Mapped[str] = mapped_column(String(8), default="day")  # day | evening | night (after the last metro)
    favorite: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class RouteCache(Base):
    """A real journey between two ~200 m cells at a time of day. No user id: only rounded coordinates."""

    __tablename__ = "route_cache"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    minutes: Mapped[int | None] = mapped_column(default=None)  # None = no journey found
    summary: Mapped[str] = mapped_column(String(200), default="")
    transfers: Mapped[int | None] = mapped_column(default=None)
    computed_at: Mapped[datetime] = mapped_column(default=utcnow)


class Conversation(Base):
    """A thread with a landlord / flatmates about one listing. Created when an application is sent;
    shown in the Messages inbox only once they answered (has_reply)."""

    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("user_id", "platform", "external_id", name="uq_conversation_thread"),
        Index("ix_conversation_inbox", "user_id", "has_reply", "last_message_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"), default=None)
    listing_id: Mapped[int | None] = mapped_column(ForeignKey("listings.id", ondelete="SET NULL"), default=None)
    platform: Mapped[str] = mapped_column(String(32))
    channel: Mapped[str] = mapped_column(String(16), default="platform")  # platform (site messaging) | email
    external_id: Mapped[str] = mapped_column(String(255))  # thread URL / e-mail thread key / "app:<id>"
    url: Mapped[str] = mapped_column(Text, default="")  # the thread on the platform
    counterpart: Mapped[str] = mapped_column(String(160), default="")
    counterpart_email: Mapped[str] = mapped_column(String(254), default="")
    subject: Mapped[str] = mapped_column(Text, default="")
    preview: Mapped[str] = mapped_column(Text, default="")  # e.g. from a "new message" e-mail, before the thread is read
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | visit | closed
    auto_reply: Mapped[bool] = mapped_column(default=False)
    auto_replies: Mapped[int] = mapped_column(default=0)
    visit: Mapped[dict] = mapped_column(default=dict)  # {"at": iso | None, "text": "..."}
    has_reply: Mapped[bool] = mapped_column(default=False)
    unread: Mapped[int] = mapped_column(default=0)
    needs_sync: Mapped[bool] = mapped_column(default=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(default=None)
    auto_checked_at: Mapped[datetime | None] = mapped_column(default=None)  # last incoming message the auto-responder handled
    last_message_at: Mapped[datetime | None] = mapped_column(default=None)
    last_incoming_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    listing: Mapped[Listing | None] = relationship()


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"
    __table_args__ = (UniqueConstraint("conversation_id", "dedupe_key", name="uq_conversation_message"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    direction: Mapped[str] = mapped_column(String(4))  # in | out
    body: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(16), default="platform")  # platform | email | application | app
    status: Mapped[str] = mapped_column(String(12), default="received")  # received | draft | queued | sending | sent | failed
    dedupe_key: Mapped[str] = mapped_column(String(80))
    external_id: Mapped[str] = mapped_column(String(255), default="")  # e-mail Message-ID...
    ai_generated: Mapped[bool] = mapped_column(default=False)
    auto: Mapped[bool] = mapped_column(default=False)  # sent by the auto-responder
    error: Mapped[str | None] = mapped_column(Text, default=None)
    attempts: Mapped[int] = mapped_column(default=0)
    claimed_at: Mapped[datetime | None] = mapped_column(default=None)
    sent_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=True, default=None)
