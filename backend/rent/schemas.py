"""API schemas (the contract used by the dashboard and the future Telegram bot)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProfileKind = Literal["room_in_coloc", "solo_apartment", "group_apartment", "student_residence"]
ApplyMode = Literal["off", "assisted", "auto"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- profiles
FeatureWish = Literal["must", "nice", "avoid"]


class Criteria(BaseModel):
    """Extra requirements of a search: all optional (None / empty = don't care)."""

    min_rent: int | None = None
    max_charges: int | None = None
    charges_included: bool = False
    max_deposit: int | None = None
    no_agency_fees: bool = False
    landlord: Literal["any", "private", "agency"] = "any"
    types: list[Literal["studio", "apartment", "house", "room", "coloc", "residence", "sublet"]] = []
    max_surface: float | None = None
    max_rooms: int | None = None
    min_floor: int | None = None
    max_floor: int | None = None
    max_dpe: Literal["A", "B", "C", "D", "E", "F", "G"] | None = None
    within_rent_cap: bool = False
    max_scam_score: int | None = None
    require_photos: bool = False
    max_age_hours: int | None = None
    available_by: date | None = None
    lease: Literal["any", "long", "short"] = "any"
    max_housemates: int | None = None
    gender: Literal["any", "female", "male"] = "any"  # legacy: "who I am" now lives in the user's preferences
    features: dict[str, FeatureWish] = {}
    exclude: dict[str, bool] = {}  # what you don't want (pipeline/signals.py)
    priorities: list[Literal["price", "travel", "comfort"]] | None = None
    # blocks this search sets itself instead of inheriting them from the user's preferences
    custom: list[Literal["exclude", "features", "priorities"]] = []


class Sector(BaseModel):
    """A named group of the search's areas with its own budget."""

    name: str = Field(min_length=1, max_length=60)
    budget: int = Field(gt=0, lt=100_000)
    postal_codes: list[str] = []
    communes: list[str] = []  # commune codes
    zones: list[str] = []  # names of drawn zones


class ProfileIn(BaseModel):
    name: str
    kind: ProfileKind = "solo_apartment"
    active: bool = True
    city: str = "Paris"
    postal_codes: list[str] = []
    communes: list[dict[str, Any]] = []  # [{"code","name","postal_codes","center","bbox"}]
    zones: list[dict[str, Any]] = []  # [{"name","ring":[[lon,lat],...]}]
    sectors: list[Sector] = Field(default=[], max_length=12)
    bbox: dict[str, float] | None = None
    max_rent: int | None = None
    max_rent_per_person: int | None = None
    min_surface: float | None = None
    min_rooms: int | None = None
    min_bedrooms: int | None = None
    people_count: int = 1
    furnished: Literal["any", "yes", "no"] = "any"
    move_in_by: date | None = None
    min_lease_months: int | None = None
    include_keywords: list[str] = []
    exclude_keywords: list[str] = []
    criteria: Criteria = Criteria()
    sources: list[str] = []
    source_overrides: dict[str, dict[str, Any]] = {}
    notify_min_score: int = 50
    apply_modes: dict[str, ApplyMode] = {}
    daily_apply_limit: int = 20
    auto_min_score: int = Field(default=60, ge=0, le=100)
    template_id: int | None = None
    applicant_ids: list[int] = []


class ProfileSave(ProfileIn):
    """What the dashboard sends: the search plus the explicit choices about Auto."""

    confirm_auto: bool = False  # required to switch a platform to Auto, or to widen a search already on Auto
    catch_up_ids: list[int] = Field(default=[], max_length=200)  # older matches to contact too (ticked in the preview)


class ProfileOut(ProfileIn, ORM):
    id: int
    created_at: datetime
    updated_at: datetime
    auto_armed_at: datetime | None = None
    stats: dict[str, int] = {}


# ---------------------------------------------------------------- listings
class MatchOut(ORM):
    profile_id: int
    score: int
    passed: bool
    reasons: list[dict[str, str]]
    verify: bool = False
    near: bool = False
    breakdown: dict[str, Any] | None = None


class ListingOut(ORM):
    id: int
    source: str
    source_id: str
    url: str
    title: str
    description: str
    listing_type: str
    price: float | None
    charges: float | None
    charges_included: bool | None
    deposit: float | None
    agency_fees: float | None
    surface: float | None
    rooms: int | None
    bedrooms: int | None
    furnished: bool | None
    housemates: int | None
    city: str | None
    postal_code: str | None
    address: str | None
    lat: float | None
    lon: float | None
    geo_precision: str = "unknown"
    available_from: date | None
    available_to: date | None
    published_at: datetime | None
    owner_type: str | None
    owner_name: str | None
    phone: str | None
    images: list[str]
    dpe: str | None
    building_year: int | None
    extra: dict[str, Any]
    first_seen_at: datetime
    last_seen_at: datetime
    first_seen_via: str
    seen_via: list[str]
    price_history: list[dict[str, Any]]
    rent_control: dict[str, Any] | None
    scam_score: int
    scam_reasons: list[str]
    ai: dict[str, Any] | None
    ai_status: str
    ai_provider: str | None = None
    commute: dict[str, Any] | None = None
    duplicate_of_id: int | None
    status: str
    notes: str
    matches: list[MatchOut] = []
    best_score: int | None = None
    verify: bool = False  # the best match has something to check by hand
    nearly: bool = False  # no search matches, one misses by a hair
    travel_week_minutes: int | None = None
    application_id: int | None = None
    application_status: str | None = None
    # listings that may be this same flat (same area, rent and size, a text that can't tell), with your application
    maybe_same: list[dict[str, Any]] = []


class ListingPatch(BaseModel):
    status: Literal["new", "seen", "favorite", "hidden"] | None = None
    notes: str | None = None


class ListingPage(BaseModel):
    items: list[ListingOut]
    total: int


class ImportUrlIn(BaseModel):
    url: str


# ---------------------------------------------------------------- applicants / docs / templates
class Guarantor(BaseModel):
    type: Literal["visale", "parent", "family", "friend", "employer", "garantme", "cautioneo", "unkle", "other"] = "parent"
    name: str = ""
    relation: str = ""  # "mère", "père", "oncle"...
    situation: str = ""  # "CDI", "fonctionnaire", "retraité"...
    monthly_income: int | None = None
    dossierfacile_url: str = ""


class ApplicantIn(BaseModel):
    first_name: str = ""
    last_name: str = ""
    email: str = ""
    phone: str = ""
    age: int | None = None
    situation: str = "student"
    school_or_employer: str = ""
    program_or_job: str = ""
    monthly_income: int | None = None
    guarantor_type: str = "none"
    guarantor_income: int | None = None
    guarantors: list[Guarantor] = []
    dossierfacile_url: str = ""
    about: str = ""
    languages: list[str] = []
    smoker: bool | None = None
    pets: bool | None = None
    is_primary: bool = False


class ApplicantOut(ApplicantIn, ORM):
    id: int


class DocumentOut(ORM):
    id: int
    applicant_id: int | None
    name: str
    kind: str
    url: str | None
    sha256: str | None
    size: int | None
    mime: str | None
    sensitive: bool
    has_file: bool = False
    created_at: datetime


class DocumentLinkIn(BaseModel):
    name: str
    url: str
    kind: str = "link"
    applicant_id: int | None = None
    sensitive: bool = False


class DocumentPatch(BaseModel):
    name: str | None = None
    kind: str | None = None
    sensitive: bool | None = None
    applicant_id: int | None = None


class TemplateVersion(BaseModel):
    """A shorter version of a template body (for message boxes with a length limit)."""
    id: str = ""  # made by the server when empty
    name: str = ""
    body: str
    platforms: list[str] = []  # empty = any platform; else reserved for these


class TemplateIn(BaseModel):
    name: str
    kind: str = "any"
    language: str = "fr"
    subject: str = ""
    body: str = ""
    versions: list[TemplateVersion] = []
    ai_personalize: bool = True


class TemplateOut(TemplateIn, ORM):
    id: int
    updated_at: datetime
    stats: dict[str, dict[str, int]] = {}  # {version: {"sent", "replies"}}


class TemplatePreviewIn(BaseModel):
    listing_id: int
    profile_id: int | None = None
    use_ai: bool = False
    body: str | None = None  # preview unsaved edits
    versions: list[TemplateVersion] | None = None


class TemplateShortenIn(BaseModel):
    body: str
    limit: int = Field(ge=100, le=20_000)


# ---------------------------------------------------------------- applications
class ApplicationCreate(BaseModel):
    listing_id: int
    profile_id: int | None = None


class ApplicationPatch(BaseModel):
    subject: str | None = None
    message: str | None = None
    notes: str | None = None
    # set by hand (e.g. "I applied by phone", "got a viewing"); sending goes through /send
    status: Literal[
        "draft", "approved", "sent", "replied", "viewing", "rejected", "accepted", "withdrawn", "failed", "uncertain"
    ] | None = None


class ApplicationSendIn(BaseModel):
    dry_run: bool = False


class ApplicationOut(ORM):
    id: int
    listing_id: int
    profile_id: int | None
    template_id: int | None
    mode: str
    channel: str
    status: str
    subject: str
    message: str
    version: str = ""
    # the message as the platform counts it against its limit: {"weight", "limit", "over", "platform_label"}
    length: dict[str, Any] | None = None
    # the version that would fit, when this one was too long (uncertain = the platform probably refused it)
    fitting_version: str | None = None
    ai_generated: bool
    ai_warnings: list[str]
    documents_shared: list[dict[str, Any]]
    attempts: int
    queued_at: datetime | None = None
    claimed_at: datetime | None = None
    dry_run: bool = False
    progress: str = ""
    error: str | None
    result: dict[str, Any]
    notes: str
    history: list[dict[str, Any]]
    created_at: datetime
    sent_at: datetime | None
    updated_at: datetime
    listing: ListingOut | None = None


# ---------------------------------------------------------------- notifications / channels
class ChannelIn(BaseModel):
    kind: Literal["inapp", "ntfy", "webhook", "email"]
    name: str
    enabled: bool = True
    config: dict[str, Any] = {}
    profile_ids: list[int] = []
    min_score: int = 0
    event_types: list[str] = []


class ChannelOut(ORM):
    id: int
    kind: str
    name: str
    enabled: bool
    config: dict[str, Any] = {}
    profile_ids: list[int]
    min_score: int
    event_types: list[str]


class NotificationOut(ORM):
    id: int
    event_id: int | None
    title: str
    body: str
    url: str | None
    listing_id: int | None
    level: str
    read_at: datetime | None
    created_at: datetime


# ---------------------------------------------------------------- sources
class SourcePatch(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = Field(default=None, ge=30, le=86400)


class SourceOut(BaseModel):
    name: str
    label: str
    homepage: str
    capabilities: list[str]
    notes: str
    login_url: str | None
    enabled: bool
    interval_seconds: int
    consecutive_failures: int
    last_run_at: datetime | None
    last_success_at: datetime | None
    last_error: str | None
    last_error_kind: str | None
    next_run_at: datetime | None
    run_requested: bool
    health: Literal["ok", "degraded", "down", "offline", "idle", "disabled"]
    listings_total: int = 0
    listings_24h: int = 0
    email_only_7d: int = 0  # seen first by e-mail = poller missed it
    # answers from only part of the Paris arrondissements asked ({"asked", "seen", "found"}), see worker.coverage_gap
    coverage: dict[str, Any] | None = None
    recent_runs: list[dict[str, Any]] = []


class SettingsPatch(BaseModel):
    values: dict[str, Any]
