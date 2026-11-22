"""Encryption for secrets at rest (passwords, browser sessions, channel tokens).

Uses Fernet (AES-128-CBC + HMAC). The key comes from SECRET_KEY or is generated
once into data/secret.key. Keep that file out of git and backups you share.
"""

from __future__ import annotations

import base64
import hashlib
import json
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from .config import get_settings


@lru_cache
def _fernet() -> MultiFernet:
    """SECRET_KEY (any long random string) -> Fernet key. Without it (local/dev),
    a key is generated once into data/secret.key.

    Key ring: new secrets use the first key; data/secret.key, if present, still decrypts what
    the local version saved before SECRET_KEY was set (nothing is lost when going hosted)."""
    s = get_settings()
    key_file = s.data_dir / "secret.key"
    keys: list[Fernet] = []
    if s.secret_key:
        try:
            keys.append(Fernet(s.secret_key.encode()))  # already a Fernet key
        except ValueError:
            keys.append(Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"rent-fernet:{s.secret_key}".encode()).digest())))
    elif not key_file.exists():
        key_file.write_bytes(Fernet.generate_key())
    if key_file.exists():
        keys.append(Fernet(key_file.read_bytes().strip()))
    return MultiFernet(keys)


def root_secret() -> bytes:
    """Bytes of the app secret (SECRET_KEY, or the generated data/secret.key), for HMAC signing."""
    s = get_settings()
    if s.secret_key:
        return s.secret_key.encode()
    _fernet()  # makes sure the key file exists
    return (s.data_dir / "secret.key").read_bytes().strip()


def encrypt(text: str) -> str:
    if not text:
        return ""
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return ""


def encrypt_json(data: Any) -> str:
    if data in (None, "", {}, []):
        return ""
    return encrypt(json.dumps(data))


def decrypt_json(token: str, default: Any = None) -> Any:
    raw = decrypt(token)
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


SECRET_KEYS = ("password", "token", "secret", "api_key", "smtp_password")


def mask_config(config: dict) -> dict:
    """Hide secret values before sending a config to the frontend."""
    return {k: ("••••••" if v and any(s in k.lower() for s in SECRET_KEYS) else v) for k, v in config.items()}


def merge_config(old: dict, new: dict) -> dict:
    """Keep old secret values when the frontend sends back the mask."""
    merged = dict(old)
    for k, v in new.items():
        if v == "••••••":
            continue
        merged[k] = v
    return merged
