"""Whether a user can see/use a given agent -- shared by every entry point
that lists or invokes agents (chat, Slack), not just the chat router that
originally owned this check."""
from app.models import AgentSettings, UserRole


def agent_visible(row: AgentSettings, user) -> bool:
    """Return True if the agent is visible to the given user."""
    if user.role in (UserRole.ADMIN, UserRole.AI_ADMIN):
        return True
    if not row.is_published:
        return False

    beta = row.beta_users or []
    if beta:
        return user.email in beta
    if row.visibility == "all":
        return True
    if row.visibility == "admin_only":
        return False
    if row.visibility == "restricted":
        allowed = row.allowed_users or []
        return user.email in allowed
    return False
