"""Password hashing, opaque tokens, TOTP and signed MFA challenges."""

import base64
import hashlib
import hmac
import json
import secrets
import time

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()
# Verified when the e-mail is unknown, so a wrong e-mail costs the same time as a wrong password.
_DUMMY_HASH = _hasher.hash("nexum-timing-equaliser")

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256  # bounds the hashing work a single request can cause


# --- Passwords ---------------------------------------------------------------

def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def password_problem(password: str) -> str | None:
    """Error code if the password breaks the policy, else None."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return "password_too_short"
    if len(password) > MAX_PASSWORD_LENGTH:
        return "password_too_long"
    if password.lower() == password or password.upper() == password:
        return "password_needs_mixed_case"
    if not any(c.isdigit() for c in password):
        return "password_needs_digit"
    return None


# --- Opaque tokens (sessions, invitations, password resets) ------------------

def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Tokens are stored hashed: a database leak does not expose live sessions or links."""
    return hashlib.sha256(token.encode()).hexdigest()


# --- TOTP --------------------------------------------------------------------

def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, account: str, issuer: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=issuer)


def totp_step(secret: str, code: str, now: float | None = None) -> int | None:
    """The 30-second step the code belongs to (current ±1), or None if the code is wrong.

    The caller stores the step and refuses steps not newer than the last one used, so a code
    seen once cannot be replayed.
    """
    code = code.strip().replace(" ", "")
    if not (len(code) == 6 and code.isascii() and code.isdigit()):
        return None
    totp = pyotp.TOTP(secret)
    current = int((time.time() if now is None else now) // totp.interval)
    for step in (current, current - 1, current + 1):
        if hmac.compare_digest(totp.generate_otp(step), code):
            return step
    return None


# --- Signed MFA challenges ---------------------------------------------------
# Issued after a correct password, consumed by the TOTP step. Stateless and short-lived.

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _sign(secret_key: str, body: str) -> str:
    key = hashlib.sha256(("nexum-mfa:" + secret_key).encode()).digest()
    return _b64(hmac.new(key, body.encode(), hashlib.sha256).digest())


def password_mark(secret_key: str, password_hash: str | None) -> str:
    """Which password a challenge was given for: another one after a change or a reset."""
    return _sign(secret_key, "password:" + (password_hash or ""))[:22]


def sign_challenge(secret_key: str, user_id: str, purpose: str, ttl_seconds: int, mark: str = "") -> str:
    payload = {"uid": user_id, "p": purpose, "exp": int(time.time()) + ttl_seconds, "n": secrets.token_hex(8), "k": mark}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{body}.{_sign(secret_key, body)}"


def read_challenge(secret_key: str, token: str, purpose: str | None = None) -> dict | None:
    try:
        body, sig = token.split(".", 1)
        if not hmac.compare_digest(sig.encode(), _sign(secret_key, body).encode()):
            return None
        payload = json.loads(_unb64(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if payload.get("exp", 0) < time.time():
        return None
    if purpose is not None and payload.get("p") != purpose:
        return None
    return payload
