"""End-to-end through the API: search -> ingest -> match -> event -> inbox -> draft."""

import asyncio
from datetime import datetime, timezone

from rent.connectors.base import ListingData
from rent.db import session_scope
from rent.pipeline.process import ingest
from rent.worker import dispatch_once


def test_seeded_defaults(client):
    assert client.get("/api/health").json() == {"ok": True}
    assert client.me["is_admin"] is True  # first account
    assert len(client.get("/api/templates").json()) >= 4
    assert len(client.get("/api/profiles").json()) == 2
    sources = client.get("/api/sources").json()
    assert {s["name"] for s in sources} == {"crous", "lokaviz", "leboncoin", "pap", "lacartedescolocs"}


def test_full_flow(client):
    prof = client.post("/api/profiles", json={
        "name": "test 11e", "kind": "solo_apartment", "max_rent": 950, "min_surface": 15,
        "sources": ["pap"], "postal_codes": ["75011"], "notify_min_score": 0,
        "apply_modes": {"pap": "assisted"},
    }).json()
    me = client.get("/api/applicants").json()[0]
    client.put(f"/api/applicants/{me['id']}", json={**me, "first_name": "Sam", "last_name": "Martin",
                                                    "dossierfacile_url": "https://locataire.dossierfacile.fr/file/abc"})

    item = ListingData(source="pap", source_id="999001", url="https://www.pap.fr/annonces/appartement-paris-11e-75011-r999001",
                       title="Studio Paris 11e", description="Studio meublé avec balcon, métro Voltaire.",
                       listing_type="studio", price=920, surface=22, rooms=1, furnished=True, postal_code="75011",
                       published_at=datetime.now(timezone.utc), owner_type="private")

    async def run():
        with session_scope() as db:
            return await ingest(db, [item], via="poll")

    stats = asyncio.run(run())
    assert stats.new == 1 and stats.matched >= 1 and stats.events >= 1

    page = client.get(f"/api/listings?profile_id={prof['id']}").json()
    assert page["total"] == 1
    listing = page["items"][0]
    assert listing["best_score"] > 0 and listing["rent_control"]["arrondissement"] == 11

    # the same listing again must not create a second event
    stats2 = asyncio.run(run())
    assert stats2.new == 0 and stats2.events == 0

    # dispatch: inbox notification + applier draft (assisted mode)
    asyncio.run(dispatch_once())
    asyncio.run(dispatch_once())
    notes = client.get("/api/notifications").json()
    assert any("Studio Paris 11e" in n["title"] for n in notes)
    apps = client.get("/api/applications").json()
    assert len(apps) == 1 and apps[0]["status"] == "draft"
    msg = apps[0]["message"]
    assert "Sam" in msg and "dossierfacile" in msg and "{" not in msg

    # manual create returns the same draft (idempotent)
    again = client.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    assert again["id"] == apps[0]["id"]

    # tracking
    r = client.patch(f"/api/applications/{again['id']}", json={"status": "viewing", "notes": "visite mardi 18h"}).json()
    assert r["status"] == "viewing" and r["history"][-1]["status"] == "viewing"


def test_settings_and_pause(client):
    r = client.patch("/api/settings", json={"values": {"sending_paused": True}}).json()
    assert r["sending_paused"] is True
    assert client.get("/api/status").json()["sending_paused"] is True
    assert client.patch("/api/settings", json={"values": {"nope": 1}}).status_code == 400
    # secrets are stored encrypted and never sent back
    r = client.patch("/api/settings", json={"values": {"prim_api_key": "my-prim-key", "sending_paused": False}}).json()
    assert r["prim_api_key"] == "••••••" and r["sending_paused"] is False
    assert client.get("/api/status").json()["prim_configured"] is True


def test_channels_masking(client):
    ch = client.post("/api/channels", json={"kind": "ntfy", "name": "phone", "config": {"topic": "t", "token": "secret"}}).json()
    assert ch["config"]["token"] == "••••••" and ch["config"]["topic"] == "t"


def test_backlog_never_alerts_on_rescore(client):
    from rent.models import Listing
    from rent.pipeline.process import UserContext, evaluate_matches

    item = ListingData(source="pap", source_id="999555", url="https://www.pap.fr/annonces/appartement-paris-11e-75011-r999555",
                       title="Backlog studio", listing_type="studio", price=700, surface=20, postal_code="75011",
                       published_at=datetime.now(timezone.utc), owner_type="private")

    async def run():
        with session_scope() as db:
            return await ingest(db, [item], via="poll", silent=True)

    stats = asyncio.run(run())
    assert stats.new == 1 and stats.events == 0
    with session_scope() as db:
        listing = db.query(Listing).filter_by(source_id="999555").one()
        assert listing.extra["backlog"] is True
        _, events = evaluate_matches(db, listing, UserContext.load(db))  # e.g. after commute/AI re-score
        assert events == 0
