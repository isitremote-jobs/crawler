from __future__ import annotations

from enum import StrEnum


class ErrorType(StrEnum):
    NETWORK = "NETWORK"
    TIMEOUT = "TIMEOUT"
    HTTP = "HTTP"
    RATE_LIMIT = "RATE_LIMIT"
    PARSER = "PARSER"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    BLOCKED = "BLOCKED"
    UNEXPECTED = "UNEXPECTED"
    POSSIBLE_SOURCE_FAILURE = "POSSIBLE_SOURCE_FAILURE"


class SourceError(Exception):
    def __init__(self, error_type: ErrorType | str, message: str, *, http_status: int | None = None):
        super().__init__(message)
        self.error_type = ErrorType(error_type)
        self.http_status = http_status


def classify_http_error(status: int) -> str:
    if status in (401, 407):
        return ErrorType.AUTH_REQUIRED
    if status in (403, 451):
        return ErrorType.BLOCKED
    if status == 429:
        return ErrorType.RATE_LIMIT
    return ErrorType.HTTP
