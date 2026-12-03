"""Hosted multi-user edition: accounts, isolation between users, the browser extension, shared crawling."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from rent.connectors.base import ListingData
from rent.db import session_scope
from rent.pipeline.process import ingest
from tests.conftest import PASSWORD, new_client


def _ingest(*items):
    async def run():
        with session_scope() as db:
            return await ingest(db, list(items), via="poll")

    return asyncio.run(run())


def _flat(source_id, **kw):
    base = dict(source="pap", source_id=source_id, url=f"https://www.pap.fr/annonces/appartement-paris-11e-75011-r{source_id}",
                title=f"Studio {source_id}", description="Studio meublé, métro Voltaire.", listing_type="studio",
                price=800, surface=20, rooms=1, furnished=True, postal_code="75011",
                published_at=datetime.now(timezone.utc), owner_type="private")
    base.update(kw)
    return ListingData(**base)


SEARCH = {"name": "11e", "kind": "solo_apartment", "max_rent": 900, "min_surface": 15, "sources": ["pap"],
          "postal_codes": ["75011"], "notify_min_score": 0, "apply_modes": {"pap": "assisted"}}


# ------------------------------------------------------------------------------- accounts


def test_login_required_and_csrf(app, client):
    anon = new_client(app, register=False)
    assert anon.get("/api/profiles").status_code == 401
    assert anon.get("/api/geo/arrondissements").status_code == 401
    assert anon.get("/api/health").status_code == 200
    assert anon.get("/api/auth/config").json()["mode"] == "hosted"
    # a cookie-authenticated write without the dashboard header = cross-site request -> refused
    from fastapi.testclient import TestClient

    raw = TestClient(app, cookies=dict(client.cookies))
    assert raw.get("/api/profiles").status_code == 200  # reads are fine
    assert raw.post("/api/profiles", json=SEARCH).status_code == 403
    assert raw.post("/api/profiles", json=SEARCH, headers={"Origin": "https://evil.example"}).status_code == 403


def test_register_login_logout(make_client):
    c = make_client(email="Bob.Smith@Example.com")
    assert c.me["email"] == "bob.smith@example.com" and c.me["is_admin"] is False
    assert len(c.get("/api/templates").json()) >= 4  # starter data for every new account
    assert c.post("/api/auth/register", json={"email": "bob.smith@example.com", "password": PASSWORD}).status_code == 409
    assert c.post("/api/auth/register", json={"email": "weak@example.com", "password": "123"}).status_code == 400
    c.post("/api/auth/logout")
    assert c.get("/api/auth/me").status_code == 401
    assert c.post("/api/auth/login", json={"email": "bob.smith@example.com", "password": "nope-nope"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "BOB.smith@example.com ", "password": PASSWORD})
    assert r.status_code == 200 and c.get("/api/auth/me").json()["email"] == "bob.smith@example.com"
    assert c.cookies.get("rent_session")
    sessions = c.get("/api/auth/sessions").json()
    assert any(s.get("current") for s in sessions)


def test_lockout_after_failed_logins(app, make_client):
    from rent import auth

    victim = make_client()
    email = victim.me["email"]
    attacker = new_client(app, register=False)
    for _ in range(auth.MAX_FAILED_LOGINS):
        auth.limiter._hits.clear()
        assert attacker.post("/api/auth/login", json={"email": email, "password": "guess-guess"}).status_code == 401
    auth.limiter._hits.clear()
    # even the right password is refused while locked
    assert attacker.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 429


def test_password_change_revokes_other_sessions(app, make_client):
    a = make_client()
    other = new_client(app, register=False)
    assert other.post("/api/auth/login", json={"email": a.me["email"], "password": PASSWORD}).status_code == 200
    r = a.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "a brand new passphrase"})
    assert r.status_code == 200, r.text
    assert a.get("/api/auth/me").status_code == 200
    assert other.get("/api/auth/me").status_code == 401


# ------------------------------------------------------------------------------- isolation


def test_users_cannot_see_each_other(make_client):
    alice, bob = make_client(), make_client()
    prof = alice.post("/api/profiles", json=SEARCH).json()
    assert prof["id"] not in {p["id"] for p in bob.get("/api/profiles").json()}
    for method in ("get", "delete"):
        assert getattr(bob, method)(f"/api/profiles/{prof['id']}").status_code == 404
    assert bob.put(f"/api/profiles/{prof['id']}", json=SEARCH).status_code == 404

    tpl = alice.get("/api/templates").json()[0]
    assert bob.put(f"/api/templates/{tpl['id']}", json={"name": "x", "body": "x"}).status_code == 404
    applicant = alice.get("/api/applicants").json()[0]
    assert bob.put(f"/api/applicants/{applicant['id']}", json=applicant).status_code == 404

    _ingest(_flat("888001"))
    listing = alice.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"][0]
    # listing state (status, notes) is personal
    alice.patch(f"/api/listings/{listing['id']}", json={"status": "favorite", "notes": "call Monday"})
    assert alice.get(f"/api/listings/{listing['id']}").json()["notes"] == "call Monday"
    theirs = bob.get(f"/api/listings/{listing['id']}").json()
    assert theirs["notes"] in ("", None) and theirs["status"] != "favorite"
    # Bob only ever sees his own searches' matches and application, never Alice's
    assert prof["id"] not in {m["profile_id"] for m in theirs["matches"]}
    assert prof["id"] in {m["profile_id"] for m in listing["matches"]}

    draft = alice.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    assert bob.get(f"/api/listings/{listing['id']}").json()["application_id"] is None
    assert bob.get(f"/api/applications/{draft['id']}").status_code in (404, 405)
    assert bob.patch(f"/api/applications/{draft['id']}", json={"notes": "hi"}).status_code == 404
    assert draft["id"] not in {a["id"] for a in bob.get("/api/applications").json()}

    ch = alice.post("/api/channels", json={"kind": "ntfy", "name": "phone", "config": {"topic": "t"}}).json()
    assert bob.delete(f"/api/channels/{ch['id']}").status_code == 404
    assert bob.post("/api/places", json={"name": "x", "address": "x"}).status_code in (400, 200)  # own place only


def test_one_alert_per_user(make_client):
    from rent.worker import dispatch_once

    a, b = make_client(), make_client()
    a.post("/api/profiles", json=SEARCH)
    b.post("/api/profiles", json={**SEARCH, "name": "b's search"})
    stats = _ingest(_flat("888002", title="Shared studio Voltaire", price=611, surface=27))
    assert stats.new == 1 and stats.events >= 2
    for _ in range(40):  # other tests leave deliveries behind: drain the whole queue
        if not asyncio.run(dispatch_once(limit=200)):
            break
    for c in (a, b):
        titles = [n["title"] for n in c.get("/api/notifications").json()]
        alerts = [t for t in titles if "Shared studio Voltaire" in t and not t.startswith("✍")]  # not the "draft ready" one
        assert len(alerts) == 1
        # the search set to Draft wins over the starter Alert-only searches: its draft is prepared
        assert any(t.startswith("✍ Draft ready") and "Shared studio Voltaire" in t for t in titles)


def test_admin_only(client, make_client):
    bob = make_client()
    assert bob.get("/api/admin/users").status_code == 403
    assert bob.patch("/api/sources/pap", json={"enabled": False}).status_code == 403
    assert bob.get("/api/sources").status_code == 200  # read-only for everyone
    assert bob.get("/api/ai/providers", params={"scope": "app"}).status_code == 403
    users = client.get("/api/admin/users").json()
    assert users["total"] >= 2
    # disabling a user logs them out everywhere
    assert client.patch(f"/api/admin/users/{bob.me['id']}", json={"is_active": False}).json()["ok"]
    assert bob.get("/api/auth/me").status_code == 401
    assert client.patch(f"/api/admin/users/{client.me['id']}", json={"is_admin": False}).status_code == 400


def test_ssrf_guard(make_client):
    c = make_client()
    for url in ("http://127.0.0.1:8000/x", "http://localhost/x", "http://169.254.169.254/latest", "http://10.0.0.5/hook"):
        r = c.post("/api/channels", json={"kind": "webhook", "name": "w", "config": {"url": url}})
        assert r.status_code == 400, url


# ------------------------------------------------------------------------------- browser extension


def _pair(app, c):
    code = c.post("/api/extension/pairing-code").json()["code"]
    ext = new_client(app, register=False)
    r = ext.post("/api/ext/pair", json={"code": code, "browser": "firefox", "version": "0.1.0"})
    assert r.status_code == 200, r.text
    ext.headers["Authorization"] = f"Bearer {r.json()['token']}"
    # a code works only once
    assert new_client(app, register=False).post("/api/ext/pair", json={"code": code}).status_code == 400
    return ext


def test_extension_flow(app, make_client):
    c = make_client()
    prof = c.post("/api/profiles", json=SEARCH).json()
    _ingest(_flat("888003", title="Studio for the extension"))
    listing = c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"][0]
    draft = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()

    # no extension yet: sending is refused with a clear message
    r = c.post(f"/api/applications/{draft['id']}/send", json={})
    assert r.status_code == 400 and "extension" in r.json()["detail"]

    ext = _pair(app, c)
    assert c.get("/api/extension/devices").json()[0]["meta"]["browser"] == "firefox"
    assert c.get("/api/status").json()["extension"]["paired"] is True
    # the dashboard session can't impersonate the extension
    assert c.get("/api/ext/poll").status_code == 401

    queued = c.post(f"/api/applications/{draft['id']}/send", json={}).json()
    assert queued["status"] == "queued"
    poll = ext.get("/api/ext/poll").json()
    assert [j["id"] for j in poll["jobs"]] == [draft["id"]]
    job = poll["jobs"][0]
    assert job["listing"]["url"].startswith("https://www.pap.fr/") and job["message"]
    assert poll["platforms"]["pap"]["login_url"]

    # another user's extension can't touch this job
    other_ext = _pair(app, make_client())
    assert other_ext.post(f"/api/ext/jobs/{draft['id']}/claim").status_code == 409
    assert other_ext.post(f"/api/ext/jobs/{draft['id']}/result", json={"status": "sent"}).status_code == 404

    assert ext.post(f"/api/ext/jobs/{draft['id']}/claim").status_code == 200
    assert ext.post(f"/api/ext/jobs/{draft['id']}/claim").status_code == 409  # claimed once only
    assert c.post(f"/api/applications/{draft['id']}/cancel").status_code == 409  # too late

    # captcha: the user is asked to solve it in the tab, then the job continues
    ext.post(f"/api/ext/jobs/{draft['id']}/progress", json={"status": "captcha", "detail": "DataDome"})
    app_state = c.get("/api/applications").json()
    mine = next(a for a in app_state if a["id"] == draft["id"])
    assert mine["status"] == "needs_user"
    ext.post(f"/api/ext/jobs/{draft['id']}/progress", json={"status": "working", "detail": "filling the form"})
    r = ext.post(f"/api/ext/jobs/{draft['id']}/result", json={"status": "sent", "detail": "Message sent.", "logged_in": True})
    assert r.json()["status"] == "sent"
    conns = {x["platform"]: x for x in c.get("/api/extension/connections").json()}
    assert conns["pap"]["status"] == "connected"

    # revoking the device kills its token
    dev = c.get("/api/extension/devices").json()[0]
    c.delete(f"/api/extension/devices/{dev['id']}")
    assert ext.get("/api/ext/poll").status_code == 401


def test_logged_out_notification(app, make_client):
    from rent.worker import dispatch_once

    c = make_client()
    ext = _pair(app, c)
    ext.post("/api/ext/connections", json=[{"platform": "leboncoin", "status": "connected", "account_label": "Sam"}])
    ext.post("/api/ext/connections", json=[{"platform": "leboncoin", "status": "logged_out"}])
    for _ in range(2):
        asyncio.run(dispatch_once())
    titles = [n["title"] for n in c.get("/api/notifications").json()]
    assert any("Logged out of Leboncoin" in t for t in titles)
    assert {x["platform"]: x for x in c.get("/api/extension/connections").json()}["leboncoin"]["status"] == "logged_out"


# ------------------------------------------------------------------------------- crawl once, match many


def test_crawl_plan_is_shared(make_client):
    from rent.worker import build_queries

    users = [make_client() for _ in range(4)]
    for i, u in enumerate(users):
        u.post("/api/profiles", json={**SEARCH, "name": f"plan {i}", "sources": ["leboncoin"], "max_rent": 700 + 100 * i,
                                      "postal_codes": [f"7501{i}"]})
    users[0].post("/api/profiles", json={**SEARCH, "name": "coloc", "kind": "room_in_coloc", "max_rent": 600,
                                         "sources": ["leboncoin"]})
    users[1].post("/api/profiles", json={**SEARCH, "name": "custom", "sources": ["leboncoin"],
                                         "source_overrides": {"leboncoin": {"url": "https://www.leboncoin.fr/recherche?x=1"}}})
    with session_scope() as db:
        queries = build_queries(db, "leboncoin")
    rent_q = [q for q in queries if q.kind == "solo_apartment" and not q.override]
    coloc_q = [q for q in queries if q.kind == "room_in_coloc"]
    custom_q = [q for q in queries if q.override]
    assert len(rent_q) == 1 and len(coloc_q) == 1 and len(custom_q) == 1
    q = rent_q[0]
    assert {"75010", "75011", "75012", "75013"} <= set(q.postal_codes)
    assert q.max_rent >= 1000  # the widest budget; each user's own limit is applied when matching
    assert len(q.profile_ids) >= 4


# ------------------------------------------------------------------------------- local edition


def test_local_mode_needs_no_login(app, monkeypatch):
    from rent.config import get_settings

    monkeypatch.setattr(get_settings(), "mode", "local")
    c = new_client(app, register=False)
    me = c.get("/api/auth/me").json()
    assert me["email"] == "local@localhost" and me["local"] is True
    assert c.get("/api/profiles").status_code == 200
    # still protected against other websites posting to localhost
    from fastapi.testclient import TestClient

    assert TestClient(app).post("/api/profiles", json=SEARCH).status_code == 403
    assert c.post("/api/auth/register", json={"email": "x@example.com", "password": PASSWORD}).status_code == 400


@pytest.mark.parametrize("path", ["/api/admin/overview", "/api/extension/devices", "/api/settings", "/api/status"])
def test_endpoints_require_login(app, path):
    assert new_client(app, register=False).get(path).status_code == 401


def test_result_survives_concurrent_reports(app, make_client):
    """The extension reports the login status and the result at the same moment: both must land
    (SQLite used to answer 'database is locked' to one of them, leaving the job 'sending…')."""
    import threading

    from rent.db import session_scope
    from rent.models import Application

    c = make_client()
    prof = c.post("/api/profiles", json=SEARCH).json()
    _ingest(_flat("888010", title="Race studio"))
    listing = c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"][0]
    draft = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    ext = _pair(app, c)
    for attempt in range(6):
        with session_scope() as db:
            a = db.get(Application, draft["id"])
            a.status, a.device_id = "in_progress", None
        out = {}
        threads = [
            threading.Thread(target=lambda: out.__setitem__("conn", ext.post("/api/ext/connections", json=[{"platform": "pap", "status": "connected"}]))),
            threading.Thread(target=lambda: out.__setitem__("res", ext.post(f"/api/ext/jobs/{draft['id']}/result", json={"status": "sent", "logged_in": True}))),
        ]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert out["res"].status_code == 200 and out["conn"].status_code == 200, (attempt, out["res"].text, out["conn"].text)
    assert c.get(f"/api/applications/{draft['id']}").json()["status"] == "sent"


def test_late_result_settles_uncertain(app, make_client):
    from rent.db import session_scope
    from rent.models import Application

    c = make_client()
    prof = c.post("/api/profiles", json=SEARCH).json()
    _ingest(_flat("888011", title="Late studio"))
    listing = c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"][0]
    draft = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    ext = _pair(app, c)
    c.post(f"/api/applications/{draft['id']}/send", json={})
    assert ext.post(f"/api/ext/jobs/{draft['id']}/claim").status_code == 200
    with session_scope() as db:  # the server gave up waiting (20 min)
        db.get(Application, draft["id"]).status = "uncertain"
    r = ext.post(f"/api/ext/jobs/{draft['id']}/result", json={"status": "sent", "detail": "Message sent."})
    assert r.status_code == 200 and r.json()["status"] == "sent"
    other = _pair(app, make_client())
    assert other.post(f"/api/ext/jobs/{draft['id']}/result", json={"status": "failed"}).status_code == 404


def test_auto_apply_scam_check_can_be_off(app, make_client):
    from rent.apply.applier import policy_check
    from rent.models import Application, Listing, SearchProfile

    c = make_client()
    prof = c.post("/api/profiles", json={**SEARCH, "apply_modes": {"pap": "auto"}, "confirm_auto": True}).json()
    _ingest(_flat("888012", title="Suspicious studio"))
    listing = c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"][0]
    draft = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    with session_scope() as db:
        db.get(Listing, listing["id"]).scam_score = 90

    def reason():
        with session_scope() as db:
            return policy_check(db, db.get(Application, draft["id"]), db.get(Listing, listing["id"]), db.get(SearchProfile, prof["id"]))

    assert "extension" in reason()  # nothing paired yet
    _pair(app, c)
    assert "scam score 90" in reason()  # checked by default
    c.patch("/api/settings", json={"values": {"auto_apply_scam_check": False}})
    assert reason() is None  # the user chose to auto-send without the scam check


# ------------------------------------------------------------------------------- auto-send catch-up


def _age(listing_id, minutes, published=None):
    from datetime import timedelta

    from rent.db import utcnow
    from rent.models import Listing

    with session_scope() as db:
        listing = db.get(Listing, listing_id)
        listing.first_seen_at = utcnow() - timedelta(minutes=minutes)
        if published is not None:
            listing.published_at = utcnow() - timedelta(minutes=published)


def _armed_ago(profile_id, minutes):
    """Pretend the search was put on Auto some time ago (Auto only covers what arrived after it was armed)."""
    from datetime import timedelta

    from rent.db import utcnow
    from rent.models import SearchProfile

    with session_scope() as db:
        db.get(SearchProfile, profile_id).auto_armed_at = utcnow() - timedelta(minutes=minutes)


def _by_title(c, profile_id, title):
    items = c.get("/api/listings", params={"profile_id": profile_id, "limit": 200}).json()["items"]
    hit = next((i["id"] for i in items if i["title"] == title), None)
    return hit


def _apps(c):
    return {a["listing_id"]: a for a in c.get("/api/applications").json()}


def test_catch_up_after_pause_and_after_switching_auto_on(app, make_client):
    from rent.worker import catch_up_once, dispatch_once

    c = make_client()
    _pair(app, c)
    c.patch("/api/settings", json={"values": {"sending_paused": True}})
    auto = c.post("/api/profiles", json={**SEARCH, "name": "auto", "apply_modes": {"pap": "auto"}, "confirm_auto": True}).json()
    _ingest(_flat("889001", title="Arrived while paused", price=640, surface=31))
    for _ in range(20):  # every test's 75011 search matches it: drain everything, not 3 rounds of 50
        if not asyncio.run(dispatch_once(limit=200)):
            break
    lid = _by_title(c, auto["id"], "Arrived while paused")
    assert _apps(c)[lid]["status"] == "draft"  # held: sending was paused
    _age(lid, 120)  # two hours later...
    _armed_ago(auto["id"], 180)

    asyncio.run(catch_up_once())
    assert _apps(c)[lid]["status"] == "draft"  # still paused: nothing moves
    c.patch("/api/settings", json={"values": {"sending_paused": False}})
    asyncio.run(catch_up_once())
    a = _apps(c)[lid]
    assert a["status"] == "queued" and "catch-up" in a["history"][-1]["note"]
    asyncio.run(dispatch_once())  # deliver the notification
    assert any("Catching up" in n["title"] for n in c.get("/api/notifications").json())

    # a search that was on Alert when the listing came, switched to Auto later
    later = c.post("/api/profiles", json={**SEARCH, "name": "later", "postal_codes": ["75012"], "apply_modes": {"pap": "off"}}).json()
    _ingest(_flat("889002", title="Alert only at first", postal_code="75012", price=655, surface=36,
                  url="https://www.pap.fr/annonces/appartement-paris-12e-75012-r889002"))
    lid2 = _by_title(c, later["id"], "Alert only at first")
    _age(lid2, 60)
    asyncio.run(catch_up_once())
    assert lid2 not in _apps(c)
    body = {k: v for k, v in later.items() if k not in ("id", "stats")}
    # switching to Auto needs an explicit confirmation, and Auto starts from now: nothing already seen goes out
    assert c.put(f"/api/profiles/{later['id']}", json={**body, "apply_modes": {"pap": "auto"}}).status_code == 409
    assert c.get(f"/api/profiles/{later['id']}").json()["apply_modes"] == {"pap": "off"}
    armed = c.put(f"/api/profiles/{later['id']}", json={**body, "apply_modes": {"pap": "auto"}, "confirm_auto": True})
    assert armed.status_code == 200 and armed.json()["auto_armed_at"]
    asyncio.run(catch_up_once())
    assert lid2 not in _apps(c)
    # ...unless the user ticked it in the preview
    assert c.put(f"/api/profiles/{later['id']}", json=body).status_code == 200
    preview = c.post(f"/api/profiles/preview?profile_id={later['id']}", json={**body, "apply_modes": {"pap": "auto"}}).json()
    assert preview["needs_confirm"] and lid2 in [i["id"] for i in preview["catch_up"]]
    assert c.put(f"/api/profiles/{later['id']}", json={**body, "apply_modes": {"pap": "auto"}, "confirm_auto": True,
                                                         "catch_up_ids": [lid2]}).status_code == 200
    asyncio.run(catch_up_once())
    assert _apps(c)[lid2]["status"] == "queued"


def test_catch_up_skips_old_backlog_manual_and_respects_limits(app, make_client):
    from rent.models import Listing
    from rent.worker import catch_up_once

    c = make_client()
    _pair(app, c)
    prof = c.post("/api/profiles", json={**SEARCH, "name": "auto2", "postal_codes": ["75013"], "apply_modes": {"pap": "auto"}, "confirm_auto": True,
                                         "daily_apply_limit": 1}).json()
    ids = {}
    for sid, title in (("889101", "Too old"), ("889102", "Backlog"), ("889103", "Mine by hand"), ("889104", "Fresh A"), ("889105", "Fresh B")):
        _ingest(_flat(sid, title=title, postal_code="75013", url=f"https://www.pap.fr/annonces/appartement-paris-13e-75013-r{sid}",
                      published_at=None))
    for item in c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"]:
        ids[item["title"]] = item["id"]
    # nothing reached the regular path: pretend they came while Auto was off (drop their drafts)
    for a in c.get("/api/applications").json():
        c.delete(f"/api/applications/{a['id']}")
    _age(ids["Too old"], 60, published=10 * 60)  # posted 10 h ago
    _age(ids["Backlog"], 30)
    with session_scope() as db:
        db.get(Listing, ids["Backlog"]).extra = {"backlog": True}  # first import, no publication date
    for t in ("Mine by hand", "Fresh A", "Fresh B"):
        _age(ids[t], 30)
    c.post("/api/applications", json={"listing_id": ids["Mine by hand"]})  # a draft YOU started
    _armed_ago(prof["id"], 24 * 60)

    c.patch("/api/settings", json={"values": {"auto_apply_catchup_hours": 0}})
    asyncio.run(catch_up_once())
    assert all(a["status"] == "draft" for a in _apps(c).values())  # 0 = off
    c.patch("/api/settings", json={"values": {"auto_apply_catchup_hours": 6}})
    asyncio.run(catch_up_once())
    apps = _apps(c)
    assert ids["Too old"] not in apps and ids["Backlog"] not in apps
    assert apps[ids["Mine by hand"]]["status"] == "draft"
    fresh = [apps.get(ids["Fresh A"]), apps.get(ids["Fresh B"])]
    assert sorted(a["status"] if a else None for a in fresh if a) in (["draft", "queued"], ["queued"])  # daily limit 1
    assert sum(1 for a in fresh if a and a["status"] == "queued") == 1


def test_a_listing_imported_silently_is_never_sent_by_auto_even_when_recent(app, make_client):
    """22/11: the Leboncoin catch-up imported missed listings silently; those published in the last 24 h (the user's
    catch-up window) were queued by the catch-up 30 s after the restart, because only an UNDATED backlog listing
    counted as old. A listing found late is the user's decision, whatever its date."""
    from rent.worker import catch_up_once, dispatch_once

    c = make_client()
    _pair(app, c)
    prof = c.post("/api/profiles", json={**SEARCH, "name": "auto-silent", "sources": ["leboncoin"], "postal_codes": ["75014"],
                                         "apply_modes": {"leboncoin": "auto"}, "confirm_auto": True}).json()
    _armed_ago(prof["id"], 4 * 24 * 60)  # armed days ago, like the user's searches
    c.patch("/api/settings", json={"values": {"auto_apply_catchup_hours": 24}})
    item = _flat("889301", source="leboncoin", url="https://www.leboncoin.fr/ad/locations/889301", title="Found late",
                 postal_code="75014", price=777, surface=47, published_at=datetime.now(timezone.utc) - timedelta(hours=1))
    async def silent():
        with session_scope() as db:
            await ingest(db, [item], via="poll", silent=True)

    asyncio.run(silent())
    lid = _by_title(c, prof["id"], "Found late")
    assert lid is not None  # in the feed...
    _age(lid, 10, published=60)
    for _ in range(3):
        asyncio.run(dispatch_once())
    asyncio.run(catch_up_once())
    assert lid not in _apps(c)  # ...but nothing goes out by itself

    # unless the user ticks it when arming
    body = {k: v for k, v in c.get(f"/api/profiles/{prof['id']}").json().items() if k not in ("id", "stats")}
    assert c.put(f"/api/profiles/{prof['id']}", json={**body, "apply_modes": {"leboncoin": "assisted"}}).status_code == 200
    assert c.put(f"/api/profiles/{prof['id']}", json={**body, "apply_modes": {"leboncoin": "auto"}, "confirm_auto": True,
                                                      "catch_up_ids": [lid]}).status_code == 200
    asyncio.run(catch_up_once())
    assert _apps(c)[lid]["status"] == "queued"


