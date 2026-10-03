import uuid

from app.domains.notifications.services.dispatch import notify_tenant_admins


async def send_credit_alert(tenant_id: uuid.UUID, *, type: str, title: str, body: str) -> None:
    """Store the in-app alert and its retryable email deliveries atomically."""
    await notify_tenant_admins(tenant_id, type=type, title=title, body=body)
