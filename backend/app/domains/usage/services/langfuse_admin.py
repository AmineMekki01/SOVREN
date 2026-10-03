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
import json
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


def _tenant_safe_cost_metadata(metadata):
    """Tenant-facing cost view: drop provider EUR, expose billed credits.

    The Langfuse events carry our internal provider cost for ops review; the
    admin trace view is tenant-facing, so it shows what they were billed
    (credits, 1 = EUR 0.01) and never our cost basis.
    """
    if not isinstance(metadata, dict):
        return metadata
    from app.core.pricing import CREDIT_VALUE_EUR

    def _convert(d: dict) -> dict:
        if "billed_cost_eur" not in d and "provider_cost_eur" not in d:
            return d
        d = dict(d)
        d.pop("provider_cost_eur", None)
        billed = d.get("billed_cost_eur")
        if isinstance(billed, (int, float)):
            d["billed_credits"] = round(billed / CREDIT_VALUE_EUR, 3)
        return d

    meta = _convert(metadata)
    steps = meta.get("step_details")
    if isinstance(steps, list):
        meta = dict(meta)
        meta["step_details"] = [
            _convert(s) if isinstance(s, dict) else s for s in steps
        ]
    return meta


def _usd_to_billed_credits(usd: float | None) -> float | None:
    """Convert Langfuse's computed provider USD price into billed credits."""
    if usd is None:
        return None
    from app.core.config import settings as _settings
    from app.core.pricing import COST_MARKUP, CREDIT_VALUE_EUR
    return round(usd * _settings.usd_to_eur_rate * COST_MARKUP / CREDIT_VALUE_EUR, 3)


# Metered operations that belong to a tool call rather than an LLM
# generation. Their cost events get folded onto the matching tool event.
_TOOL_OPERATION_NAMES = {
    "web_search": "web_search",
    "sandbox_execution": "execute_code",
}

# Pure routing/plumbing nodes: they carry no information beyond what the
# surrounding real nodes already show, and their input/output is a whole
# graph-state dump.
_PLUMBING_PREFIXES = ("_dispatch_", "_route_")
_PLUMBING_NAMES = {"__start__", "__end__"}

# Langfuse/SDK internals merged into every observation's metadata. The
# admin view only wants our own diagnostic keys (and `tags`, which the
# frontend uses to group the flow by graph step).
_METADATA_NOISE_KEYS = {
    "resourceAttributes", "scope", "thread_id", "tenant_id",
    "checkpoint_ns", "is_langchain_root",
}
_METADATA_NOISE_PREFIXES = ("ls_", "langgraph_")


def _clean_metadata(metadata):
    """Drop Langfuse/SDK internals from the tenant-facing metadata view."""
    if not isinstance(metadata, dict):
        return metadata
    cleaned = {
        k: v for k, v in metadata.items()
        if k not in _METADATA_NOISE_KEYS and not k.startswith(_METADATA_NOISE_PREFIXES)
    }
    return cleaned or None


def _is_plumbing(obs) -> bool:
    name = obs.name or ""
    return name in _PLUMBING_NAMES or name.startswith(_PLUMBING_PREFIXES)

_STATE_SCALAR_KEYS = (
    "current_agent", "orchestrator_agent", "forced_agent", "mode",
    "effective_mode", "step_count", "reflection_done", "retrieval_budget",
    "response_text",
)
_STATE_TEXT_LIMIT = 2000


def _message_tool_calls(m: dict) -> list[dict]:
    """Normalize a serialized message's tool calls to {name, args}."""
    calls = [
        {"name": tc.get("name"), "args": tc.get("args")}
        for tc in m.get("tool_calls") or []
        if isinstance(tc, dict)
    ]
    if calls:
        return calls
    for tc in (m.get("additional_kwargs") or {}).get("tool_calls") or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                pass
        calls.append({"name": fn.get("name") or tc.get("name"), "args": args})
    return calls


def _compact_message(m: dict) -> dict:
    """One serialized LangChain message without SDK bookkeeping fields."""
    out = {k: m[k] for k in ("type", "role", "name", "status") if m.get(k) is not None}
    if m.get("content"):
        out["content"] = m["content"]
    calls = _message_tool_calls(m)
    if calls:
        out["tool_calls"] = calls
    return out


def _compact_state_io(obs) -> None:
    """Replace a node span's whole-state input/output with compacted
    messages plus the scalar routing fields."""
    for field in ("input", "output"):
        value = getattr(obs, field)
        if isinstance(value, dict) and isinstance(value.get("messages"), list):
            compact = {
                "messages": [
                    _compact_message(m) if isinstance(m, dict) else m
                    for m in value["messages"]
                ]
            }
            for key in _STATE_SCALAR_KEYS:
                v = value.get(key)
                if v is None:
                    continue
                if isinstance(v, str) and len(v) > _STATE_TEXT_LIMIT:
                    v = v[:_STATE_TEXT_LIMIT] + "…"
                compact[key] = v
            setattr(obs, field, compact)
        elif obs.type == "GENERATION" and isinstance(value, dict) and (
            "role" in value or "content" in value or "tool_calls" in value
        ):
            setattr(obs, field, _compact_message(value))


def _compact_tools_io(obs) -> None:
    """Replace the tools node's whole-state input/output with the calls it
    ran and the results they produced."""
    if obs.name != "tools":
        return
    if isinstance(obs.input, dict) and isinstance(obs.input.get("messages"), list):
        calls = []
        for m in reversed(obs.input["messages"]):
            if not isinstance(m, dict):
                continue
            calls = _message_tool_calls(m)
            if calls:
                break
        if calls:
            obs.input = {"tool_calls": calls}
    if isinstance(obs.output, dict) and isinstance(obs.output.get("messages"), list):
        results = [
            {"name": m.get("name"), "content": m.get("content")}
            for m in obs.output["messages"]
            if isinstance(m, dict) and m.get("type") == "tool"
        ]
        if results:
            obs.output = {"tool_results": results}


