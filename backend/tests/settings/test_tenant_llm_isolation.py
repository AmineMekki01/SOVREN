"""Regression tests: one tenant's LLM config must never leak into another's."""

from app.core.tracing import (
    DEFAULT_TRACING_MODE,
    get_tracing_mode,
    reset_tracing_mode,
    set_tracing_mode,
)


def test_falls_back_to_deployment_default_when_unset():
    assert get_tracing_mode() == DEFAULT_TRACING_MODE


def test_tenant_value_overrides_default():
    token = set_tracing_mode("masked")
    try:
        assert get_tracing_mode() == "masked"
    finally:
        reset_tracing_mode(token)


def test_one_tenant_value_does_not_leak_into_another():
    """The core regression: tenant A's setting must not persist into tenant B.

    Each request sets the contextvar and resets it in a finally block. If a
    reset is ever dropped, the next tenant inherits the previous one's config.
    For tracing, this means one tenant's masking silently protecting, or
    failing to protect, another's prompts.
    """
    a = set_tracing_mode("off")
    assert get_tracing_mode() == "off"
    reset_tracing_mode(a)

    b = set_tracing_mode("masked")
    assert get_tracing_mode() == "masked"
    reset_tracing_mode(b)

    assert get_tracing_mode() == DEFAULT_TRACING_MODE


def test_unknown_mode_falls_back_rather_than_disabling_masking():
    """A typo must not silently downgrade to 'off' and start recording prompts."""
    token = set_tracing_mode("nonsense")
    try:
        assert get_tracing_mode() == DEFAULT_TRACING_MODE
    finally:
        reset_tracing_mode(token)


def test_saving_settings_does_not_mutate_global():
    """admin_llm_settings must not write tenant config into app settings.

    `_sync_to_runtime` was exactly that bug. Asserting on the source keeps the
    pattern from being reintroduced under a different name.
    """
    import inspect

    import app.domains.settings.routers.llm as mod

    src = inspect.getsource(mod)
    assert "_sync_to_runtime" not in src
    assert "app_settings." not in src.replace("app_settings import", ""), (
        "tenant settings must never be written into process-global app settings"
    )
