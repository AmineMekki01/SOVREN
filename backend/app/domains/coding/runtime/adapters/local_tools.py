"""Focused coding tools over the existing permission-aware executor.

The model sees small tool schemas. Each call is translated to the existing
`coding_workspace` adapter for one transition release, so instruction checks,
approvals, bounded output and operation persistence stay in one place.
"""
from __future__ import annotations

import json
from collections.abc import Mapping

from app.domains.coding.runtime.types import CodingSession, Role, ToolCall, ToolResult, ToolSpec

TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "instructions",
        "Load the root-to-directory AGENTS.md rules for a path before editing or running commands.",
        {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Repository-relative directory or file path."}},
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "list_files",
        "List repository files under a directory. Results are bounded; follow next_cursor with the same arguments.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Repository-relative directory; . for root."},
                "glob": {"type": "string", "description": "Optional filename or scope-relative glob."},
                "cursor": {"type": "string"},
            },
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "search",
        "Search literal text in repository files. Results are bounded and paged with next_cursor.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1},
                "path": {"type": "string", "description": "Repository-relative directory; . for root."},
                "glob": {"type": "string"},
                "cursor": {"type": "string"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "read_file",
        "Read a bounded line range from a file. The result includes the SHA256 needed by apply_patch.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1},
                "start_line": {"type": "integer", "minimum": 1},
                "line_count": {"type": "integer", "minimum": 1, "maximum": 500},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "apply_patch",
        "Replace exactly one exact-text match in a file using its current SHA256. Read the file first.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1},
                "expected_sha256": {"type": "string", "minLength": 64, "maxLength": 64},
                "old_text": {"type": "string", "minLength": 1},
                "new_text": {"type": "string"},
                "task": {"type": "string", "minLength": 1},
            },
            "required": ["path", "expected_sha256", "old_text", "new_text", "task"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "create_file",
        "Create a new UTF-8 file without overwriting an existing one. Missing parent directories are created.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1},
                "content": {"type": "string"},
                "task": {"type": "string", "minLength": 1},
            },
            "required": ["path", "content", "task"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "write_file",
        "Replace a complete UTF-8 file using its current SHA256. Read the file first.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1},
                "content": {"type": "string"},
                "expected_sha256": {"type": "string", "minLength": 64, "maxLength": 64},
                "task": {"type": "string", "minLength": 1},
            },
            "required": ["path", "content", "expected_sha256", "task"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "delete_file",
        "Delete one file using its current SHA256. Read the file first.",
        {
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1},
                "expected_sha256": {"type": "string", "minLength": 64, "maxLength": 64},
                "task": {"type": "string", "minLength": 1},
            },
            "required": ["path", "expected_sha256", "task"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "update_plan",
        "Create or update the acceptance checklist before multi-step work. Include every existing task; completed tasks cannot be reopened.",
        {
            "type": "object",
            "properties": {"tasks": {"type": "array", "maxItems": 32, "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"}, "title": {"type": "string"},
                    "requirement": {"type": "string"}, "acceptance": {"type": "string"},
                    "kind": {"type": "string", "enum": ["change", "inspect"]},
                    "verification": {"type": "string", "enum": ["command", "inspection", "manual"]},
                    "status": {"type": "string", "enum": ["pending", "in_progress", "completed", "blocked"]},
                    "paths": {"type": "array", "items": {"type": "string"}},
                    "evidence_call_ids": {"type": "array", "items": {"type": "string"}},
                    "verification_call_ids": {"type": "array", "items": {"type": "string"}},
                    "note": {"type": "string"},
                },
                "required": ["id", "title", "requirement", "acceptance"],
                "additionalProperties": False,
            }}},
            "required": ["tasks"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "review",
        "Review the actual current diff and changed files. Use after the final edit before finishing a change.",
        {"type": "object", "properties": {}, "additionalProperties": False},
    ),
    ToolSpec(
        "read_output",
        "Read bounded saved output from an earlier command by its operation_record_id. This never reruns or verifies anything.",
        {
            "type": "object",
            "properties": {
                "operation_record_id": {"type": "string", "minLength": 36, "maxLength": 36},
                "start_line": {"type": "integer", "minimum": 1},
                "line_count": {"type": "integer", "minimum": 1, "maximum": 200},
            },
            "required": ["operation_record_id"],
            "additionalProperties": False,
        },
    ),
    ToolSpec(
        "run_command",
        "Run a bounded command in the repository after approval. Supply task and reason.",
        {
            "type": "object",
            "properties": {
                "command": {"type": "string", "minLength": 1},
                "cwd": {"type": "string", "description": "Repository-relative directory; . for root."},
                "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": 1800},
                "task": {"type": "string", "minLength": 1},
                "reason": {"type": "string", "minLength": 1},
            },
            "required": ["command", "task", "reason"],
            "additionalProperties": False,
        },
    ),
    ToolSpec("browser_open", "Open an allowed loopback URL in the isolated project browser.",
             {"type": "object", "properties": {"url": {"type": "string"}, "task": {"type": "string"}},
              "required": ["url"], "additionalProperties": False}),
    ToolSpec("browser_snapshot", "Read the current page accessibility snapshot.",
             {"type": "object", "properties": {}, "additionalProperties": False}),
    ToolSpec("browser_click", "Click using a Playwright locator string (CSS or text=\"Exact label\"), not getByText(...).",
             {"type": "object", "properties": {"selector": {"type": "string"}, "task": {"type": "string"}},
              "required": ["selector"], "additionalProperties": False}),
    ToolSpec("browser_fill", "Fill using a Playwright locator string (CSS or text=\"Exact label\"), not getByText(...).",
             {"type": "object", "properties": {"selector": {"type": "string"}, "value": {"type": "string"}, "task": {"type": "string"}},
              "required": ["selector", "value"], "additionalProperties": False}),
    ToolSpec("browser_viewport", "Set the isolated browser viewport size.",
             {"type": "object", "properties": {"width": {"type": "integer"}, "height": {"type": "integer"}},
              "required": ["width", "height"], "additionalProperties": False}),
    ToolSpec("browser_console", "Read bounded browser console and network diagnostics.",
             {"type": "object", "properties": {}, "additionalProperties": False}),
    ToolSpec("browser_screenshot", "Capture a bounded screenshot of the current project page.",
             {"type": "object", "properties": {}, "additionalProperties": False}),
    ToolSpec("browser_assert", "Assert visible/text/value/count using a Playwright locator string. Unquoted text= is substring matching; prefer text=\"Exact label\" or CSS.",
             {"type": "object", "properties": {
                 "selector": {"type": "string"}, "assertion": {"type": "string", "enum": ["visible", "text", "value", "count"]},
                 "value": {"type": "string"}, "expected": {"type": "string"},
             }, "required": ["selector", "assertion"], "additionalProperties": False}),
    ToolSpec("browser_close", "Close the isolated project browser.", {"type": "object", "properties": {}, "additionalProperties": False}),
    ToolSpec("operation_status", "Check an interrupted operation by its operation_record_id before retrying.",
             {"type": "object", "properties": {"operation_record_id": {"type": "string", "minLength": 36, "maxLength": 36}},
              "required": ["operation_record_id"], "additionalProperties": False}),
    ToolSpec(
        "finish",
        "Finish the turn with a clear outcome and summary. Do not use it for an interim progress update.",
        {
            "type": "object",
            "properties": {
                "outcome": {"type": "string", "enum": ["completed", "partial", "blocked", "needs_input"]},
                "summary": {"type": "string", "minLength": 1},
                "remaining_work": {"type": "string"},
                "task_kind": {"type": "string", "enum": ["change", "inspect"]},
            },
            "required": ["outcome", "summary"],
            "additionalProperties": False,
        },
    ),
)

