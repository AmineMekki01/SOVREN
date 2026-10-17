"""Reusable, immutable JSON computations, scoped to an owned conversation.

These are historical computations, not verified facts. Reuse requires the
same currently accessible file versions. Message deletion/edit/regeneration
removes persisted results with their originating answer.
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.tenant_context import get_current_tenant
from app.db.session import tenant_scoped_session
from app.domains.chat.services.file_context import authorized_spreadsheets
from app.models import Conversation, Message

MAX_RESULTS = 50
MAX_TOTAL_BYTES = 512 * 1024


def _expiry(value):
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def file_version(file):
    return hashlib.sha256(
        json.dumps([file["id"], file["s3_bucket"], file["s3_key"]]).encode()
    ).hexdigest()


def result_manifest(results):
    return [
        {
            key: value[key]
            for key in ("id", "label", "kind", "description", "created_at", "code_sha256", "files")
        }
        for value in results.values()
    ]


def _identity(state):
    try:
        tenant = get_current_tenant()
        return (
            (
                tenant,
                uuid.UUID(str(state.get("user_id"))),
                uuid.UUID(str(state.get("conversation_id"))),
            )
            if tenant
            else None
        )
    except (TypeError, ValueError):
        return None


async def allowed_results(state, candidates):
    if not candidates:
        return {}
    identity = _identity(state)
    if identity is None:
        return {}
    tenant, owner, conversation = identity
    async with tenant_scoped_session() as db:
        owned = await db.scalar(
            select(Conversation.id).where(
                Conversation.id == conversation,
                Conversation.user_id == owner,
                Conversation.tenant_id == tenant,
            )
        )
        origins = []
        for value in candidates.values():
            try:
                origins.append(uuid.UUID(value["message_id"]))
            except (KeyError, ValueError, TypeError):
                continue
        live_origins = (
            set(
                str(id)
                for id in await db.scalars(
                    select(Message.id).where(
                        Message.id.in_(origins),
                        Message.conversation_id == conversation,
                        Message.tenant_id == tenant,
                        Message.role == "assistant",
                    )
                )
            )
            if owned is not None and origins
            else set()
        )
    if owned is None:
        return {}
    dependencies = {item["id"] for value in candidates.values() for item in value.get("files", [])}
    files = (
        await authorized_spreadsheets(state, [{"id": id} for id in dependencies])
        if dependencies
        else []
    )
    versions = {file["id"]: file_version(file) for file in files}
    available = {}
    now = datetime.now(UTC)
    for key, value in candidates.items():
        try:
            if (
                value["id"] != key
                or value["conversation_id"] != str(conversation)
                or value["user_id"] != str(owner)
                or value["tenant_id"] != str(tenant)
            ):
                continue
            if value.get("message_id") not in live_origins and value.get("message_id") != state.get(
                "agent_message_id"
            ):
                continue
            if not value.get("message_id"):
                continue
            if _expiry(value["expires_at"]) <= now:
                continue
            if any(versions.get(file["id"]) != file["version"] for file in value["files"]):
                continue
            available[key] = value
        except (KeyError, TypeError, ValueError):
            continue
    return available


async def restore_results(state):
    identity = _identity(state)
    if identity is None:
        return {}
    tenant, owner, conversation = identity
    async with tenant_scoped_session() as db:
        rows = await db.execute(
            select(Message.id, Message.analysis_results)
            .join(Conversation)
            .where(
                Message.conversation_id == conversation,
                Message.tenant_id == tenant,
                Conversation.user_id == owner,
                Conversation.tenant_id == tenant,
                Message.role == "assistant",
                Message.analysis_results.is_not(None),
            )
            .order_by(Message.created_at.desc())
            .limit(MAX_RESULTS)
        )
        candidates, size = {}, 0
        for message_id, group in rows:
            for key, value in (group or {}).items():
                value = {**value, "message_id": str(message_id)}
                amount = len(json.dumps(value).encode())
                if len(candidates) >= MAX_RESULTS or size + amount > MAX_TOTAL_BYTES:
                    continue
                candidates[key] = value
                size += amount
    return await allowed_results(state, candidates)


def package_results(outputs, state, code, files, parents=()):
    identity = _identity(state)
    if identity is None:
        return {}, [
            "Reusable results were not saved: no owned conversation context."
        ] if outputs else []
    tenant, owner, conversation = identity
    now = datetime.now(UTC)
    expiry = now + timedelta(days=30)
    for file in files:
        if file.get("retention_until"):
            expiry = min(expiry, _expiry(file["retention_until"]))
    versions = [{"id": file["id"], "version": file_version(file)} for file in files]
    for parent in parents:
        expiry = min(expiry, _expiry(parent["expires_at"]))
        versions.extend(file for file in parent["files"] if file not in versions)
    results, notes = {}, []
    size = len(json.dumps(state.get("new_analysis_results") or {}).encode())
    for label, output in list(outputs.items())[:10]:
        try:
            value = json.loads(json.dumps(output, allow_nan=False))
            if (
                not isinstance(value, dict)
                or value.get("kind") not in {"table", "json"}
                or "data" not in value
            ):
                raise ValueError("invalid result")
            if value["kind"] == "table":
                data = value["data"]
                if not isinstance(data, dict) or not all(
                    isinstance(data.get(key), list) for key in ("columns", "index", "data")
                ):
                    raise ValueError("invalid table")
                if len(data["data"]) != len(data["index"]) or any(
                    not isinstance(row, list) or len(row) != len(data["columns"])
                    for row in data["data"]
                ):
                    raise ValueError("inconsistent table shape")
            if len(json.dumps(value).encode()) > 128 * 1024:
                raise ValueError("result too large")
            id = "result_" + uuid.uuid4().hex
            value.update(
                {
                    "id": id,
                    "label": str(label)[:64],
                    "description": str(value.get("description", ""))[:500],
                    "conversation_id": str(conversation),
                    "user_id": str(owner),
                    "tenant_id": str(tenant),
                    "message_id": state.get("agent_message_id"),
                    "created_at": now.isoformat(),
                    "expires_at": expiry.isoformat(),
                    "files": versions,
                    "parents": [item["id"] for item in parents],
                    "code": code,
                    "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
                }
            )
            amount = len(json.dumps(value).encode())
            if expiry <= now or size + amount > MAX_TOTAL_BYTES:
                raise ValueError("result storage limit")
            results[id], size = value, size + amount
        except (ValueError, TypeError, RecursionError):
            notes.append(
                "A saved result was dropped because its format, expiry or size was invalid."
            )
    return results, notes


async def read_result(state, result_id, section="data", start_char=0, max_chars=8000):
    if section not in {"data", "code"}:
        return {"error": "Choose the data or code section."}
    candidate = (state.get("analysis_results") or {}).get(result_id)
    value = (await allowed_results(state, {result_id: candidate} if candidate else {})).get(result_id)
    if value is None:
        return {
            "error": "Saved result unavailable, expired, or based on inaccessible/changed files."
        }
    text = json.dumps(value["data"], ensure_ascii=False) if section == "data" else value["code"]
    try:
        start, limit = max(0, int(start_char)), min(12000, max(1, int(max_chars)))
    except (ValueError, TypeError):
        return {"error": "Invalid section range."}
    end = min(len(text), start + limit)
    return {
        "id": result_id,
        "label": value["label"],
        "kind": value["kind"],
        "description": value["description"],
        "code_sha256": value["code_sha256"],
        "files": value["files"],
        "created_at": value["created_at"],
        "section": section,
        "text": text[start:end],
        "start_char": start,
        "end_char": end,
        "has_more": end < len(text),
        "note": "Historical computation. Check its code and treatment before reusing it as evidence.",
    }
