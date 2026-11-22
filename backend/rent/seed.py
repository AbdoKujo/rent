"""Defaults: app-level AI providers from the environment, per-user starter data,
and adoption of single-user data when switching to accounts."""

from __future__ import annotations

from sqlalchemy import select

from .db import session_scope
from sqlalchemy import update
from sqlalchemy.orm import Session

from .models import (
    AIProvider, AppSetting, Applicant, Application, Document, Event, Listing, Match, Notification,
    NotificationChannel, Place, SearchProfile, Template, User, UserListing, UserSetting,
)

ALL_SOURCES = ["crous", "lokaviz", "leboncoin", "pap", "lacartedescolocs"]

TEMPLATES = [
    {
        "name": "Colocation : une chambre", "kind": "room_in_coloc",
        "subject": "Votre chambre en colocation",
        "body": """Bonjour,

Votre annonce « {listing_title} » m'intéresse beaucoup.
Je m'appelle {first_name}, j'ai {age} ans.
Je suis {situation_fr} en {program_or_job} à {school_or_employer}.
Je suis quelqu'un de calme, respectueux et facile à vivre, et j'aime partager un repas de temps en temps.
Mon dossier complet est consultable ici : {dossierfacile_url}
Je suis disponible pour une visite ou un appel quand cela vous arrange : {phone}

Belle journée,
{first_name}""",
    },
    {
        "name": "Appartement : seul(e)", "kind": "solo_apartment",
        "subject": "Candidature pour votre logement",
        "body": """Bonjour,

Votre annonce « {listing_title} » ({listing_price}) a retenu toute mon attention.
Je m'appelle {full_name}, j'ai {age} ans.
Je suis {situation_fr} en {program_or_job} à {school_or_employer}.
Mes revenus mensuels sont de {income}.
Côté garantie, {guarantor_fr}.
Mon dossier complet et vérifié : {dossierfacile_url}
Je peux visiter très rapidement. Vous pouvez me joindre au {phone}.

Bien cordialement,
{full_name}""",
    },
    {
        "name": "Appartement : à plusieurs", "kind": "group_apartment",
        "subject": "Candidature à {people_count} pour votre appartement",
        "body": """Bonjour,

Nous sommes {people_count} ({names}) et votre appartement « {listing_title} » nous intéresse vivement.
Chacun de nous a un dossier complet, consultable ici : {dossierfacile_url}
Côté garantie, {guarantor_fr}.
Nous sommes disponibles rapidement pour une visite. Contact : {phone}

Bien cordialement,
{names}""",
    },
    {
        "name": "Générique", "kind": "any",
        "subject": "Votre annonce",
        "body": """Bonjour,

Votre annonce « {listing_title} » m'intéresse.
Je m'appelle {full_name}, {situation_fr} à {school_or_employer}.
Mon dossier : {dossierfacile_url}
Disponible pour une visite rapidement : {phone}

Cordialement,
{full_name}""",
    },
]


ENV_KEYS = {  # provider kind -> Settings attribute
    "xai": "xai_api_key", "groq": "groq_api_key", "gemini": "gemini_api_key",
    "openrouter": "openrouter_api_key", "cerebras": "cerebras_api_key", "mistral": "mistral_api_key",
    "anthropic": "anthropic_api_key",
}


def import_env_providers() -> None:
    """App-level AI keys from the environment show up in Admin > AI (once; the DB wins after)."""
    from .config import get_settings
    from .security import encrypt

    s = get_settings()
    with session_scope() as db:
        existing = {p.kind for p in db.query(AIProvider).filter(AIProvider.user_id.is_(None))}
        priority = 10 * (len(existing) + 1)
        for kind, attr in ENV_KEYS.items():
            key = getattr(s, attr, "")
            if key and kind not in existing:
                db.add(AIProvider(kind=kind, api_key_enc=encrypt(key), priority=priority))
                priority += 10
        if s.ollama and "ollama" not in existing:
            db.add(AIProvider(kind="ollama", priority=priority))


