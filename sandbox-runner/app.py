"""Isolated, resource-bounded executor for dataframe analysis.

The runner is the only service permitted to create Docker containers. Treat
every URL, filename, byte stream, log line, and chart produced around that
boundary as untrusted.
"""
import asyncio
import io
import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import socket
import threading
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import docker
import httpx
import pandas as pd
import pyarrow.parquet as pq
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)
app = FastAPI(title="sandbox-runner")
_docker = docker.from_env(timeout=5)

HARNESS_IMAGE = "sovren-analysis-harness:latest"
CONTAINER_WORKDIR_ROOT = Path("/workdirs")
HOST_WORKDIR_ROOT = os.environ["HOST_WORKDIR_ROOT"]
SANDBOX_TOKEN = os.environ["SANDBOX_TOKEN"]

MAX_TIMEOUT_SECONDS = int(os.environ.get("SANDBOX_MAX_TIMEOUT_SECONDS", "120"))
MAX_CONCURRENT_EXECUTIONS = int(os.environ.get("SANDBOX_MAX_CONCURRENT", "4"))
PIDS_LIMIT = int(os.environ.get("SANDBOX_PIDS_LIMIT", "256"))
MEMORY_LIMIT = os.environ.get("SANDBOX_MEMORY_LIMIT", "1g")
MAX_WORKDIR_BYTES = int(os.environ.get("SANDBOX_MAX_WORKDIR_BYTES", str(256 * 1024 * 1024)))
MAX_DOWNLOAD_BYTES = int(os.environ.get("SANDBOX_MAX_DOWNLOAD_BYTES", str(50 * 1024 * 1024)))
MAX_DECOMPRESSED_BYTES = int(os.environ.get("SANDBOX_MAX_DECOMPRESSED_BYTES", str(200 * 1024 * 1024)))
MAX_CACHE_PUT_BYTES = int(os.environ.get("SANDBOX_MAX_CACHE_PUT_BYTES", str(50 * 1024 * 1024)))
MAX_STDOUT_BYTES = int(os.environ.get("SANDBOX_MAX_STDOUT_BYTES", str(256 * 1024)))
MAX_STDERR_BYTES = int(os.environ.get("SANDBOX_MAX_STDERR_BYTES", str(256 * 1024)))
# Charts beyond this limit are dropped, not fatal; the backend execute_code
# tool description tells the model the same number so it splits dashboards.
MAX_CHART_COUNT = int(os.environ.get("SANDBOX_MAX_CHART_COUNT", "20"))
MAX_CHART_BYTES = int(os.environ.get("SANDBOX_MAX_CHART_BYTES", str(512 * 1024)))
MAX_TOTAL_CHART_BYTES = int(os.environ.get("SANDBOX_MAX_TOTAL_CHART_BYTES", str(2 * 1024 * 1024)))
ROW_CEILING = int(os.environ.get("SANDBOX_MAX_ROWS", "200000"))
CSV_CHUNK_ROWS = 10_000
_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
_RESULT_IDENTIFIER = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")

ALLOWED_PRIVATE_FETCH_HOSTS = {
    host.strip().rstrip(".").lower()
    for host in os.environ.get("SANDBOX_ALLOWED_FETCH_HOSTS", "").split(",")
    if host.strip()
}
_execution_slots = asyncio.Semaphore(MAX_CONCURRENT_EXECUTIONS)


class SandboxResourceLimitError(ValueError):
    def __init__(self, resource: str, limit: int, unit: str = "bytes") -> None:
        self.resource, self.limit, self.unit = resource, limit, unit
        super().__init__(f"Sandbox {resource} limit exceeded ({limit} {unit}).")

    @property
    def code(self) -> str:
        return "resource_limit_exceeded"


class SandboxFetchError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class SandboxErrorDetail(BaseModel):
    code: str
    resource: str | None = None
    limit: int | None = None
    unit: str | None = None


class DataframeRef(BaseModel):
    # `name` is a generated safe ID, never a filename.
    name: str
    display_name: str = Field(min_length=1, max_length=255)
    source_get_url: str = Field(min_length=1, max_length=8192)
    cache_get_url: str = Field(min_length=1, max_length=8192)
    cache_put_url: str = Field(min_length=1, max_length=8192)

    @field_validator("name")
    @classmethod
    def _internal_name_only(cls, value: str) -> str:
        if not _IDENTIFIER.fullmatch(value):
            raise ValueError("dataframe name must be a generated identifier")
        return value


