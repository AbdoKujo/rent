"""Shorter versions of a template, chosen to fit the platform's message box (regle.md §4, 18/11)."""

import pytest

from rent.apply import versions
from rent.db import session_scope
from rent.models import AppSetting
from tests.test_multiuser import SEARCH, _flat, _ingest, _pair

# no placeholder: the filled text is the text (line breaks count 2 for the box)
FULL = "Bonjour,\n\n" + "Je suis étudiant à Paris et votre studio m'intéresse beaucoup. " * 21 + "\n\nBien cordialement,\nSam"
V1000 = "Bonjour,\n\n" + "Étudiant à Paris, votre studio m'intéresse. " * 19 + "\n\nCordialement,\nSam"
V600 = "Bonjour,\n\nÉtudiant à Paris, garant Visale, dossier complet. Disponible pour visiter.\n\nSam"


@pytest.fixture(autouse=True)
def fresh_limits(app):
    """Learned limits are shared by everyone: each test starts from the measured ones only."""
    def clear():
        with session_scope() as db:
            row = db.get(AppSetting, "platform_limits")
            if row is not None:
                db.delete(row)
    clear()
    yield
    clear()


def _template(c, *extra, name="Long"):
    vs = [{"name": "1000", "body": V1000}, *extra]
    r = c.post("/api/templates", json={"name": name, "kind": "solo_apartment", "body": FULL, "versions": vs,
                                       "ai_personalize": False})
    assert r.status_code == 200, r.text
    return r.json()


def _draft(c, template_id, sid, source="pap"):
    k = int(sid) % 1000  # far apart: close prices and surfaces would be folded as duplicates (across tests too)
    # 75017: no other test ingests there (a flat in the same postcode at a close price and surface is a duplicate)
    search = {**SEARCH, "name": f"s{sid}", "sources": [source], "apply_modes": {source: "assisted"}, "template_id": template_id,
              "postal_codes": ["75017"]}
    prof = c.post("/api/profiles", json=search).json()
    url = (f"https://www.leboncoin.fr/ad/locations/{sid}" if source == "leboncoin"
           else f"https://www.pap.fr/annonces/appartement-paris-17e-75017-r{sid}")
    _ingest(_flat(sid, source=source, title=f"Studio versions {sid}", price=400 + (k * 37) % 480, surface=15 + (k * 13) % 45,
                  description=f"Annonce {sid} : studio au calme, cuisine équipée.", postal_code="75017", url=url))
    listing = next(i for i in c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"]
                   if i["title"] == f"Studio versions {sid}")
    r = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]})
    assert r.status_code == 200, r.text
    return r.json()


def test_weight_and_best_fit():
    assert versions.weight("ab\ncd") == 6 and versions.weight("a\r\nb") == 4  # a line break counts 2
    assert versions.weight("😀") == 2  # like the browser's maxlength (UTF-16)
    full = {"version": "full", "name": "Full", "platforms": [], "text": "x" * 1200, "weight": 1200}
    long_ = {"version": "a1b2c3d4", "name": "1000", "platforms": [], "text": "x" * 990, "weight": 990}
    short = {"version": "e5f6a7b8", "name": "600", "platforms": [], "text": "x" * 590, "weight": 590}
    lbc = {"version": "c9d0e1f2", "name": "lbc", "platforms": ["leboncoin"], "text": "x" * 400, "weight": 400}
    opts = [full, long_, short, lbc]
    assert versions.best_fit(opts, "lacartedescolocs", None) is full  # no limit: the full text
    assert versions.best_fit(opts, "pap", 1000) is long_  # the longest that fits
    assert versions.best_fit(opts, "pap", 600) is short
    assert versions.best_fit(opts, "pap", 500) is None  # reserved for Leboncoin: never on PAP
    assert versions.best_fit(opts, "leboncoin", None) is lbc  # reserved for this platform: first, even when the full fits
    assert versions.best_fit([full, long_], "leboncoin", 1000) is long_


