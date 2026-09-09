"""sandbox-runner: the only service with Docker socket access. Spawns one
network-isolated container per /execute call, never touches S3 credentials
or the database -- callers pass presigned URLs (see Task 2).

Files go in/out of the sandboxed container via a bind-mounted scratch
directory, not the Docker API's put_archive (put_archive refuses to write
when the target container's rootfs is marked read-only, which conflicts
with this service's deliberate --read-only + one-writable-scratch-mount
security posture -- bind mounts are exempt from that restriction, which is
the standard Docker pattern for this).

sandbox-runner reaches the daemon over a mounted host socket, so it and the
containers it spawns are siblings, not parent/child: a bind-mount source
path must be a HOST path, not a path inside sandbox-runner's own container
filesystem (the daemon resolves bind-mount sources against the host, not
against sandbox-runner's view). CONTAINER_WORKDIR_ROOT and HOST_WORKDIR_ROOT
below are therefore two different paths to the *same* underlying directory:
CONTAINER_WORKDIR_ROOT is how this process reads/writes it (bind-mounted at
/workdirs, see docker-compose.yml), HOST_WORKDIR_ROOT is how the daemon
resolves it when told to bind-mount that directory into a sandboxed
container.

execute() owns the workdir's full lifecycle (create, populate, run, read
outputs back, delete) rather than _run_in_container -- output collection
(chart JSON files the code wrote) has to happen after the container exits
but before the workdir is destroyed.
"""
import asyncio
import io
import ipaddress
import json
import logging
import os
import secrets
import shutil
import socket
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import docker
import pandas as pd
import requests
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)
app = FastAPI(title="sandbox-runner")
_docker = docker.from_env()

HARNESS_IMAGE = "sovren-analysis-harness:latest"
CONTAINER_WORKDIR_ROOT = Path("/workdirs")
HOST_WORKDIR_ROOT = os.environ["HOST_WORKDIR_ROOT"]
SANDBOX_TOKEN = os.environ["SANDBOX_TOKEN"]


MAX_TIMEOUT_SECONDS = int(os.environ.get("SANDBOX_MAX_TIMEOUT_SECONDS", "120"))
MAX_CONCURRENT_EXECUTIONS = int(os.environ.get("SANDBOX_MAX_CONCURRENT", "4"))
PIDS_LIMIT = int(os.environ.get("SANDBOX_PIDS_LIMIT", "256"))
ALLOWED_PRIVATE_FETCH_HOSTS = {
    h.strip().lower()
    for h in os.environ.get("SANDBOX_ALLOWED_FETCH_HOSTS", "").split(",")
    if h.strip()
}

_execution_slots = asyncio.Semaphore(MAX_CONCURRENT_EXECUTIONS)


ROW_CEILING = 200_000


