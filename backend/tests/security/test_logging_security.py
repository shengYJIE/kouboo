"""Security tests for logs emitted by real Kouboo request boundaries."""

import json
import logging
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.services.password import hash_password


async def _create_user(db_session: AsyncSession) -> tuple[User, str]:
    password = "RawLoginPassword-7b4f!"
    user = User(
        email="alice.audit@example.com",
        hashed_password=hash_password(password),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user, password


@pytest.mark.asyncio
async def test_request_id_header_is_uuid(client: AsyncClient):
    response = await client.get("/health/live")

    assert response.status_code == 200
    assert UUID(response.headers["X-Request-ID"])


@pytest.mark.asyncio
async def test_404_response_does_not_expose_internals(client: AsyncClient):
    response = await client.get("/does-not-exist")

    assert response.status_code == 404
    body = response.text.lower()
    assert "traceback" not in body
    assert "exception" not in body
    assert str(response.request.url).split("//", 1)[-1] not in body


@pytest.mark.asyncio
async def test_successful_login_emits_complete_audit_event(
    client: AsyncClient, db_session: AsyncSession, caplog: pytest.LogCaptureFixture
):
    user, password = await _create_user(db_session)
    caplog.set_level(logging.INFO, logger="app")

    response = await client.post(
        "/auth/login", json={"email": user.email, "password": password}
    )

    assert response.status_code == 200
    access_token = response.json()["access_token"]
    refresh_token = response.json().get("refresh_token")
    authenticated = await client.get(
        "/tasks", headers={"Authorization": f"Bearer {access_token}"}
    )
    assert authenticated.status_code == 200

    events = []
    for record in caplog.records:
        try:
            event = json.loads(record.getMessage())
        except (json.JSONDecodeError, TypeError):
            continue
        if event.get("event") in {"user_login", "security.login"}:
            events.append(event)

    assert events, "successful /auth/login must emit a structured audit event"
    event = events[-1]

    # Required audit fields
    assert event["request_id"], "audit event must include request_id"
    assert UUID(event["request_id"]), "request_id must be a valid UUID"
    assert event["actor_id"] == user.id, "audit event must include actor_id"
    assert event["resource_type"] == "session", "audit event must specify resource_type=session"
    assert event["resource_id"], "audit event must include non-secret resource_id"
    assert event["outcome"] == "success", "audit event must indicate outcome=success"
    assert event["timestamp"], "audit event must include timestamp"

    # Email field with local part masked
    assert "email" in event, "audit event must include email field"
    email_in_event = event["email"]
    assert "@" in email_in_event, "email field must contain domain"
    local_part, domain = user.email.split("@", 1)
    assert local_part not in email_in_event, "email local part must be masked"
    assert domain in email_in_event, "email domain must be preserved"
    assert email_in_event.startswith("***@") or "*" in email_in_event.split("@")[0], \
        "email local part must be replaced with masking pattern"

    # No secrets in logs
    assert password not in caplog.text, "raw password must not appear in logs"
    assert access_token not in caplog.text, "access_token must not appear in logs"
    if refresh_token:
        assert refresh_token not in caplog.text, "refresh_token must not appear in logs"

    # Check for Authorization header values
    for record in caplog.records:
        msg = record.getMessage().lower()
        if "bearer" in msg and access_token[:10].lower() in msg:
            pytest.fail("Authorization header value found in logs")


@pytest.mark.asyncio
async def test_login_audit_event_redacts_email_local_part(
    client: AsyncClient, db_session: AsyncSession, caplog: pytest.LogCaptureFixture
):
    user, password = await _create_user(db_session)
    caplog.set_level(logging.INFO, logger="app")

    response = await client.post(
        "/auth/login", json={"email": user.email, "password": password}
    )

    assert response.status_code == 200
    audit_records = []
    audit_events = []
    for record in caplog.records:
        if not record.name.startswith("app"):
            continue
        try:
            event = json.loads(record.getMessage())
        except (json.JSONDecodeError, TypeError):
            continue
        if event.get("event") in {"user_login", "security.login"}:
            audit_records.append(record.getMessage())
            audit_events.append(event)

    assert audit_records, "successful /auth/login must emit an audit record before redaction is tested"

    # Email local part must not appear in any audit record
    local_part = user.email.split("@", 1)[0]
    assert local_part not in "\n".join(audit_records), \
        f"email local part '{local_part}' must be redacted from audit logs"

    # Email field must be present with masking
    assert audit_events, "at least one structured audit event must be parsed"
    event = audit_events[-1]
    assert "email" in event, "audit event must include email field"
    email_value = event["email"]
    assert "@" in email_value, "email field must preserve domain"
    assert local_part not in email_value, "email local part must be masked in structured field"
    assert user.email.split("@")[1] in email_value, "email domain must be preserved"


@pytest.mark.asyncio
async def test_failed_login_audit_contains_no_secrets(
    client: AsyncClient, db_session: AsyncSession, caplog: pytest.LogCaptureFixture
):
    """Failed login audit: structured event required with failure outcome and masked email, no secrets."""
    user, _ = await _create_user(db_session)
    wrong_password = "WrongPasswordValue123!"
    caplog.set_level(logging.INFO, logger="app")

    response = await client.post(
        "/auth/login", json={"email": user.email, "password": wrong_password}
    )

    assert response.status_code == 401

    # Require structured failed login event
    audit_events = []
    for record in caplog.records:
        if not record.name.startswith("app"):
            continue
        try:
            event = json.loads(record.getMessage())
        except (json.JSONDecodeError, TypeError):
            continue
        if event.get("event") in {"user_login", "security.login", "auth.login_failed"}:
            audit_events.append(event)

    assert audit_events, "failed login must emit a structured audit event"
    event = audit_events[-1]

    # Require failure outcome
    assert event.get("outcome") in {"failure", "denied", "invalid_credentials"}, \
        "failed login audit must indicate failure outcome"

    # Require masked email in event
    assert "email" in event, "failed login audit must include email field"
    email_value = event["email"]
    local_part = user.email.split("@")[0]
    assert local_part not in email_value, "email local part must be masked in failed login audit"

    # Verify no secrets in all logs
    log_text = caplog.text
    assert wrong_password not in log_text, "raw password must not appear in logs"
    assert local_part not in log_text, "email local part must be redacted from logs"


@pytest.mark.asyncio
async def test_redactor_masks_sensitive_values():
    """Direct redactor contract: password/token/Authorization/credential values are masked."""
    try:
        from app.services.audit_log import redact_sensitive
    except (ModuleNotFoundError, ImportError, AttributeError) as e:
        pytest.fail(f"redact_sensitive not found at app.services.audit_log: {e}")

    test_cases = [
        ('{"password": "secret123"}', "secret123"),
        ('{"token": "abc-xyz-token"}', "abc-xyz-token"),
        ('Authorization: Bearer eyJhbGc...', "Bearer eyJhbGc"),
        ('{"access_token": "at_12345"}', "at_12345"),
        ('{"refresh_token": "rt_67890"}', "rt_67890"),
        ('X-Signing-Credential: AKIAIOSFODNN7EXAMPLE', "AKIAIOSFODNN7"),
        ('?Signature=abcd1234&query=param', "abcd1234"),
    ]

    for input_text, secret_value in test_cases:
        redacted = redact_sensitive(input_text)
        assert secret_value not in redacted, \
            f"redactor must mask '{secret_value}' in: {input_text}"
        assert "***" in redacted or "[REDACTED]" in redacted.upper(), \
            "redactor must include masking pattern in output"


def test_redactor_masks_non_bearer_authorization():
    """Authorization values are masked regardless of authentication scheme."""
    from app.services.audit_log import redact_sensitive

    redacted = redact_sensitive("Authorization: Basic dXNlcjpwYXNz")

    assert "dXNlcjpwYXNz" not in redacted
    assert "***" in redacted or "[REDACTED]" in redacted.upper()


def test_redactor_masks_structured_credentials_and_signatures():
    """Credential and signature values are masked inside structured logs."""
    from app.services.audit_log import redact_sensitive

    redacted = redact_sensitive(
        '{"signing_credential":"AKIAIOSFODNN7EXAMPLE","signature":"abcd1234"}'
    )
    parsed = json.loads(redacted)

    assert parsed["signing_credential"] == "***"
    assert parsed["signature"] == "***"


def test_redactor_masks_email_inside_arbitrary_json_string():
    """Email local parts are masked even outside a dedicated email field."""
    from app.services.audit_log import redact_sensitive

    redacted = redact_sensitive('{"message":"contact alice.audit@example.com"}')
    parsed = json.loads(redacted)

    assert "alice.audit" not in parsed["message"]
    assert "***@example.com" in parsed["message"]
