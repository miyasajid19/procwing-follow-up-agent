"""Helpers for writing audit events in the caller's transaction."""

from fastapi import Request
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


def record_audit_event(
    db: Session,
    *,
    actor_label: str = "system",
    event_type: str,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    before_state: dict | None = None,
    after_state: dict | None = None,
    details: dict | None = None,
    request: Request | None = None,
) -> AuditLog:
    """Add an audit row; the caller commits it with the business change."""
    headers = request.headers if request is not None else {}
    client_host = (
        request.client.host if request is not None and request.client else None
    )
    entry = AuditLog(
        actor_label=actor_label[:120] or "unknown",
        event_type=event_type,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        before_state=before_state,
        after_state=after_state,
        details=details,
        ip_address=client_host,
        user_agent=headers.get("user-agent", "")[:500] or None,
        request_id=headers.get("x-request-id", "")[:100] or None,
    )
    db.add(entry)
    return entry
