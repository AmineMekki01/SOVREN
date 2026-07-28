"""Tests for parsing a Slack app_mention's text into (agent_slug, question)."""

from app.domains.integrations.tasks.slack import _parse_mention


class _Spec:
    def __init__(self, slug):
        self.slug = slug


def _registry(*slugs):
    return {s: _Spec(s) for s in slugs}


def test_parse_mention_strips_bot_mention_and_agent_slug():
    registry = _registry("finance_assistant", "chat")
    text = "<@U0BOTID> @finance_assistant what was Q3 revenue?"
    slug, question = _parse_mention(text, registry)
    assert slug == "finance_assistant"
    assert question == "what was Q3 revenue?"


def test_parse_mention_no_agent_slug_falls_back_to_none():
    registry = _registry("finance_assistant", "chat")
    text = "<@U0BOTID> what was Q3 revenue?"
    slug, question = _parse_mention(text, registry)
    assert slug is None
    assert question == "what was Q3 revenue?"


def test_parse_mention_unknown_slug_ignored():
    registry = _registry("finance_assistant")
    text = "<@U0BOTID> @not_a_real_agent hello there"
    slug, question = _parse_mention(text, registry)
    assert slug is None
    assert "@not_a_real_agent" in question


def test_parse_mention_case_insensitive_slug():
    registry = _registry("finance_assistant")
    text = "<@U0BOTID> @Finance_Assistant what was Q3 revenue?"
    slug, question = _parse_mention(text, registry)
    assert slug == "finance_assistant"
    assert "what was Q3 revenue?" in question


def test_parse_mention_no_bot_mention_prefix():
    registry = _registry("finance_assistant")
    text = "@finance_assistant what was Q3 revenue?"
    slug, question = _parse_mention(text, registry)
    assert slug == "finance_assistant"
    assert question == "what was Q3 revenue?"
