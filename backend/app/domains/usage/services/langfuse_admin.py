"""Administrative purging of Langfuse traces.

Traces hold the customer's prompts, completions and retrieved document chunks,
in a database that RLS and the per-tenant encryption keys do not reach. Two
things therefore have to be possible from code:

  * retention  - traces must not accumulate customer content forever
  * erasure    - deleting a tenant must delete that tenant's traces too,
                 otherwise "we deleted your data" is not true

Both rely on the `tenant:<id>` tag that app.core.tracing puts on every trace.
All functions are best-effort and never raise: a failed purge must not take
down a Celery worker, but it is logged loudly because it is a compliance gap.
"""
import logging
import uuid
from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.domains.usage.schemas import TraceDetailOut, TraceObservationOut

logger = logging.getLogger(__name__)

_PAGE_LIMIT = 100
_MAX_PAGES = 500


def tenant_tag(tenant_id: uuid.UUID | str) -> str:
    """The Langfuse tag every trace of this tenant carries."""
    return f"tenant:{tenant_id}"


def _client():
    """Return a Langfuse client, or None if tracing isn't configured."""
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        return None
    try:
        from langfuse import Langfuse

        return Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host or None,
        )
    except Exception:
        logger.warning("Langfuse admin client init failed", exc_info=True)
        return None


def _collect_trace_ids(client, **list_kwargs) -> list[str]:
    """Page through trace.list collecting ids for the given filter."""
    ids: list[str] = []
    for page in range(1, _MAX_PAGES + 1):
        resp = client.api.trace.list(page=page, limit=_PAGE_LIMIT, **list_kwargs)
        batch = getattr(resp, "data", None) or []
        ids.extend(t.id for t in batch)
        if len(batch) < _PAGE_LIMIT:
            break
    else:
        logger.warning("Trace listing hit the %d page cap; purge may be partial", _MAX_PAGES)
    return ids


def _delete(client, trace_ids: list[str]) -> int:
    """Delete traces in batches. Returns how many were requested for deletion."""
    for i in range(0, len(trace_ids), _PAGE_LIMIT):
        client.api.trace.delete_multiple(trace_ids=trace_ids[i : i + _PAGE_LIMIT])
    return len(trace_ids)


def purge_traces_older_than(days: int | None = None) -> int:
    """Delete traces older than `days` (default: settings.langfuse_trace_retention_days).

    Returns the number of traces deleted (0 if tracing is unconfigured/disabled).
    """
    days = settings.langfuse_trace_retention_days if days is None else days
    if not days or days <= 0:
        logger.info("Langfuse trace retention disabled (days=%s); skipping purge", days)
        return 0

    client = _client()
    if client is None:
        return 0

    cutoff = datetime.now(UTC) - timedelta(days=days)
    try:
        ids = _collect_trace_ids(client, to_timestamp=cutoff)
        if not ids:
            return 0
        deleted = _delete(client, ids)
        logger.info("Purged %d Langfuse traces older than %d days", deleted, days)
        return deleted
    except Exception:
        logger.exception("Langfuse retention purge failed (customer content may be over-retained)")
        return 0


def _to_trace_detail_out(trace) -> TraceDetailOut:
    observations = sorted(trace.observations, key=lambda o: o.start_time)
    return TraceDetailOut(
        id=trace.id,
        name=trace.name,
        timestamp=trace.timestamp,
        latency=trace.latency,
        total_cost=trace.total_cost,
        input=trace.input,
        output=trace.output,
        observations=[
            TraceObservationOut(
                id=o.id,
                type=o.type,
                name=o.name,
                model=o.model,
                input=o.input,
                output=o.output,
                start_time=o.start_time,
                end_time=o.end_time,
                latency=getattr(o, "latency", None),
                level=o.level,
                status_message=o.status_message,
                prompt_tokens=o.usage.input if o.usage else None,
                completion_tokens=o.usage.output if o.usage else None,
                total_tokens=o.usage.total if o.usage else None,
                cost=getattr(o, "total_price", None) or getattr(o, "calculated_total_cost", None),
                parent_observation_id=o.parent_observation_id,
            )
            for o in observations
        ],
    )