def test_template_versions_are_cleaned(make_client):
    c = make_client()
    t = _template(c, {"name": "", "body": V600, "platforms": ["pap", "crous", "nowhere"]}, {"name": "empty", "body": "  "})
    assert [v["name"] for v in t["versions"]] == ["1000", "Short 2"]  # empty body dropped, a name given
    assert t["versions"][1]["platforms"] == ["pap"]  # Crous takes no message, unknown platforms dropped
    ids = [v["id"] for v in t["versions"]]
    assert all(len(i) == 8 for i in ids) and "full" not in ids
    again = c.put(f"/api/templates/{t['id']}", json={**t, "versions": t["versions"]}).json()
    assert [v["id"] for v in again["versions"]] == ids  # ids kept (stats per version)
    limits = {p["name"]: p for p in c.get("/api/templates/limits").json()["platforms"]}
    assert limits["pap"]["limit"] == 1000 and limits["pap"]["source"] == "known"
    assert "crous" not in limits and limits["leboncoin"]["limit"] is None


def test_draft_job_and_result(app, make_client):
    c = make_client()
    t = _template(c, {"name": "600", "body": V600})
    v1000, v600 = (v["id"] for v in t["versions"])
    # PAP takes 1 000 characters: the draft is the 1000 version, with its count
    pap = _draft(c, t["id"], "990101")
    assert pap["version"] == v1000 and pap["message"] == V1000
    assert pap["length"] == {"weight": versions.weight(V1000), "limit": 1000, "over": False, "platform_label": "PAP"}
    # Leboncoin: no limit known, the full text
    lbc = _draft(c, t["id"], "990102", source="leboncoin")
    assert lbc["version"] == "full" and lbc["message"] == FULL and lbc["length"]["limit"] is None

    # the drawer's switch: what exists, what fits
    vs = c.get(f"/api/applications/{pap['id']}/versions").json()
    assert vs["best"] == v1000 and {o["version"]: o["fits"] for o in vs["options"]} == {"full": False, v1000: True, v600: True}
    switched = c.post(f"/api/applications/{pap['id']}/version", json={"version": v600}).json()
    assert switched["message"] == V600 and switched["version"] == v600

    ext = _pair(app, c)
    assert c.post(f"/api/applications/{pap['id']}/send", json={}).status_code == 200
    job = ext.post(f"/api/ext/jobs/{pap['id']}/claim").json()
    assert job["limit"] == 1000 and job["version"] == v600
    assert [o["version"] for o in job["options"]] == [v600, "full", v1000]  # the one you picked first, then the others
    # the browser put the 1000 one (it read a box of 1 000 on the page): the application shows what went out
    r = ext.post(f"/api/ext/jobs/{pap['id']}/result", json={"status": "sent", "logged_in": True, "version": v1000,
                                                             "text": V1000, "limit": 1000, "limit_source": "page"})
    assert r.json()["status"] == "sent"
    sent = c.get(f"/api/applications/{pap['id']}").json()
    assert sent["message"] == V1000 and sent["version"] == v1000
    conv = next(x for x in c.get("/api/conversations", params={"all": True}).json() if x["application_id"] == pap["id"])
    first = c.get(f"/api/conversations/{conv['id']}").json()["messages"][0]
    assert first["direction"] == "out" and first["body"].startswith("Bonjour")  # recognised as ours when read back
    stats = next(x for x in c.get("/api/templates").json() if x["id"] == t["id"])["stats"]
    assert stats == {v1000: {"sent": 1, "replies": 0}}


def test_your_own_text_is_never_replaced(app, make_client):
    c = make_client()
    t = _template(c)
    d = _draft(c, t["id"], "990201")
    mine = "Bonjour, " + "je suis très motivé par votre logement. " * 30
    p = c.patch(f"/api/applications/{d['id']}", json={"message": mine}).json()
    assert p["version"] == "edited" and p["length"]["over"]
    _pair(app, c)
    r = c.post(f"/api/applications/{d['id']}/send", json={})
    assert r.status_code == 400 and "Too long for PAP" in r.json()["detail"] and "1,000" in r.json()["detail"]
    assert c.get(f"/api/applications/{d['id']}").json()["message"] == mine  # not swapped for a template version
    check = c.get(f"/api/applications/{d['id']}/check").json()
    assert not check["allowed"] and "too long for PAP" in check["reason"]  # Auto would hold it too
    # back to a template version: it's a version again
    back = c.patch(f"/api/applications/{d['id']}", json={"message": V1000}).json()
    assert back["version"] == t["versions"][0]["id"]


