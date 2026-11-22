"""Auto armed per search, exclusions (confirmed / suspected / no signal), sectors with budgets,
places and travel, the three-part score, preferences inherited by searches."""

import asyncio
from datetime import date
from types import SimpleNamespace

from rent.db import session_scope
from rent.pipeline import areas, commute, matching, signals
from rent.pipeline.criteria import plain
from rent.pipeline.prefs import UserPrefs
from tests.test_logic import listing, profile
from tests.test_multiuser import SEARCH, _flat, _ingest, _pair


def sig(exclude, identity=None, min_months=None, **kw):
    item = listing(**kw)
    text = plain(f"{item.title} {item.description}")
    return [(k, level) for k, level, _ in signals.check(exclude, item, text, plain(item.title), identity, min_months)]


def test_exclusions_three_levels():
    assert sig({"sublet": True}, listing_type="sublet") == [("sublet", "yes")]
    assert sig({"sublet": True}, description="Je sous-loue mon studio") == [("sublet", "yes")]
    assert sig({"sublet": True}, description="Bail classique, sous-location interdite") == []
    assert sig({"sublet": True}, description="Disponible du lundi 30 novembre au mardi 8 janvier") == [("sublet", "maybe")]
    assert sig({"sublet": True}, description="Studio calme proche métro") == []  # no signal: never hidden
    assert sig({}, listing_type="sublet") == []  # only what you excluded

    assert sig({"short_stay": True}, description="Chambre libre pour 2 mois") == [("short_stay", "yes")]
    assert sig({"short_stay": True}, min_months=1, description="Chambre libre pour 2 mois") == []
    assert sig({"short_stay": True}, listing_type="sublet") == [("short_stay", "maybe")]  # length not given
    assert sig({"short_stay": True}, available_from=date(2026, 12, 1), available_to=date(2027, 1, 5)) == [("short_stay", "yes")]
    assert sig({"short_stay": True}, description="Bail de 12 mois minimum") == []

    girls = dict(description="Colocation 100% filles, ambiance sympa")
    assert sig({"other_profile": True}, {"gender": "male"}, **girls) == [("other_profile", "yes")]
    assert sig({"other_profile": True}, {"gender": "female"}, **girls) == []
    assert sig({"other_profile": True}, {"gender": "any"}, **girls) == [("other_profile", "maybe")]
    assert sig({"other_profile": True}, {"status": "student"}, description="Jeunes actifs uniquement") == [("other_profile", "yes")]
    assert sig({"other_profile": True}, {"status": "employee"}, description="Jeunes actifs uniquement") == []

    assert sig({"services": True}, description="Chambre gratuite en échange de services") == [("services", "yes")]
    assert sig({"host_room": True}, description="Chambre chez l'habitant") == [("host_room", "yes")]
    assert sig({"wanted_ad": True}, title="Étudiante cherche studio Paris") == [("wanted_ad", "yes")]
    assert sig({"wanted_ad": True}, title="Cherche colocataire pour grand appartement") == []


def test_suspected_exclusion_keeps_the_listing_flagged():
    p = profile(include_keywords=[], exclude_keywords=[], criteria={"exclude": {"sublet": True, "short_stay": True}})
    assert not matching.evaluate(p, listing(listing_type="sublet")).passed
    r = matching.evaluate(p, listing(description="Libre du 1er février au 30 avril"))
    assert not r.passed  # three months: a confirmed short stay
    r = matching.evaluate(p, listing(description="Studio à louer pendant mon stage"))
    assert r.passed and r.verify and any(x["kind"] == "?" for x in r.reasons)
    assert not matching.evaluate(p, listing()).verify


def test_sector_budgets_and_nearly():
    sectors = [{"name": "Centre", "budget": 1000, "postal_codes": ["75004", "75005"]},
               {"name": "Est", "budget": 850, "postal_codes": ["75011"]}]
    p = profile(postal_codes=["75004", "75005", "75011", "75012"], sectors=sectors, include_keywords=[], exclude_keywords=[])
    assert areas.budget_of(p, listing(postal_code="75005"))[:2] == (1000, "Centre")
    assert areas.budget_of(p, listing(postal_code="75011"))[:2] == (850, "Est")
    assert areas.budget_of(p, listing(postal_code="75012"))[:2] == (900, None)  # the search budget
    assert areas.max_budget(p) == 1000  # what the crawl must cover
    assert matching.evaluate(p, listing(postal_code="75005", price=980)).passed
    assert not matching.evaluate(p, listing(postal_code="75011", price=880)).passed
    # an area in two sectors gets the highest budget
    both = profile(postal_codes=["75011"], sectors=[*sectors, {"name": "Large", "budget": 950, "postal_codes": ["75011"]}])
    assert areas.budget_of(both, listing(postal_code="75011"))[:2] == (950, "Large")
    # the price score uses the sector's budget: same share under budget = same score
    a = matching.evaluate(p, listing(postal_code="75005", price=900)).breakdown["pillars"][0]
    b = matching.evaluate(p, listing(postal_code="75011", price=765)).breakdown["pillars"][0]
    assert a["key"] == b["key"] == "price" and a["score"] == b["score"]

    near = matching.evaluate(p, listing(postal_code="75011", price=880))
    assert near.near and near.score == 0  # 3.5 % over: "Nearly", never a match
    assert not matching.evaluate(p, listing(postal_code="75011", price=950)).near
    assert not matching.evaluate(p, listing(postal_code="75011", price=880, surface=10)).near  # two misses


