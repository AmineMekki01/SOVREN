"""Safety-contract tests for the sandbox runner (no real Docker daemon)."""
import io
import threading
from unittest.mock import MagicMock, patch

import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient

AUTH = {"X-Sandbox-Token": "test-token"}


def _ref(**overrides):
    ref = {
        "name": "df_1", "display_name": "sales.csv",
        "source_get_url": "https://storage.example.com/source",
        "cache_get_url": "https://storage.example.com/cache",
        "cache_put_url": "https://storage.example.com/cache",
    }
    ref.update(overrides)
    return ref


def _container(logs: bytes = b"42\n", status: int = 0):
    container = MagicMock()
    container.wait.return_value = {"StatusCode": status}
    container.logs.side_effect = [iter([logs]), iter([b""])]
    return container


def test_execute_runs_a_nonroot_networkless_container_and_cleans_it_up():
    with patch("app._docker") as docker_client:
        import app
        container = _container()
        docker_client.containers.run.return_value = container
        app._docker = docker_client
        response = TestClient(app.app).post("/execute", headers=AUTH, json={"code": "print(42)"})

    assert response.status_code == 200
    assert response.json()["stdout"] == "42\n"
    kwargs = docker_client.containers.run.call_args.kwargs
    assert kwargs["network_mode"] == "none"
    assert kwargs["read_only"] is True
    assert kwargs["user"] == "1000:1000"
    assert kwargs["cap_drop"] == ["ALL"]
    assert kwargs["pids_limit"] == app.PIDS_LIMIT
    container.remove.assert_called_once_with(force=True)


def test_dataframe_identifier_rejects_traversal_and_absolute_paths():
    import app
    client = TestClient(app.app)
    for name in ("../../etc/passwd", "/tmp/evil", "sales.csv", "df-1"):
        response = client.post("/execute", headers=AUTH, json={"code": "print(1)", "dataframe_refs": [_ref(name=name)]})
        assert response.status_code == 422


def test_cache_parquet_is_validated_before_frame_materialization(tmp_path, monkeypatch):
    import app
    parquet = io.BytesIO()
    pd.DataFrame({"a": [1, 2]}).to_parquet(parquet)

    def download(url, target, **_kwargs):
        target.write_bytes(parquet.getvalue())
        return True

    monkeypatch.setattr(app, "_assert_fetchable", lambda _url: None)
    monkeypatch.setattr(app, "_stream_download", download)
    rows, truncated = app._resolve_dataframes([_ref()], tmp_path)
    assert rows == {"sales.csv": 2}
    assert truncated == {"sales.csv": False}


def test_cache_miss_downloads_source_and_cache_write_requires_success(tmp_path, monkeypatch):
    """A miss may use the source, but a failed cache PUT is never ignored."""
    import app
    real_put_cache = app._put_cache

    def download(url, target, **_kwargs):
        if url.endswith("cache"):
            return False
        target.write_bytes(b"amount\n10\n20\n")
        return True

    monkeypatch.setattr(app, "_assert_fetchable", lambda _url: None)
    monkeypatch.setattr(app, "_stream_download", download)
    monkeypatch.setattr(app, "_put_cache", lambda *_args: None)
    rows, _ = app._resolve_dataframes([_ref()], tmp_path)
    assert rows == {"sales.csv": 2}

    path = tmp_path / "cache.parquet"
    path.write_bytes(b"cache")
    client = MagicMock()
    client.__enter__.return_value = client
    client.put.return_value = MagicMock(is_success=False)
    monkeypatch.setattr(app, "_put_cache", real_put_cache)
    monkeypatch.setattr(app, "_pinned_client", lambda *_args: client)
    with pytest.raises(app.SandboxFetchError, match="could not save"):
        app._put_cache("https://storage.example.com/cache", path)


def test_stream_download_stops_at_the_compressed_byte_limit(tmp_path, monkeypatch):
    import app

    response = MagicMock(status_code=200, is_success=True, headers={})
    response.iter_bytes.return_value = iter([b"123", b"456"])
    stream = MagicMock()
    stream.__enter__.return_value = response
    client = MagicMock()
    client.__enter__.return_value = client
    client.stream.return_value = stream
    monkeypatch.setattr(app, "MAX_DOWNLOAD_BYTES", 5)
    monkeypatch.setattr(app, "_pinned_client", lambda *_args: client)
    target = tmp_path / "download"
    with pytest.raises(app.SandboxResourceLimitError, match="download_compressed"):
        app._stream_download("https://storage.example.com/source", target, workdir=tmp_path, required=True, timeout=1)
    assert not target.exists()


