"""Runtime acceptance ledger: declared tasks and host-issued evidence IDs."""
from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domains.coding.runtime.types import CodingSession, Role


class PlanTask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=60, pattern=r"^[a-zA-Z0-9_-]+$")
    title: str = Field(min_length=1, max_length=200)
    requirement: str = Field(min_length=1, max_length=1000)
    acceptance: str = Field(min_length=1, max_length=1000)
    kind: Literal["change", "inspect"] = "change"
    verification: Literal["command", "inspection", "manual"] = "command"
    status: Literal["pending", "in_progress", "completed", "blocked"] = "pending"
    evidence_call_ids: list[str] = Field(default_factory=list, max_length=20)
    verification_call_ids: list[str] = Field(default_factory=list, max_length=20)
    note: str = Field(default="", max_length=1000)
    paths: list[str] = Field(default_factory=list, max_length=20)


def request_id(user_message: str) -> str:
    return hashlib.sha256(user_message.encode()).hexdigest()


def validate_plan(raw: list[dict] | None, previous: list[dict] | None = None) -> list[dict]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= 32:
        raise ValueError("A plan needs 1–32 tasks.")
    tasks = [PlanTask.model_validate(task).model_dump() for task in raw]
    ids = [task["id"] for task in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("Plan task IDs must be unique.")
    if sum(task["status"] == "in_progress" for task in tasks) > 1:
        raise ValueError("At most one plan task may be in progress.")
    previous = {task["id"]: task for task in (previous or [])}
    current = {task["id"]: task for task in tasks}
    for old_id, old in previous.items():
        if old_id not in current:
            raise ValueError("Existing plan tasks cannot be removed.")
        task = current[old_id]
        if old["status"] == "completed":
            if task["status"] != "completed":
                raise ValueError("A completed plan task cannot be reopened.")
            for field in ("title", "requirement", "acceptance", "kind", "verification"):
                if task[field] != old[field]:
                    raise ValueError("A completed plan task's scope and acceptance cannot be changed.")
    return tasks


def set_plan(session: CodingSession, tasks: list[dict]) -> dict:
    plan = {"request_id": session.metadata.get("request_id") or "unknown",
            "tasks": validate_plan(tasks, (session.metadata.get("plan") or {}).get("tasks"))}
    session.metadata["plan"] = plan
    return plan


def tool_ids(session: CodingSession) -> dict[str, dict]:
    return {
        str(message.tool_call_id): dict(message.metadata)
        for message in session.messages
        if message.role is Role.TOOL and message.tool_call_id
    }


def finish_issue(session: CodingSession, task_kind: str, outcome: str) -> str | None:
    plan = session.metadata.get("plan")
    if not plan or plan.get("request_id") != session.metadata.get("request_id"):
        return None
    tasks = plan.get("tasks") or []
    if not tasks:
        return None
    unresolved = [task for task in tasks if task["status"] != "completed"]
    if outcome == "completed" and unresolved:
        return "Every planned task must be completed before finishing: " + ", ".join(t["id"] for t in unresolved)
    if outcome != "completed":
        return None
    calls = tool_ids(session)
    for task in tasks:
        missing = [ref for ref in task["evidence_call_ids"] if ref not in calls]
        if task["kind"] == "change" and not missing and task["paths"]:
            edited = {
                str(calls[ref].get("path") or "")
                for ref in task["evidence_call_ids"]
                if calls[ref].get("operation") in {"create", "patch", "write", "delete"}
            }
            if any(path not in edited for path in task["paths"]):
                return f"Task {task['id']} has no implementation evidence for every declared path."
        if missing:
            return f"Task {task['id']} references unknown evidence IDs: " + ", ".join(missing)
        if task["verification"] == "manual":
            return f"Task {task['id']} still needs user manual verification."
        if task["verification"] == "command":
            for ref in task["verification_call_ids"]:
                call = calls.get(ref)
                if call is None or call.get("exit_code") != 0:
                    return f"Task {task['id']} needs a successful recorded verification command."
        elif task["verification"] == "inspection" and not task["note"]:
            return f"Task {task['id']} needs an inspection note."
    return None