def test_too_long_on_the_page_then_a_version_fits(app, make_client):
    from rent.worker import dispatch_once
    import asyncio

    c = make_client()
    t = _template(c)  # the 1000 version fits what's known, but this page takes only 500
    d = _draft(c, t["id"], "990301")
    ext = _pair(app, c)
    c.post(f"/api/applications/{d['id']}/send", json={})
    ext.post(f"/api/ext/jobs/{d['id']}/claim")
    r = ext.post(f"/api/ext/jobs/{d['id']}/result", json={
        "status": "failed", "reason": "too_long", "limit": 500, "limit_source": "page", "logged_in": True,
        "detail": "Too long for PAP (1,000 / 500 characters) and no shorter version fits. Nothing was sent."})
    assert r.json()["status"] == "failed"
    failed = c.get(f"/api/applications/{d['id']}").json()
    assert failed["result"]["too_long"] and failed["length"]["limit"] == 500  # learned for everyone
    assert c.get("/api/applications/too-long").json() == []  # nothing fits yet
    for _ in range(3):
        asyncio.run(dispatch_once(limit=200))
    assert any(n["title"].startswith("✂ Too long for PAP") for n in c.get("/api/notifications").json())

    # a version that fits: rent offers to send it again (nothing reached them)
    t2 = c.put(f"/api/templates/{t['id']}", json={**t, "versions": [*t["versions"], {"name": "450", "body": V600}]}).json()
    offer = c.get("/api/applications/too-long").json()
    assert [(o["id"], o["version"]) for o in offer] == [(d["id"], "450")]
    assert c.post("/api/applications/resend-fitting", json={"ids": [d["id"]]}).json() == {"queued": 1}
    again = c.get(f"/api/applications/{d['id']}").json()
    assert again["status"] == "queued" and again["message"] == V600 and again["version"] == t2["versions"][1]["id"]


def test_uncertain_and_too_long_send_the_short_version(app, make_client):
    c = make_client()
    r = c.post("/api/templates", json={"name": "No short", "kind": "solo_apartment", "body": FULL, "ai_personalize": False})
    t = r.json()
    d = _draft(c, t["id"], "990401")
    assert d["version"] == "full" and d["length"]["over"]  # nothing fits PAP yet
    _pair(app, c)
    assert c.post(f"/api/applications/{d['id']}/send", json={}).status_code == 400  # never sent too long
    # sent before this existed: "uncertain" at 1 400 characters (PAP answered "Ce message est trop long.")
    c.patch(f"/api/applications/{d['id']}", json={"status": "uncertain"})
    u = c.get(f"/api/applications/{d['id']}").json()
    assert u["length"]["over"] and u["fitting_version"] is None
    assert c.post(f"/api/applications/{d['id']}/resend-short").status_code == 400  # no version fits: says so
    c.put(f"/api/templates/{t['id']}", json={**t, "versions": [{"name": "1000", "body": V1000}]})
    u = c.get(f"/api/applications/{d['id']}").json()
    assert u["fitting_version"] == "1000"
    r = c.post(f"/api/applications/{d['id']}/resend-short")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "queued" and out["message"] == V1000
    assert "“1000” version (your click)" in out["history"][-1]["note"]
    # an uncertain one that fitted is never re-sent (we don't know what they got)
    ok = _draft(c, t["id"], "990402")
    c.patch(f"/api/applications/{ok['id']}", json={"status": "uncertain"})
    assert c.post(f"/api/applications/{ok['id']}/resend-short").status_code == 409


def test_drafts_follow_the_template(make_client):
    c = make_client()
    r = c.post("/api/templates", json={"name": "Grows", "kind": "solo_apartment", "body": FULL, "ai_personalize": False})
    t = r.json()
    d = _draft(c, t["id"], "990501")
    assert d["length"]["over"]
    # a version that fits is added: the draft takes it
    t = c.put(f"/api/templates/{t['id']}", json={**t, "versions": [{"name": "1000", "body": V1000}]}).json()
    assert c.get(f"/api/applications/{d['id']}").json()["message"] == V1000
    # that version's text changes: the draft follows
    t = c.put(f"/api/templates/{t['id']}", json={**t, "versions": [{**t["versions"][0], "body": V600}]}).json()
    assert c.get(f"/api/applications/{d['id']}").json()["message"] == V600
    # your own text: never touched
    c.patch(f"/api/applications/{d['id']}", json={"message": "Mon texte à moi."})
    c.put(f"/api/templates/{t['id']}", json={**t, "versions": []})
    assert c.get(f"/api/applications/{d['id']}").json()["message"] == "Mon texte à moi."


