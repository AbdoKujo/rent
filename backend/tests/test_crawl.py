"""Crawling without missing listings or provoking blocks, and a dashboard that survives its own burst of requests.

What happened on 21/11: the PC slept 3 h 30, Leboncoin refused the first check after waking (DataDome) and lbc
answered that refusal with five instant retries; every other red source was this computer without internet;
the dashboard, opened again, sent ~20 requests at once and three of them failed with "database is locked".
PAP's room search asked for every rental type: 26 of its first 30 cards were parkings and offices. No network here.
"""

import asyncio
import json
import re
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError
from starlette.requests import Request

from rent.connectors import base, get_connector
from rent.connectors.base import ConnectorError, ListingData, SearchQuery, is_offline, mostly_new
from rent.connectors.pap import BAND_MAX, MAX_PAGES, PapConnector, pick_place
from rent.db import SessionLocal, engine, session_scope, utcnow

SEARCH = {"name": "crawl", "kind": "solo_apartment", "max_rent": 900, "sources": ["pap"],
          "postal_codes": ["75011"], "notify_min_score": 0, "apply_modes": {"pap": "assisted"}}
CARD = ('<div class="search-list-item-alt"><a class="item-title" href="/annonces/appartement-paris-11e-75011-r{id}">'
        '<span class="h1">Paris 11e (75011)</span></a><span class="item-price">{price} €</span></div>')
CLICHY = {"code": "92024", "name": "Clichy", "postal_codes": ["92110"], "center": [2.30412, 48.9041]}


def _page(ids, total: int | None = None) -> str:
    """A PAP search page; `total` = how many listings the whole search holds (PAP writes it in its page data)."""
    data = f'<div data-infinite-scroll="{{&quot;piano&quot;:{{&quot;annonces_total&quot;:{total}}}}}"></div>' if total is not None else ""
    return "<html><body>" + data + "".join(CARD.format(id=i, price=700 + n) for n, i in enumerate(ids)) + "</body></html>"


async def _no_sleep(_seconds):
    return None


# ------------------------------------------------------------------------------- database is locked


def _request(cookie: str | None = None, endpoint=None) -> Request:
    from rent import auth

    headers = [(b"cookie", f"{auth.SESSION_COOKIE}={cookie}".encode())] if cookie else []
    scope = {"type": "http", "method": "GET", "path": "/api/auth/me", "query_string": b"", "headers": headers}
    if endpoint is not None:
        scope["endpoint"] = endpoint
    return Request(scope)


def test_a_reading_request_survives_someone_writing_meanwhile(make_client):
    """The dashboard's requests all read the session, then the first one past 10 minutes records it: on SQLite the
    others' read snapshot is now stale and their write would fail at once. It must never fail the request."""
    from rent import auth
    from rent.app_settings import set_setting
    from rent.models import AuthSession

    c = make_client()
    cookie = c.cookies.get(auth.SESSION_COOKIE)
    with session_scope() as db:
        sess = db.scalar(select(AuthSession).where(AuthSession.token_hash == auth.token_hash(cookie)))
        sess.last_seen_at = utcnow() - timedelta(hours=1)
        sid = sess.id

    def stale_reader():
        db = SessionLocal()
        db.scalar(select(func.count(AuthSession.id)))  # the request's read snapshot begins
        with session_scope() as other:  # another request (or the worker) writes meanwhile
            set_setting(other, "test_crawl_race", {"at": time.time()})
        return db

    if engine.dialect.name == "sqlite":  # the trap itself: a stale reader can't write, whatever the timeout
        db = stale_reader()
        with pytest.raises(OperationalError, match="locked"):
            db.execute(update(AuthSession).where(AuthSession.id == sid).values(last_seen_at=utcnow()))
            db.commit()
        db.close()

    db = stale_reader()
    try:
        found = auth._authenticate(_request(cookie), db)
    finally:
        db.close()
    assert found is not None and found[0].email == c.me["email"]
    with session_scope() as db:
        assert utcnow() - db.get(AuthSession, sid).last_seen_at < timedelta(minutes=1)  # and it was recorded


def test_a_get_that_writes_takes_the_write_lock():
    """The extension's poll is a GET that hands out tasks: it must open its transaction like a POST."""
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient

    from rent.api.extension import poll
    from rent.db import get_db, is_sqlite_reader, writes

    assert getattr(poll, "rent_writes", False)
    mini = FastAPI()

    @mini.get("/w")
    @writes
    def w(db=Depends(get_db)):
        return {"reader": is_sqlite_reader(db)}

    @mini.get("/r")
    def r(db=Depends(get_db)):
        return {"reader": is_sqlite_reader(db)}

    tc = TestClient(mini)
    assert tc.get("/w").json()["reader"] is False
    assert tc.get("/r").json()["reader"] is (engine.dialect.name == "sqlite")


