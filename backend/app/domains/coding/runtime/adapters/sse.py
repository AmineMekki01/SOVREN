"""Map runtime events to the existing chat SSE step payloads."""
from __future__ import annotations

import json

from app.domains.coding.activity import coding_activity
from app.domains.coding.runtime.types import RuntimeEvent

_OPERATIONS = {
    "list_files": "list",
    "search": "search",
    "read_file": "read",
    "apply_patch": "patch",
    "run_command": "command",
}


def to_sse(event: RuntimeEvent) -> dict | None:
    if event.kind == "message.delta":
        return {"event": "token", "data": json.dumps({"delta": event.payload.get("text", "")})}
    if event.kind in {"tool.started", "approval.required", "tool.finished"}:
        tool = str(event.payload.get("tool") or "")
        if tool in {"finish", "update_plan"}:
            # The plan is enforced internally; do not render an empty activity row.
            return None
        args = dict(event.payload.get("arguments") or {})
        args["operation"] = _OPERATIONS.get(tool, tool)
        call_id = str(event.payload.get("call_id") or "")
        if event.kind == "tool.started" or event.kind == "approval.required":
            return _step(coding_activity(call_id, args))
        result = str(event.payload.get("result_preview") or "")
        executed = False if "Approval was not granted" in result else None
        return _step(coding_activity(
            call_id, args, result,
            int(event.payload.get("duration_ms") or 0),
            executed=executed,
            is_error=event.payload.get("is_error"),
            result_truncated=bool(event.payload.get("result_truncated")),
            image_data=event.payload.get("image_data"),
        ))
    return None


def _step(payload: dict) -> dict:
    return {"event": "step", "data": json.dumps(payload)}
