"""Crawling through an anti-bot challenge (PAP behind Cloudflare). No network: the fetch is replaced."""

import asyncio

import pytest

from rent.connectors import base
from rent.connectors.base import BROWSERS, ConnectorError, SearchQuery, is_challenge
from rent.connectors.pap import PapConnector

CHALLENGE = '<!DOCTYPE html><html lang="en-US"><head><title>Just a moment...</title></head><body>/cdn-cgi/challenge-platform/</body></html>'
CARD = ('<div class="search-list-item-alt"><a class="item-title" href="/annonces/appartement-paris-11e-75011-r{id}">'
        '<span class="h1">Paris 11e (75011)</span></a><span class="item-price">{price} €</span></div>')


def _page(*ids: int) -> str:
    return "<html><body>" + "".join(CARD.format(id=i, price=700 + n) for n, i in enumerate(ids)) + "</body></html>"


@pytest.fixture
def fetch(monkeypatch, tmp_path):
    """Replace the real request: `answers(url, browser)` gives (status, text); every call is recorded."""
    calls: list[tuple[str, str]] = []
    holder = {"answers": lambda url, browser: (200, _page(470000001))}

    async def fake(url: str, browser: str):
        calls.append((url.rsplit("/", 1)[-1], browser))
        status, text = holder["answers"](url, browser)
        return status, text, url

    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(PapConnector, "_browser_fetch", staticmethod(fake))
    monkeypatch.setattr(PapConnector, "_orders_file", lambda self: tmp_path / "pap_order.json")
    monkeypatch.setattr(base.asyncio, "sleep", no_sleep)
    return holder, calls


def _discover():
    return asyncio.run(PapConnector().discover(SearchQuery(profile_ids=[1], max_rent=900)))


def test_challenge_is_not_a_rate_limit():
    assert is_challenge(429, CHALLENGE) and is_challenge(403, CHALLENGE)
    assert not is_challenge(429, "Too many requests")  # a real rate limit
    assert not is_challenge(200, _page(470000002))


def test_challenged_request_is_retried_as_another_browser(fetch):
    holder, calls = fetch
    holder["answers"] = lambda url, browser: (429, CHALLENGE) if browser == BROWSERS[0] else (200, _page(470000003, 470000004))
    items = _discover()
    assert {i.source_id for i in items} == {"470000003", "470000004"}
    assert [b for _, b in calls[:2]] == [BROWSERS[0], BROWSERS[1]]  # same page, next fingerprint


def test_blocked_only_when_every_browser_is_challenged(fetch):
    holder, calls = fetch
    holder["answers"] = lambda url, browser: (429, CHALLENGE)
    with pytest.raises(ConnectorError) as err:
        _discover()
    assert err.value.kind == "blocked" and "challenge" in str(err.value)
    assert [b for _, b in calls] == list(BROWSERS)  # each tried once, no more


def test_a_plain_refusal_is_not_retried(fetch):
    holder, calls = fetch
    holder["answers"] = lambda url, browser: (429, "Too many requests")
    with pytest.raises(ConnectorError) as err:
        _discover()
    assert err.value.kind == "blocked" and "challenge" not in str(err.value)
    assert len(calls) == 1  # a real rate limit: never hit it three times


def test_page_two_refused_keeps_page_one(fetch):
    holder, calls = fetch
    holder["answers"] = lambda url, browser: (429, CHALLENGE) if url.endswith("-2") else (200, _page(470000005))
    assert [i.source_id for i in _discover()] == ["470000005"]
