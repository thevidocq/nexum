"""Google service account credentials: an OAuth 2.0 access token from a signed JWT (RFC 7523), as Google's client
libraries do, without them."""

import base64
import json
import time
from typing import Any

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.connectors.http import ConnectorError

SCOPE = "https://www.googleapis.com/auth/cloud-platform"
GRANT = "urn:ietf:params:oauth:grant-type:jwt-bearer"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def service_account(text: str) -> dict[str, Any]:
    """The service account key file (JSON) with the fields the token needs."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ConnectorError("configuration", "the service account key is not valid JSON") from exc
    if not isinstance(data, dict) or data.get("type") != "service_account" or not all(
            isinstance(data.get(k), str) and data.get(k) for k in ("client_email", "private_key", "token_uri")):
        raise ConnectorError("configuration", "the service account key must be a service account JSON key file "
                             "(client_email, private_key, token_uri)")
    return data


def assertion(account: dict[str, Any], audience: str, now: float | None = None) -> str:
    """The signed JWT that asks for an access token (RS256)."""
    now = time.time() if now is None else now
    header = {"alg": "RS256", "typ": "JWT"}
    if account.get("private_key_id"):
        header["kid"] = account["private_key_id"]
    claims = {"iss": account["client_email"], "scope": SCOPE, "aud": audience, "iat": int(now),
              "exp": int(now) + 3600}
    signing_input = f"{_b64(json.dumps(header).encode())}.{_b64(json.dumps(claims).encode())}".encode()
    try:
        key = serialization.load_pem_private_key(account["private_key"].encode(), password=None)
    except (ValueError, TypeError) as exc:
        raise ConnectorError("configuration", "the service account's private key cannot be read") from exc
    if not isinstance(key, rsa.RSAPrivateKey):
        raise ConnectorError("configuration", "the service account's private key is not an RSA key")
    signature = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input.decode()}.{_b64(signature)}"


def placeholder_account() -> str:
    """A service account key of no real account, for a simulated connector (the simulator accepts any signed JWT)."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    return json.dumps({"type": "service_account", "project_id": "simulator", "private_key_id": "simulator",
                       "private_key": pem, "client_email": "nexum@simulator.invalid",
                       "token_uri": "https://simulator.invalid/token"})
