"""Tests for Langfuse trace purging (retention + per-tenant erasure)."""
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.domains.usage.services.langfuse_admin import (
    purge_tenant_traces,
    purge_traces_older_than,
    sync_model_pricing,
    tenant_tag,
)


def _fake_client(pages):
    """Client whose trace.list returns each page in turn."""
    client = MagicMock()
    client.api.trace.list.side_effect = [SimpleNamespace(data=p) for p in pages]
    return client


def _traces(n, prefix="t"):
    return [SimpleNamespace(id=f"{prefix}{i}") for i in range(n)]


def test_tenant_tag_format():
    tid = uuid.uuid4()
    assert tenant_tag(tid) == f"tenant:{tid}"


def test_purge_noop_when_unconfigured(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "langfuse_public_key", "")
    monkeypatch.setattr(settings, "langfuse_secret_key", "")
    assert purge_traces_older_than(30) == 0
    assert purge_tenant_traces(uuid.uuid4()) == 0


def test_retention_disabled_when_days_zero():
    with patch("app.domains.usage.services.langfuse_admin._client") as c:
        assert purge_traces_older_than(0) == 0
        c.assert_not_called()


def test_retention_deletes_old_traces():
    client = _fake_client([_traces(2)])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        deleted = purge_traces_older_than(30)

    assert deleted == 2
    assert "to_timestamp" in client.api.trace.list.call_args.kwargs
    client.api.trace.delete_multiple.assert_called_once_with(trace_ids=["t0", "t1"])


def test_retention_survives_api_failure():
    client = MagicMock()
    client.api.trace.list.side_effect = RuntimeError("langfuse down")
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        assert purge_traces_older_than(30) == 0


def test_tenant_purge_filters_by_tenant_tag():
    tid = uuid.uuid4()
    client = _fake_client([_traces(3)])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        deleted = purge_tenant_traces(tid)

    assert deleted == 3
    assert client.api.trace.list.call_args.kwargs["tags"] == [f"tenant:{tid}"]
    client.api.trace.delete_multiple.assert_called_once_with(trace_ids=["t0", "t1", "t2"])


def test_tenant_purge_raises_on_failure():
    """Erasure must not fail silently - a swallowed error means we would claim
    a tenant's data was deleted when their prompts still exist."""
    client = MagicMock()
    client.api.trace.list.side_effect = RuntimeError("langfuse down")
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        with pytest.raises(RuntimeError):
            purge_tenant_traces(uuid.uuid4())


def test_tenant_purge_paginates():
    """A tenant with more traces than one page must be fully purged."""
    client = _fake_client([_traces(100, "a"), _traces(5, "b")])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        deleted = purge_tenant_traces(uuid.uuid4())

    assert deleted == 105
    assert client.api.trace.list.call_count == 2
    assert client.api.trace.delete_multiple.call_count == 2


def _models_client(existing_names=()):
    client = MagicMock()
    client.api.models.list.return_value = SimpleNamespace(
        data=[SimpleNamespace(model_name=n) for n in existing_names]
    )
    return client


def test_sync_model_pricing_registers_open_weight_and_mistral_models():
    client = _models_client()
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        created = sync_model_pricing()

    assert created == 6
    registered = {c.kwargs["model_name"] for c in client.api.models.create.call_args_list}
    assert registered == {
        "scaleway/glm-5.2",
        "scaleway/deepseek-v4-flash-0731",
        "mistral/zai-glm-5-2",
        "mistral/mistral-large-2512",
        "mistral/mistral-medium-3-5",
        "mistral/mistral-small-2603",
    }
    for c in client.api.models.create.call_args_list:
        assert not c.kwargs["model_name"].startswith("openai/")
        assert not c.kwargs["model_name"].startswith("anthropic/")


def test_sync_model_pricing_skips_already_registered():
    client = _models_client(existing_names=["scaleway/glm-5.2"])
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        created = sync_model_pricing()

    assert created == 5
    registered = {c.kwargs["model_name"] for c in client.api.models.create.call_args_list}
    assert "scaleway/glm-5.2" not in registered


def test_sync_model_pricing_converts_per_1k_price_to_per_token():
    client = _models_client()
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        sync_model_pricing()

    glm_call = next(
        c for c in client.api.models.create.call_args_list
        if c.kwargs["model_name"] == "scaleway/glm-5.2"
    )
    assert glm_call.kwargs["input_price"] == pytest.approx(0.0018 / 1000)
    assert glm_call.kwargs["output_price"] == pytest.approx(0.0055 / 1000)


def test_sync_model_pricing_noop_when_unconfigured(monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "langfuse_public_key", "")
    monkeypatch.setattr(settings, "langfuse_secret_key", "")
    assert sync_model_pricing() == 0


def test_sync_model_pricing_survives_api_failure():
    client = MagicMock()
    client.api.models.list.side_effect = RuntimeError("langfuse down")
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        assert sync_model_pricing() == 0


def test_sync_model_pricing_skips_a_model_that_lost_the_startup_race():
    """Every uvicorn worker runs this at startup and each lists existing
    models before creating -- two workers can both see the same model as
    missing and race to create it. The loser gets Langfuse's "already
    exists" 400 for a model a sibling worker just registered; that must be
    treated as done, not as a failure that aborts the rest of the batch."""
    from langfuse.api.commons.errors.error import Error as LangfuseApiError

    def create(*, model_name, **kwargs):
        if model_name == "scaleway/glm-5.2":
            raise LangfuseApiError({
                "message": "Model name 'scaleway/glm-5.2' already exists in project",
                "error": "InvalidRequestError",
            })

    client = _models_client()
    client.api.models.create.side_effect = create
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        created = sync_model_pricing()

    assert created == 5


def test_sync_model_pricing_still_aborts_on_a_real_langfuse_error():
    """A 400 for a genuinely different reason (bad match_pattern, auth
    trouble, etc.) must not be silently swallowed the same way a benign
    race loss is."""
    from langfuse.api.commons.errors.error import Error as LangfuseApiError

    client = _models_client()
    client.api.models.create.side_effect = LangfuseApiError({
        "message": "match_pattern is not a valid regex", "error": "InvalidRequestError",
    })
    with patch("app.domains.usage.services.langfuse_admin._client", return_value=client):
        assert sync_model_pricing() == 0
