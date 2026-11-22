from types import SimpleNamespace

from sqlalchemy import Column, Integer, MetaData, Table, create_engine, inspect

from rent.ingest.email_alerts import classify, quoted_titles
from rent.pipeline import commute, matching


def place(**kw):
    base = dict(id=1, name="Sorbonne", lat=48.8486, lon=2.3434, max_minutes=None, weight=1)
    base.update(kw)
    return SimpleNamespace(**base)


def test_commute_estimate_and_matching():
    # listing in the 5e, right next to the Sorbonne
    near = SimpleNamespace(lat=48.846, lon=2.349, postal_code="75005")
    far = SimpleNamespace(lat=None, lon=None, postal_code="75019")  # no coords: arrondissement centre
    e_near = commute.estimate(near, [place()])["1"]
    e_far = commute.estimate(far, [place()])["1"]
    assert e_near["minutes"] < 15 and not e_near["approx"]
    assert 20 < e_far["minutes"] < 60 and e_far["approx"]

    from tests.test_logic import listing, profile

    p = profile(min_surface=None, include_keywords=[], exclude_keywords=[])
    ok = listing(commute={"1": {**e_near}})
    assert matching.evaluate(p, ok).passed
    too_far = listing(commute={"1": {"name": "Sorbonne", "minutes": 70, "mode": "estimate", "max_minutes": 30}})
    assert not matching.evaluate(p, too_far).passed
    # an exact journey slightly over the limit fails; an estimate slightly over is kept, to verify
    assert not matching.evaluate(p, listing(commute={"1": {"name": "S", "minutes": 33, "mode": "transit", "max_minutes": 30}})).passed
    r = matching.evaluate(p, listing(commute={"1": {"name": "S", "minutes": 33, "mode": "estimate", "max_minutes": 30}}))
    assert r.passed and r.verify
    # an area-only address never fails a maximum
    r = matching.evaluate(p, listing(commute={"1": {"name": "S", "minutes": 70, "mode": "transit", "approx": True, "max_minutes": 30}}))
    assert r.passed and r.verify


def test_reply_classification():
    assert classify("Nouveau message concernant « Studio 18 m² Paris 11 »", "leboncoin <noreply@leboncoin.fr>") == "reply"
    assert classify("Vous avez reçu une réponse à votre message", "pap.fr") == "reply"
    assert classify("3 nouvelles annonces correspondent à votre recherche", "alerte@pap.fr") == "alert"
    assert quoted_titles("Nouveau message concernant « Studio 18 m² Paris 11 »", "") == ["Studio 18 m² Paris 11"]


def test_reply_marks_application(client):
    import asyncio
    from datetime import datetime, timezone

    from rent.apply.applier import _history
    from rent.connectors.base import ListingData
    from rent.db import session_scope
    from rent.models import Application, Listing
    from rent.pipeline.process import ingest
    from rent.worker import handle_reply

    item = ListingData(source="leboncoin", source_id="777", url="https://www.leboncoin.fr/ad/locations/777",
                       title="Studio lumineux Bastille", price=850, surface=20, postal_code="75011",
                       published_at=datetime.now(timezone.utc), listing_type="studio")

    async def run():
        with session_scope() as db:
            await ingest(db, [item])

    asyncio.run(run())
    with session_scope() as db:
        listing = db.query(Listing).filter_by(source_id="777").one()
        app = Application(user_id=client.me["id"], listing_id=listing.id, idempotency_key="flat:test777", message="Bonjour")
        _history(app, "sent")
        db.add(app)
    with session_scope() as db:
        out = handle_reply(db, {"platform": "leboncoin", "subject": "Nouveau message concernant « Studio lumineux Bastille »",
                                "urls": [], "titles": ["Studio lumineux Bastille"], "snippet": "Bonjour, dispo jeudi ?"},
                           client.me["id"])
        assert out.endswith("replied")
    with session_scope() as db:
        assert db.query(Application).filter_by(idempotency_key="flat:test777").one().status == "replied"


def test_migration_adds_columns(tmp_path):
    from rent.db import Base
    from rent.migrate import upgrade

    from sqlalchemy import String, text

    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    old = MetaData()
    Table("places", old, Column("id", Integer, primary_key=True))  # an "old" version of the table
    Table("search_profiles", old, Column("id", Integer, primary_key=True), Column("name", String))
    old.create_all(engine)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO search_profiles (id, name) VALUES (1, 'old search')"))
    added = upgrade(engine)
    with engine.connect() as conn:  # list columns added later are [] on old rows, never NULL
        assert conn.execute(text("SELECT communes, zones FROM search_profiles")).one() == ("[]", "[]")
    assert "places.name" in added and "places.max_minutes" in added
    cols = {c["name"] for c in inspect(engine).get_columns("places")}
    assert {"name", "lat", "lon", "weight"} <= cols
    assert set(Base.metadata.tables) <= set(inspect(engine).get_table_names())
