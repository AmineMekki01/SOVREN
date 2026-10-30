"""Cache metering preserves provider semantics without making inference calls."""

import logging
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from langchain_core.outputs import ChatGeneration, LLMResult
from langchain_core.messages import AIMessage
from sqlalchemy import select

from app.core.execution_context import (
    ExecutionContext, UsageMeterCallback, flush_usage, record_usage_from_context,
    reset_execution_context, set_execution_context,
)
from app.core import pricing
from app.domains.agents.runtime.catalogue import ModelEntry
from app.domains.usage.services.token_details import token_details
from app.domains.usage.services.token_tracker import record_usage
from app.models import TokenUsage


@pytest.fixture
def rates(monkeypatch):
    entry = ModelEntry(
        id="fixture-model", litellm_model="mistral/fixture-model", profile="eu_sovereign",
        jurisdiction="EU", context_window=128000, label="Fixture", api_key_setting="",
        cost_per_1k_in=0.002, cost_per_1k_out=0.008,
        cost_per_1k_cache_read=0.0002, cost_per_1k_cache_write=0.0025,
        cache_write_rates=(("1h", 0.004),),
    )
    monkeypatch.setattr(pricing, "get_entry", lambda _: entry)
    monkeypatch.setattr(pricing, "CATALOGUE", (entry,))
    return entry


@pytest.mark.asyncio
@pytest.mark.parametrize("usage,expected", [
    ({"input_tokens": 10000, "output_tokens": 100,
      "input_token_details": {"cache_read": 9000, "cache_creation": 100},
      "output_token_details": {"reasoning": 40}},
     {"input_tokens": 10000, "cache_read_tokens": 9000, "cache_write_tokens": 100, "reasoning_tokens": 40}),
    ({"prompt_tokens": 10000, "completion_tokens": 100,
      "prompt_tokens_details": {"cached_tokens": 9000}},
     {"input_tokens": 10000, "cache_read_tokens": 9000}),
    ({"input_tokens": 10000, "output_tokens": 100,
      "input_tokens_details": {"cached_tokens": 9000}},
     {"input_tokens": 10000, "cache_read_tokens": 9000}),
    ({"input_tokens": 15000, "output_tokens": 100,
      "input_tokens_details": {"cached_tokens": 12000, "cache_write_tokens": 3000,
                              "cache_write_tokens_details": {"ttl_30m_tokens": 1000, "ttl_12h_tokens": 2000}},
      "output_tokens_details": {"reasoning_tokens": 40}},
     {"input_tokens": 15000, "cache_read_tokens": 12000, "cache_write_tokens": 3000,
      "cache_write_tokens_by_ttl": {"30m": 1000, "12h": 2000}, "reasoning_tokens": 40}),
    ({"input_tokens": 100, "output_tokens": 10,
      "cache_read_input_tokens": 900, "cache_creation_input_tokens": 200,
      "cache_creation": {"ephemeral_5m_input_tokens": 150, "ephemeral_1h_input_tokens": 50}},
     {"input_tokens": 1200, "cache_read_tokens": 900, "cache_write_tokens": 200,
      "cache_write_tokens_by_ttl": {"5m": 150, "1h": 50}}),
])
async def test_cache_usage_reaches_persistence(monkeypatch, usage, expected):
    record = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record)
    token = set_execution_context(ExecutionContext(user_id="fixture", agent_slug="coding"))
    try:
        record_usage_from_context(SimpleNamespace(usage_metadata=usage), "fixture-model")
        await flush_usage()
    finally:
        reset_execution_context(token)
    assert record.await_count == 1
    for key, value in expected.items():
        assert record.call_args.kwargs[key] == value


@pytest.mark.asyncio
async def test_cache_metrics_are_visible_without_logging_prompt_content(monkeypatch, caplog):
    record = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record)
    token = set_execution_context(ExecutionContext(user_id="fixture", agent_slug="coding"))
    try:
        with caplog.at_level(logging.INFO):
            record_usage_from_context(SimpleNamespace(usage_metadata={
                "input_tokens": 10000, "output_tokens": 100,
                "input_token_details": {"cache_read": 9000},
            }), "fixture-model")
            await flush_usage()
    finally:
        reset_execution_context(token)
    assert "prompt_cache model=fixture-model agent=coding input=10000 read=9000" in caplog.text
    assert "share=90.0%" in caplog.text
    assert "question text" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("groups,aggregate", [(1, False), (2, False), (2, True)])
async def test_callback_does_not_bill_duplicate_candidate_usage(monkeypatch, groups, aggregate):
    record = AsyncMock()
    monkeypatch.setattr("app.domains.usage.services.token_tracker.record_usage", record)
    message = AIMessage(content="fixture", usage_metadata={
        "input_tokens": 10000, "output_tokens": 100, "total_tokens": 10100,
        "input_token_details": {"cache_read": 9000},
    })
    result = LLMResult(generations=[[
        ChatGeneration(message=message), ChatGeneration(message=message.model_copy()),
    ] for _ in range(groups)], llm_output={
        "token_usage": {"prompt_tokens": 20000, "completion_tokens": 200,
                       "prompt_tokens_details": {"cached_tokens": 18000}},
    } if aggregate else None)
    token = set_execution_context(ExecutionContext(user_id="fixture"))
    try:
        await UsageMeterCallback("fixture-model").on_llm_end(result)
        await flush_usage()
    finally:
        reset_execution_context(token)
    assert record.await_count == (1 if aggregate else groups)
    assert record.call_args.kwargs["cache_read_tokens"] == (18000 if aggregate else 9000)


