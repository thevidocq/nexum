"""Application errors: a stable code (translated by the UI), an HTTP status and English text."""

from typing import Any


class AppError(Exception):
    status_code = 400

    def __init__(self, code: str, message: str, status_code: int | None = None,
                 details: dict[str, Any] | None = None, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        self.details = details or {}
        self.headers = headers


class NotAuthenticated(AppError):
    def __init__(self, code: str = "not_authenticated", message: str = "Sign in to continue."):
        super().__init__(code, message, 401)


class Forbidden(AppError):
    def __init__(self, code: str = "forbidden", message: str = "You do not have permission to do this.", **details):
        super().__init__(code, message, 403, details)


class NotFound(AppError):
    def __init__(self, code: str = "not_found", message: str = "Not found."):
        super().__init__(code, message, 404)


class Conflict(AppError):
    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(code, message, 409, details)


class Invalid(AppError):
    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(code, message, 422, details)


class TooManyRequests(AppError):
    def __init__(self, retry_after: int):
        super().__init__("rate_limited", "Too many requests. Wait a moment and try again.", 429,
                         {"retry_after": retry_after}, {"Retry-After": str(retry_after)})


class Unavailable(AppError):
    def __init__(self, code: str = "service_unavailable", message: str = "Service temporarily unavailable."):
        super().__init__(code, message, 503)