def test_travel_modes_and_week():
    night = SimpleNamespace(id=1, name="Bar", lat=48.8655, lon=2.3780, max_minutes=None, visits_per_week=3, band="night", favorite=False)
    day = SimpleNamespace(id=2, name="Fac", lat=48.8470, lon=2.3560, max_minutes=30, visits_per_week=5, band="day", favorite=True)
    flat = SimpleNamespace(lat=48.8310, lon=2.3560, postal_code="75013")
    no_bike = commute.estimate(flat, [night, day], {"bike": False, "walk_max": 25})
    bike = commute.estimate(flat, [night, day], {"bike": True, "bike_night": True, "walk_max": 25})
    assert no_bike["1"]["via"] == "transit" and bike["1"]["via"] == "bike"
    assert bike["1"]["minutes"] < no_bike["1"]["minutes"]  # the night bus is slow
    assert commute.estimate(flat, [night], {"bike": True, "bike_night": False})["1"]["via"] == "transit"
    assert bike["2"]["max_minutes"] == 30 and bike["1"]["max_minutes"] is None  # only a favourite can refuse
    assert commute.week_minutes(bike) == round(3 * 2 * bike["1"]["minutes"] + 5 * 2 * bike["2"]["minutes"])
    assert commute.band_datetime("night", date(2026, 11, 13)).endswith("T013000")
    assert commute.cache_key(48.8310, 2.3560, 48.8470, 2.3560, "day") == commute.cache_key(48.8312, 2.3562, 48.8472, 2.3558, "day")


def test_score_follows_the_users_priorities():
    def trips(fac, bar):
        return {"1": {"name": "Fac", "minutes": fac, "visits": 5, "mode": "transit", "via": "transit", "band": "day"},
                "2": {"name": "Bar", "minutes": bar, "visits": 3, "mode": "estimate", "via": "bike", "band": "night"}}

    a = listing(price=780, surface=22, postal_code="75013", description="lave-linge")
    b = listing(price=650, surface=30, postal_code="93100", description="")
    crit = {"features": {"washing_machine": "nice", "balcony": "nice"}}

    def score(item, trip, order):
        p = profile(min_surface=18, include_keywords=[], exclude_keywords=[], criteria={**crit, "priorities": order})
        return matching.evaluate(p, item, commute=trip)

    travel_first = ["travel", "price", "comfort"]
    ra, rb = score(a, trips(12, 16), travel_first), score(b, trips(31, 14), travel_first)
    assert ra.score > rb.score  # the flat close to what you do every day wins
    pillars = {x["key"]: x for x in ra.breakdown["pillars"]}
    assert pillars["travel"]["weight"] == 50 and pillars["price"]["weight"] == 33 and pillars["comfort"]["weight"] == 17
    assert pillars["travel"]["score"] == 99 and pillars["price"]["score"] == 72 and "3 h 36" in pillars["travel"]["detail"]
    price_first = ["price", "travel", "comfort"]
    assert score(b, trips(31, 14), price_first).score > score(a, trips(12, 16), price_first).score
    # a risk caps the score instead of trading against it
    assert score(listing(price=780, surface=22, scam_score=70), trips(12, 16), travel_first).score == 30
    # no places: the weights are shared between the parts that exist
    alone = matching.evaluate(profile(include_keywords=[], exclude_keywords=[]), a)
    assert [x["weight"] for x in alone.breakdown["pillars"]] == [75, 25]


def test_preferences_are_inherited_unless_the_search_customises():
    prefs = UserPrefs(preferences={"priorities": ["comfort", "price", "travel"], "exclude": {"sublet": True}, "features": {}})
    sub = listing(listing_type="sublet")
    assert not matching.evaluate(profile(include_keywords=[], exclude_keywords=[]), sub, prefs=prefs).passed  # inherited
    own = profile(include_keywords=[], exclude_keywords=[], criteria={"custom": ["exclude"], "exclude": {}})
    assert matching.evaluate(own, sub, prefs=prefs).passed  # this search accepts sublets
    r = matching.evaluate(profile(include_keywords=[], exclude_keywords=[]), listing(), prefs=prefs)
    assert r.breakdown["pillars"][0]["key"] == "comfort"


