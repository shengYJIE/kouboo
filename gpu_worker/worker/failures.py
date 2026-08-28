"""Explicit task failure categories used by the backend retry contract."""
from dataclasses import dataclass


class RetryableTaskError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class PermanentTaskError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FailureReport:
    error_code: str
    retryable: bool
    message: str


def classify_failure(error: Exception) -> FailureReport:
    if isinstance(error, RetryableTaskError):
        return FailureReport(error.code, True, str(error))
    if isinstance(error, PermanentTaskError):
        return FailureReport(error.code, False, str(error))
    if isinstance(error, ValueError):
        return FailureReport("INVALID_INPUT", False, str(error))
    return FailureReport("GENERATION_FAILED", False, str(error))
