"""The same flat on two platforms (regle.md section 3, 24/11).

24/11: PAP r466300211 (a 14 m² studio, 730 €, rue de la Fontaine au Roi, 11e) was crawled within minutes, matched the
user's Auto search with a score of 61, and was never shown, alerted nor sent: rent had folded it into a Leboncoin
studio of boulevard Voltaire seen two weeks before (14 m², 750 €, 11e) whose application had failed. Same postcode,
rent within 3 % and surface within 1 m² was the whole test; 152 of the 236 folded listings were other flats.
"""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select

from rent.db import session_scope, utcnow
from rent.models import Application, Listing
from rent.pipeline import dedup
from tests.test_multiuser import SEARCH, _armed_ago, _flat, _ingest, _pair
from tests.test_preferences import _dispatch

# the real texts of the two flats (24/11), the PAP one as its card gives it: cut, ending on "..."
VOLTAIRE = ("Je propose en location ce studio meublé de 14 m² situé au 6ème étage sans ascenseur dans un immeuble "
            "Haussmannien boulevard Voltaire avec gardienne et digicode.\nCe bien offre un espace compact et fonctionnel "
            "il comprend une pièce principale avec une kitchenette équipée et une salle de bain avec toilettes.")
FONTAINE = ("Studio meublé situé dans un bel immeuble ancien des années 1930, rue de la Fontaine au Roi à équidistance "
            "(400m) des métros Parmentier (L3) et Goncourt (L2 + L11). En très bon état, muni d'un canapé...")
# one flat posted twice: Leboncoin adds its own first line, PAP's card cuts the text
COPIED = ("Au cœur du quartier Jourdain, studio meublé de 14 m² au 2e étage avec ascenseur d'un immeuble récent, "
          "pièce de vie lumineuse sur cour, cuisine équipée (plaques, four, réfrigérateur), salle d'eau avec WC. "
          "Libre le 1er décembre, idéal étudiant, garantie Visale acceptée. Visites en soirée et le week-end.")


def _l(description, extra=None):
    return SimpleNamespace(description=description, extra=extra or {})


def test_verdict_on_real_texts():
    assert dedup.verdict(_l(FONTAINE), _l(VOLTAIRE)) == dedup.DIFFERENT
    assert dedup.verdict(_l(COPIED[:170] + "..."), _l("Appartement de 14m2 " + COPIED)) == dedup.SAME
    # a text that says too little, or another language: can't tell
    assert dedup.verdict(_l("Meublé, indépendant, dans un immeuble"), _l(VOLTAIRE)) == dedup.MAYBE
    english = ("A fully furnished independent studio with its own private bathroom, in a building with rooftop access. "
               "Everything is included and ready, no furniture to buy, close to the metro and the shops.")
    french = ("Un studio indépendant entièrement meublé avec sa propre salle de bain privée, dans un immeuble avec accès "
              "au rooftop. Tout est inclus et prêt, rien à acheter, proche du métro et des commerces.")
    assert dedup.verdict(_l(english), _l(french)) == dedup.MAYBE
    # an operator's template for two colivings: the same words, another floor (24/11, La Carte des Colocs / Leboncoin)
    template = ("découvrez ce superbe coliving comprenant 5 chambres privatives, entièrement rénové et décoré avec soin, "
                "situé au {} avec ascenseur, cuisine équipée, salon commun, salle de sport et coworking inclus.")
    assert dedup.verdict(_l(template.format("13ème étage")), _l(template.format("1er étage"))) == dedup.MAYBE
    assert dedup.verdict(_l(template.format("3ème étage")), _l(template.format("3e étage"))) == dedup.SAME
    # floors: Leboncoin's own field, the ground floor, and never a surface after "dernier étage"
    assert dedup.floors("", {"floor": "Étage 6/6"}) == {6}
    assert dedup.floors("studio en rez-de-chaussée sur cour") == {0}
    assert dedup.floors("au dernier étage 45 m² lumineux") == set()
    # "à proximité" is French: "a" never counts as English
    pap_146 = ("Studio très clair Paris 15, secteur Vaugirard. Chauffage par radiateur à électrique à huile. Tous "
               "commerces et commodités à proximité, 5ème étage.")
    assert dedup.language(pap_146) != "en"