def test_csv_is_parsed_incrementally_and_stops_at_row_ceiling(tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "ROW_CEILING", 3)
    payload = b"a\n1\n2\n3\n4\n"

    def download(url, target, **_kwargs):
        if url.endswith("cache"):
            return False
        target.write_bytes(payload)
        return True

    monkeypatch.setattr(app, "_assert_fetchable", lambda _url: None)
    monkeypatch.setattr(app, "_stream_download", download)
    monkeypatch.setattr(app, "_put_cache", lambda *_args: None)
    rows, truncated = app._resolve_dataframes([_ref()], tmp_path)
    assert rows == {"sales.csv": 3}
    assert truncated == {"sales.csv": True}


def test_xlsx_expansion_ratio_and_chart_limits_are_rejected(tmp_path, monkeypatch):
    import app
    xlsx = tmp_path / "input.xlsx"
    with __import__("zipfile").ZipFile(xlsx, "w") as archive:
        archive.writestr("xl/sharedStrings.xml", b"x" * 10_000, compress_type=__import__("zipfile").ZIP_DEFLATED)
    monkeypatch.setattr(app, "MAX_DECOMPRESSED_BYTES", 100)
    with pytest.raises(app.SandboxResourceLimitError):
        app._validate_xlsx_archive(xlsx)

    output = tmp_path / "output"; output.mkdir()
    monkeypatch.setattr(app, "MAX_CHART_COUNT", 1)
    (output / "one.json").write_text("{}")
    (output / "two.json").write_text("{}")
    charts, notes = app._collect_charts(tmp_path)
    assert charts == {"one": {}}
    assert len(notes) == 1 and "limit is 1" in notes[0]


def test_dns_rebinding_to_private_address_is_rejected_before_connect(monkeypatch):
    import app
    origin = app.FetchOrigin("https", "storage.example.com", 443, False)
    transport = app.PinnedFetchTransport(origin, transport=httpx.MockTransport(lambda request: httpx.Response(200)))
    monkeypatch.setattr(app, "_resolve_addresses", lambda *_args: (app.ipaddress.ip_address("127.0.0.1"),))
    with pytest.raises(app.SandboxFetchError, match="non-public"):
        transport.handle_request(httpx.Request("GET", "https://storage.example.com/object"))


def test_stdout_and_stderr_are_capped_with_a_structured_error(tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "MAX_STDOUT_BYTES", 4)
    with patch("app._docker") as docker_client:
        container = _container(logs=b"123456")
        docker_client.containers.run.return_value = container
        app._docker = docker_client
        result = app._run_in_container("host/workdir", tmp_path, timeout_seconds=1)
    assert result.detail is not None
    assert result.detail.code == "resource_limit_exceeded"
    assert result.detail.resource == "stdout"
    container.remove.assert_called_once_with(force=True)


def test_timeout_cleanup_and_isolated_workdirs(tmp_path, monkeypatch):
    import app

    monkeypatch.setattr(app, "CONTAINER_WORKDIR_ROOT", tmp_path)
    monkeypatch.setattr(app, "HOST_WORKDIR_ROOT", str(tmp_path))
    first, _ = app._make_workdir()
    second, _ = app._make_workdir()
    assert first != second
    (first / "private.txt").write_text("first")
    assert not (second / "private.txt").exists()

    killed = threading.Event()
    container = _container()
    container.wait.side_effect = lambda timeout: (killed.wait(timeout=2), {"StatusCode": 137})[1]
    container.kill.side_effect = killed.set
    with patch("app._docker") as docker_client:
        docker_client.containers.run.return_value = container
        app._docker = docker_client
        result = app._run_in_container("host/workdir", first, timeout_seconds=1)
    assert result.detail is not None
    assert result.detail.code == "execution_timeout"
    container.kill.assert_called_once()
    container.remove.assert_called_once_with(force=True)
    assert not [thread for thread in threading.enumerate() if thread.name == "sandbox-watchdog"]


def test_resource_errors_are_machine_readable_and_workdirs_are_removed(tmp_path, monkeypatch):
    import app
    monkeypatch.setattr(app, "CONTAINER_WORKDIR_ROOT", tmp_path)
    response = TestClient(app.app).post("/execute", headers=AUTH, json={"code": "print(1)" * 100_001})
    assert response.status_code == 422

    error = app._error_response(app.SandboxResourceLimitError("download_compressed", 10))
    assert error.error_detail == app.SandboxErrorDetail(code="resource_limit_exceeded", resource="download_compressed", limit=10, unit="bytes")
    assert list(tmp_path.iterdir()) == []


def test_auth_and_private_metadata_sources_are_refused():
    import app
    client = TestClient(app.app)
    assert client.post("/execute", json={"code": "print(1)"}).status_code == 401
    with pytest.raises(app.SandboxFetchError):
        app._assert_fetchable("http://169.254.169.254/latest/meta-data/")
