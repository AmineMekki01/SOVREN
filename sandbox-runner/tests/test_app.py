"""Unit tests for the /execute endpoint's request/response contract.
Mocks docker.from_env() so these run without a real Docker daemon."""
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

AUTH = {"X-Sandbox-Token": "test-token"}


def test_execute_returns_stdout_on_success():
    with patch("app._docker") as mock_docker:
        container = MagicMock()
        container.wait.return_value = {"StatusCode": 0}
        container.logs.return_value = b"42\n"
        container.status = "exited"
        mock_docker.containers.run.return_value = container
        import app
        app._docker = mock_docker
        client = TestClient(app.app)
        res = client.post("/execute", headers=AUTH, json={"code": "print(42)"})
        assert res.status_code == 200
        assert res.json()["stdout"] == "42\n"
        assert res.json()["error"] is None
        run_kwargs = mock_docker.containers.run.call_args.kwargs
        assert run_kwargs["read_only"] is True
        assert list(run_kwargs["volumes"].values())[0]["bind"] == "/workspace"


def test_run_in_container_watchdog_uses_the_requested_timeout_not_a_fixed_constant():
    """The watchdog that force-kills a hung container must scale with the
    caller's own timeout_seconds -- a fixed constant either kills a request
    that asked for a longer timeout early (reported as a bogus "timed out"),
    or, for a request under the constant, never gets a chance to fire
    before container.wait() times out first and loses the informative
    error message to the generic exception branch."""
    import threading

    with patch("app._docker") as mock_docker:
        import app

        kill_event = threading.Event()
        captured_sleep_seconds = {}

        def fake_sleep(seconds):
            captured_sleep_seconds["value"] = seconds

        container = MagicMock()
        container.status = "running"
        container.logs.return_value = b""
        container.kill.side_effect = kill_event.set

        def fake_wait(timeout):
            kill_event.wait(timeout=2)
            return {"StatusCode": 137}

        container.wait.side_effect = fake_wait
        mock_docker.containers.run.return_value = container
        app._docker = mock_docker

        with patch("app.time.sleep", side_effect=fake_sleep):
            stdout, error = app._run_in_container("host/workdir", timeout_seconds=90)

    assert captured_sleep_seconds["value"] == 90
    assert error == "execution timed out"


def test_execute_returns_error_on_nonzero_exit():
    with patch("app._docker") as mock_docker:
        container = MagicMock()
        container.wait.return_value = {"StatusCode": 1}
        container.logs.return_value = b"Traceback...\nValueError: boom\n"
        container.status = "exited"
        mock_docker.containers.run.return_value = container
        import app
        app._docker = mock_docker
        client = TestClient(app.app)
        res = client.post("/execute", headers=AUTH, json={"code": "raise ValueError('boom')"})
        assert res.status_code == 200
        assert res.json()["error"] is not None
        assert "boom" in res.json()["error"]


def test_resolve_dataframe_uses_cache_when_available(tmp_path, monkeypatch):
    """A dataframe_ref whose cache_get_url returns 200 must be used directly
    -- the source file must never be re-fetched/re-parsed."""
    import io

    import pandas as pd

    import app

    monkeypatch.setattr(app, "ALLOWED_PRIVATE_FETCH_HOSTS", {"x"})

    buf = io.BytesIO()
    pd.DataFrame({"a": [1, 2, 3]}).to_parquet(buf)
    fake_parquet_bytes = buf.getvalue()

    with patch("app.requests.get") as mock_get:
        cache_response = MagicMock(status_code=200, content=fake_parquet_bytes)
        mock_get.return_value = cache_response

        row_counts, truncated = app._resolve_dataframes(
            [{"name": "sales", "source_get_url": "http://x/source", "cache_get_url": "http://x/cache", "cache_put_url": "http://x/put"}],
            tmp_path,
        )
        cached_file = tmp_path / "data" / "sales.parquet"
        assert cached_file.read_bytes() == fake_parquet_bytes
        assert row_counts["sales"] == 3
        assert truncated["sales"] is False
        mock_get.assert_called_once_with("http://x/cache", timeout=30, allow_redirects=False)