_OPERATIONS = {
    "instructions": "instructions",
    "list_files": "list",
    "search": "search",
    "read_file": "read",
    "apply_patch": "patch",
    "create_file": "create",
    "write_file": "write",
    "delete_file": "delete",
    "review": "review",
    "read_output": "read_output",
    "run_command": "command",
    "browser_open": "browser_open",
    "browser_snapshot": "browser_snapshot",
    "browser_click": "browser_click",
    "browser_fill": "browser_fill",
    "browser_viewport": "browser_viewport",
    "browser_console": "browser_console",
    "browser_screenshot": "browser_screenshot",
    "browser_assert": "browser_assert",
    "browser_close": "browser_close",
}


class WorkspaceToolExecutor:
    """Execute focused tools through the owner-aware local/server service."""

    async def execute(self, call: ToolCall, session: CodingSession) -> ToolResult:
        from app.core.execution_context import current_context
        from app.domains.coding.instructions import instruction_scope, known_instructions, valid_instructions
        from app.domains.coding.service import operate

        if call.name == "update_plan":
            from app.domains.coding.runtime.plan import set_plan
            try:
                plan = set_plan(session, list(call.arguments.get("tasks") or []))
            except Exception as exc:
                return ToolResult(call.id, str(exc)[:1000], is_error=True)
            return ToolResult(call.id, json.dumps(plan, ensure_ascii=False),
                              metadata={"operation": "plan", "path": None})
        if call.name == "finish":
            outcome = str(call.arguments.get("outcome") or "completed")
            summary = str(call.arguments.get("summary") or "")
            task_kind = str(call.arguments.get("task_kind") or "change")
            remaining = str(call.arguments.get("remaining_work") or "")
            if outcome != "completed" and not remaining:
                return ToolResult(call.id, "An unfinished outcome requires remaining_work.", is_error=True)
            if outcome == "completed":
                evidence = [
                    str(message.metadata.get("operation") or "")
                    for message in session.messages
                    if message.role is Role.TOOL and not message.metadata.get("is_error")
                ]
                if task_kind == "change" and not any(op in {"create", "patch", "write", "delete"} for op in evidence):
                    return ToolResult(
                        call.id,
                        "A completed change needs actual create/patch/write/delete evidence. "
                        "Continue the work, use task_kind=inspect for a review-only task, or report partial.",
                        is_error=True,
                    )
                if task_kind == "change" and "review" not in evidence:
                    return ToolResult(
                        call.id,
                        "A completed change needs a review of the actual diff before finishing. Call review, then finish again.",
                        is_error=True,
                    )
                busy_ops = {str(message.metadata.get("operation") or "") for message in session.messages
                            if message.role is Role.TOOL and message.metadata.get("is_error")}
                if session.metadata.get("visual_task") and task_kind == "change" and not (
                    "browser_screenshot" in evidence or "browser_assert" in evidence
                ):
                    return ToolResult(
                        call.id,
                        "This is a visual layout task. Take a browser screenshot or run browser_assert "
                        "before completing, or report partial with the visual check pending.",
                        is_error=True,
                    )
                import re
                claims_check = bool(re.search(r"(tests?|checks?|build|export).{0,40}(passed|pass|succeeded|success|green|verified)", summary, re.I))
                if claims_check and "command" not in evidence:
                    return ToolResult(
                        call.id,
                        "The summary claims a check passed, but this turn has no successful command evidence. "
                        "Run the actual check or remove the claim.",
                        is_error=True,
                    )
                if claims_check and busy_ops & {"command"}:
                    return ToolResult(
                        call.id,
                        "A command failed or was interrupted; do not claim that checks passed.",
                        is_error=True,
                    )
                from app.domains.coding.runtime.plan import finish_issue
                issue = finish_issue(session, task_kind, outcome)
                if issue:
                    return ToolResult(call.id, issue, is_error=True)
            return ToolResult(call.id, summary, terminal=True, outcome=outcome)

        ctx = current_context()
        if ctx is None or not ctx.user_id or not ctx.tenant_id or not ctx.conversation_id or not ctx.agent_slug:
            return ToolResult(call.id, "Coding requires an authenticated conversation.", is_error=True)
        if call.name == "operation_status":
            from app.domains.coding.service import operation_status
            try:
                from uuid import UUID
                data = await operation_status(
                    UUID(ctx.user_id), UUID(ctx.tenant_id), UUID(ctx.conversation_id),
                    ctx.agent_slug, UUID(str(call.arguments.get("operation_record_id"))),
                )
            except Exception as exc:
                return ToolResult(call.id, str(getattr(exc, "detail", exc))[:2000], is_error=True)
            return ToolResult(call.id, json.dumps(data, ensure_ascii=False), is_error=bool(data.get("error")),
                              metadata={"operation": "operation_status"})
        operation = _OPERATIONS.get(call.name)
        if operation is None:
            return ToolResult(call.id, f"Unknown coding tool: {call.name}", is_error=True)
        args = dict(call.arguments)
        if operation == "read_output":
            args["path"] = args.pop("operation_record_id", "")
        args["operation"] = operation
        scope = instruction_scope(args)
        if operation != "review":
            args["instruction_digest"] = (known_instructions.get() or {}).get(scope, "")
        try:
            from uuid import UUID
            data = await operate(UUID(ctx.user_id), UUID(ctx.tenant_id), UUID(ctx.conversation_id),
                                 ctx.agent_slug, args)
        except Exception as exc:
            detail = str(getattr(exc, "detail", exc))[:2000]
            operation_id = getattr(exc, "operation_id", None)
            content = json.dumps({"error": detail, "operation_record_id": operation_id},
                                 ensure_ascii=False) if operation_id else detail
            return ToolResult(call.id, content, is_error=True,
                              metadata={"operation_record_id": operation_id})
        if not isinstance(data, Mapping):
            return ToolResult(call.id, "The coding executor returned an invalid result.", is_error=True)
        envelope = data.get("repository_instructions")
        if operation != "review" and (envelope is not None or not data.get("error")) and not valid_instructions(envelope, scope):
            return ToolResult(
                call.id,
                "Executor did not return repository instruction evidence. Update the desktop/coding runner before continuing.",
                is_error=True, metadata={"error_code": "instructions_unavailable"},
            )
        if isinstance(envelope, dict) and envelope.get("digest"):
            current = dict(known_instructions.get() or {})
            current[scope] = str(envelope["digest"])
            known_instructions.set(current)
        display: dict[str, str] = {}
        model_data = data
        if operation == "browser_screenshot" and data.get("image_data") is not None:
            image = data.get("image_data")
            model_data = {key: value for key, value in data.items() if key != "image_data"}
            if isinstance(image, str) and image.startswith("data:image/jpeg;base64,") and len(image) <= 1_500_000:
                display["image_data"] = image
        return ToolResult(
            call.id,
            json.dumps(model_data, ensure_ascii=False),
            is_error=bool(data.get("error")),
            display=display,
            metadata={
                "operation": operation,
                "operation_record_id": data.get("operation_record_id"),
                "error_code": data.get("error_code"),
                "path": args.get("path"),
                "command": args.get("command"),
                "exit_code": data.get("exit_code"),
                "verification_call_id": data.get("verification_call_id"),
                "revision_before": data.get("revision_before"),
                "revision_after": data.get("revision_after"),
            },
        )
