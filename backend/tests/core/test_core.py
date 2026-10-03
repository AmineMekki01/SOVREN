"""Tests for core utility modules: security, encryption, pricing, config, logging."""

import jwt
import pytest
from cryptography.fernet import Fernet

from app.core.config import Settings, settings
from app.core.encryption import EncryptionService
from app.core.logging import configure_logging, get_logger
from app.core.pricing import estimate_cost
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_hash_and_verify_password():
    hashed = hash_password("mysecret")
    assert verify_password("mysecret", hashed) is True


def test_verify_password_wrong():
    hashed = hash_password("mysecret")
    assert verify_password("wrong", hashed) is False


def test_create_and_decode_token():
    import uuid

    uid = uuid.uuid4()
    token = create_access_token(uid, "user")
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid)
    assert payload["role"] == "user"


def test_decode_expired_token():
    import uuid
    from datetime import UTC, datetime, timedelta

    uid = uuid.uuid4()
    payload = {
        "sub": str(uid),
        "role": "user",
        "exp": datetime.now(UTC) - timedelta(hours=1),
        "iat": datetime.now(UTC),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(token)


def test_decode_invalid_token():
    with pytest.raises(jwt.PyJWTError):
        decode_access_token("garbage.token.here")


def test_encrypt_decrypt_roundtrip(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "fernet_key", key)
    svc = EncryptionService()
    encrypted = svc.encrypt("my secret data")
    assert encrypted != "my secret data"
    assert svc.decrypt(encrypted) == "my secret data"


def test_decrypt_wrong_key(monkeypatch):
    key1 = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "fernet_key", key1)
    svc1 = EncryptionService()
    encrypted = svc1.encrypt("data")

    key2 = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "fernet_key", key2)
    svc2 = EncryptionService()
    with pytest.raises(Exception):
        svc2.decrypt(encrypted)


def test_encrypt_empty_string(monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "fernet_key", key)
    svc = EncryptionService()
    encrypted = svc.encrypt("")
    assert svc.decrypt(encrypted) == ""


def test_no_fernet_key_raises(monkeypatch):
    monkeypatch.setattr(settings, "fernet_key", "")
    with pytest.raises(RuntimeError, match="FERNET_KEY is required"):
        EncryptionService()


def test_estimate_cost_known_model():
    cost = estimate_cost("gpt-5.6-terra", input_tokens=1000, output_tokens=1000)
    assert cost == round(1000 / 1000 * 0.0025 + 1000 / 1000 * 0.015, 6)


def test_estimate_cost_does_not_prefix_match():
    """'gpt-5.6-terra-custom' is not gpt-5.6-terra. The old prefix lookup
    mispriced any id that extended a real one."""
    assert estimate_cost("gpt-5.6-terra-custom", input_tokens=100, output_tokens=50) == 0.0


def test_estimate_cost_unknown_model_returns_zero_not_raises():
    """A missing price is a reporting gap. Raising would take chat down for
    any model whose price has not been filled in yet."""
    assert estimate_cost("nonexistent-model", 100, 100) == 0.0


def test_estimate_cost_zero_tokens():
    cost = estimate_cost("gpt-5.6-terra", 0, 0)
    assert cost == 0.0


def test_estimate_cost_calculation():
    cost = estimate_cost("gpt-5.6-luna", input_tokens=500, output_tokens=200)
    expected = round(500 / 1000 * 0.001 + 200 / 1000 * 0.006, 6)
    assert cost == expected


def test_settings_has_required_fields():
    assert settings.app_name
    assert settings.jwt_secret
    assert settings.database_url
    assert settings.qdrant_url
    assert settings.redis_url


def test_settings_defaults():
    s = Settings()
    assert s.environment == "development"
    assert s.app_name == "Sovren"
    assert "http://localhost:5173" in s.cors_origins


def test_configure_logging():
    configure_logging()


def test_get_logger():
    logger = get_logger("test_module")
    assert logger.name == "test_module"