def test_cached_input_is_not_billed_twice(rates):
    price = pricing.usage_price("fixture-model", 10000, 100, cache_read_tokens=9000, cache_write_tokens=1000)
    assert price.estimated_cost_usd == 0.0051


def test_mixed_cache_lifetimes_use_reviewed_rates(rates):
    price = pricing.usage_price("fixture-model", 10000, 100, cache_read_tokens=8000,
                                cache_write_tokens=1000, cache_write_tokens_by_ttl={"5m": 750, "1h": 250})
    assert price.estimated_cost_usd == 0.007275


def test_missing_read_or_extended_write_price_is_not_free(rates, monkeypatch):
    monkeypatch.setattr(pricing, "get_entry", lambda _: replace(rates, cost_per_1k_cache_read=None))
    price = pricing.usage_price("fixture-model", 10000, 100, cache_read_tokens=9000)
    assert price.cost_status == "unpriced" and price.estimated_cost_usd is None
    monkeypatch.setattr(pricing, "get_entry", lambda _: replace(rates, cache_write_rates=()))
    price = pricing.usage_price("fixture-model", 10000, 100, cache_write_tokens=1000,
                                cache_write_tokens_by_ttl={"1h": 1000})
    assert price.cost_source == "missing_cache_price" and price.estimated_cost_usd is None


def test_unreported_cache_usage_is_identified_as_a_base_estimate(rates):
    price = pricing.usage_price("fixture-model", 10000, 100)
    assert price.estimated_cost_usd == 0.0208
    assert price.cost_source == "model_catalogue_base_estimate"
    assert token_details({"prompt_tokens": 100, "completion_tokens": 10}) == {
        "input_tokens": 100, "output_tokens": 10,
    }


def test_reviewed_rates_use_model_specific_regional_prices_and_explicit_currency_conversion():
    from scripts.configure_cache_rates import reviewed_configuration
    flash = SimpleNamespace(id='glm-5.3-flash-mistral', provider='mistral', provider_model_id='zai-glm-5-3-flash', configuration={})
    assert reviewed_configuration(flash, .92)['cost_per_1k_cache_read'] == .033 / 1000
    scaleway = SimpleNamespace(id='deepseek-v4-flash-0731', provider='scaleway', provider_model_id='deepseek-v4-flash-0731', configuration={})
    config = reviewed_configuration(scaleway, .92)
    assert config['cost_per_1k_in'] == .4 / .92 / 1000
    assert config['cost_per_1k_cache_read'] == .08 / .92 / 1000
    assert config['pricing_review']['source_currency'] == 'EUR'
    assert config['pricing_review']['usd_to_eur_estimate'] == .92
    assert config.get('cost_per_1k_cache_write') is None


def test_reviewed_rate_script_does_not_overwrite_manual_rates():
    from scripts.configure_cache_rates import reviewed_configuration
    row = SimpleNamespace(id='glm-5.3-flash-mistral', provider='mistral', provider_model_id='zai-glm-5-3-flash',
                          configuration={'cost_per_1k_cache_read': .003})
    with pytest.raises(ValueError, match='manual review'):
        reviewed_configuration(row, .92)


@pytest.mark.parametrize("usage", [
    {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": 101}},
    {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": -1}},
    {"prompt_tokens": 100, "prompt_tokens_details": {"cached_tokens": True}},
    {"input_tokens": 100, "output_tokens": 10, "output_token_details": {"reasoning": 11}},
])
def test_invalid_details_cannot_create_a_cache_discount(usage):
    with pytest.raises(ValueError):
        token_details(usage)


@pytest.mark.asyncio
async def test_cache_details_and_cost_are_persisted_without_repricing_old_rows(rates, session_factory, monkeypatch):
    monkeypatch.setattr("app.domains.usage.services.token_tracker.tenant_scoped_session", session_factory)
    await record_usage(None, "coding", "fixture-model", 10000, 100, cache_read_tokens=9000,
                       cache_write_tokens=1000, reasoning_tokens=40)
    async with session_factory() as db:
        old = await db.scalar(select(TokenUsage))
        saved = (old.estimated_cost_usd, old.pricing_version, old.pricing_snapshot)
        assert old.pricing_snapshot["cache_read_per_1k"] == 0.0002
        assert (old.cache_read_tokens, old.cache_write_tokens, old.reasoning_tokens) == (9000, 1000, 40)
    monkeypatch.setattr(pricing, "CATALOGUE", (replace(rates, cost_per_1k_cache_read=0.0001),))
    assert pricing.pricing_table_version() != saved[1]
    async with session_factory() as db:
        old = await db.scalar(select(TokenUsage))
        assert (old.estimated_cost_usd, old.pricing_version, old.pricing_snapshot) == saved