def _search(c, name, postcode, **kw):
    body = {**SEARCH, "name": name, "postal_codes": [postcode], "max_rent": 1000, "min_surface": 10,
            "sources": ["leboncoin", "pap"], "apply_modes": {"leboncoin": "auto", "pap": "auto"},
            "auto_min_score": 0, "notify_min_score": 0, "confirm_auto": True, **kw}
    prof = c.post("/api/profiles", json=body).json()
    _armed_ago(prof["id"], 2 * 24 * 60)  # armed two days ago, as the user's
    return prof


def _listing(source, source_id):
    with session_scope() as db:
        row = db.scalar(select(Listing).where(Listing.source == source, Listing.source_id == source_id))
        return {"id": row.id, "duplicate_of_id": row.duplicate_of_id, "extra": dict(row.extra or {})}


def _app_of(listing_id):
    with session_scope() as db:
        a = db.scalar(select(Application).where(Application.listing_id == listing_id))
        return None if a is None else {"id": a.id, "status": a.status, "key": a.idempotency_key, "user_id": a.user_id}


def _set_status(app_id, status, **result):
    with session_scope() as db:
        a = db.get(Application, app_id)
        a.status = status
        a.result = result
        if status == "sent":
            a.sent_at = utcnow()


def _seen_days_ago(listing_id, days):
    with session_scope() as db:
        db.get(Listing, listing_id).first_seen_at = utcnow() - timedelta(days=days)


def _lbc(source_id, postcode, price, surface, description, **kw):
    return _flat(source_id, source="leboncoin", url=f"https://www.leboncoin.fr/ad/locations/{source_id}",
                 title=f"Studio {surface} m² Paris", postal_code=postcode, price=price, surface=surface,
                 description=description, **kw)


def _pap(source_id, postcode, price, surface, description):
    return _flat(source_id, url=f"https://www.pap.fr/annonces/appartement-paris-75-{postcode}-r{source_id}",
                 title=f"Appartement Paris ({postcode})", postal_code=postcode, price=price, surface=surface,
                 description=description)


def test_another_flat_with_the_same_numbers_is_shown_alerted_and_sent(app, make_client):
    """The 24/11 case, end to end: it fails with the old rule (folded: not in the feed, no alert, no application)."""
    c = make_client()
    _pair(app, c)
    prof = _search(c, "studio 20e", "75020")
    _ingest(_lbc("3306601650", "75020", 750, 14, VOLTAIRE))
    _dispatch()
    voltaire = _listing("leboncoin", "3306601650")
    first = _app_of(voltaire["id"])
    assert first and first["status"] == "queued"
    _set_status(first["id"], "failed", detail="No contact button found (listing removed, or the page changed).")
    _seen_days_ago(voltaire["id"], 14)

    _ingest(_pap("466300211", "75020", 730, 14, FONTAINE))
    _dispatch()
    fontaine = _listing("pap", "466300211")
    assert fontaine["duplicate_of_id"] is None and not fontaine["extra"].get("maybe_same")
    feed = c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"]
    assert fontaine["id"] in [i["id"] for i in feed]
    assert any("466300211" in (n.get("url") or "") or "75020" in n["title"] for n in c.get("/api/notifications").json())
    sent = _app_of(fontaine["id"])
    assert sent and sent["status"] == "queued" and sent["key"] == f"u{sent['user_id']}:flat:{fontaine['id']}"
    # and the search box finds it by its link or its PAP number (24/11: 0 results for all three)
    for q in ("https://www.pap.fr/annonces/appartement-paris-75-75020-r466300211?utm=x", "r466300211", " 466300211 "):
        found = c.get("/api/listings", params={"q": q, "matched": "all", "limit": 1000}).json()["items"]
        assert [i["id"] for i in found] == [fontaine["id"]], q