# ------------------------------------------------------------------------------- offline is not a block


def test_offline_is_recognised_in_every_library():
    assert is_offline(httpx.ConnectError("[Errno 11001] getaddrinfo failed"))
    assert is_offline(Exception("Failed to perform, curl: (6) Could not resolve host: www.pap.fr (Could not contact DNS servers)"))
    assert is_offline(Exception("curl: (28) Resolving timed out after 20011 milliseconds"))
    wrapped = ConnectorError("leboncoin: RequestError")
    wrapped.__cause__ = OSError("Temporary failure in name resolution")
    assert is_offline(wrapped)
    assert not is_offline(ConnectorError("PAP HTTP 429", "blocked"))
    assert not is_offline(httpx.ReadTimeout("timed out"))  # the site itself was slow


def test_no_internet_is_retried_within_a_minute_and_never_alerted(make_client, monkeypatch):
    from rent.api.system import health
    from rent.models import Event, SourceState
    from rent.worker import ensure_source_states, run_source

    make_client().post("/api/profiles", json={**SEARCH, "name": "offline", "sources": ["crous"], "apply_modes": {"crous": "off"}})
    ensure_source_states()
    with session_scope() as db:
        st = db.get(SourceState, "crous")
        st.consecutive_failures, st.unhealthy_notified, st.interval_seconds = 0, False, 300
        alerts_before = db.scalar(select(func.count(Event.id)).where(Event.type == "connector.unhealthy"))
    crous = get_connector("crous")

    async def offline(_q):
        raise httpx.ConnectError("[Errno 11001] getaddrinfo failed")

    monkeypatch.setattr(crous, "discover", offline)
    for _ in range(4):
        asyncio.run(run_source("crous"))
    with session_scope() as db:
        st = db.get(SourceState, "crous")
        assert st.last_error_kind == "offline" and st.consecutive_failures == 4
        assert st.next_run_at - utcnow() < timedelta(seconds=75)  # not the 1-hour back-off of a real failure
        assert health(st) == "offline" and not st.unhealthy_notified
        assert db.scalar(select(func.count(Event.id)).where(Event.type == "connector.unhealthy")) == alerts_before

    async def back(_q):
        return []

    monkeypatch.setattr(crous, "discover", back)
    asyncio.run(run_source("crous"))
    with session_scope() as db:
        st = db.get(SourceState, "crous")
        assert st.consecutive_failures == 0 and health(st) == "ok"


def test_check_now_waits_while_a_platform_refuses_us(client):
    from rent.models import SourceState
    from rent.worker import ensure_source_states

    ensure_source_states()
    with session_scope() as db:
        st = db.get(SourceState, "leboncoin")
        saved = (st.last_error_kind, st.consecutive_failures, st.next_run_at)
        st.last_error_kind, st.consecutive_failures, st.next_run_at = "blocked", 1, utcnow() + timedelta(minutes=9)
    try:
        r = client.post("/api/sources/leboncoin/run")
        assert r.status_code == 409 and "anti-bot" in r.json()["detail"]
        assert client.get("/api/sources").json()  # nothing else broken
    finally:
        with session_scope() as db:
            st = db.get(SourceState, "leboncoin")
            st.last_error_kind, st.consecutive_failures, st.next_run_at = saved


# ------------------------------------------------------------------------------- reading as deep as needed


def test_mostly_new():
    items = [ListingData(source="x", source_id=str(i), url="u") for i in range(10)]
    assert mostly_new(items, frozenset())
    assert mostly_new(items, frozenset(str(i) for i in range(5)))  # half new: the boundary may be further
    assert not mostly_new(items, frozenset(str(i) for i in range(6)))
    assert not mostly_new([], frozenset())


