"""The OpenAPI spec lists every route, schema and the platform/tenant split,
and FastAPI attaches no auth dependencies to the docs routes -- so serving
them is a decision, not a default."""
import pytest
from fastapi.testclient import TestClient


def _client(monkeypatch, enabled: bool) -> TestClient:
    from app.core import config as config_module

    monkeypatch.setattr(config_module.settings, "enable_api_docs", enabled)
    import app.main as main_module

    return TestClient(main_module.create_app())


def test_the_field_default_is_closed():
    """The failure mode this guards against is a deploy that never sets the
    flag: it must stay closed, not fall open. Asserted on the field default
    rather than Settings(), which resolves from the ambient environment (the
    dev container sets ENABLE_API_DOCS=true on purpose)."""
    from app.core.config import Settings

    assert Settings.model_fields["enable_api_docs"].default is False


@pytest.mark.parametrize("path", ["/api/docs", "/api/openapi.json"])
def test_docs_routes_are_absent_when_disabled(monkeypatch, path):
    with _client(monkeypatch, False) as client:
        assert client.get(path).status_code == 404


@pytest.mark.parametrize("path", ["/api/docs", "/api/openapi.json"])
def test_docs_routes_are_served_when_enabled(monkeypatch, path):
    with _client(monkeypatch, True) as client:
        assert client.get(path).status_code == 200
