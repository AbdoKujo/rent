import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from rent.ai.draft import guarantor_sentence, guarantors_income
from rent.pipeline import areas


def test_guarantor_sentences():
    a = SimpleNamespace(guarantors=[
        {"type": "visale"},
        {"type": "parent", "relation": "ma mère", "situation": "CDI", "monthly_income": 3200},
        {"type": "parent", "relation": "mon père", "monthly_income": 2900},
    ], guarantor_type="none", guarantor_income=None)
    s = guarantor_sentence(a)
    assert s.startswith("j'ai la garantie Visale")
    assert "ma mère (CDI, 3 200 €/mois) et mon père (2 900 €/mois) se portent garants" in s
    assert guarantors_income([a]) == 6100
    legacy = SimpleNamespace(guarantors=[], guarantor_type="visale", guarantor_income=None)
    assert guarantor_sentence(legacy) == "j'ai la garantie Visale (Action Logement)"
    assert guarantor_sentence(SimpleNamespace(guarantors=[], guarantor_type="none")) == ""


def test_area_check_communes_and_zones():
    profile = SimpleNamespace(postal_codes=["75011"], communes=[{"code": "92012", "name": "Boulogne", "postal_codes": ["92100"]}],
                              zones=[{"name": "near Fac", "ring": [[2.33, 48.84], [2.36, 48.84], [2.36, 48.86], [2.33, 48.86], [2.33, 48.84]]}])
    L = lambda **kw: SimpleNamespace(**{"postal_code": None, "lat": None, "lon": None, "geo_precision": "unknown", **kw})  # noqa: E731
    assert areas.check(profile, L(postal_code="75011"))[0] is True
    assert areas.check(profile, L(postal_code="92100"))[0] is True
    inside = areas.check(profile, L(postal_code="75005", lat=48.85, lon=2.345, geo_precision="exact"))
    assert inside == (True, "inside near Fac")
    assert areas.check(profile, L(postal_code="75019", lat=48.88, lon=2.38, geo_precision="exact"))[0] is False
    assert areas.check(profile, L())[0] is None
    nothing = SimpleNamespace(postal_codes=[], communes=[], zones=[])
    assert areas.check(nothing, L(postal_code="69001"))[0] is True
    box = areas.profile_bbox(SimpleNamespace(postal_codes=[], communes=[{"bbox": [2.22, 48.82, 2.26, 48.85]}], zones=profile.zones))
    assert box == {"lon_min": 2.22, "lat_min": 48.82, "lon_max": 2.36, "lat_max": 48.86}


def test_filters_and_map(client):
    from rent.connectors.base import ListingData
    from rent.db import session_scope
    from rent.pipeline.process import ingest

    now = datetime.now(timezone.utc)
    items = [
        ListingData(source="leboncoin", source_id="m1", url="https://www.leboncoin.fr/ad/locations/1", title="Grand T2 meublé",
                    listing_type="apartment", price=880, surface=34, rooms=2, furnished=True, postal_code="75011",
                    lat=48.858, lon=2.38, published_at=now, images=["https://img/1.jpg"], dpe="C",
                    extra={"geo_type": "streetNumber"}),
        ListingData(source="pap", source_id="m2", url="https://www.pap.fr/annonces/studio-r2", title="Petit studio",
                    listing_type="studio", price=640, surface=14, rooms=1, furnished=False, postal_code="75018", dpe="G"),
    ]

    async def run():
        with session_scope() as db:
            await ingest(db, items)

    asyncio.run(run())
    q = lambda **p: client.get("/api/listings", params={"matched": "all", **p}).json()  # noqa: E731
    ids = lambda r: {i["source_id"] for i in r["items"]}  # noqa: E731
    assert {"m1", "m2"} <= ids(q())
    assert ids(q(min_price=700, source="leboncoin,pap")) & {"m1", "m2"} == {"m1"}
    assert "m1" not in ids(q(max_surface=20))
    assert ids(q(furnished="no")) & {"m1", "m2"} == {"m2"}
    assert "m2" not in ids(q(dpe_max="D"))
    assert ids(q(types="apartment", min_rooms=2)) & {"m1", "m2"} == {"m1"}
    assert ids(q(has_photos=True)) & {"m1", "m2"} == {"m1"}
    # bbox around the 11e only; m2 (18e, area-only) is placed at the 18e centre -> outside
    assert ids(q(bbox="2.36,48.85,2.40,48.87")) & {"m1", "m2"} == {"m1"}
    m = client.get("/api/listings/map", params={"matched": "all"}).json()
    by_id = {i["title"]: i for i in m["items"]}
    assert by_id["Grand T2 meublé"]["precision"] == "exact"
    assert by_id["Petit studio"]["precision"] == "area" and by_id["Petit studio"]["area"] == "75018"
    assert client.get("/api/listings", params={"bbox": "1,2,3"}).status_code == 400