def test_resolve_dataframe_fetches_and_caches_on_miss(tmp_path, monkeypatch):
    """A cache miss (non-200) must fall back to the source URL, parse it,
    write the parquet cache locally for the sandbox, and PUT it back to the
    cache_put_url so later calls hit the cache instead."""
    import pandas as pd

    import app

    monkeypatch.setattr(app, "ALLOWED_PRIVATE_FETCH_HOSTS", {"x"})

    csv_bytes = b"a,b\n1,2\n3,4\n"

    def fake_get(url, timeout, allow_redirects=True):
        if url == "http://x/cache":
            return MagicMock(status_code=404)
        if url == "http://x/source":
            return MagicMock(status_code=200, content=csv_bytes, raise_for_status=lambda: None)
        raise AssertionError(f"unexpected GET {url}")

    with patch("app.requests.get", side_effect=fake_get), patch("app.requests.put") as mock_put:
        row_counts, truncated = app._resolve_dataframes(
            [{"name": "sales.csv", "source_get_url": "http://x/source", "cache_get_url": "http://x/cache", "cache_put_url": "http://x/put"}],
            tmp_path,
        )
        cached_file = tmp_path / "data" / "sales.csv.parquet"
        assert cached_file.exists()
        assert pd.read_parquet(cached_file).to_dict() == {"a": {0: 1, 1: 3}, "b": {0: 2, 1: 4}}
        assert row_counts["sales.csv"] == 2
        assert truncated["sales.csv"] is False
        mock_put.assert_called_once()
        assert mock_put.call_args.args[0] == "http://x/put"


def test_collect_charts_reads_output_json(tmp_path):
    import app

    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / "revenue.json").write_text('{"data": [], "layout": {"title": "Test"}}')

    charts = app._collect_charts(tmp_path)
    assert charts == {"revenue": {"data": [], "layout": {"title": "Test"}}}


def test_collect_charts_drops_unreadable_files(tmp_path):
    import app

    output_dir = tmp_path / "output"
    output_dir.mkdir()
    (output_dir / "broken.json").write_text("not valid json {{{")

    charts = app._collect_charts(tmp_path)
    assert charts == {}


def test_collect_charts_returns_empty_when_no_output_dir(tmp_path):
    import app

    assert app._collect_charts(tmp_path) == {}


def test_two_concurrent_execute_calls_run_in_parallel_not_serialized():
    """uvicorn runs this service with a single worker/event loop -- if
    /execute's Docker SDK calls run synchronously on that loop instead of
    being offloaded via asyncio.to_thread, the loop has no chance to
    interleave (there's no await point inside the blocking stretch), so a
    second concurrent call -- or /health, or anything else -- can't even
    start until the first one fully completes. Two calls that each block
    for BLOCK_SECONDS take ~BLOCK_SECONDS total if truly concurrent, or
    ~2x that if serialized; the threshold sits well below 2x so this only
    passes when they actually overlapped.
    """
    import asyncio
    import time

    from httpx import ASGITransport, AsyncClient

    import app as app_module

    BLOCK_SECONDS = 0.3

    async def _run():
        with patch("app._docker") as mock_docker:
            def slow_wait(*args, **kwargs):
                time.sleep(BLOCK_SECONDS)
                return {"StatusCode": 0}

            def make_container(*args, **kwargs):
                container = MagicMock()
                container.wait.side_effect = slow_wait
                container.logs.return_value = b"ok\n"
                container.status = "exited"
                return container

            mock_docker.containers.run.side_effect = make_container
            app_module._docker = mock_docker

            transport = ASGITransport(app=app_module.app)
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                start = time.monotonic()
                res1, res2 = await asyncio.gather(
                    client.post("/execute", headers=AUTH, json={"code": "print(1)"}),
                    client.post("/execute", headers=AUTH, json={"code": "print(2)"}),
                )
                elapsed = time.monotonic() - start

        assert res1.status_code == 200
        assert res2.status_code == 200
        return elapsed

    elapsed = asyncio.run(_run())
    assert elapsed < BLOCK_SECONDS * 1.6