def test_the_same_flat_twice_is_folded_and_applied_once(app, make_client):
    c = make_client()
    _pair(app, c)
    prof = _search(c, "studio 20e copy", "75020", max_rent=990)
    _ingest(_lbc("3306609001", "75020", 912, 21, "Appartement de 21m2 " + COPIED))
    _dispatch()
    _ingest(_pap("466309001", "75020", 899, 21, COPIED[:170] + "..."))
    _dispatch()
    lbc, pap = _listing("leboncoin", "3306609001"), _listing("pap", "466309001")
    assert pap["duplicate_of_id"] == lbc["id"]
    feed = [i["id"] for i in c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"]]
    assert lbc["id"] in feed and pap["id"] not in feed
    assert _app_of(lbc["id"])["status"] == "queued" and _app_of(pap["id"]) is None  # one application for the flat


def test_maybe_the_same_flat_is_never_sent_by_auto_after_the_other_one(app, make_client):
    from rent.worker import catch_up_once

    c = make_client()
    _pair(app, c)
    c.patch("/api/settings", json={"values": {"auto_apply_catchup_hours": 24}})
    prof = _search(c, "studio 9e", "75009")
    _ingest(_lbc("3306609101", "75009", 720, 15, VOLTAIRE.replace("boulevard Voltaire", "rue des Martyrs")))
    _dispatch()
    lbc = _listing("leboncoin", "3306609101")
    first = _app_of(lbc["id"])
    assert first["status"] == "queued"
    _set_status(first["id"], "sent")

    _ingest(_pap("466309101", "75009", 730, 15, "Studio meublé, libre de suite."))  # says too little to tell
    _dispatch()
    pap, lbc = _listing("pap", "466309101"), _listing("leboncoin", "3306609101")
    assert pap["duplicate_of_id"] is None
    assert pap["extra"]["maybe_same"] == [lbc["id"]] and lbc["extra"]["maybe_same"] == [pap["id"]]
    held = _app_of(pap["id"])
    assert held["status"] == "draft"  # Auto: a draft, never sent
    assert any("maybe the same flat" in (n.get("body") or "") for n in c.get("/api/notifications").json())
    with session_scope() as db:  # the catch-up, a few minutes later, doesn't send it either
        db.get(Listing, pap["id"]).first_seen_at = utcnow() - timedelta(minutes=10)
    asyncio.run(catch_up_once())
    assert _app_of(pap["id"])["status"] == "draft"
    shown = c.get(f"/api/listings/{pap['id']}").json()["maybe_same"]
    assert shown == [{"id": lbc["id"], "source": "leboncoin", "url": "https://www.leboncoin.fr/ad/locations/3306609101",
                      "title": "Studio 15 m² Paris", "application_status": "sent"}]

    # the other one was never reached (its application failed): nothing to hold, Auto sends
    _ingest(_lbc("3306609102", "75009", 880, 22, VOLTAIRE.replace("14 m²", "22 m²")))
    _dispatch()
    other = _listing("leboncoin", "3306609102")
    _set_status(_app_of(other["id"])["id"], "failed", detail="No contact button found")
    _ingest(_pap("466309102", "75009", 890, 22, "Studio meublé, libre de suite."))
    _dispatch()
    again = _listing("pap", "466309102")
    assert again["extra"]["maybe_same"] == [other["id"]] and _app_of(again["id"])["status"] == "queued"
    assert prof["id"] in [m["profile_id"] for m in c.get(f"/api/listings/{again['id']}").json()["matches"]]


def test_repair_unfolds_silently_and_keeps_one_application_per_flat(app, make_client):
    """Listings folded by the old rule: shown again, never alerted nor sent by Auto, even inside the catch-up window.
    Built as it was on 24/11: the PAP listing folded into a Leboncoin one whose application had failed, a search on
    Auto armed two days before, a 24 h catch-up. Without `backlog`, the catch-up queues the unfolded one at once."""
    from rent.pipeline.process import repair_duplicates
    from rent.worker import catch_up_once

    c = make_client()
    _pair(app, c)
    c.patch("/api/settings", json={"values": {"auto_apply_catchup_hours": 24}})
    # listings first, the search after: no alert event, as when the folded one's alert key was the other's
    _ingest(_lbc("3306609201", "75003", 755, 14, VOLTAIRE.replace("boulevard Voltaire", "rue de Turbigo")),
            _lbc("3306609202", "75003", 905, 23, "Appartement de 23m2 " + COPIED),
            _lbc("3306609203", "75003", 1705, 41, VOLTAIRE.replace("14 m²", "41 m²")))
    _ingest(_pap("466309201", "75003", 740, 14, FONTAINE),
            _pap("466309202", "75003", 899, 23, COPIED[:170] + "..."),
            _pap("466309203", "75003", 1710, 41, FONTAINE.replace("Studio", "Deux pièces")))
    voltaire, copied, big = (_listing("leboncoin", s) for s in ("3306609201", "3306609202", "3306609203"))
    fontaine, twin, big_pap = (_listing("pap", s) for s in ("466309201", "466309202", "466309203"))
    assert twin["duplicate_of_id"] == copied["id"] and fontaine["duplicate_of_id"] is None
    with session_scope() as db:  # what the old rule did (numbers only)
        db.get(Listing, fontaine["id"]).duplicate_of_id = voltaire["id"]
        db.get(Listing, big_pap["id"]).duplicate_of_id = big["id"]
        for lid in (voltaire["id"], copied["id"], fontaine["id"], twin["id"]):
            db.get(Listing, lid).first_seen_at = utcnow() - timedelta(hours=2)
    prof = _search(c, "studio 3e", "75003")
    failed = c.post("/api/applications", json={"listing_id": voltaire["id"], "profile_id": prof["id"]}).json()
    _set_status(failed["id"], "failed", detail="No contact button found")
    sent = c.post("/api/applications", json={"listing_id": copied["id"], "profile_id": prof["id"]}).json()
    _set_status(sent["id"], "sent")
    # an application made from a folded listing's page carries the key of the flat it was folded into (over budget:
    # no search of yours, made by hand)
    by_hand = c.post("/api/applications", json={"listing_id": big_pap["id"]}).json()
    _set_status(by_hand["id"], "sent")
    uid = _app_of(big_pap["id"])["user_id"]
    assert _app_of(big_pap["id"])["key"] == f"u{uid}:flat:{big['id']}"
    before = {a["id"] for a in c.get("/api/applications").json()}

    with session_scope() as db:
        counts = repair_duplicates(db)
    assert counts["same"] >= 1 and counts["different"] >= 2 and counts["applications"] >= 1
    fontaine, twin, big_pap = (_listing("pap", s) for s in ("466309201", "466309202", "466309203"))
    assert twin["duplicate_of_id"] == copied["id"]  # the copied text stays one flat
    assert fontaine["duplicate_of_id"] is None and fontaine["extra"]["unfolded_from"] == voltaire["id"]
    feed = [i["id"] for i in c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"]]
    assert fontaine["id"] in feed and twin["id"] not in feed

    # the worker's next minutes: nothing queued, nothing drafted, nothing alerted for what was unfolded
    _dispatch()
    asyncio.run(catch_up_once())
    _dispatch()
    assert [a for a in c.get("/api/applications").json() if a["id"] not in before] == []
    assert fontaine["extra"]["backlog"]
    # the application made from the folded page belongs to that page's flat now: the flat it was folded into is free,
    # and it gets nothing by itself (no search of yours matches it)
    assert _app_of(big_pap["id"])["key"] == f"u{uid}:flat:{big_pap['id']}"
    assert _app_of(big["id"]) is None
    with session_scope() as db:
        from rent.apply.applier import idempotency_key

        twice = db.scalar(select(Application).where(Application.user_id == uid, Application.idempotency_key
                                                    == idempotency_key(db.get(Listing, big_pap["id"]), uid)))
        assert twice is not None and twice.id == by_hand["id"]  # applying again from that page finds the sent one