def backfill() -> None:
    """Fill columns added by later versions on listings stored before."""
    from .pipeline.geo import in_idf
    from .pipeline.process import geo_precision

    with session_scope() as db:
        for listing in db.query(Listing).filter(Listing.geo_precision.is_(None) | (Listing.geo_precision == "unknown")):
            listing.geo_precision = geo_precision(listing)
        # early geocoder bug: homonym towns outside Île-de-France (Montreuil 27 vs 93)
        for listing in db.query(Listing).filter(Listing.lat.is_not(None)):
            if (listing.extra or {}).get("geocoded") and not in_idf(listing.lat, listing.lon):
                listing.lat = listing.lon = None
                listing.extra = {k: v for k, v in listing.extra.items() if k not in ("geocoded", "geo_type")}
                listing.geo_precision = geo_precision(listing)


def seed_user(db: Session, user: User) -> None:
    """Starter data for a new account: inbox, French templates, an applicant, two alert-only searches."""
    if not db.scalar(select(NotificationChannel.id).where(NotificationChannel.user_id == user.id)):
        db.add(NotificationChannel(user_id=user.id, kind="inapp", name="Dashboard inbox"))
    if not db.scalar(select(Template.id).where(Template.user_id == user.id)):
        for t in TEMPLATES:
            db.add(Template(user_id=user.id, **t))
    if not db.scalar(select(Applicant.id).where(Applicant.user_id == user.id)):
        db.add(Applicant(user_id=user.id, first_name=user.display_name or "", email=user.email if "@localhost" not in user.email else "",
                         is_primary=True, situation="student"))
    if not db.scalar(select(SearchProfile.id).where(SearchProfile.user_id == user.id)):
        db.add(SearchProfile(
            user_id=user.id, name="Studio / appart seul·e ≤ 900 €", kind="solo_apartment", max_rent=900, min_surface=12,
            sources=ALL_SOURCES, notify_min_score=45, apply_modes={s: "off" for s in ALL_SOURCES},
            exclude_keywords=["parking", "box", "bureau", "local commercial"],
        ))
        db.add(SearchProfile(
            user_id=user.id, name="Chambre en coloc ≤ 750 €", kind="room_in_coloc", max_rent_per_person=750,
            sources=["lacartedescolocs", "leboncoin", "lokaviz", "pap"], notify_min_score=45,
            apply_modes={s: "off" for s in ALL_SOURCES},
        ))
    db.flush()


OWNED = (SearchProfile, Applicant, Document, Template, Application, NotificationChannel, Notification, Place, Event)
LEGACY_USER_SETTINGS = ("sending_paused", "auto_apply_max_scam_score", "auto_apply_requires_ai", "quiet_hours",
                        "prim_api_key", "prim_error")


def claim_orphans(db: Session, user: User) -> int:
    """Data created before accounts existed (single-user version) becomes this user's."""
    moved = 0
    for model in OWNED:
        moved += db.execute(update(model).where(model.user_id.is_(None)).values(user_id=user.id)).rowcount or 0
    # application keys are per user now ("flat:12" -> "u1:flat:12")
    for app in db.scalars(select(Application).where(Application.user_id == user.id, Application.idempotency_key.like("flat:%"))):
        app.idempotency_key = f"u{user.id}:{app.idempotency_key}"
    # matches follow their search profile
    for match in db.scalars(select(Match).where(Match.user_id.is_(None))):
        match.user_id = db.scalar(select(SearchProfile.user_id).where(SearchProfile.id == match.profile_id))
    # listing status / notes / commute used to live on the shared listing
    for listing in db.scalars(select(Listing).where((Listing.status != "new") | (Listing.notes != "") | Listing.commute.is_not(None))):
        if db.scalar(select(UserListing.id).where(UserListing.user_id == user.id, UserListing.listing_id == listing.id)):
            continue
        db.add(UserListing(user_id=user.id, listing_id=listing.id, status=listing.status or "new",
                           notes=listing.notes or "", commute=listing.commute))
    # global settings that are personal now
    for key in LEGACY_USER_SETTINGS:
        row = db.get(AppSetting, key)
        if row is not None and not db.scalar(select(UserSetting.id).where(UserSetting.user_id == user.id, UserSetting.key == key)):
            db.add(UserSetting(user_id=user.id, key=key, value=row.value))
    db.flush()
    return moved


def seed() -> None:
    """Startup: app-level things only. Local mode also prepares its single user."""
    from .auth import local_user
    from .config import get_settings

    import_env_providers()
    backfill()
    if get_settings().local:
        with session_scope() as db:
            user = local_user(db)
            claim_orphans(db, user)
            seed_user(db, user)
