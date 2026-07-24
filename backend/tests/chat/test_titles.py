"""Tests for titles service."""

import pytest

from app.domains.chat.services.titles import _truncate, generate_title



def test_truncate_short():
    assert _truncate("hello") == "hello"


def test_truncate_long():
    text = "a" * 100
    result = _truncate(text, limit=60)
    assert len(result) == 60
    assert result.endswith("…")


def test_truncate_collapses_whitespace():
    assert _truncate("hello    world") == "hello world"


async def test_generate_title_no_api_key(monkeypatch):
    """Must check the key DEFAULT_MODEL actually needs. A deployment running
    only Mistral (no OpenAI key at all) is a real, targeted customer profile,
    not an edge case -- it must still get real titles."""
    monkeypatch.setattr("app.domains.chat.services.titles.is_available", lambda entry: False)
    title = await generate_title("What is the vacation policy?")
    assert "vacation" in title.lower()


async def test_generate_title_with_llm(monkeypatch):
    monkeypatch.setattr("app.domains.chat.services.titles.is_available", lambda entry: True)

    class FakeLLM:
        async def ainvoke(self, messages):
            class Resp:
                content = "Vacation Policy Inquiry"
            return Resp()

    monkeypatch.setattr("app.domains.chat.services.titles.get_chat_model", lambda model, **kw: FakeLLM())
    title = await generate_title("What is the vacation policy?")
    assert title == "Vacation Policy Inquiry"


async def test_generate_title_llm_failure(monkeypatch):
    monkeypatch.setattr("app.domains.chat.services.titles.is_available", lambda entry: True)

    class FakeLLM:
        async def ainvoke(self, messages):
            raise RuntimeError("LLM error")

    monkeypatch.setattr("app.domains.chat.services.titles.get_chat_model", lambda model, **kw: FakeLLM())
    title = await generate_title("What is the vacation policy?")
    assert "vacation" in title.lower()
