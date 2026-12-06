"""Structured logging: one JSON object per line on stdout.

- Context (request_id, tenant_id, user_id, job_id, …) is bound once at the edge of a request or job
  with `bind_context` and added to every line by structlog's contextvars processor.
- `emit(event, **fields)` is the only way application code logs: the event must be in the catalogue
  (app.core.events), its level comes from there.
- Two redaction barriers: secret field names are dropped, and values that look like credentials
  are replaced with [REDACTED].
"""

import logging
import re
import sys
from typing import Any

import structlog

from app.core import events
from app.core.config import get_settings

# Field names never written to the log, whatever their value.
SECRET_KEYS = frozenset({
    "password", "new_password", "current_password", "password_hash", "token", "session_token", "secret",
    "totp_secret", "totp_code", "otp", "authorization", "cookie", "set_cookie", "api_key", "client_secret",
    "challenge", "invitation_token", "reset_token",
})

_SECRET_VALUE = re.compile(
    r"(?i)(bearer\s+[a-z0-9\-._~+/]+=*)"            # bearer tokens
    r"|(eyJ[a-zA-Z0-9_-]{8,}\.[a-zA-Z0-9_-]{8,}\.[a-zA-Z0-9_-]+)"  # JWTs
    r"|(-----BEGIN [A-Z ]*PRIVATE KEY-----)"         # private keys
)


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return _SECRET_VALUE.sub("[REDACTED]", value)
    if isinstance(value, dict):
        return {k: _redact_value(v) for k, v in value.items() if k.lower() not in SECRET_KEYS}
    if isinstance(value, list | tuple):
        return [_redact_value(v) for v in value]
    return value


def redact(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    for key in [k for k in event_dict if k.lower() in SECRET_KEYS]:
        del event_dict[key]
    for key, value in list(event_dict.items()):
        event_dict[key] = _redact_value(value)
    return event_dict


def _add_service(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    s = get_settings()
    event_dict.setdefault("service", s.service)
    event_dict.setdefault("version", s.version)
    return event_dict


def _rename_level(_logger: Any, method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    event_dict["level"] = "warning" if method == "warn" else method
    return event_dict


def _drop_empty(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in event_dict.items() if v is not None and v != ""}


def configure_logging(service: str | None = None, *, to_stderr: bool = False) -> None:
    s = get_settings()
    if service:
        s.service = service
    level = getattr(logging, s.log_level.upper(), logging.INFO)
    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        _rename_level,
        _add_service,
        structlog.processors.TimeStamper(fmt="iso", utc=True, key="ts"),
        structlog.processors.format_exc_info,
        redact,
        _drop_empty,
        structlog.processors.EventRenamer("msg", replace_by="event_name"),
        _event_name_to_event,
        structlog.processors.JSONRenderer(sort_keys=False, default=str),
    ]
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(level),
        # Resolve the stream at each write: it can be replaced (test capture, reopened streams).
        # Interactive commands log to stderr so that their own output on stdout stays readable.
        logger_factory=lambda *_: structlog.PrintLogger(sys.stderr if to_stderr else sys.stdout),
        cache_logger_on_first_use=False,
    )
    # Libraries using the standard logging module: route to stdout at WARNING and above, as JSON.
    handler = logging.StreamHandler()
    handler.stream = sys.stderr if to_stderr else sys.stdout
    handler.setFormatter(_StdlibJsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.WARNING)
    for name in ("uvicorn.access",):  # our own middleware logs requests
        logging.getLogger(name).disabled = True


def _event_name_to_event(_logger: Any, _method: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    # After EventRenamer the human message is in "msg" and the catalogue name in "event_name".
    name = event_dict.pop("event_name", None)
    if name:
        event_dict["event"] = name
    ordered = {k: event_dict.pop(k) for k in ("ts", "level", "service", "version", "event", "msg") if k in event_dict}
    ordered.update(event_dict)
    return ordered


class _StdlibJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        import json
        from datetime import UTC, datetime

        s = get_settings()
        data = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname.lower(),
            "service": s.service,
            "version": s.version,
            "event": "library.log",
            "msg": _SECRET_VALUE.sub("[REDACTED]", record.getMessage()),
            "logger": record.name,
        }
        if record.exc_info:
            data["error.stack"] = self.formatException(record.exc_info)
        return json.dumps(data)


_log = structlog.get_logger()


def emit(name: str, msg: str | None = None, **fields: Any) -> None:
    """Log a catalogue event at its catalogue level."""
    ev = events.get(name)
    message = msg or ev.description
    getattr(_log, ev.level)(message, event_name=name, **fields)


def emit_error(name: str, exc: BaseException, msg: str | None = None, **fields: Any) -> None:
    """Log a catalogue event with an exception; the stack is included only at error level and above."""
    ev = events.get(name)
    fields["error.type"] = type(exc).__name__
    fields["error.message"] = str(exc)[:500]
    if ev.level in ("error", "critical"):
        import traceback

        fields["error.stack"] = "".join(traceback.format_exception(exc))[-8000:]
    getattr(_log, ev.level)(msg or ev.description, event_name=name, **fields)


def bind_context(**fields: Any) -> None:
    structlog.contextvars.bind_contextvars(**{k: (str(v) if v is not None else None) for k, v in fields.items()})


def clear_context() -> None:
    structlog.contextvars.clear_contextvars()