def extract_trace_id(trace_url: str) -> str | None:
    """Message.trace_url stores the full Langfuse browser URL; Langfuse's API
    takes the bare trace id, which is the trailing /trace/<id> path segment."""
    parts = trace_url.rstrip("/").split("/trace/")
    return parts[1] if len(parts) == 2 and parts[1] else None


def get_trace_detail(trace_id: str, tenant_id: uuid.UUID | str) -> TraceDetailOut | None:
    """Fetch one trace from Langfuse, scoped to `tenant_id`.

    Returns None if Langfuse isn't configured, the fetch fails, or the trace's
    tenant tag doesn't match. RLS should already prevent an admin from reaching
    a message belonging to another tenant, so a tag mismatch here means
    something upstream is wrong (e.g. a corrupted trace_url) - it's logged
    loudly rather than silently trusted.
    """
    client = _client()
    if client is None:
        return None
    try:
        trace = client.api.trace.get(trace_id)
    except Exception:
        logger.warning("Failed to fetch Langfuse trace %s", trace_id, exc_info=True)
        return None

    expected_tag = tenant_tag(tenant_id)
    if expected_tag not in (trace.tags or []):
        logger.warning(
            "Langfuse trace %s missing expected tenant tag %s; refusing to return it",
            trace_id,
            expected_tag,
        )
        return None

    return _to_trace_detail_out(trace)


def sync_model_pricing() -> int:
    """Register catalogue pricing for open-weight/Mistral models in Langfuse.

    Langfuse computes trace/observation cost itself, server-side, purely from
    its own Settings > Models price table matched against the literal
    generation.model string -- it has no idea what glm-5.2 or
    mistral-large-2512 cost unless told. Idempotent: skips any model_name
    already registered (Langfuse allows duplicates and resolves by
    precedence, but that's just clutter we don't want). Returns how many
    were newly created.
    """
    client = _client()
    if client is None:
        return 0
    try:
        import re

        from langfuse.api import ModelUsageUnit
        from langfuse.api.commons.errors.error import Error as LangfuseApiError

        from app.domains.agents.catalogue import CATALOGUE

        existing = {m.model_name for m in client.api.models.list().data}
        created = 0
        for entry in CATALOGUE:
            if entry.litellm_model in existing:
                continue
            if not (entry.open_weight or entry.litellm_model.startswith("mistral/")):
                continue
            if entry.cost_per_1k_in is None or entry.cost_per_1k_out is None:
                continue
            try:
                client.api.models.create(
                    model_name=entry.litellm_model,
                    match_pattern=f"(?i)^{re.escape(entry.litellm_model)}$",
                    unit=ModelUsageUnit.TOKENS,
                    input_price=entry.cost_per_1k_in / 1000,
                    output_price=entry.cost_per_1k_out / 1000,
                )
            except LangfuseApiError as exc:
                if "already exists" not in str(getattr(exc, "body", {}).get("message", "")):
                    raise
                continue
            created += 1
        if created:
            logger.info("Registered %d model price definitions in Langfuse", created)
        return created
    except Exception:
        logger.warning("Langfuse model pricing sync failed", exc_info=True)
        return 0


def purge_tenant_traces(tenant_id: uuid.UUID | str) -> int:
    """Delete every trace belonging to one tenant. Part of tenant erasure.

    Returns the number of traces deleted.
    """
    client = _client()
    if client is None:
        return 0

    try:
        ids = _collect_trace_ids(client, tags=[tenant_tag(tenant_id)])
        if not ids:
            logger.info("No Langfuse traces found for tenant %s", tenant_id)
            return 0
        deleted = _delete(client, ids)
        logger.info("Purged %d Langfuse traces for tenant %s", deleted, tenant_id)
        return deleted
    except Exception:
        logger.exception(
            "Langfuse purge FAILED for tenant %s - their traces still hold customer "
            "content; erasure is incomplete until this succeeds",
            tenant_id,
        )
        raise
