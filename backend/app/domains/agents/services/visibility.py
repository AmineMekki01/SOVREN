"""Whether a user can see/use a given agent -- shared by every entry point
that lists or invokes agents (chat, Slack), not just the chat router that
originally owned this check."""
from app.domains.agents.graph.builder import CHAT_AGENT_SLUG
from app.models import AgentSettings, UserRole


def agent_allowed(agent_row: AgentSettings | None, slug: str, user) -> bool:
    """Whether `user` may invoke `slug`, given the settings row for it -- which
    may be missing.

    A missing row denies. Callers used to spell this
    `agent_row and not agent_visible(agent_row, user)`, which skipped the check
    entirely in exactly that case: the row is the only thing carrying
    is_published, visibility and allowed_users, so "no row" can never mean
    "permitted". The lookup that produces it is tenant-scoped, so None also
    means the slug may belong to some other tenant.

    The built-in chat agent is the one legitimate None: AgentRuntime injects it
    into every tenant's registry (get_builtin_chat_spec) with no backing
    agent_settings row, so a tenant that never customised it has nothing to
    look up. Denying on a missing row must not take that path down with it.
    """
    if agent_row is None:
        return slug == CHAT_AGENT_SLUG
    return agent_visible(agent_row, user)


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
