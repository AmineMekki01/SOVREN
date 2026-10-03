import pytest

from app.domains.knowledge.services.embeddings import EMBED_DIM, EMBED_MODEL, ScalewayEmbeddings


def test_embedding_config_is_pinned():
    """Not settings. Changing the dimension invalidates every vector already in
    Qdrant, so it must be a deliberate code change paired with a reindex."""
    assert EMBED_MODEL == "qwen3-embedding-8b"
    assert EMBED_DIM == 2048


def test_requests_carry_the_dimensions_parameter(monkeypatch):
    """Scaleway honours `dimensions`; omitting it returns 4096-dim vectors that
    Qdrant rejects against a 2048 collection."""
    captured = {}

    class _Resp:
        status_code = 200

        def json(self):
            return {"data": [{"embedding": [0.0] * EMBED_DIM}]}

        def raise_for_status(self):
            pass

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update(json)
        return _Resp()

    monkeypatch.setattr("app.domains.knowledge.services.embeddings.requests.post", fake_post)
    ScalewayEmbeddings().embed_query("bonjour")

    assert captured["model"] == EMBED_MODEL
    assert captured["dimensions"] == EMBED_DIM


def test_wrong_dimension_response_raises(monkeypatch):
    """If the API stops honouring `dimensions`, fail loudly at the source rather
    than letting Qdrant reject inserts far downstream."""

    class _Resp:
        status_code = 200

        def json(self):
            return {"data": [{"embedding": [0.0] * 4096}]}

        def raise_for_status(self):
            pass

    monkeypatch.setattr("app.domains.knowledge.services.embeddings.requests.post", lambda *a, **k: _Resp())

    with pytest.raises(ValueError, match="2048"):
        ScalewayEmbeddings().embed_query("bonjour")


def test_documents_are_batched(monkeypatch):
    """A single request with hundreds of inputs times out; batching keeps each
    call bounded."""
    calls = []

    class _Resp:
        status_code = 200

        def __init__(self, n):
            self._n = n

        def json(self):
            return {"data": [{"embedding": [0.0] * EMBED_DIM} for _ in range(self._n)]}

        def raise_for_status(self):
            pass

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(len(json["input"]))
        return _Resp(len(json["input"]))

    monkeypatch.setattr("app.domains.knowledge.services.embeddings.requests.post", fake_post)
    out = ScalewayEmbeddings().embed_documents(["x"] * 70)

    assert len(out) == 70
    assert len(calls) > 1, "70 documents should span multiple batches"
    assert max(calls) <= 32