def test_preview_per_platform(make_client):
    c = make_client()
    t = _template(c)
    d = _draft(c, t["id"], "990601")
    r = c.post(f"/api/templates/{t['id']}/preview", json={
        "listing_id": d["listing_id"], "body": FULL,
        "versions": [*t["versions"], {"name": "lbc", "body": V600, "platforms": ["leboncoin"]}]}).json()
    picks = {p["platform"]: p["name"] for p in r["platforms"]}
    assert picks["pap"] == "1000" and picks["leboncoin"] == "lbc" and picks["lacartedescolocs"] == "Full"
    assert [v["name"] for v in r["versions"]] == ["Full", "1000", "lbc"]


def test_ai_is_told_the_limit_and_too_long_falls_back(monkeypatch, make_client):
    import rent.ai as ai_pkg
    from rent.ai.draft import Draft

    seen = {}

    async def fake_draft(**kw):
        seen.update(kw)
        return Draft(subject="Candidature", message="x" * 1500, missing_facts=[])

    monkeypatch.setattr(ai_pkg, "ai_configured", lambda user_id=None: True)
    monkeypatch.setattr(ai_pkg, "draft_message", fake_draft)
    c = make_client()
    r = c.post("/api/templates", json={"name": "AI", "kind": "solo_apartment", "body": FULL, "ai_personalize": True,
                                       "versions": [{"name": "1000", "body": V1000}]})
    d = _draft(c, r.json()["id"], "990701")
    assert seen["max_chars"] == 1000
    assert not d["ai_generated"] and d["message"] == V1000  # the AI text didn't fit: your version, without AI
    assert "too long for PAP" in d["result"]["note"]


def test_shorten_with_ai(monkeypatch, make_client):
    import rent.ai.draft as draft_mod

    async def fake_structured(**kw):
        assert "at most 300 characters" in kw["user"].lower() or "maximum: 300" in kw["user"].lower()
        return draft_mod.Shortened(text="Bonjour,\n\nJe suis {first_name}.\nMon revenu : {salaire_mensuel}\n\n" + "y" * 400)

    monkeypatch.setattr(draft_mod, "structured", fake_structured)
    c = make_client()
    t = c.post("/api/templates", json={"name": "S", "body": "Bonjour,\n\nJe suis {first_name}, étudiant.\n" + "z" * 600}).json()
    r = c.post(f"/api/templates/{t['id']}/shorten", json={"body": t["body"], "limit": 300})
    assert r.status_code == 200, r.text
    out = r.json()
    assert "{salaire_mensuel}" not in out["text"] and "{first_name}" in out["text"]  # invented placeholder removed
    assert any("invented" in w for w in out["warnings"]) and any("Still" in w for w in out["warnings"])
    assert out["weight"] == versions.weight(out["text"])


def test_reply_too_long(app, make_client):
    from tests.test_conversations import _sent_application

    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/versions-1"
    ext, application, _listing = _sent_application(app, c, "990801", "Studio réponses longues", thread)
    ext.post("/api/ext/threads", json={"platform": "leboncoin", "url": thread, "messages": [
        {"direction": "out", "body": application["message"]}, {"direction": "in", "body": "Bonjour, toujours intéressé ?"}]})
    conv = c.get("/api/conversations").json()[0]
    m = c.post(f"/api/conversations/{conv['id']}/messages", json={"body": "Oui ! " + "Je suis toujours là. " * 10}).json()
    poll = ext.get("/api/ext/poll").json()
    assert next(x for x in poll["replies"] if x["id"] == m["id"])["limit"] is None
    ext.post(f"/api/ext/replies/{m['id']}/claim")
    r = ext.post(f"/api/ext/replies/{m['id']}/result", json={
        "status": "failed", "reason": "too_long", "limit": 150, "limit_source": "page",
        "detail": "Too long for Leboncoin (218 / 150 characters): shorten it and send it again. Nothing was sent."})
    assert r.json()["status"] == "failed"
    # learned: the next reply that doesn't fit is refused right away, with the numbers
    r = c.post(f"/api/conversations/{conv['id']}/messages", json={"body": "Oui ! " + "Je suis toujours là. " * 10})
    assert r.status_code == 400 and "Too long for Leboncoin" in r.json()["detail"] and "/ 150 characters" in r.json()["detail"]
    assert c.post(f"/api/conversations/{conv['id']}/messages", json={"body": "Oui, toujours !"}).status_code == 200
