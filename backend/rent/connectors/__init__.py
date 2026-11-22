"""Connector registry. Add a platform = add a module + one line here."""

from __future__ import annotations

from functools import lru_cache

from .base import Connector, ConnectorError, ListingData, SearchQuery
from .crous import CrousConnector
from .lacartedescolocs import LaCarteDesColocsConnector
from .leboncoin import LeboncoinConnector
from .lokaviz import LokavizConnector
from .pap import PapConnector

CONNECTOR_CLASSES: dict[str, type[Connector]] = {
    c.name: c
    for c in (CrousConnector, LokavizConnector, LeboncoinConnector, PapConnector, LaCarteDesColocsConnector)
}


@lru_cache
def get_connector(name: str) -> Connector:
    try:
        return CONNECTOR_CLASSES[name]()
    except KeyError as exc:
        raise KeyError(f"unknown connector {name!r}") from exc


def all_connectors() -> list[Connector]:
    return [get_connector(n) for n in CONNECTOR_CLASSES]


def connector_for_url(url: str) -> Connector | None:
    for c in all_connectors():
        if c.matches_url(url):
            return c
    return None


__all__ = [
    "Connector", "ConnectorError", "ListingData", "SearchQuery",
    "CONNECTOR_CLASSES", "get_connector", "all_connectors", "connector_for_url",
]
