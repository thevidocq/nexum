"""Symmetric encryption for secrets stored in the database (TOTP secrets, later connector credentials)."""

import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.core.config import get_settings


class SecretUnreadable(Exception):
    """A stored secret cannot be decrypted with the current or previous keys."""


@lru_cache
def _fernet(secret_key: str) -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(("nexum-secrets:" + secret_key).encode()).digest())
    return Fernet(key)


def _keys() -> MultiFernet:
    """The current key first (it encrypts), then previous ones (they only decrypt)."""
    s = get_settings()
    previous = [k.strip() for k in s.secret_key_previous.split(",") if k.strip()]
    return MultiFernet([_fernet(s.secret_key), *(_fernet(k) for k in previous)])


def encrypt(value: str) -> str:
    return _fernet(get_settings().secret_key).encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return _keys().decrypt(value.encode()).decode()
    except InvalidToken as exc:
        # Usually a changed NEXUM_SECRET_KEY: the old one belongs in NEXUM_SECRET_KEY_PREVIOUS.
        raise SecretUnreadable("stored secret cannot be decrypted; was NEXUM_SECRET_KEY changed?") from exc