def test_execute_rejects_a_missing_or_wrong_token():
    """/execute runs arbitrary code from the process holding the Docker socket.
    It was unauthenticated, so anything that could reach port 8100 -- any pod in
    the namespace, a compromised sidecar -- could execute on the host."""
    import app

    client = TestClient(app.app)
    assert client.post("/execute", json={"code": "print(1)"}).status_code == 401
    assert client.post(
        "/execute", headers={"X-Sandbox-Token": "wrong"}, json={"code": "print(1)"}
    ).status_code == 401


def test_health_stays_unauthenticated():
    """A kubelet probe has no token to present."""
    import app

    assert TestClient(app.app).get("/health").status_code == 200


def test_execute_rejects_a_timeout_above_the_ceiling():
    import app

    client = TestClient(app.app)
    res = client.post(
        "/execute", headers=AUTH, json={"code": "print(1)", "timeout_seconds": 999999}
    )
    assert res.status_code == 422


def test_assert_fetchable_refuses_private_and_metadata_targets():
    """The refs are caller-supplied URLs that this process fetches, so without
    this guard the one service with Docker socket access doubles as an SSRF
    proxy into cloud metadata and cluster-internal services."""
    import pytest

    import app

    for url in (
        "http://169.254.169.254/latest/meta-data/iam/security-credentials/",
        "http://127.0.0.1:8000/api/admin",
        "http://10.0.0.5/internal",
        "http://[::1]:9000/",
        "file:///etc/passwd",
    ):
        with pytest.raises(ValueError):
            app._assert_fetchable(url)


def test_assert_fetchable_allows_a_public_host():
    import app

    app._assert_fetchable("https://s3.eu-west-3.amazonaws.com/bucket/key?X-Amz-Signature=x")


def test_assert_fetchable_honours_the_private_host_allowlist(monkeypatch):
    """An in-cluster object store (MinIO) resolves private by design, so it has
    to be opt-in-able without weakening the default."""
    import pytest

    import app

    with pytest.raises(ValueError):
        app._assert_fetchable("http://localhost:9000/bucket/key")

    monkeypatch.setattr(app, "ALLOWED_PRIVATE_FETCH_HOSTS", {"localhost"})
    app._assert_fetchable("http://localhost:9000/bucket/key")


def test_resolve_dataframes_refuses_a_metadata_url_before_fetching(tmp_path, monkeypatch):
    """The guard must run before requests.get, not merely alongside it."""
    import pytest

    import app

    def _explode(*a, **kw):
        raise AssertionError("must not reach the network")

    monkeypatch.setattr(app.requests, "get", _explode)
    monkeypatch.setattr(app.requests, "put", _explode)

    refs = [{
        "name": "sales",
        "source_get_url": "http://169.254.169.254/latest/meta-data/",
        "cache_get_url": "http://169.254.169.254/latest/meta-data/",
        "cache_put_url": "http://169.254.169.254/latest/meta-data/",
    }]
    with pytest.raises(ValueError):
        app._resolve_dataframes(refs, tmp_path)


def test_container_runs_with_pid_and_capability_limits():
    with patch("app._docker") as mock_docker:
        container = MagicMock()
        container.wait.return_value = {"StatusCode": 0}
        container.logs.return_value = b"ok\n"
        container.status = "exited"
        mock_docker.containers.run.return_value = container
        import app
        app._docker = mock_docker
        client = TestClient(app.app)
        assert client.post("/execute", headers=AUTH, json={"code": "print(1)"}).status_code == 200

        kwargs = mock_docker.containers.run.call_args.kwargs
        assert kwargs["network_mode"] == "none"
        assert kwargs["read_only"] is True
        assert kwargs["cap_drop"] == ["ALL"]
        assert kwargs["security_opt"] == ["no-new-privileges"]
        assert kwargs["pids_limit"] == app.PIDS_LIMIT