def test_one_job_per_platform_in_parallel(app, make_client):
    """The extension gets the oldest waiting job of each platform: Leboncoin and PAP go out side by side."""
    c = make_client()
    ext = _pair(app, c)
    lbc = c.post("/api/profiles", json={**SEARCH, "name": "lbc-par", "sources": ["leboncoin"], "postal_codes": ["75019"]}).json()
    pap = c.post("/api/profiles", json={**SEARCH, "name": "pap-par", "postal_codes": ["75019"]}).json()
    items = [
        _flat("990001", source="leboncoin", url="https://www.leboncoin.fr/ad/locations/990001", title="LBC one", postal_code="75019", price=701, surface=41),
        _flat("990002", source="leboncoin", url="https://www.leboncoin.fr/ad/locations/990002", title="LBC two", postal_code="75019", price=733, surface=52),
        _flat("990003", title="PAP one", postal_code="75019", url="https://www.pap.fr/annonces/x-r990003", price=764, surface=63),
    ]
    _ingest(*items)
    ids = {}
    for prof in (lbc, pap):
        for i in c.get("/api/listings", params={"profile_id": prof["id"], "limit": 200}).json()["items"]:
            if i["title"] in ("LBC one", "LBC two", "PAP one"):
                ids[i["title"]] = (i["id"], prof["id"])
    queued = []
    for title in ("LBC one", "LBC two", "PAP one"):
        lid, pid = ids[title]
        a = c.post("/api/applications", json={"listing_id": lid, "profile_id": pid}).json()
        assert c.post(f"/api/applications/{a['id']}/send", json={}).json()["status"] == "queued"
        queued.append(a["id"])
    jobs = ext.get("/api/ext/poll").json()["jobs"]
    assert sorted(j["platform"] for j in jobs) == ["leboncoin", "pap"]
    assert {j["id"] for j in jobs} == {queued[0], queued[2]}  # the oldest Leboncoin one + the PAP one
