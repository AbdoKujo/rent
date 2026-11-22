"""Turn events into human messages."""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..models import Event, Listing, Match
from ..pipeline.geo import arrondissement
from .channels import Message

SOURCE_LABELS = {
    "crous": "Crous", "lokaviz": "Lokaviz", "leboncoin": "Leboncoin", "pap": "PAP",
    "lacartedescolocs": "La Carte des Colocs",
}


def listing_line(listing: Listing) -> str:
    bits = []
    if listing.price:
        bits.append(f"{listing.price:.0f} €")
    if listing.surface:
        bits.append(f"{listing.surface:.0f} m²")
    arr = arrondissement(listing.postal_code)
    bits.append(f"Paris {arr}e" if arr else (listing.postal_code or listing.city or ""))
    return " · ".join(b for b in bits if b)


def render_event(db: Session, event: Event, dashboard_url: str | None = None) -> Message:
    from ..config import get_settings

    dashboard_url = (dashboard_url or get_settings().app_url).rstrip("/")
    if event.type == "listing.matched" and event.listing_id:
        listing = db.get(Listing, event.listing_id)
        match = db.query(Match).filter_by(listing_id=event.listing_id, profile_id=event.profile_id).first()
        score = match.score if match else event.payload.get("score")
        src = SOURCE_LABELS.get(listing.source, listing.source)
        lines = [listing_line(listing), f"{src} · score {score} · {event.payload.get('profile', '')}"]
        if listing.scam_score >= 30:
            lines.append(f"⚠ scam risk {listing.scam_score}: " + "; ".join(listing.scam_reasons[:2]))
        rc = listing.rent_control or {}
        if rc.get("status") == "over":
            lines.append(f"⚠ ~{rc['over_by']} € over the legal max rent")
        if listing.phone:
            lines.append(f"☎ {listing.phone}")
        if event.payload.get("apply_mode") == "auto":
            lines.append("Auto-apply is on for this search.")
        return Message(
            title=f"🏠 {listing.title[:90]}",
            body="\n".join(lines),
            url=listing.url,
            level="match",
            listing_id=listing.id,
            event_id=event.id,
            image=(listing.images or [None])[0],
            actions=[{"label": "Open listing", "url": listing.url},
                     {"label": "Dashboard", "url": f"{dashboard_url}/?listing={listing.id}"}],
        )
    if event.type == "connector.unhealthy" and event.payload.get("kind") == "coverage":
        p = event.payload
        seen = ", ".join(f"{int(pc[-2:])}e" for pc in p.get("seen", [])) or "none"
        return Message(title=f"⚠ {p.get('label') or p.get('source')} only answers for part of Paris",
                       body=f"Its last checks brought listings from {len(p.get('seen', []))} of the "
                            f"{len(p.get('asked', []))} arrondissements your searches ask for ({seen}). "
                            "Listings elsewhere are being missed: rent's search on this platform needs fixing.",
                       level="warning", event_id=event.id)
    if event.type == "connector.unhealthy":
        p = event.payload
        return Message(title=f"⚠ {p.get('source')} stopped working",
                       body=f"{p.get('failures')} failures in a row: {p.get('error', '')[:300]}",
                       level="warning", event_id=event.id)
    if event.type.startswith(("application.", "message.", "connection.", "conversation.")):
        p = event.payload
        return Message(title=p.get("title", event.type), body=p.get("body", ""), url=p.get("url"),
                       level=p.get("level", "info"), listing_id=event.listing_id, event_id=event.id)
    return Message(title=event.type, body=str(event.payload)[:500], event_id=event.id)
