"""Replies: threads read by the extension, e-mail replies, answering, auto-reply until a visit."""

import asyncio

import pytest

from rent.db import session_scope
from tests.test_multiuser import SEARCH, _flat, _ingest, _pair

LBC = {**SEARCH, "name": "lbc", "sources": ["leboncoin"], "apply_modes": {"leboncoin": "assisted"}}


def _lbc(sid, **kw):
    return _flat(sid, source="leboncoin", url=f"https://www.leboncoin.fr/ad/locations/{sid}", **kw)


def _sent_application(app, c, sid, title, thread_url=""):
    """An application your browser sent on Leboncoin; returns (ext client, application, listing)."""
    prof = c.post("/api/profiles", json=LBC).json()
    _ingest(_lbc(sid, title=title))
    listing = next(i for i in c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"] if i["title"] == title)
    draft = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    ext = _pair(app, c)
    c.post(f"/api/applications/{draft['id']}/send", json={})
    assert ext.post(f"/api/ext/jobs/{draft['id']}/claim").status_code == 200
    r = ext.post(f"/api/ext/jobs/{draft['id']}/result", json={"status": "sent", "logged_in": True, "thread_url": thread_url})
    assert r.json()["status"] == "sent"
    return ext, c.get(f"/api/applications/{draft['id']}").json(), listing


def test_thread_replies_show_up_once_and_answering(app, make_client):
    from rent.worker import dispatch_once

    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/abc-123"
    ext, application, listing = _sent_application(app, c, "770001", "Studio Oberkampf lumineux", thread)
    # sent, but nobody answered yet: not in the inbox
    assert c.get("/api/conversations").json() == []
    assert len(c.get("/api/conversations", params={"all": True}).json()) == 1

    ours = application["message"]
    report = {"platform": "leboncoin", "url": thread, "counterpart": "Marie",
              "messages": [{"direction": "out", "body": ours}, {"direction": "in", "body": "Bonjour, le studio est dispo. Visite samedi ?"}]}
    r = ext.post("/api/ext/threads", json=report).json()
    assert r["matched"] and r["new"] == 1  # our own message was already there
    assert ext.post("/api/ext/threads", json=report).json()["new"] == 0  # re-reading never duplicates

    inbox = c.get("/api/conversations").json()
    assert len(inbox) == 1 and inbox[0]["unread"] == 1 and inbox[0]["counterpart"] == "Marie"
    assert inbox[0]["application_status"] == "replied"
    for _ in range(2):
        asyncio.run(dispatch_once())
    assert any("Reply" in n["title"] for n in c.get("/api/notifications").json())

    conv_id = inbox[0]["id"]
    detail = c.get(f"/api/conversations/{conv_id}").json()
    assert [m["direction"] for m in detail["messages"]] == ["out", "in"]
    assert any("visite" in q["body"].lower() for q in detail["quick_replies"])
    c.post(f"/api/conversations/{conv_id}/read")
    assert c.get("/api/conversations/unread").json()["count"] == 0

    # answer by hand -> a job for the browser, sent in the thread
    m = c.post(f"/api/conversations/{conv_id}/messages", json={"body": "Bonjour, samedi 14h me convient !"}).json()
    assert m["status"] == "queued"
    poll = ext.get("/api/ext/poll").json()
    assert [x["id"] for x in poll["replies"]] == [m["id"]] and poll["replies"][0]["url"] == thread
    assert ext.post(f"/api/ext/replies/{m['id']}/claim").status_code == 200
    assert ext.post(f"/api/ext/replies/{m['id']}/claim").status_code == 409
    assert ext.post(f"/api/ext/replies/{m['id']}/result", json={"status": "sent"}).json()["status"] == "sent"
    # the sent reply read back from the thread is the same message
    report["messages"].append({"direction": "out", "body": "Bonjour, samedi 14h me convient !"})
    assert ext.post("/api/ext/threads", json=report).json()["new"] == 0

    # visit by hand
    r = c.patch(f"/api/conversations/{conv_id}", json={"visit_text": "samedi 14h, 12 rue Oberkampf"}).json()
    assert r["status"] == "visit" and r["application_status"] == "viewing"


def test_unrelated_threads_are_never_stored(app, make_client):
    c = make_client()
    ext, _, _ = _sent_application(app, c, "770002", "Appartement Nation 2 pièces")
    r = ext.post("/api/ext/threads", json={"platform": "leboncoin", "url": "https://www.leboncoin.fr/messages/id/other",
                                            "titles": ["Vélo de course Peugeot"],
                                            "messages": [{"direction": "in", "body": "Il est encore dispo le vélo ?"}]}).json()
    assert r["matched"] is False
    assert c.get("/api/conversations", params={"all": True}).json()[0]["last_message"] != "Il est encore dispo le vélo ?"
    # found later from the inbox page by its listing title
    r = ext.post("/api/ext/thread-links", json={"platform": "leboncoin", "links": [
        {"href": "https://www.leboncoin.fr/messages/id/nation", "text": "Paul · Appartement Nation 2 pièces · Bonjour"}]}).json()
    assert r["found"] == 1
    sync = ext.get("/api/ext/poll").json()["sync"]
    assert any(s["url"] == "https://www.leboncoin.fr/messages/id/nation" for s in sync)


def test_reply_checking_can_be_turned_off(app, make_client):
    from rent.app_settings import set_user_setting

    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/off-1"
    ext, application, _ = _sent_application(app, c, "770003", "Deux pièces Belleville calme", thread)
    assert c.get("/api/settings").json()["reply_check_minutes"] == 30  # on by default, as before
    assert [s["url"] for s in ext.get("/api/ext/poll").json()["sync"]] == [thread]

    assert c.patch("/api/settings", json={"values": {"reply_check_minutes": 0}}).json()["reply_check_minutes"] == 0
    with session_scope() as db:  # even a "you have a new message" e-mail doesn't open a tab
        set_user_setting(db, c.me["id"], "ext_sync_requested", "2026-11-18T10:00:00+00:00")
    poll = ext.get("/api/ext/poll").json()
    assert poll["sync"] == [] and poll["inbox"] == []
    assert any(a["title"] == "Deux pièces Belleville calme" for a in poll["applied"])  # a thread you open is still read
    r = ext.post("/api/ext/threads", json={"platform": "leboncoin", "url": thread, "messages": [
        {"direction": "out", "body": application["message"]}, {"direction": "in", "body": "Bonjour, visite jeudi ?"}]}).json()
    assert r["matched"] and r["new"] == 1
    conv_id = c.get("/api/conversations").json()[0]["id"]
    m = c.post(f"/api/conversations/{conv_id}/messages", json={"body": "Jeudi 18h, parfait."}).json()
    assert [x["id"] for x in ext.get("/api/ext/poll").json()["replies"]] == [m["id"]]  # what you write still goes out

    # back on: the e-mail seen while it was off doesn't make every thread open at once
    c.patch("/api/settings", json={"values": {"reply_check_minutes": 60}})
    with session_scope() as db:
        from rent.app_settings import get_user_setting
        assert get_user_setting(db, c.me["id"], "ext_sync_requested") is None
    assert c.patch("/api/settings", json={"values": {"reply_check_minutes": 7}}).status_code == 400
    assert c.patch("/api/settings", json={"values": {"reply_check_minutes": True}}).status_code == 400


def test_email_replies(app, make_client):
    from rent.worker import handle_reply_mail

    c = make_client()
    prof = c.post("/api/profiles", json={**SEARCH, "name": "pap"}).json()
    _ingest(_flat("770100", title="Studio meublé Bastille 18 m²", price=777, surface=18))
    listing = next(i for i in c.get("/api/listings", params={"profile_id": prof["id"]}).json()["items"] if "Bastille" in i["title"])
    draft = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    c.patch(f"/api/applications/{draft['id']}", json={"status": "sent"})
    uid = c.me["id"]
    mail = {"kind": "direct", "platform": None, "subject": "Re: votre annonce", "urls": [], "titles": [],
            "from_addr": "proprio@example.fr", "from_name": "M. Dupont", "message_id": "<m1@example.fr>",
            "body": "Bonjour, oui le studio est libre. Pouvez-vous passer jeudi 18h ?",
            "quoted": "> " + draft["message"].replace("\n", "\n> ")}
    with session_scope() as db:
        assert handle_reply_mail(db, mail, uid).endswith("e-mail stored")
    with session_scope() as db:  # unrelated mail: ignored
        spam = {**mail, "from_addr": "shop@example.com", "subject": "Promo", "quoted": "", "body": "-50% today", "message_id": "<x>"}
        assert "ignored" in handle_reply_mail(db, spam, uid)
    inbox = c.get("/api/conversations").json()
    assert len(inbox) == 1 and inbox[0]["channel"] == "email" and inbox[0]["counterpart"] == "M. Dupont"
    with session_scope() as db:  # the same e-mail again: no duplicate
        handle_reply_mail(db, mail, uid)
    assert len(c.get(f"/api/conversations/{inbox[0]['id']}").json()["messages"]) == 2


@pytest.fixture
def fake_ai(monkeypatch):
    """Pretend an AI provider is configured and answers with `plan`."""
    from rent import ai
    from rent.ai import reply

    box = {}

    async def plan_reply(**kw):
        box["calls"] = box.get("calls", 0) + 1
        return reply.ReplyPlan(**box["plan"])

    monkeypatch.setattr(ai, "ai_configured", lambda user_id=None: True)
    monkeypatch.setattr(reply, "plan_reply", plan_reply)
    return box


def _incoming(ext, thread, text, ours):
    return ext.post("/api/ext/threads", json={"platform": "leboncoin", "url": thread, "messages": [
        {"direction": "out", "body": ours}, {"direction": "in", "body": text}]}).json()


def _ripen(conv_id):
    from datetime import timedelta

    from rent.db import utcnow
    from rent.models import Conversation

    with session_scope() as db:
        db.get(Conversation, conv_id).last_incoming_at = utcnow() - timedelta(minutes=2)


def test_auto_reply_until_visit(app, make_client, fake_ai):
    from rent.worker import conversations_once

    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/auto-1"
    ext, application, _ = _sent_application(app, c, "770200", "T2 Belleville balcon", thread)
    _incoming(ext, thread, "Bonjour ! Visite possible samedi 11h ?", application["message"])
    conv = c.get("/api/conversations").json()[0]
    assert c.patch(f"/api/conversations/{conv['id']}", json={"auto_reply": True}).json()["auto_reply"] is True
    fake_ai["plan"] = {"intent": "visit_proposed", "reply": "Bonjour, samedi 11h c'est parfait. Quelle est l'adresse exacte ?",
                       "visit_agreed": True, "visit_text": "samedi 11h", "visit_at": None, "handover": False, "handover_reason": ""}
    _ripen(conv["id"])
    asyncio.run(conversations_once())
    after = c.get(f"/api/conversations/{conv['id']}").json()
    assert after["conversation"]["status"] == "visit" and after["conversation"]["auto_reply"] is False
    assert after["messages"][-1]["status"] == "queued" and after["messages"][-1]["auto"] is True
    assert after["conversation"]["application_status"] == "viewing"
    asyncio.run(conversations_once())
    assert fake_ai["calls"] == 1  # handled once, never answered twice


def test_auto_reply_hands_over_on_scam_and_questions(app, make_client, fake_ai):
    from rent.worker import conversations_once

    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/auto-2"
    ext, application, _ = _sent_application(app, c, "770300", "Studio Montmartre vue", thread)
    _incoming(ext, thread, "Je suis à l'étranger, envoyez 500 € par Western Union pour les clés.", application["message"])
    conv = c.get("/api/conversations").json()[0]
    c.patch(f"/api/conversations/{conv['id']}", json={"auto_reply": True})
    fake_ai["plan"] = {"intent": "scam_suspected", "reply": "", "visit_agreed": False, "visit_text": "", "visit_at": None,
                       "handover": True, "handover_reason": "money before visit"}
    _ripen(conv["id"])
    asyncio.run(conversations_once())
    after = c.get(f"/api/conversations/{conv['id']}").json()
    assert after["conversation"]["auto_reply"] is False
    assert all(m["status"] != "queued" for m in after["messages"])  # nothing sent

    # a question only you can answer: the suggested answer waits for you as a draft
    _incoming(ext, thread, "Quel est le montant exact de vos revenus ?", application["message"])
    c.patch(f"/api/conversations/{conv['id']}", json={"auto_reply": True})
    fake_ai["plan"] = {"intent": "asks_question", "reply": "Bonjour, je vous réponds très vite.", "visit_agreed": False,
                       "visit_text": "", "visit_at": None, "handover": True, "handover_reason": "income not in the dossier"}
    _ripen(conv["id"])
    asyncio.run(conversations_once())
    after = c.get(f"/api/conversations/{conv['id']}").json()
    assert after["draft"].startswith("Bonjour, je vous réponds") and after["conversation"]["auto_reply"] is False


def test_auto_reply_needs_ai(app, make_client):
    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/noai"
    ext, application, _ = _sent_application(app, c, "770400", "Chambre coloc Bastille", thread)
    _incoming(ext, thread, "Bonjour, toujours intéressé ?", application["message"])
    conv = c.get("/api/conversations").json()[0]
    r = c.patch(f"/api/conversations/{conv['id']}", json={"auto_reply": True})
    assert r.status_code == 400 and "AI" in r.json()["detail"]


def test_already_contacted_outside_rent_is_never_sent_twice(app, make_client):
    """Your browser found an existing conversation (you wrote to them yourself): marked contacted, not sent."""
    from rent.apply.applier import policy_check
    from rent.models import Application, Listing, SearchProfile

    c = make_client()
    prof = c.post("/api/profiles", json={**LBC, "apply_modes": {"leboncoin": "auto"}, "confirm_auto": True}).json()
    _ingest(_lbc("770500", title="Duplex Canal Saint-Martin", price=702, surface=33))
    listing = next(i for i in c.get("/api/listings", params={"profile_id": prof["id"], "limit": 200}).json()["items"]
                   if i["title"] == "Duplex Canal Saint-Martin")
    draft = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    ext = _pair(app, c)
    c.post(f"/api/applications/{draft['id']}/send", json={})
    ext.post(f"/api/ext/jobs/{draft['id']}/claim")
    thread = "https://www.leboncoin.fr/messages/id/mine-already"
    r = ext.post(f"/api/ext/jobs/{draft['id']}/result", json={"status": "already_contacted", "thread_url": thread,
                                                                "detail": "A conversation with them already exists on the platform."})
    a = c.get(f"/api/applications/{draft['id']}").json()
    assert r.json()["status"] == "sent" and a["result"]["already_contacted"] is True
    assert "not sent again" in a["history"][-1]["note"]
    convs = c.get("/api/conversations", params={"all": True}).json()
    assert any(x["url"] == thread for x in convs)

    # another application for the same flat (e.g. another search) is held: a conversation exists
    with session_scope() as db:
        other = Application(user_id=c.me["id"], listing_id=listing["id"], profile_id=prof["id"], idempotency_key="other-key",
                            message="Bonjour", status="draft")
        db.add(other)
        db.flush()
        reason = policy_check(db, other, db.get(Listing, listing["id"]), db.get(SearchProfile, prof["id"]))
    assert reason and "conversation" in reason


def test_unconfirmed_reply_is_not_resent(app, make_client):
    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/unconfirmed"
    ext, application, _ = _sent_application(app, c, "770600", "Studio Pigalle refait", thread)
    _incoming(ext, thread, "Bonjour, quand pouvez-vous visiter ?", application["message"])
    conv = c.get("/api/conversations").json()[0]
    m = c.post(f"/api/conversations/{conv['id']}/messages", json={"body": "Demain 18h ?"}).json()
    ext.post(f"/api/ext/replies/{m['id']}/claim")
    ext.post(f"/api/ext/replies/{m['id']}/result", json={"status": "uncertain", "detail": "not confirmed"})
    msgs = c.get(f"/api/conversations/{conv['id']}").json()["messages"]
    assert msgs[-1]["status"] == "sent" and msgs[-1]["error"]
    assert ext.get("/api/ext/poll").json()["replies"] == []


def test_platform_notices_are_never_a_reply(app, make_client):
    """What an older reader stored from a real Leboncoin thread: none of it is an answer."""
    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/real-shape"
    ext, application, listing = _sent_application(app, c, "770700", "Appartement 2 pièces Nation", thread)
    junk = [
        {"direction": "in", "body": "À propos de ce vendeur"},
        {"direction": "in", "body": "Membre depuis septembre 2014"},
        {"direction": "in", "body": application["message"]},  # our own message, read on the wrong side
        {"direction": "in", "body": "Vous avez partagé votre profil locataire à debusni"},
        {"direction": "out", "body": "Vous pouvez modifier ou gérer les accès à votre profil locataire à tout moment depuis votre espace locataire."},
        {"direction": "out", "body": "01:50 - Message automatique leboncoin"},
    ]
    r = ext.post("/api/ext/threads", json={"platform": "leboncoin", "url": thread, "ad_urls": [listing["url"]], "messages": junk}).json()
    assert r["matched"] and r["new"] == 0
    assert c.get("/api/conversations").json() == []  # nothing answered: not in the inbox
    assert c.get(f"/api/applications/{application['id']}").json()["status"] == "sent"

    # a landlord writing "profil locataire" in a real answer is still an answer
    real = {"direction": "in", "body": "Bonjour, merci. Pouvez-vous m'envoyer votre profil locataire ? Visite jeudi 18h possible."}
    r = ext.post("/api/ext/threads", json={"platform": "leboncoin", "url": thread, "ad_urls": [listing["url"]], "messages": [*junk, real]}).json()
    assert r["new"] == 1
    inbox = c.get("/api/conversations").json()
    assert len(inbox) == 1 and inbox[0]["last_message"].startswith("Bonjour, merci")


def test_thread_of_another_listing_is_unlinked(app, make_client):
    c = make_client()
    thread = "https://www.leboncoin.fr/messages/id/wrongly-linked"
    ext, application, listing = _sent_application(app, c, "770800", "Studio Bastille meublé", thread)
    conv = c.get("/api/conversations", params={"all": True}).json()[0]
    r = ext.post("/api/ext/threads", json={"platform": "leboncoin", "url": thread, "conversation_id": conv["id"],
                                            "ad_urls": ["https://www.leboncoin.fr/ad/locations/99999999"],
                                            "messages": [{"direction": "in", "body": "Bonjour, toujours dispo !"}]}).json()
    assert r["matched"] is False and r["reason"] == "different listing"
    after = c.get("/api/conversations", params={"all": True}).json()[0]
    assert after["url"] == "" and after["has_reply"] is False


def test_english_carte_des_colocs_is_matched_on_numbers(app, make_client):
    """Their site in English shows « Apartment with 3 rooms · 63 m² »; our listing says « Appartement 3 pièces de 63 m² »."""
    c = make_client()
    prof = c.post("/api/profiles", json={**SEARCH, "name": "lcdc", "sources": ["lacartedescolocs"],
                                         "apply_modes": {"lacartedescolocs": "assisted"}}).json()
    _ingest(_flat("lcdc-63", source="lacartedescolocs", url="https://www.lacartedescolocs.fr/x/a/lcdc63",
                  title="Appartement 3 pièces de 63 m² · Paris", price=860, surface=63, listing_type="apartment"))
    listing = next(i for i in c.get("/api/listings", params={"profile_id": prof["id"], "limit": 200}).json()["items"]
                   if i["title"].startswith("Appartement 3 pièces de 63"))
    draft = c.post("/api/applications", json={"listing_id": listing["id"], "profile_id": prof["id"]}).json()
    c.patch(f"/api/applications/{draft['id']}", json={"status": "sent"})
    ext = _pair(app, c)
    applied = ext.get("/api/ext/poll").json()["applied"]
    mine = next(a for a in applied if a["source_id"] == "lcdc-63")
    assert mine["surface"] == 63 and mine["rooms"] == 3 and mine["price"] == 860
    # a conversation about another flat is refused even if the extension names this application
    r = ext.post("/api/ext/thread-links", json={"platform": "lacartedescolocs", "links": [
        {"href": "https://www.lacartedescolocs.fr/inbox/999", "text": "Apartment with 3 rooms · 80 m² 1 200€", "source_id": "lcdc-63"}]}).json()
    assert r["found"] == 0
    r = ext.post("/api/ext/thread-links", json={"platform": "lacartedescolocs", "links": [
        {"href": "https://www.lacartedescolocs.fr/inbox/14772493", "text": "Apartment with 3 rooms · 63 m² 860€", "source_id": "lcdc-63"}]}).json()
    assert r["found"] == 1
    conv = next(x for x in c.get("/api/conversations", params={"all": True}).json() if x["platform"] == "lacartedescolocs")
    assert conv["url"] == "https://www.lacartedescolocs.fr/inbox/14772493"
    # reading it later: the English title shown on the page is accepted as the same listing
    r = ext.post("/api/ext/threads", json={"platform": "lacartedescolocs", "url": conv["url"], "conversation_id": conv["id"],
                                            "listing_title": "Apartment with 3 rooms · 63 m² 860€",
                                            "messages": [{"direction": "in", "body": "Hi! The room is still free, visit on Thursday?"}]}).json()
    assert r["matched"] and r["new"] == 1