# ------------------------------------------------------------------------------- API


def _dispatch(n=6):
    """Earlier tests leave deliveries pending: drain until nothing is left. Only in-app
    notifications are really delivered (an older test leaves an ntfy channel: never call it from here)."""
    from unittest.mock import patch

    from rent import worker

    real = worker.send

    async def inapp_only(db, channel, message):
        if channel.kind == "inapp":
            await real(db, channel, message)

    with patch.object(worker, "send", inapp_only):
        for _ in range(n):
            if not asyncio.run(worker.dispatch_once(limit=200)):
                break


def _apps(c):
    return {a["listing_id"]: a for a in c.get("/api/applications").json()}


def _id(c, profile_id, title):
    items = c.get("/api/listings", params={"profile_id": profile_id, "limit": 200}).json()["items"]
    return next(i["id"] for i in items if i["title"] == title)


def test_auto_is_armed_per_search(app, make_client):
    c = make_client()
    _pair(app, c)
    base = {**SEARCH, "name": "armed", "postal_codes": ["75014"], "notify_min_score": 0}
    # a search never sends before an explicit confirmation
    assert c.post("/api/profiles", json={**base, "apply_modes": {"pap": "auto"}}).status_code == 409
    assert all(p["name"] != "armed" for p in c.get("/api/profiles").json())
    prof = c.post("/api/profiles", json={**base, "apply_modes": {"pap": "auto"}, "confirm_auto": True}).json()
    assert prof["auto_armed_at"] and prof["auto_min_score"] == 60

    url = "https://www.pap.fr/annonces/appartement-paris-14e-75014-r{}"
    _ingest(_flat("891001", title="Goes by itself", postal_code="75014", price=611, surface=27, url=url.format("891001")),
            _flat("891002", title="Pendant mon stage", postal_code="75014", price=722, surface=24, url=url.format("891002"),
                  description="Studio à louer pendant mon stage, métro Alésia."),
            _flat("891003", title="Too close to the budget", postal_code="75014", price=899, surface=15, url=url.format("891003")),
            _flat("891004", title="A sublet", postal_code="75014", price=633, surface=29, url=url.format("891004"),
                  listing_type="sublet"))
    _dispatch()
    apps = _apps(c)
    assert apps[_id(c, prof["id"], "Goes by itself")]["status"] == "queued"
    assert apps[_id(c, prof["id"], "Pendant mon stage")]["status"] == "draft"  # suspected sublet: never by itself
    assert apps[_id(c, prof["id"], "Too close to the budget")]["status"] == "draft"  # under the Auto score
    titles = [i["title"] for i in c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"]]
    assert "A sublet" not in titles  # excluded by default
    flagged = c.get(f"/api/listings/{_id(c, prof['id'], 'Pendant mon stage')}").json()
    assert flagged["verify"] and flagged["matches"][0]["breakdown"]["pillars"]
    assert any("Not sent by itself" in n["body"] for n in c.get("/api/notifications").json())

    # a duplicate sends nothing until you choose
    copy = c.post(f"/api/profiles/{prof['id']}/duplicate").json()
    assert copy["name"] == "armed (copy)" and copy["apply_modes"] == {"pap": "off"} and copy["auto_armed_at"] is None

    # pausing the search takes back what no browser took yet
    body = {k: v for k, v in prof.items() if k not in ("id", "stats", "created_at", "updated_at", "auto_armed_at")}
    assert c.put(f"/api/profiles/{prof['id']}", json={**body, "active": False}).status_code == 200
    paused = _apps(c)[_id(c, copy["id"], "Goes by itself")]
    assert paused["status"] == "draft" and "paused" in paused["history"][-1]["note"]
    # resuming is arming again
    assert c.put(f"/api/profiles/{prof['id']}", json={**body, "active": True}).status_code == 409
    assert c.put(f"/api/profiles/{prof['id']}", json={**body, "active": True, "confirm_auto": True}).status_code == 200
    # an edit that makes Auto cover more listings asks again; one that doesn't is free
    assert c.put(f"/api/profiles/{prof['id']}", json={**body, "name": "renamed"}).status_code == 200
    assert c.put(f"/api/profiles/{prof['id']}", json={**body, "auto_min_score": 40}).status_code == 409

    # deleting keeps the name of the search on what it sent
    from rent.models import Application

    assert c.delete(f"/api/profiles/{prof['id']}").json() == {"ok": True}
    with session_scope() as db:
        app_row = db.get(Application, paused["id"])
        assert app_row.profile_id is None and app_row.profile_name in ("armed", "renamed")


def test_preferences_rerank_silently_and_never_send(app, make_client):
    from rent.worker import catch_up_once

    c = make_client()
    _pair(app, c)
    prof = c.post("/api/profiles", json={**SEARCH, "name": "prefs", "postal_codes": ["75015"], "apply_modes": {"pap": "auto"},
                                         "confirm_auto": True}).json()
    _ingest(_flat("892001", title="Sublet seen before", postal_code="75015", price=644, surface=26, listing_type="sublet",
                  url="https://www.pap.fr/annonces/appartement-paris-15e-75015-r892001"))
    _dispatch()
    assert c.get("/api/listings", params={"profile_id": prof["id"]}).json()["total"] == 0
    settings = c.get("/api/settings").json()
    assert settings["preferences"]["exclude"] == {"sublet": True} and settings["identity"]["gender"] == "any"
    unread = c.get("/api/notifications/unread-count").json()["count"]

    # accepting sublets widens the search: it shows up, re-armed from now, and nothing already seen is sent
    out = c.patch("/api/settings", json={"values": {"preferences": {**settings["preferences"], "exclude": {}}}}).json()
    assert out["rearmed"] == ["prefs"]
    assert c.get("/api/listings", params={"profile_id": prof["id"]}).json()["total"] == 1
    asyncio.run(catch_up_once())
    _dispatch()
    assert _apps(c) == {} and c.get("/api/notifications/unread-count").json()["count"] == unread
    # junk is cleaned, unknown keys refused
    cleaned = c.patch("/api/settings", json={"values": {"identity": {"gender": "robot", "age": 22, "status": "student"}}}).json()
    assert cleaned["identity"] == {"gender": "any", "status": "student", "age": 22}
    assert c.patch("/api/settings", json={"values": {"nope": 1}}).status_code == 400


def test_preview_writes_nothing(make_client):
    c = make_client()
    body = {**SEARCH, "name": "preview", "postal_codes": ["75016"], "max_rent": 800,
            "sectors": [{"name": "Auteuil", "budget": 1000, "postal_codes": ["75016", "75999"]}]}
    url = "https://www.pap.fr/annonces/appartement-paris-16e-75016-r{}"
    _ingest(_flat("893001", title="In the sector budget", postal_code="75016", price=955, surface=28, url=url.format("893001")),
            _flat("893002", title="Nearly", postal_code="75016", price=1030, surface=33, url=url.format("893002")))
    p = c.post("/api/profiles/preview", json={**body, "apply_modes": {"pap": "auto"}}).json()
    assert p["matches"] == 1 and p["nearly"] == 1 and p["needs_confirm"] and p["auto"] == ["pap"]
    assert p["sectors"] == [{"name": "Auteuil", "total": 2, "under": 1}]
    assert all(p["name"] != "preview" for p in c.get("/api/profiles").json()) and c.get("/api/applications").json() == []
    saved = c.post("/api/profiles", json=body).json()
    assert saved["sectors"][0]["postal_codes"] == ["75016"]  # a sector only refers to the search's own areas
    assert saved["stats"]["matches"] == 1 and saved["stats"]["nearly"] == 1
    nearly = c.get("/api/listings", params={"matched": "nearly", "profile_id": saved["id"]}).json()["items"]
    assert [i["title"] for i in nearly] == ["Nearly"] and nearly[0]["nearly"] and nearly[0]["best_score"] is None
    opts = c.get("/api/profiles/options").json()
    assert opts["exclusions"][0] == {"key": "sublet", "label": "Sublets"} and len(opts["pillars"]) == 3


def test_places_carry_frequency_time_and_favourite(make_client, monkeypatch):
    from rent.api import places as places_api

    async def fake_geocode(address):
        return {"lat": 48.8470, "lon": 2.3560, "label": address}

    monkeypatch.setattr(places_api, "geocode", fake_geocode)
    c = make_client()
    p = c.post("/api/places", json={"name": "Bar", "address": "1 rue Oberkampf", "visits_per_week": 3, "band": "night",
                                    "max_minutes": 20}).json()
    assert p["band"] == "night" and p["visits_per_week"] == 3 and p["max_minutes"] is None  # not a favourite: no maximum
    p = c.put(f"/api/places/{p['id']}", json={"name": "Bar", "address": "1 rue Oberkampf", "visits_per_week": 3, "band": "night",
                                               "favorite": True, "max_minutes": 20}).json()
    assert p["favorite"] and p["max_minutes"] == 20
    assert c.post("/api/places", json={"name": "X", "address": "1 rue Y", "band": "noon"}).status_code == 422


def test_far_too_cheap_is_never_sent_by_itself():
    r = matching.evaluate(profile(include_keywords=[], exclude_keywords=[]), listing(price=120))
    assert r.passed and r.verify and any("far below" in x["text"] for x in r.reasons)
    assert not matching.evaluate(profile(include_keywords=[], exclude_keywords=[]), listing(price=500)).verify
