"""Tests for agent_visible (app/domains/agents/services/visibility.py).

Moved out of test_ws_router.py: this logic used to be duplicated across
chat.py, ws.py, and the two Slack files, each with its own copy or import.
It now lives in one shared module, so its unit tests belong here rather
than under any one of its callers.
"""
import uuid

from app.domains.agents.services.visibility import agent_visible
from app.models import AgentSettings, User


def _make_user_obj(role="user", email="x@example.com"):
    return User(id=uuid.uuid4(), email=email, role=role, password_hash="x")


def test_agent_visible_admin_bypasses_everything():
    agent = AgentSettings(slug="a", name="A", is_published=False, visibility="admin_only")
    admin = _make_user_obj(role="admin")
    assert agent_visible(agent, admin) is True


def test_agent_visible_ai_admin_bypasses_everything():
    agent = AgentSettings(slug="a", name="A", is_published=False)
    ai_admin = _make_user_obj(role="ai_admin")
    assert agent_visible(agent, ai_admin) is True


def test_agent_visible_unpublished_hidden_from_regular_user():
    agent = AgentSettings(slug="a", name="A", is_published=False, visibility="all")
    user = _make_user_obj()
    assert agent_visible(agent, user) is False


def test_agent_visible_beta_users_allow_list():
    agent = AgentSettings(slug="a", name="A", is_published=True, beta_users=["beta@example.com"])
    allowed = _make_user_obj(email="beta@example.com")
    denied = _make_user_obj(email="other@example.com")
    assert agent_visible(agent, allowed) is True
    assert agent_visible(agent, denied) is False


def test_agent_visible_visibility_all():
    agent = AgentSettings(slug="a", name="A", is_published=True, visibility="all")
    user = _make_user_obj()
    assert agent_visible(agent, user) is True


def test_agent_visible_visibility_admin_only():
    agent = AgentSettings(slug="a", name="A", is_published=True, visibility="admin_only")
    user = _make_user_obj()
    assert agent_visible(agent, user) is False


def test_agent_visible_visibility_restricted():
    agent = AgentSettings(slug="a", name="A", is_published=True, visibility="restricted", allowed_users=["ok@example.com"])
    allowed = _make_user_obj(email="ok@example.com")
    denied = _make_user_obj(email="nope@example.com")
    assert agent_visible(agent, allowed) is True
    assert agent_visible(agent, denied) is False


def test_agent_visible_unknown_visibility_denied():
    agent = AgentSettings(slug="a", name="A", is_published=True, visibility="bogus")
    user = _make_user_obj()
    assert agent_visible(agent, user) is False
