import json
import time

import pyotp
import structlog

from app.core import crypto, security
from app.core.config import get_settings
from app.core.logging import configure_logging, emit
from app.core.permissions import Perm, Role, permissions_of


def test_password_policy():
    assert security.password_problem("short1A") == "password_too_short"
    assert security.password_problem("alllowercase123") == "password_needs_mixed_case"
    assert security.password_problem("NoDigitsHereAtAll") == "password_needs_digit"
    assert security.password_problem("Valid-Password-1") is None
    h = security.hash_password("Valid-Password-1")
    assert security.verify_password("Valid-Password-1", h)
    assert not security.verify_password("wrong", h)
    assert not security.verify_password("anything", None)


def test_totp_step_window_and_format():
    secret = pyotp.random_base32()
    now = time.time()
    current = int(now // 30)
    assert security.totp_step(secret, pyotp.TOTP(secret).at(now), now) == current
    assert security.totp_step(secret, pyotp.TOTP(secret).at(now - 30), now) == current - 1
    assert security.totp_step(secret, pyotp.TOTP(secret).at(now - 90), now) is None
    assert security.totp_step(secret, "12a456", now) is None
    assert security.totp_step(secret, "١٢٣٤٥٦", now) is None  # non-ASCII digits


def test_challenge_signature_purpose_and_expiry():
    key = get_settings().secret_key
    tok = security.sign_challenge(key, "u1", "mfa", 60)
    assert security.read_challenge(key, tok, "mfa")["uid"] == "u1"
    assert security.read_challenge(key, tok, "enroll") is None
    assert security.read_challenge("another-key-0123456789abcdef", tok) is None
    body, sig = tok.split(".")
    assert security.read_challenge(key, body + "x." + sig) is None
    assert security.read_challenge(key, security.sign_challenge(key, "u1", "mfa", -1)) is None


def test_secrets_encrypt_and_rotate(monkeypatch):
    s = get_settings()
    enc = crypto.encrypt("JBSWY3DPEHPK3PXP")
    assert crypto.decrypt(enc) == "JBSWY3DPEHPK3PXP"
    old = s.secret_key
    monkeypatch.setattr(s, "secret_key", "rotated-key-0123456789abcdef")
    monkeypatch.setattr(s, "secret_key_previous", old)
    assert crypto.decrypt(enc) == "JBSWY3DPEHPK3PXP"


def test_log_redaction(capsys):
    configure_logging("test")
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(10))
    emit("auth.login.failed", password="hunter2", token="abc", note="Bearer abc.def.ghi", email="a@b.c")
    line = capsys.readouterr().out.strip().splitlines()[-1]
    data = json.loads(line)
    assert data["event"] == "auth.login.failed"
    assert data["level"] == "warning"
    assert "password" not in data and "token" not in data
    assert data["note"] == "[REDACTED]"
    assert data["email"] == "a@b.c"
    assert data["service"] == "test" and data["ts"].endswith("Z")


def test_roles():
    assert Perm.ALARM_READ not in permissions_of(Role.SUPER_ADMIN)
    assert permissions_of(Role.VIEWER) == {Perm.ORGANIZATION_READ, Perm.ALARM_READ, Perm.REPORT_READ}
    assert Perm.USER_MANAGE in permissions_of(Role.TENANT_ADMIN)
    assert Perm.USER_MANAGE not in permissions_of(Role.SOC_LEAD)
    assert Perm.ALARM_ASSIGN_ANY in permissions_of(Role.SOC_LEAD)
    assert Perm.ALARM_ASSIGN_ANY not in permissions_of(Role.ANALYST)


def test_no_route_takes_a_token_in_its_address():
    """The web server's access log has the address of every request: a link's token there could be used by who reads it."""
    from app.main import app

    assert [p for p in app.openapi()["paths"] if "token" in p or "password}" in p] == []
