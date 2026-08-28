"""Structured audit logging with sensitive value redaction"""
import json
import re
import logging
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("app.audit")


def _mask_emails(text: str) -> str:
    return re.sub(r'\b[a-zA-Z0-9._%+-]+@', '***@', text)


def redact_sensitive(text: str) -> str:
    """
    Redact sensitive values from text while preserving structure.

    Masks: password, token, access_token, refresh_token, Authorization bearer,
    signing credentials, query signatures, and email local parts.
    """
    # Handle JSON structures
    try:
        data = json.loads(text)
        redacted = _redact_dict(data)
        return json.dumps(redacted)
    except (json.JSONDecodeError, TypeError):
        pass

    # Redact patterns in plain text
    result = text

    # Authorization header value (any scheme)
    result = re.sub(r'(Authorization:\s*)[^\r\n]+', r'\1***', result, flags=re.IGNORECASE)

    # Signing credentials
    result = re.sub(r'(X-Signing-Credential:\s*)[^\s]+', r'\1***', result, flags=re.IGNORECASE)
    result = re.sub(r'(Credential=)[^&\s]+', r'\1***', result, flags=re.IGNORECASE)

    # Query signatures
    result = re.sub(r'(Signature=)[^&\s]+', r'\1***', result, flags=re.IGNORECASE)

    # Email local parts (preserve domain)
    result = _mask_emails(result)

    return result


def _redact_dict(data: Any) -> Any:
    """Recursively redact sensitive keys in dict/list structures"""
    if isinstance(data, dict):
        result = {}
        for key, value in data.items():
            key_lower = key.lower()
            if key_lower in {
                "password", "token", "access_token", "refresh_token", "authorization",
                "credential", "signing_credential", "signature",
            }:
                result[key] = "***"
            elif key_lower == "email" and isinstance(value, str) and "@" in value:
                result[key] = "***@" + value.split("@", 1)[1]
            else:
                result[key] = _redact_dict(value)
        return result
    elif isinstance(data, list):
        return [_redact_dict(item) for item in data]
    elif isinstance(data, str):
        return _mask_emails(data)
    else:
        return data


def emit_audit_event(
    event: str,
    request_id: str,
    actor_id: int | None,
    resource_type: str,
    resource_id: str | int,
    outcome: str,
    email: str | None = None,
) -> None:
    """
    Emit a structured audit event as compact JSON.

    All sensitive values are automatically redacted.
    """
    timestamp = datetime.now(timezone.utc).isoformat()

    audit_data = {
        "event": event,
        "request_id": request_id,
        "actor_id": actor_id,
        "resource_type": resource_type,
        "resource_id": str(resource_id),
        "outcome": outcome,
        "timestamp": timestamp,
    }

    # Redact email local part
    if email:
        if "@" in email:
            audit_data["email"] = "***@" + email.split("@", 1)[1]
        else:
            audit_data["email"] = "***"

    logger.info(json.dumps(audit_data))