@pytest.fixture
def pap(monkeypatch, tmp_path):
    """A fake PAP that behaves like the real one (measured 23/11): `lists[key]` = the ids of one search, in PAP's order,
    `key` = the end of its address ("jusqu-a-900-euros", "entre-1401-et-2835-euros"); 13 cards a page; the page
    says how many listings the search holds; past the last page, or past page 25, PAP answers page 1. The place box
    answers like the real one. Every address asked is recorded."""
    calls: list[str] = []
    lists: dict[str, list[int]] = {}

    async def fake(url: str, browser: str):
        calls.append(url.rsplit("/", 1)[-1])
        if "/json/ac-geo" in url:
            return 200, json.dumps([{"id": 43322, "name": "Clichy-sous-Bois (93390)"}, {"id": 43269, "name": "Clichy (92110)"}]), url
        m = re.search(r"-((?:jusqu-a-\d+|entre-\d+-et-\d+)-euros)(?:-(\d+))?$", url)
        key, page = (m.group(1), int(m.group(2) or 1)) if m else ("", 1)
        ids = lists.get(key, [])
        last = min(MAX_PAGES, max(1, -(-len(ids) // 13)))
        if page > last:  # PAP sends back to page 1
            return 200, _page(ids[:13], total=len(ids)), url[: url.rindex(f"-{page}")]
        return 200, _page(ids[13 * (page - 1):13 * page], total=len(ids)), url

    monkeypatch.setattr(PapConnector, "_browser_fetch", staticmethod(fake))
    monkeypatch.setattr(PapConnector, "_cache_file", lambda self: tmp_path / "pap_places.json")
    monkeypatch.setattr(base.asyncio, "sleep", _no_sleep)
    return lists, calls


def _pages_read(calls):
    return [c for c in calls if "locations-appartement" in c]


def test_pap_reads_the_whole_list_every_time(pap):
    """23/11: PAP sorts by (re)publication DAY only. Page 1 held the same re-dated listings at every crawl while the
    listings published that day sat on pages 8-11; rent stopped at page 1 ("same as last time") and missed 47. A list
    whose cards show no date is read to its last page, at every crawl."""
    lists, calls = pap
    redated = list(range(470005000, 470005091))  # 7 pages of old listings re-dated today, known to rent
    new = [470009001, 470009002, 470009003]
    rest = list(range(470006000, 470006030))
    lists["jusqu-a-900-euros"] = redated + new + rest
    known = frozenset(str(i) for i in redated + rest)
    q = SearchQuery(profile_ids=[1], max_rent=900, known=known)
    found = {f.source_id for f in asyncio.run(PapConnector().discover(q))}
    assert {str(i) for i in new} <= found and len(found) == 124
    assert len(_pages_read(calls)) == 10  # pages 1-10, then page 11 is page 1 again: the end

    calls.clear()  # 15 minutes later PAP put one more listing of the day on page 8: still read, page 1 unchanged
    lists["jusqu-a-900-euros"] = redated + new[:1] + [470009004] + new[1:] + rest
    found = {f.source_id for f in asyncio.run(PapConnector().discover(SearchQuery(profile_ids=[1], max_rent=900, known=known)))}
    assert "470009004" in found and len(_pages_read(calls)) == 10


def test_pap_stops_where_pap_sends_back_to_page_1(pap):
    lists, calls = pap
    ids = list(range(470001000, 470001027))
    # promoted cards repeat on later pages, so PAP's total (30 cards) is never reached by different listings (27)
    lists["jusqu-a-900-euros"] = ids[:13] + ids[:3] + ids[13:]
    found = asyncio.run(PapConnector().discover(SearchQuery(profile_ids=[1], max_rent=900)))
    assert len(found) == 27
    assert [c.rsplit("-", 1)[-1] for c in _pages_read(calls)] == ["euros", "2", "3", "4"]  # page 4 = page 1: stop


def test_pap_cuts_a_list_longer_than_25_pages_in_price_bands(pap):
    """PAP shows 25 pages at most: 399 listings up to 2 835 € could not all be reached through one list (303 seen)."""
    lists, calls = pap
    cheap, dear = list(range(470010000, 470010150)), list(range(470020000, 470020180))
    lists["jusqu-a-2835-euros"] = (cheap + dear)[:13 * MAX_PAGES]  # what the single list would show
    lists["jusqu-a-1400-euros"] = cheap
    lists["entre-1401-et-2835-euros"] = dear
    assert len(cheap) + len(dear) > BAND_MAX >= max(len(cheap), len(dear))
    found = {f.source_id for f in asyncio.run(PapConnector().discover(SearchQuery(profile_ids=[1], max_rent=2835)))}
    assert found == {str(i) for i in cheap + dear}  # every one, none lost to the 25-page limit
    read = _pages_read(calls)
    assert read[0].endswith("jusqu-a-2835-euros") and read.count(read[0]) == 1  # page 1 only: too long, cut
    assert any(c.endswith("jusqu-a-1400-euros") for c in read) and any(c.endswith("entre-1401-et-2835-euros") for c in read)


def test_pap_price_bands():
    q = SearchQuery(profile_ids=[1], max_rent=2835)
    assert PapConnector.build_url(q).endswith("-paris-75-g439-jusqu-a-2835-euros")
    assert PapConnector.build_url(q, None, (1001, 2835)).endswith("-paris-75-g439-entre-1001-et-2835-euros")
    assert PapConnector.split_band((0, 2835)) == [(0, 1400), (1401, 2835)]
    assert PapConnector.split_band((1401, 1550)) is None  # too narrow to cut: read whole


def test_pap_does_not_claim_complete_when_a_deeper_page_fails(pap, monkeypatch):
    lists, calls = pap
    lists["jusqu-a-900-euros"] = list(range(470004000, 470004030))
    real = PapConnector._browser_fetch

    async def page_two_refused(url, browser):
        if url.endswith("-2"):
            return 429, "Too many requests", url
        return await real(url, browser)

    monkeypatch.setattr(PapConnector, "_browser_fetch", staticmethod(page_two_refused))
    q = SearchQuery(profile_ids=[1], max_rent=900)
    assert len(asyncio.run(PapConnector().discover(q))) == 13 and q.incomplete


def test_pap_asks_for_flats_in_paris_and_the_suburbs_and_learns_each_place_once(pap):
    lists, calls = pap
    lists["jusqu-a-1050-euros"] = [470002001]
    q = SearchQuery(profile_ids=[1], postal_codes=["75011"], communes=[CLICHY], max_rent=1050)
    asyncio.run(PapConnector().discover(q))
    assert [c for c in calls if "ac-geo" in c] == ["ac-geo?q=Clichy"]
    assert _pages_read(calls)[0] == "locations-appartement-paris-75-g439g43269-jusqu-a-1050-euros"  # no parkings
    calls.clear()
    asyncio.run(PapConnector().discover(q))  # a new process: the place comes from the file
    assert not [c for c in calls if "ac-geo" in c]


def test_pap_place_is_the_commune_not_its_namesake():
    found = [{"id": 43322, "name": "Clichy-sous-Bois (93390)"}, {"id": 43269, "name": "Clichy (92110)"}]
    assert pick_place(found, CLICHY)["id"] == 43269
    assert pick_place([{"id": 1, "name": "Saint-Ouen (41100)"}, {"id": 43335, "name": "Saint-Ouen-sur-Seine (93400)"}],
                      {"name": "Saint-Ouen-sur-Seine", "postal_codes": ["93400"]})["id"] == 43335
    assert pick_place(found, {"name": "Clichy", "postal_codes": ["75001"]}) is None


def test_pap_crawl_is_one_query_for_every_kind_of_search(make_client):
    from rent.worker import build_queries

    u = make_client()
    room = u.post("/api/profiles", json={**SEARCH, "name": "pap room", "kind": "room_in_coloc", "max_rent": 650,
                                         "postal_codes": ["75018"], "communes": [CLICHY]}).json()
    flat = u.post("/api/profiles", json={**SEARCH, "name": "pap flat", "max_rent": 1000}).json()
    with session_scope() as db:
        queries = [q for q in build_queries(db, "pap") if not q.override]
    assert queries and all(q.kind == "solo_apartment" for q in queries)  # no "every rental type" query any more
    assert all(room["id"] in q.profile_ids and flat["id"] in q.profile_ids for q in queries)
    first = queries[0]
    assert {"75018", "75011"} <= set(first.postal_codes) and first.max_rent >= 1000
    assert any(c.get("code") == "92024" for q in queries for c in q.communes)  # the suburbs are crawled too


# ------------------------------------------------------------------------------- La Carte des Colocs


class _LcdcSite:
    """A fake La Carte des Colocs: Paris holds `total` listings, newest first, given 30 at a time by offset."""

    def __init__(self, total: int):
        self.total, self.offsets, self.filters = total, [], []

    async def get(self, url):
        page = ('<meta name="csrf-token" content="tok">'
                '<div data-viewport-json="{&quot;north&quot;:48.9,&quot;south&quot;:48.8}"></div>')
        return type("R", (), {"status_code": 200, "text": page, "raise_for_status": lambda self: None})()

    async def post(self, url, json, headers):
        filters = json["listing_search"]["filters"]
        self.filters.append(filters)
        start = filters["offset"]
        self.offsets.append(start)
        ids = range(900000 - start, max(900000 - self.total, 900000 - start - 30), -1)
        results = [{"id": i, "relative_url": f"/x/{i}", "cost_total_rent": 700, "listing_type": "flatshare"} for i in ids]
        body = {"results": json_mod.dumps(results), "featured": "[]", "results_count": self.total, "batch_size": 30}
        return type("R", (), {"status_code": 200, "json": lambda self: body, "raise_for_status": lambda self: None})()


json_mod = json


def test_la_carte_des_colocs_reads_past_the_first_30(monkeypatch):
    """Paris holds ~660 listings and the first batch of 30 is ~10 hours: a night asleep was lost (22/11)."""
    from rent.connectors.lacartedescolocs import LaCarteDesColocsConnector

    monkeypatch.setattr(LaCarteDesColocsConnector, "snapshot", lambda self, *a, **k: None)
    monkeypatch.setattr(base.asyncio, "sleep", _no_sleep)
    c = LaCarteDesColocsConnector()

    site = _LcdcSite(660)  # rent ran a minute ago: everything known, one batch
    every = frozenset(str(900000 - i) for i in range(660))
    asyncio.run(c._read_path(site, "/paris", SearchQuery(profile_ids=[1], known=every)))
    assert site.offsets == [0] and site.filters[0]["sortBy"] == "published_at DESC"

    site = _LcdcSite(660)  # the PC slept: 40 new listings, then what rent already has
    found = asyncio.run(c._read_path(site, "/paris", SearchQuery(profile_ids=[1], known=every - {str(900000 - i) for i in range(40)})))
    assert site.offsets == [0, 30] and len(found) == 60

    site = _LcdcSite(40)  # Clichy: 40 in all, never asked beyond the end
    found = asyncio.run(c._read_path(site, "/clichy", SearchQuery(profile_ids=[1])))
    assert site.offsets == [0, 30] and len(found) == 40


# ------------------------------------------------------------------------------- Leboncoin


class _Ad:
    def __init__(self, i: int, index_date: str | None = None):
        self.id, self.raw = i, {"id": i, "index_date": index_date}


@pytest.fixture
def lbc_fake(monkeypatch):
    from rent.connectors import leboncoin

    state = {"made": [], "pages": {}, "error": None, "asked": [], "places": []}

    class FakeClient:
        def __init__(self, user_agent, timeout):
            state["made"].append(user_agent)

        def _answer(self, page):
            state["asked"].append(page)
            if state["error"]:
                raise state["error"]
            return [a if isinstance(a, _Ad) else _Ad(a) for a in state["pages"].get(page, [])]

        def search(self, **kw):  # a user's own search URL
            return type("S", (), {"ads": self._answer(kw["page"])})()

        def find(self, payload):
            state["places"].append(payload["filters"]["location"]["locations"])
            return self._answer(payload["offset"] // payload["limit"] + 1)

    monkeypatch.setattr(leboncoin, "PhoneClient", FakeClient)
    monkeypatch.setattr(leboncoin, "parse_ad", lambda ad: ListingData(source="leboncoin", source_id=str(ad.id), url="u"))
    monkeypatch.setattr(leboncoin.LeboncoinConnector, "snapshot", lambda self, *a, **k: None)
    monkeypatch.setattr(leboncoin.asyncio, "sleep", _no_sleep)
    return state


def test_leboncoin_refusal_is_one_request_and_drops_the_session(lbc_fake):
    from lbc.exceptions import DatadomeError

    from rent.connectors.leboncoin import LeboncoinConnector

    c = LeboncoinConnector()
    lbc_fake["error"] = DatadomeError("Access blocked by Datadome")
    with pytest.raises(ConnectorError) as err:
        asyncio.run(c.discover(SearchQuery(profile_ids=[1])))
    assert err.value.kind == "blocked" and lbc_fake["asked"] == [1]  # one request, no retry
    assert c._client is None  # a new session next time...
    lbc_fake["error"] = None
    asyncio.run(c.discover(SearchQuery(profile_ids=[1])))
    assert len(lbc_fake["made"]) == 2 and lbc_fake["made"][0] != lbc_fake["made"][1]  # ...as a new device


def test_leboncoin_is_one_iphone_running_the_app(monkeypatch):
    """DataDome challenges a browser fingerprint wearing the app's user-agent (t=it, 21/11); the iPhone app passes."""
    from curl_cffi import requests as curl_requests

    from rent.connectors import leboncoin

    def no_network(*_a, **_k):
        raise AssertionError("the app never opens the website")

    monkeypatch.setattr(curl_requests.Session, "get", no_network)
    first = leboncoin.LeboncoinConnector().client
    assert first.max_retries == 0  # lbc's own retries were the burst
    agent = first.session.headers["User-Agent"]
    assert agent.startswith("LBC;iOS;") and ";iPhone;phone;" in agent
    assert leboncoin.LeboncoinConnector().client.session.headers["User-Agent"] == agent  # same phone after a restart


def test_leboncoin_never_hands_datadome_its_cookie_back(monkeypatch):
    """A request carrying the `datadome` cookie of the previous answer gets the interstitial (21/11, measured)."""
    from rent.connectors.leboncoin import PhoneClient, new_device_agent

    client = PhoneClient(new_device_agent(), 20)
    sent: list[list[str]] = []

    class Answer:
        ok, status_code = True, 200

        @staticmethod
        def json():
            return {"ads": []}

    def request(**_kw):
        sent.append(sorted(client.session.cookies.keys()))
        client.session.cookies.set("datadome", "abc", domain=".leboncoin.fr")  # what every answer does
        return Answer()

    monkeypatch.setattr(client.session, "request", request)
    client.search(category=lbc_category(), limit=35, page=1)
    client.search(category=lbc_category(), limit=35, page=2)
    assert sent == [[], []]


def lbc_category():
    import lbc

    return lbc.Category.IMMOBILIER_COLOCATIONS


def test_leboncoin_keeps_its_session_when_the_internet_drops(lbc_fake):
    from lbc.exceptions import RequestError

    from rent.connectors.leboncoin import LeboncoinConnector

    c = LeboncoinConnector()
    lbc_fake["error"] = RequestError("Request failed: curl: (6) Could not resolve host: api.leboncoin.fr")
    with pytest.raises(ConnectorError) as err:
        asyncio.run(c.discover(SearchQuery(profile_ids=[1])))
    assert err.value.kind == "offline" and c._client is not None


def test_leboncoin_reads_page_two_only_after_a_gap(lbc_fake):
    from rent.connectors.leboncoin import LeboncoinConnector

    lbc_fake["pages"] = {n: list(range(1000 * n, 1000 * n + 35)) for n in range(1, 6)}
    everything = frozenset(str(i) for p in lbc_fake["pages"].values() for i in p)
    c = LeboncoinConnector()
    assert len(asyncio.run(c.discover(SearchQuery(profile_ids=[1], known=everything)))) == 35
    assert lbc_fake["asked"] == [1]

    lbc_fake["asked"].clear()  # the PC slept: page 1 is all new, page 2 mostly known
    known = everything - {str(i) for i in lbc_fake["pages"][1]} - {str(i) for i in lbc_fake["pages"][2][:10]}
    found = asyncio.run(c.discover(SearchQuery(profile_ids=[1], known=known)))
    assert lbc_fake["asked"] == [1, 2] and len(found) == 70  # known ads come back too (a price may have changed)


def test_leboncoin_reads_back_to_the_last_complete_crawl(lbc_fake):
    """Sorted by bump date: bumped old ads are known but recent, so only the date says how far to read."""
    from datetime import datetime

    from rent.connectors.leboncoin import LeboncoinConnector

    def page(start_hour: int) -> list:  # 35 ads, one every 20 min going back from start_hour (Paris time)
        base_t = datetime(2026, 11, 22, start_hour, 0)
        return [_Ad(10000 * start_hour + n, (base_t - timedelta(minutes=20 * n)).strftime("%Y-%m-%d %H:%M:%S")) for n in range(35)]

    lbc_fake["pages"] = {1: page(23), 2: page(11), 3: page(0)}  # page 1: 23:00 -> 11:40, page 2: 11:00 -> 23:40 the day before
    every = frozenset(str(a.id) for p in lbc_fake["pages"].values() for a in p)  # all known: bumps, not new ads
    since = datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc)  # 09:00 Paris: the PC fell asleep before that
    asyncio.run(LeboncoinConnector().discover(SearchQuery(profile_ids=[1], known=every, since=since)))
    assert lbc_fake["asked"] == [1, 2]  # page 1 ends at 11:40, after 09:00: page 2 too; page 2 goes back past it


SAINT_OUEN = {"code": "93070", "name": "Saint-Ouen-sur-Seine", "postal_codes": ["93400"], "center": [2.33288, 48.91183],
              "dep": "93"}
PARIS_ZONE = {"name": "east", "ring": [[2.35, 48.84], [2.40, 48.84], [2.40, 48.83], [2.35, 48.83]]}
MONTREUIL_ZONE = {"name": "montreuil", "ring": [[2.43, 48.86], [2.46, 48.86], [2.46, 48.85], [2.43, 48.85]]}


def _square(lon0, lat0, lon1, lat1):
    return {"type": "Polygon", "coordinates": [[[lon0, lat0], [lon1, lat0], [lon1, lat1], [lon0, lat1], [lon0, lat0]]]}


@pytest.fixture
def paris_shape():
    """Stand-ins for data/geo: one 'arrondissement' over the middle of Paris, and Charenton-le-Pont just south-east."""
    from rent.config import get_settings

    geo = get_settings().data_dir / "geo"
    geo.mkdir(parents=True, exist_ok=True)
    files = {
        geo / "arrondissements.json": [{"type": "Feature", "geometry": _square(2.25, 48.82, 2.41, 48.90),
                                        "properties": {"code": "75011", "bbox": [2.25, 48.82, 2.41, 48.90]}}],
        geo / "communes_94.json": [{"type": "Feature", "geometry": _square(2.39, 48.81, 2.42, 48.82), "properties": {
            "code": "94018", "name": "Charenton-le-Pont", "dep": "94", "postal_codes": ["94220"],
            "center": [2.405, 48.815], "bbox": [2.39, 48.81, 2.42, 48.82]}}],
    }
    before = {f: f.read_text(encoding="utf-8") if f.exists() else None for f in files}
    for f, features in files.items():
        f.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    yield
    for f, text in before.items():
        if text is None:
            f.unlink()
        else:
            f.write_text(text, encoding="utf-8")


def test_leboncoin_searches_paris_and_the_towns_in_one_request_without_a_circle(paris_shape):
    """22/11, measured: Paris + two 3 km circles = the circles only (105 listings, the same as without Paris);
    Paris + "Saint-Ouen-sur-Seine (93400)" + "Clichy (92110)" = 394 (Paris's 368 + 26). From 12/11 rent sent circles
    and saw no Paris listing outside the 17th and 18th for ten days."""
    from rent.connectors.leboncoin import LeboncoinConnector, places

    q = SearchQuery(profile_ids=[1], postal_codes=["75011", "75018"], communes=[SAINT_OUEN, {**CLICHY, "dep": "92"}],
                    zones=[PARIS_ZONE])
    groups = places(q)
    assert len(groups) == 1  # one request: the zone is inside Paris, already searched
    assert groups[0][0] == {"locationType": "department", "department_id": "75", "region_id": "12"}
    assert [(p.get("city"), p.get("zipcode")) for p in groups[0][1:]] == [("Saint-Ouen-sur-Seine", "93400"), ("Clichy", "92110")]
    payload = LeboncoinConnector.payload(q, groups[0])
    assert not any("area" in p for p in payload["filters"]["location"]["locations"])
    assert payload["sort_by"] == "time" and payload["filters"]["category"] == {"id": "10"}


def test_leboncoin_names_what_a_drawn_zone_covers(paris_shape):
    """22/11: the "2 / 3 room" zone (12e-13e) has one corner over the boundary, in Charenton-le-Pont. Named like the
    website would ("Charenton-le-Pont (94220)"), it joins Paris in the same request: no circle, no extra request."""
    from rent.connectors.leboncoin import places

    over_the_edge = {"name": "Zone 1", "ring": [[2.36, 48.84], [2.40, 48.84], [2.40, 48.815], [2.36, 48.83]]}
    paris = {"locationType": "department", "department_id": "75", "region_id": "12"}
    charenton = {"locationType": "city", "city": "Charenton-le-Pont", "zipcode": "94220", "label": "Charenton-le-Pont (94220)",
                 "department_id": "94", "region_id": "12"}
    assert places(SearchQuery(profile_ids=[1], postal_codes=["75011"], zones=[over_the_edge, over_the_edge])) == [[paris, charenton]]
    assert places(SearchQuery(profile_ids=[1], zones=[PARIS_ZONE])) == [[paris]]  # a zone-only search inside Paris
    unmapped = {"name": "far", "ring": [[2.385, 48.805], [2.43, 48.805], [2.43, 48.825], [2.385, 48.825]]}
    (only,) = places(SearchQuery(profile_ids=[1], postal_codes=["75011"], zones=[unmapped]))[1:]
    assert only[0]["area"]["radius"] > 0  # corners where rent has no map: its own circle, in its own request


def test_leboncoin_asks_for_circles_in_a_request_of_their_own(lbc_fake, paris_shape):
    from rent.connectors.leboncoin import LeboncoinConnector, places

    no_postcode = {"code": "93048", "name": "Montreuil", "center": [2.44, 48.86], "dep": "93"}
    q = SearchQuery(profile_ids=[1], postal_codes=["75011"], communes=[no_postcode], zones=[MONTREUIL_ZONE, PARIS_ZONE])
    named, circles = places(q)
    assert named == [{"locationType": "department", "department_id": "75", "region_id": "12"}]
    assert len(circles) == 2 and all("area" in c for c in circles)  # the town without postcode + the zone outside Paris
    lbc_fake["pages"] = {1: [1, 2, 3]}
    asyncio.run(LeboncoinConnector().discover(q))
    assert lbc_fake["places"] == [named, circles]  # never a name and a circle in the same request
    assert places(SearchQuery(profile_ids=[1])) == [[{"locationType": "department", "department_id": "75", "region_id": "12"}]]


def test_a_platform_answering_for_part_of_paris_is_flagged(make_client, monkeypatch):
    """Ten days of Leboncoin from the 17th and 18th only, every check "ok": rent must notice it by itself."""
    from rent.models import Event, SourceState
    from rent.notify.render import render_event
    from rent.worker import coverage_gap, ensure_source_states, run_source

    c = make_client()
    c.post("/api/profiles", json={**SEARCH, "name": "coverage", "sources": ["lokaviz"], "apply_modes": {"lokaviz": "off"},
                                  "postal_codes": [f"750{n:02d}" for n in range(1, 21)]})
    ensure_source_states()
    lokaviz = get_connector("lokaviz")
    areas = ["75017", "75018"]

    async def answer(q):
        return [ListingData(source="lokaviz", source_id=f"cov-{areas[0]}-{n}", url=f"https://x/cov-{areas[0]}-{n}",
                            postal_code=areas[n % len(areas)], price=4000 + n, surface=90 + n) for n in range(35)]

    monkeypatch.setattr(lokaviz, "discover", answer)
    with session_scope() as db:
        db.get(SourceState, "lokaviz").last_success_at = utcnow()  # not a first import
    asyncio.run(run_source("lokaviz"))
    with session_scope() as db:  # one narrow check could be chance: no alarm yet
        assert not db.scalar(select(func.count(Event.id)).where(Event.key.like("connector.coverage:lokaviz:%")))
    asyncio.run(run_source("lokaviz"))
    with session_scope() as db:
        ev = db.scalar(select(Event).where(Event.key.like("connector.coverage:lokaviz:%")))
        assert ev is not None and ev.payload["seen"] == ["75017", "75018"] and len(ev.payload["asked"]) == 20
        msg = render_event(db, ev)
        assert "2 of the 20 arrondissements" in msg.body and "17e, 18e" in msg.body
    src = next(s for s in c.get("/api/sources").json() if s["name"] == "lokaviz")
    assert src["health"] == "degraded" and src["coverage"]["seen"] == ["75017", "75018"]

    areas[:] = [f"750{n:02d}" for n in range(1, 21)]  # fixed: the answers come from all over Paris again
    asyncio.run(run_source("lokaviz"))
    src = next(s for s in c.get("/api/sources").json() if s["name"] == "lokaviz")
    assert src["health"] == "ok" and src["coverage"] is None
    small = type("R", (), {"ok": True, "coverage": {"asked": areas, "seen": ["75011"], "found": 12}})
    assert coverage_gap([small, small]) is None  # a quiet check of 12 listings proves nothing


def test_la_carte_des_colocs_reads_back_to_the_last_complete_crawl(monkeypatch):
    from rent.connectors.lacartedescolocs import LaCarteDesColocsConnector

    monkeypatch.setattr(LaCarteDesColocsConnector, "snapshot", lambda self, *a, **k: None)
    monkeypatch.setattr(base.asyncio, "sleep", _no_sleep)
    site = _LcdcSite(660)
    real_post = site.post

    async def dated(url, json, headers):  # one listing every 20 min, newest first, from 22/11 15:00 Paris
        r = await real_post(url, json, headers)
        body = r.json()
        items = json_mod.loads(body["results"])
        for n, item in enumerate(items):
            minutes = 20 * (json["listing_search"]["filters"]["offset"] + n)
            item["published_at"] = (datetime(2026, 11, 22, 15, 0) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S.000+01:00")
        body["results"] = json_mod.dumps(items)
        return type("R", (), {"status_code": 200, "json": lambda self: body, "raise_for_status": lambda self: None})()

    site.post = dated
    every = frozenset(str(900000 - i) for i in range(660))  # all known (the fallback would stop at once)
    since = datetime(2026, 11, 21, 22, 0, tzinfo=timezone.utc)  # 23:00 Paris: 16 hours = 48 listings back
    asyncio.run(LaCarteDesColocsConnector()._read_path(site, "/paris", SearchQuery(profile_ids=[1], known=every, since=since)))
    assert site.offsets == [0, 30]


def test_a_crawl_cut_short_is_not_caught_up(make_client, monkeypatch):
    from rent.models import SourceState
    from rent.worker import ensure_source_states, run_source

    make_client().post("/api/profiles", json={**SEARCH, "name": "caught up", "sources": ["lokaviz"], "apply_modes": {"lokaviz": "off"}})
    ensure_source_states()
    lokaviz = get_connector("lokaviz")
    seen_since = []

    async def cut_short(q):
        seen_since.append(q.since)
        q.incomplete = True
        return []

    monkeypatch.setattr(lokaviz, "discover", cut_short)
    with session_scope() as db:
        st = db.get(SourceState, "lokaviz")
        st.caught_up_at = before = utcnow() - timedelta(hours=10)
    asyncio.run(run_source("lokaviz"))
    with session_scope() as db:
        st = db.get(SourceState, "lokaviz")
        assert st.consecutive_failures == 0 and st.caught_up_at == before  # a success, but not caught up
    assert seen_since[-1] == before - timedelta(hours=3)

    async def whole(q):
        return []

    monkeypatch.setattr(lokaviz, "discover", whole)
    asyncio.run(run_source("lokaviz"))
    with session_scope() as db:
        assert utcnow() - db.get(SourceState, "lokaviz").caught_up_at < timedelta(minutes=1)