async def require_token(x_sandbox_token: str = Header(default="")) -> None:
    """Gate /execute on a shared secret the backend holds.

    Deliberately not applied to /health, which has to answer an unauthenticated
    kubelet probe. Compared with compare_digest so a wrong token can't be
    recovered a byte at a time from response timing.
    """
    if not secrets.compare_digest(x_sandbox_token, SANDBOX_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid or missing sandbox token")


def _assert_fetchable(url: str) -> None:
    """Check if the URL is fetchable. Raises ValueError if not."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"sandbox fetch refused: unsupported scheme {parsed.scheme!r}")
    host = parsed.hostname
    if not host:
        raise ValueError("sandbox fetch refused: URL has no host")
    if host.lower() in ALLOWED_PRIVATE_FETCH_HOSTS:
        return
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except socket.gaierror as exc:
        raise ValueError(f"sandbox fetch refused: cannot resolve {host!r}") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError(
                f"sandbox fetch refused: {host!r} resolves to non-public address {address}"
            )


class DataframeRef(BaseModel):
    name: str
    source_get_url: str
    cache_get_url: str
    cache_put_url: str


class ExecuteRequest(BaseModel):
    code: str
    timeout_seconds: int = Field(default=30, ge=1, le=MAX_TIMEOUT_SECONDS)
    dataframe_refs: list[DataframeRef] = []


class ExecuteResponse(BaseModel):
    stdout: str
    error: str | None = None
    row_counts: dict[str, int] = {}
    truncated: dict[str, bool] = {}
    charts: dict[str, dict] = {}


def _collect_charts(container_workdir: Path) -> dict[str, dict]:
    """Reads back any /workspace/output/*.json files the code wrote via
    save_chart(). A malformed/unreadable chart is dropped with a logged
    warning rather than failing the whole execution."""
    output_dir = container_workdir / "output"
    if not output_dir.exists():
        return {}
    charts: dict[str, dict] = {}
    for f in output_dir.glob("*.json"):
        try:
            charts[f.stem] = json.loads(f.read_text())
        except (json.JSONDecodeError, OSError):
            logger.warning("Dropping unreadable chart output: %s", f.name)
    return charts


def _parse_to_dataframe(name: str, content: bytes) -> pd.DataFrame:
    if name.lower().endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(content))
    return pd.read_csv(io.BytesIO(content))


def _resolve_dataframes(refs: list[dict], container_workdir: Path) -> tuple[dict[str, int], dict[str, bool]]:
    """Fetch each ref's parquet cache if present, else fetch+parse the
    original file and populate the cache. Writes {container_workdir}/data/
    {name}.parquet for every ref -- never touches the network from inside
    the isolated container, only from this (network-enabled) process.
    Returns (row_counts, truncated) so callers can surface a truncation
    note when a dataset exceeded ROW_CEILING."""
    data_dir = container_workdir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    row_counts: dict[str, int] = {}
    truncated: dict[str, bool] = {}

    for ref in refs:
        for key in ("cache_get_url", "source_get_url", "cache_put_url"):
            _assert_fetchable(ref[key])

        target = data_dir / f"{ref['name']}.parquet"
        cache_resp = requests.get(ref["cache_get_url"], timeout=30, allow_redirects=False)
        if cache_resp.status_code == 200:
            target.write_bytes(cache_resp.content)
            cached_df = pd.read_parquet(target)
            row_counts[ref["name"]] = len(cached_df)
            truncated[ref["name"]] = len(cached_df) >= ROW_CEILING
            continue

        source_resp = requests.get(ref["source_get_url"], timeout=60, allow_redirects=False)
        source_resp.raise_for_status()
        df = _parse_to_dataframe(ref["name"], source_resp.content)
        original_rows = len(df)
        if original_rows > ROW_CEILING:
            df = df.head(ROW_CEILING)
        row_counts[ref["name"]] = len(df)
        truncated[ref["name"]] = original_rows > ROW_CEILING
        buf = io.BytesIO()
        df.to_parquet(buf)
        parquet_bytes = buf.getvalue()
        target.write_bytes(parquet_bytes)
        requests.put(ref["cache_put_url"], data=parquet_bytes, timeout=60, allow_redirects=False)

    return row_counts, truncated


def _make_workdir() -> tuple[Path, str]:
    """Returns (container_side_path, host_side_path) for a fresh
    per-execution scratch directory -- both point at the same directory."""
    name = f"sandbox-{uuid.uuid4().hex}"
    container_path = CONTAINER_WORKDIR_ROOT / name
    container_path.mkdir(parents=True, exist_ok=True)
    host_path = f"{HOST_WORKDIR_ROOT}/{name}"
    return container_path, host_path


def _run_in_container(host_workdir: str, timeout_seconds: int) -> tuple[str, str | None]:
    """Runs the harness image against an already-populated workdir. Does not
    create or clean up the workdir -- that's execute()'s job, since it needs
    to read output files back after this returns but before cleanup."""
    container = _docker.containers.run(
        HARNESS_IMAGE,
        detach=True,
        network_mode="none",
        mem_limit="1g",
        nano_cpus=1_000_000_000,
        read_only=True,
        volumes={host_workdir: {"bind": "/workspace", "mode": "rw"}},
        tmpfs={"/tmp": ""},
        pids_limit=PIDS_LIMIT,
        cap_drop=["ALL"],
        security_opt=["no-new-privileges"],
    )
    try:
        killed = {"value": False}

        def _watchdog():
            time.sleep(timeout_seconds)
            try:
                container.reload()
                if container.status == "running":
                    killed["value"] = True
                    container.kill()
            except docker.errors.NotFound:
                pass

        watchdog = threading.Thread(target=_watchdog, daemon=True)
        watchdog.start()

        try:
            result = container.wait(timeout=timeout_seconds + 5)
            exit_code = result.get("StatusCode", 1)
            logs = container.logs(stdout=True, stderr=True).decode("utf-8", errors="replace")
        except Exception as exc:
            return "", f"sandbox execution failed to complete: {exc}"

        if killed["value"]:
            return "", "execution timed out"
        if exit_code != 0:
            return "", logs
        return logs, None
    finally:
        try:
            container.remove(force=True)
        except docker.errors.NotFound:
            pass


@app.post("/execute", response_model=ExecuteResponse, dependencies=[Depends(require_token)])
async def execute(body: ExecuteRequest) -> ExecuteResponse:
    """Every blocking call below (network I/O, pandas parsing, Docker SDK
    calls) runs in a thread via asyncio.to_thread -- uvicorn runs this
    service with a single worker/event loop, so a synchronous call here
    would freeze /health and every other in-flight request (including a
    second user's concurrent tool call) for the duration of this one."""
    async with _execution_slots:
        return await _execute(body)


async def _execute(body: ExecuteRequest) -> ExecuteResponse:
    container_workdir, host_workdir = _make_workdir()
    try:
        Path(container_workdir, "script.py").write_text(body.code)
        row_counts, truncated = {}, {}
        if body.dataframe_refs:
            row_counts, truncated = await asyncio.to_thread(
                _resolve_dataframes,
                [r.model_dump() for r in body.dataframe_refs], container_workdir,
            )
        stdout, error = await asyncio.to_thread(_run_in_container, host_workdir, body.timeout_seconds)
        charts = await asyncio.to_thread(_collect_charts, container_workdir)
        return ExecuteResponse(stdout=stdout, error=error, row_counts=row_counts, truncated=truncated, charts=charts)
    finally:
        shutil.rmtree(container_workdir, ignore_errors=True)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
