"""Outgoing requests to user-supplied addresses (webhooks, ntfy servers, SMTP/IMAP hosts,
custom AI endpoints). On a shared server these must never reach internal machines
(SSRF): localhost, private networks, cloud metadata (169.254.169.254), etc."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from fastapi import HTTPException

from .config import get_settings


def _blocked(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved or addr.is_multicast or addr.is_unspecified


def check_host(host: str) -> None:
    """Raise if `host` resolves to a non-public address (hosted mode only)."""
    if get_settings().local or not host:
        return
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise HTTPException(400, f"Can't resolve {host}") from exc
    for info in infos:
        if _blocked(info[4][0]):
            raise HTTPException(400, f"{host} points to a private network address: not allowed on a shared server.")


def check_url(url: str) -> None:
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise HTTPException(400, "Enter a full http(s):// URL.")
    check_host(parsed.hostname)