class ExecuteRequest(BaseModel):
    code: str = Field(min_length=1, max_length=100_000)
    timeout_seconds: int = Field(default=30, ge=1, le=MAX_TIMEOUT_SECONDS)
    dataframe_refs: list[DataframeRef] = Field(default_factory=list, max_length=25)
    saved_results: dict[str, Any] = Field(default_factory=dict)

    @field_validator("saved_results")
    @classmethod
    def _bounded_results(cls, value):
        if len(value) > 10 or len(json.dumps(value, allow_nan=False).encode()) > 512 * 1024:
            raise ValueError("saved results exceed the input limit")
        return value


class ExecuteResponse(BaseModel):
    stdout: str
    error: str | None = None
    error_detail: SandboxErrorDetail | None = None
    row_counts: dict[str, int] = Field(default_factory=dict)
    truncated: dict[str, bool] = Field(default_factory=dict)
    charts: dict[str, dict] = Field(default_factory=dict)
    results: dict[str, dict] = Field(default_factory=dict)


async def require_token(x_sandbox_token: str = Header(default="")) -> None:
    if not secrets.compare_digest(x_sandbox_token, SANDBOX_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid or missing sandbox token")


def _canonical_hostname(hostname: str) -> str:
    try:
        return hostname.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise SandboxFetchError("invalid_source_url", "Sandbox fetch refused: invalid hostname.") from exc


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return address.is_global and not any((address.is_private, address.is_loopback, address.is_link_local, address.is_multicast, address.is_reserved, address.is_unspecified))


def _resolve_addresses(hostname: str, port: int) -> tuple[ipaddress.IPv4Address | ipaddress.IPv6Address, ...]:
    try:
        records = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        addresses = {ipaddress.ip_address(record[4][0]) for record in records}
    except (OSError, ValueError) as exc:
        raise SandboxFetchError("unresolvable_source_host", "Sandbox fetch refused: hostname cannot be resolved.") from exc
    if not addresses:
        raise SandboxFetchError("unresolvable_source_host", "Sandbox fetch refused: hostname has no addresses.")
    return tuple(sorted(addresses, key=lambda address: (address.version, address.packed)))


@dataclass(frozen=True)
class FetchOrigin:
    scheme: str
    hostname: str
    port: int
    private_host_allowed: bool


def _fetch_origin(url: str) -> FetchOrigin:
    try:
        parsed = urlsplit(url)
        hostname, port = parsed.hostname, parsed.port
    except ValueError as exc:
        raise SandboxFetchError("invalid_source_url", "Sandbox fetch refused: invalid URL.") from exc
    if not hostname or parsed.username is not None or parsed.password is not None:
        raise SandboxFetchError("invalid_source_url", "Sandbox fetch refused: URL host or credentials are invalid.")
    hostname = _canonical_hostname(hostname)
    private_host_allowed = hostname in ALLOWED_PRIVATE_FETCH_HOSTS
    if parsed.scheme == "https":
        effective_port = port or 443
        if not private_host_allowed and effective_port != 443:
            raise SandboxFetchError("invalid_source_url", "Sandbox fetch refused: public HTTPS must use port 443.")
    elif parsed.scheme == "http" and private_host_allowed:
        # Explicitly opted-in internal object stores (e.g. local MinIO) may use HTTP.
        effective_port = port or 80
    else:
        raise SandboxFetchError("invalid_source_url", "Sandbox fetch refused: sources must use HTTPS.")
    addresses = _resolve_addresses(hostname, effective_port)
    if not private_host_allowed and any(not _is_public(address) for address in addresses):
        raise SandboxFetchError("unsafe_source_host", "Sandbox fetch refused: source resolves to a non-public address.")
    return FetchOrigin(parsed.scheme, hostname, effective_port, private_host_allowed)


def _assert_fetchable(url: str) -> None:
    """Validate before I/O. The transport repeats this at connect time and
    pins the resulting IP, closing the DNS-rebinding window."""
    _fetch_origin(url)


class PinnedFetchTransport(httpx.BaseTransport):
    """Connect to a just-validated IP while preserving Host and TLS SNI."""
    def __init__(self, origin: FetchOrigin, transport: httpx.BaseTransport | None = None) -> None:
        self.origin = origin
        self.transport = transport or httpx.HTTPTransport(trust_env=False, retries=0)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        request_host = _canonical_hostname(request.url.host)
        request_port = request.url.port or (443 if request.url.scheme == "https" else 80)
        if request.url.scheme != self.origin.scheme or request_host != self.origin.hostname or request_port != self.origin.port:
            raise SandboxFetchError("unsafe_source_redirect", "Sandbox fetch refused: request changed origin.")
        addresses = _resolve_addresses(self.origin.hostname, self.origin.port)
        if not self.origin.private_host_allowed and any(not _is_public(address) for address in addresses):
            raise SandboxFetchError("unsafe_source_host", "Sandbox fetch refused: source resolves to a non-public address.")
        host_header = self.origin.hostname if self.origin.port in (80, 443) else f"{self.origin.hostname}:{self.origin.port}"
        request.headers["host"] = host_header
        request.url = request.url.copy_with(host=str(addresses[0]))
        if self.origin.scheme == "https":
            request.extensions["sni_hostname"] = self.origin.hostname
        return self.transport.handle_request(request)

    def close(self) -> None:
        self.transport.close()


def _pinned_client(url: str, timeout: float) -> httpx.Client:
    return httpx.Client(transport=PinnedFetchTransport(_fetch_origin(url)), timeout=timeout, follow_redirects=False)


def _workdir_size(workdir: Path) -> int:
    total = 0
    for path in workdir.rglob("*"):
        try:
            if path.is_file(): total += path.stat().st_size
        except OSError:
            continue
    return total


def _assert_workdir_quota(workdir: Path) -> None:
    if _workdir_size(workdir) > MAX_WORKDIR_BYTES:
        raise SandboxResourceLimitError("workdir_disk", MAX_WORKDIR_BYTES)


def _stream_download(url: str, target: Path, *, workdir: Path, required: bool, timeout: float) -> bool:
    """Stream a source/cache object to disk. False is only a cache miss."""
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with _pinned_client(url, timeout) as client, client.stream("GET", url) as response:
            if response.status_code == 404 and not required: return False
            if not response.is_success:
                raise SandboxFetchError("source_download_failed", "Sandbox fetch failed to download a source.")
            content_length = response.headers.get("content-length")
            if content_length and int(content_length) > MAX_DOWNLOAD_BYTES:
                raise SandboxResourceLimitError("download_compressed", MAX_DOWNLOAD_BYTES)
            total = 0
            with target.open("wb") as output:
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > MAX_DOWNLOAD_BYTES:
                        raise SandboxResourceLimitError("download_compressed", MAX_DOWNLOAD_BYTES)
                    output.write(chunk)
                    _assert_workdir_quota(workdir)
        return True
    except Exception:
        target.unlink(missing_ok=True)
        raise


def _validate_parquet(path: Path) -> int:
    try:
        metadata = pq.ParquetFile(path).metadata
    except Exception as exc:
        raise SandboxFetchError("invalid_parquet_cache", "Sandbox cache contains invalid Parquet data.") from exc
    if metadata.num_rows > ROW_CEILING:
        raise SandboxResourceLimitError("parquet_rows", ROW_CEILING, "rows")
    decompressed = sum(metadata.row_group(i).total_byte_size for i in range(metadata.num_row_groups))
    if decompressed > MAX_DECOMPRESSED_BYTES:
        raise SandboxResourceLimitError("parquet_decompressed", MAX_DECOMPRESSED_BYTES)
    return metadata.num_rows


def _validate_xlsx_archive(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > 1_000: raise SandboxResourceLimitError("xlsx_entries", 1_000, "entries")
            compressed = sum(entry.compress_size for entry in entries)
            uncompressed = sum(entry.file_size for entry in entries)
    except zipfile.BadZipFile as exc:
        raise SandboxFetchError("invalid_xlsx", "Sandbox source is not a valid XLSX archive.") from exc
    if uncompressed > MAX_DECOMPRESSED_BYTES: raise SandboxResourceLimitError("xlsx_decompressed", MAX_DECOMPRESSED_BYTES)
    if uncompressed and (compressed == 0 or uncompressed / compressed > 100):
        raise SandboxFetchError("suspicious_xlsx", "Sandbox refused an XLSX with a suspicious expansion ratio.")


def _parse_csv(path: Path) -> tuple[pd.DataFrame, bool]:
    chunks: list[pd.DataFrame] = []
    rows, truncated = 0, False
    try:
        for chunk in pd.read_csv(path, chunksize=CSV_CHUNK_ROWS):
            remaining = ROW_CEILING - rows
            if remaining <= 0:
                truncated = True; break
            if len(chunk) > remaining:
                chunks.append(chunk.head(remaining)); rows += remaining; truncated = True; break
            chunks.append(chunk); rows += len(chunk)
    except Exception as exc:
        raise SandboxFetchError("invalid_csv", "Sandbox could not parse the CSV source.") from exc
    return (pd.concat(chunks, ignore_index=True) if chunks else pd.DataFrame()), truncated


def _parse_source(path: Path, display_name: str) -> tuple[pd.DataFrame, bool]:
    suffix = Path(display_name).suffix.lower()
    if suffix == ".csv": return _parse_csv(path)
    if suffix == ".xlsx": _validate_xlsx_archive(path)
    if suffix not in {".xlsx", ".xls"}:
        raise SandboxFetchError("unsupported_source_format", "Sandbox supports CSV, XLSX, and XLS data sources.")
    try:
        frame = pd.read_excel(path)
    except Exception as exc:
        raise SandboxFetchError("invalid_spreadsheet", "Sandbox could not parse the spreadsheet source.") from exc
    return frame.head(ROW_CEILING), len(frame) > ROW_CEILING


def _write_parquet(frame: pd.DataFrame, target: Path, workdir: Path) -> None:
    buffer = io.BytesIO(); frame.to_parquet(buffer); payload = buffer.getvalue()
    if len(payload) > MAX_CACHE_PUT_BYTES: raise SandboxResourceLimitError("parquet_cache", MAX_CACHE_PUT_BYTES)
    target.write_bytes(payload); _assert_workdir_quota(workdir)


def _put_cache(url: str, path: Path) -> None:
    if path.stat().st_size > MAX_CACHE_PUT_BYTES: raise SandboxResourceLimitError("cache_put", MAX_CACHE_PUT_BYTES)
    with path.open("rb") as payload, _pinned_client(url, 60) as client:
        response = client.put(url, content=payload)
    if not response.is_success: raise SandboxFetchError("cache_put_failed", "Sandbox could not save the dataframe cache.")


def _resolve_dataframes(refs: list[dict], container_workdir: Path) -> tuple[dict[str, int], dict[str, bool]]:
    data_dir = container_workdir / "data"; data_dir.mkdir(parents=True, exist_ok=True)
    row_counts: dict[str, int] = {}; truncated: dict[str, bool] = {}
    for ref in refs:
        for key in ("cache_get_url", "source_get_url", "cache_put_url"): _assert_fetchable(ref[key])
        target = data_dir / f"{ref['name']}.parquet"
        if _stream_download(ref["cache_get_url"], target, workdir=container_workdir, required=False, timeout=30):
            row_counts[ref["display_name"]] = _validate_parquet(target); truncated[ref["display_name"]] = False; continue
        source_path = data_dir / f"{ref['name']}.source"
        _stream_download(ref["source_get_url"], source_path, workdir=container_workdir, required=True, timeout=60)
        try:
            frame, was_truncated = _parse_source(source_path, ref["display_name"])
            _write_parquet(frame, target, container_workdir)
        finally:
            source_path.unlink(missing_ok=True)
        _put_cache(ref["cache_put_url"], target)
        row_counts[ref["display_name"]] = len(frame); truncated[ref["display_name"]] = was_truncated
    return row_counts, truncated


def _collect_charts(container_workdir: Path) -> tuple[dict[str, dict], list[str]]:
    """Return (charts, drop_notes) for saved chart output.

    Charts over the limits are dropped rather than failing the execution:
    raising here would discard all of the run's stdout and the valid charts
    along with the extras. Notes describe every drop so the caller can relay
    them to the agent, which can then split the remaining charts into another
    execute_code call.
    """
    output_dir = container_workdir / "output"
    if not output_dir.exists(): return {}, []
    files = sorted(output_dir.glob("*.json"))
    charts: dict[str, dict] = {}; total = 0; notes: list[str] = []
    for file in files[:MAX_CHART_COUNT]:
        size = file.stat().st_size
        if size > MAX_CHART_BYTES:
            notes.append(f"chart '{file.stem}' dropped: exceeds the {MAX_CHART_BYTES}-byte per-chart limit")
            continue
        if total + size > MAX_TOTAL_CHART_BYTES:
            notes.append(f"chart '{file.stem}' dropped: exceeds the {MAX_TOTAL_CHART_BYTES}-byte total chart limit")
            continue
        try:
            charts[file.stem] = json.loads(file.read_text()); total += size
        except (json.JSONDecodeError, OSError): logger.warning("Dropping malformed chart output id=%s", file.stem)
    if len(files) > MAX_CHART_COUNT:
        notes.append(
            f"{len(files) - MAX_CHART_COUNT} chart(s) dropped: the limit is {MAX_CHART_COUNT} per call. "
            "Save the remaining charts in another execute_code call."
        )
    return charts, notes


def _make_workdir() -> tuple[Path, str]:
    name = f"sandbox-{uuid.uuid4().hex}"
    container_path = CONTAINER_WORKDIR_ROOT / name; container_path.mkdir(parents=True, exist_ok=False)
    return container_path, f"{HOST_WORKDIR_ROOT}/{name}"


def _reject_json_constant(value):
    raise ValueError("Non-finite JSON is not supported")


def _collect_results(workdir: Path) -> tuple[dict, list[str]]:
    directory = workdir / "output" / "results"
    if not directory.exists():
        return {}, []
    if directory.is_symlink() or directory.parent.is_symlink() or not directory.resolve().is_relative_to(workdir.resolve()):
        return {}, ["saved results dropped: invalid output directory"]
    results, notes, total = {}, [], 0
    for path in sorted(directory.glob("*.json")):
        if len(results) >= 10:
            notes.append("additional saved results dropped: limit is 10 per execution")
            break
        if path.is_symlink() or not path.is_file() or not _RESULT_IDENTIFIER.fullmatch(path.stem):
            notes.append("saved result dropped: invalid output file")
            continue
        size = path.stat().st_size
        if size > 128 * 1024 or total + size > 512 * 1024:
            notes.append("saved result dropped: JSON size limit exceeded")
            continue
        try:
            value = json.loads(path.read_text(), parse_constant=_reject_json_constant)
            if not isinstance(value, dict) or value.get("kind") not in {"json", "table"} or "data" not in value:
                raise ValueError("invalid saved result")
            json.dumps(value, allow_nan=False)
            results[path.stem] = {"kind": value["kind"], "description": str(value.get("description", ""))[:500], "data": value["data"]}
            total += size
        except (ValueError, OSError, RecursionError):
            notes.append("malformed saved result dropped")
    return results, notes


def _read_limited_logs(container, *, stdout: bool, limit: int) -> tuple[str, bool]:
    chunks: list[bytes] = []; total = 0
    stream = container.logs(stdout=stdout, stderr=not stdout, stream=True)
    if isinstance(stream, bytes): stream = (stream,)
    for chunk in stream:
        total += len(chunk)
        if total > limit:
            chunks.append(chunk[:max(0, limit - (total - len(chunk)))])
            return b"".join(chunks).decode("utf-8", errors="replace"), True
        chunks.append(chunk)
    return b"".join(chunks).decode("utf-8", errors="replace"), False


@dataclass
class RunResult:
    stdout: str
    error: str | None = None
    detail: SandboxErrorDetail | None = None


def _run_in_container(host_workdir: str, container_workdir: Path, timeout_seconds: int) -> RunResult:
    container = _docker.containers.run(
        HARNESS_IMAGE, detach=True, network_mode="none", mem_limit=MEMORY_LIMIT, nano_cpus=1_000_000_000,
        read_only=True, volumes={host_workdir: {"bind": "/workspace", "mode": "rw"}},
        tmpfs={"/tmp": "rw,noexec,nosuid,size=64m"}, pids_limit=PIDS_LIMIT, cap_drop=["ALL"],
        security_opt=["no-new-privileges"], user="1000:1000",
        log_config=docker.types.LogConfig(type="json-file", config={"max-size": "256k", "max-file": "1"}),
    )
    stop = threading.Event(); state = {"timeout": False, "disk": False}
    def watchdog() -> None:
        deadline = time.monotonic() + timeout_seconds
        while not stop.wait(0.2):
            if time.monotonic() >= deadline: state["timeout"] = True
            elif _workdir_size(container_workdir) > MAX_WORKDIR_BYTES: state["disk"] = True
            else: continue
            try: container.kill()
            except docker.errors.NotFound: pass
            return
    watcher = threading.Thread(target=watchdog, name="sandbox-watchdog"); watcher.start()
    try:
        try: result = container.wait(timeout=timeout_seconds + 5)
        except Exception:
            try: container.kill()
            except docker.errors.NotFound: pass
            return RunResult("", "Sandbox execution timed out.", SandboxErrorDetail(code="execution_timeout", resource="execution_time", limit=timeout_seconds, unit="seconds"))
        if state["timeout"]: return RunResult("", "Sandbox execution timed out.", SandboxErrorDetail(code="execution_timeout", resource="execution_time", limit=timeout_seconds, unit="seconds"))
        if state["disk"]: return RunResult("", f"Sandbox workdir limit exceeded ({MAX_WORKDIR_BYTES} bytes).", SandboxErrorDetail(code="resource_limit_exceeded", resource="workdir_disk", limit=MAX_WORKDIR_BYTES, unit="bytes"))
        stdout, stdout_limited = _read_limited_logs(container, stdout=True, limit=MAX_STDOUT_BYTES)
        stderr, stderr_limited = _read_limited_logs(container, stdout=False, limit=MAX_STDERR_BYTES)
        if stdout_limited or stderr_limited:
            resource = "stdout" if stdout_limited else "stderr"; limit = MAX_STDOUT_BYTES if stdout_limited else MAX_STDERR_BYTES
            return RunResult(stdout, f"Sandbox {resource} limit exceeded.", SandboxErrorDetail(code="resource_limit_exceeded", resource=resource, limit=limit, unit="bytes"))
        if result.get("StatusCode", 1) != 0: return RunResult("", stderr or stdout or "Sandbox process failed.")
        return RunResult(stdout)
    finally:
        stop.set(); watcher.join()
        try: container.remove(force=True)
        except docker.errors.NotFound: pass


def _error_response(error: Exception) -> ExecuteResponse:
    if isinstance(error, SandboxResourceLimitError):
        return ExecuteResponse(stdout="", error=str(error), error_detail=SandboxErrorDetail(code=error.code, resource=error.resource, limit=error.limit, unit=error.unit))
    if isinstance(error, SandboxFetchError): return ExecuteResponse(stdout="", error=str(error), error_detail=SandboxErrorDetail(code=error.code))
    logger.exception("Sandbox execution setup failed")
    return ExecuteResponse(stdout="", error="Sandbox could not prepare this execution.", error_detail=SandboxErrorDetail(code="sandbox_setup_failed"))


@app.post("/execute", response_model=ExecuteResponse, dependencies=[Depends(require_token)])
async def execute(body: ExecuteRequest) -> ExecuteResponse:
    async with _execution_slots: return await _execute(body)


async def _execute(body: ExecuteRequest) -> ExecuteResponse:
    container_workdir, host_workdir = _make_workdir()
    try:
        (container_workdir / "script.py").write_text(body.code, encoding="utf-8"); _assert_workdir_quota(container_workdir)
        row_counts: dict[str, int] = {}; truncated: dict[str, bool] = {}
        if body.dataframe_refs:
            row_counts, truncated = await asyncio.to_thread(_resolve_dataframes, [ref.model_dump() for ref in body.dataframe_refs], container_workdir)
        if body.saved_results:
            data_dir = container_workdir / "data"
            data_dir.mkdir(exist_ok=True)
            (data_dir / "results.json").write_text(json.dumps(body.saved_results, allow_nan=False), encoding="utf-8")
            _assert_workdir_quota(container_workdir)
        result = await asyncio.to_thread(_run_in_container, host_workdir, container_workdir, body.timeout_seconds)
        if result.error: return ExecuteResponse(stdout=result.stdout, error=result.error, error_detail=result.detail, row_counts=row_counts, truncated=truncated)
        charts, chart_notes = await asyncio.to_thread(_collect_charts, container_workdir)
        results, result_notes = await asyncio.to_thread(_collect_results, container_workdir)
        chart_notes.extend(result_notes)
        stdout = result.stdout
        if chart_notes: stdout = (stdout + "\n" if stdout else "") + "".join(f"[sandbox] {note}\n" for note in chart_notes)
        return ExecuteResponse(stdout=stdout, row_counts=row_counts, truncated=truncated, charts=charts, results=results)
    except Exception as exc:
        return _error_response(exc)
    finally:
        shutil.rmtree(container_workdir, ignore_errors=True)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