def test_json_formatter_basic():
    import json as _json
    import logging as _logging

    from app.core.logging import JsonFormatter

    formatter = JsonFormatter()
    record = _logging.LogRecord(
        name="test.module",
        level=_logging.WARNING,
        pathname="test.py",
        lineno=1,
        msg="agent_response",
        args=(),
        exc_info=None,
    )
    output = formatter.format(record)
    parsed = _json.loads(output)
    assert parsed["level"] == "warning"
    assert parsed["event"] == "agent_response"
    assert parsed["logger"] == "test.module"
    assert "timestamp" in parsed


def test_json_formatter_extra_fields():
    import json as _json
    import logging as _logging

    from app.core.logging import JsonFormatter

    formatter = JsonFormatter()
    record = _logging.LogRecord(
        name="app.domains.agents.graph.builder",
        level=_logging.WARNING,
        pathname="graph.py",
        lineno=100,
        msg="agent_response",
        args=(),
        exc_info=None,
    )
    record.agent = "it_agent"
    record.len = 1234
    record.conv = "abc-123"
    output = formatter.format(record)
    parsed = _json.loads(output)
    assert parsed["agent"] == "it_agent"
    assert parsed["len"] == 1234
    assert parsed["conv"] == "abc-123"


def test_json_formatter_exception():
    import json as _json
    import logging as _logging

    from app.core.logging import JsonFormatter

    formatter = JsonFormatter()
    try:
        raise ValueError("test error")
    except ValueError:
        import sys
        exc_info = sys.exc_info()
    record = _logging.LogRecord(
        name="test.module",
        level=_logging.ERROR,
        pathname="test.py",
        lineno=1,
        msg="something failed",
        args=(),
        exc_info=exc_info,
    )
    output = formatter.format(record)
    parsed = _json.loads(output)
    assert "exception" in parsed
    assert "ValueError" in parsed["exception"]


def test_configure_logging_production_json(monkeypatch):
    import io
    import json as _json
    import logging as _logging

    from app.core.config import settings
    from app.core.logging import JsonFormatter, configure_logging

    monkeypatch.setattr(settings, "environment", "production")
    configure_logging()

    root = _logging.getLogger()
    handler = root.handlers[0]
    assert isinstance(handler.formatter, JsonFormatter)

    stream = io.StringIO()
    handler.stream = stream

    logger = _logging.getLogger("test.production")
    logger.warning("agent_response", extra={"agent": "it_agent", "len": 1234, "conv": "abc-123"})

    parsed = _json.loads(stream.getvalue().strip())
    assert parsed["level"] == "warning"
    assert parsed["event"] == "agent_response"
    assert parsed["agent"] == "it_agent"
    assert parsed["len"] == 1234
    assert parsed["conv"] == "abc-123"

    monkeypatch.setattr(settings, "environment", "development")
    configure_logging()


def test_configure_logging_development_text(monkeypatch):
    import logging as _logging

    from app.core.config import settings
    from app.core.logging import JsonFormatter, configure_logging

    monkeypatch.setattr(settings, "environment", "development")
    configure_logging()

    root = _logging.getLogger()
    handler = root.handlers[0]
    assert isinstance(handler.formatter, _logging.Formatter)
    assert not isinstance(handler.formatter, JsonFormatter)


def test_tenant_config_defaults():
    from app.core.config import settings
    assert settings.default_tenant_id
    assert settings.database_url_migrations


def test_settings_refuses_a_weak_or_missing_jwt_secret():
    """The signing key for every token in the system is validated at
    construction, so a bad one stops the process instead of surfacing later.

    Empty and short fail very differently in the wild, which is why both are
    covered here: PyJWT raises InvalidKeyError on an empty HMAC key, so that
    case merely 500s the first login; a short key mints and verifies tokens
    perfectly well (only an InsecureKeyLengthWarning in the log) while being
    brute-forceable offline from one captured token.
    """
    import pytest

    from app.core.config import MIN_JWT_SECRET_LENGTH, Settings

    for bad in ("", "short", "x" * (MIN_JWT_SECRET_LENGTH - 1)):
        with pytest.raises(ValueError, match="JWT_SECRET must be at least"):
            Settings(jwt_secret=bad)

    assert Settings(jwt_secret="x" * MIN_JWT_SECRET_LENGTH).jwt_secret