def _decorate_tool_event(event, parent, tool_name: str, pos: int) -> None:
    """Lift this tool call's args and result off the parent tools node's
    compacted IO so the event row is self-contained: summary on the row,
    args/result on expand. `pos` is the event's index among same-named
    calls under the same parent."""
    calls = parent.input.get("tool_calls") if isinstance(parent.input, dict) else None
    results = parent.output.get("tool_results") if isinstance(parent.output, dict) else None
    matching = [c for c in calls or [] if c.get("name") == tool_name]
    if pos < len(matching):
        args = matching[pos].get("args")
        event.input = args if isinstance(args, dict) else {"args": args}
        if isinstance(args, dict):
            detail = args.get("task") or args.get("query")
            if isinstance(detail, str) and detail:
                meta = dict(event.metadata or {})
                meta["detail"] = detail[:200]
                event.metadata = meta
    matching_results = [r for r in results or [] if r.get("name") == tool_name]
    if pos < len(matching_results):
        content = matching_results[pos].get("content")
        event.output = content
        if isinstance(content, str) and content.startswith(("Error", "Execution failed", "Execution rejected", "Cancelled")):
            meta = dict(event.metadata or {})
            if meta.get("status") == "ok":
                meta["status"] = "error"
                event.metadata = meta


def _merge_cost_and_tool_events(
    observations: list[TraceObservationOut],
) -> tuple[list[TraceObservationOut], float | None]:
    """Fold internal ledger/tool events into the nodes they belong to.

    Cost and tool events are emitted from the metering layer, not LangChain,
    so they arrive as detached root-level rows. This rehomes each tool event
    under the 'tools' node that ran it and merges cost events into the
    matching tool event or drops them when the underlying operation already
    shows its own credits (LLM generations do).
    """
    total_credits: float | None = None
    tool_events: list[TraceObservationOut] = []
    cost_events: list[TraceObservationOut] = []
    kept: list[TraceObservationOut] = []
    spans: list[TraceObservationOut] = []

    for obs in observations:
        if obs.type == "EVENT" and obs.name == "cost_total":
            meta = obs.metadata or {}
            billed = meta.get("billed_credits")
            if isinstance(billed, (int, float)):
                total_credits = billed
            continue
        if obs.type == "EVENT" and obs.name and obs.name.startswith("cost:"):
            cost_events.append(obs)
            continue
        if obs.type == "EVENT" and obs.name and obs.name.startswith("tool:"):
            tool_events.append(obs)
            continue
        kept.append(obs)
        if obs.type != "EVENT":
            spans.append(obs)

    seen: dict[tuple[str, str], int] = {}
    for event in tool_events:
        containers = [
            s for s in spans
            if s.end_time is not None and s.start_time <= event.start_time <= s.end_time
        ]
        tool_containers = [s for s in containers if s.name == "tools"]
        pool = tool_containers or containers
        container = max(pool, key=lambda s: s.start_time) if pool else None
        tool = (event.metadata or {}).get("tool")
        if container is not None:
            event.parent_observation_id = container.id
            if tool:
                key = (container.id, str(tool))
                pos = seen.get(key, 0)
                seen[key] = pos + 1
                _decorate_tool_event(event, container, str(tool), pos)
        if tool:
            event.name = str(tool)
        kept.append(event)

    remaining = list(tool_events)
    for cost_event in cost_events:
        meta = cost_event.metadata or {}
        billed = meta.get("billed_credits")
        if not isinstance(billed, (int, float)):
            continue
        tool_name = _TOOL_OPERATION_NAMES.get(meta.get("operation"))
        if tool_name is None:
            continue
        match = next(
            (e for e in remaining if (e.metadata or {}).get("tool") == tool_name),
            None,
        )
        if match is None:
            continue
        merged = dict(match.metadata or {})
        merged["billed_credits"] = round((merged.get("billed_credits") or 0.0) + billed, 3)
        match.metadata = merged
        remaining.remove(match)

    for event in tool_events:
        meta = event.metadata or {}
        billed = meta.get("billed_credits")
        if isinstance(billed, (int, float)) and event.parent_observation_id:
            parent = next((s for s in spans if s.id == event.parent_observation_id), None)
            if parent is not None:
                merged = dict(parent.metadata or {})
                merged["billed_credits"] = round((merged.get("billed_credits") or 0.0) + billed, 3)
                parent.metadata = merged

    return kept, total_credits


def _to_trace_detail_out(trace) -> TraceDetailOut:
    observations = [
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
            cost=None,
            cost_credits=(
                _usd_to_billed_credits(
                    getattr(o, "total_price", None) or getattr(o, "calculated_total_cost", None)
                )
                if o.type == "GENERATION" else None
            ),
            parent_observation_id=o.parent_observation_id,
            metadata=_tenant_safe_cost_metadata(
                _clean_metadata(getattr(o, "metadata", None))
            ),
        )
        for o in sorted(trace.observations, key=lambda x: x.start_time)
    ]
    observations = [o for o in observations if not _is_plumbing(o)]
    for obs in observations:
        _compact_tools_io(obs)
        _compact_state_io(obs)
    observations, total_credits = _merge_cost_and_tool_events(observations)
    return TraceDetailOut(
        id=trace.id,
        name=trace.name,
        timestamp=trace.timestamp,
        latency=trace.latency,
        total_cost=None,
        total_credits=total_credits,
        input=trace.input,
        output=trace.output,
        observations=observations,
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

        from app.domains.agents.runtime.catalogue import CATALOGUE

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
