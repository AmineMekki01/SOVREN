"""Bounded user-facing analysis evidence, separate from research phase updates."""
from app.core.log_safety import scrub_log_text
import re

_SECRET = re.compile(
    r"(?i)(\b(?:authorization|password|passwd|token|api[_-]?key|secret)\b[\s\"']*[:=]\s*[\"']?)(?:Bearer\s+)?([^\s\"']+)"
    r"|(\bBearer\s+)[\w.\-/+=]+"
    r"|https?://[^\s/@]+:[^\s/@]+@"
    r"|\b(?:sk-[\w-]{16,}|gh[pousr]_[\w]+|glpat-[\w-]+)"
)


def public_text(value: object, limit: int = 8000) -> str:
    text = _SECRET.sub(lambda m: (m.group(1) or m.group(3) or '') + '[redacted]', str(value or ''))
    return text if len(text) <= limit else text[:limit] + '\n… [truncated]'


def analysis_activity(call_id: str, args: dict, *, result: str | None = None,
                      duration_ms: int | None = None, charts: dict | None = None,
                      files: list | None = None, results: list | None = None) -> dict:
    # Never forward injected dataframe URLs, connector credentials, arbitrary
    # handler arguments, saved-result bodies, or private model reasoning.
    redacted = False

    def text(value: object, limit: int) -> str:
        nonlocal redacted
        original = str(value or "")
        clean = public_text(scrub_log_text(original), max(len(original), limit))
        redacted = redacted or clean != original
        return clean if len(clean) <= limit else clean[:limit] + "\n… [truncated]"

    code = str(args.get("code") or "")
    payload = {
        "step": "analysis_activity", "id": f"analysis:{call_id}",
        "tool": "execute_code", "detail": text(args.get("task"), 240),
        "status": "running", "tool_input": {"code": text(code, 24000)},
        "input_truncated": len(code) > 24000,
    }
    if args.get("task"):
        payload["tool_input"]["task"] = text(args["task"], 240)
    ids = args.get("result_ids")
    if isinstance(ids, list):
        payload["tool_input"]["result_ids"] = [text(id, 160) for id in ids[:10] if isinstance(id, str)]
    if result is not None:
        payload.update(
            status="failed" if result.startswith(("Execution failed", "Execution rejected", "Execution limit")) else "completed",
            output=text(result, 16000), truncated=len(result) > 16000,
            chart_ids=[text(id, 160) for id in (charts or {})][:20],
            data_files=[text(file["filename"], 300) for file in (files or [])
                        if isinstance(file, dict) and isinstance(file.get("filename"), str)][:10],
        )
    if duration_ms is not None:
        payload["duration_ms"] = duration_ms
    if results:
        payload["saved_results"] = [
            {**{key: text(item.get(key), 600 if key == "description" else 160)
                for key in ("id", "label", "description", "code_sha256")},
             "files": [{"id": text(file.get("id"), 100), "version": text(file.get("version"), 64)}
                       for file in item.get("files", [])[:10] if isinstance(file, dict)]}
            for item in results[:10] if isinstance(item, dict)
        ]
    payload["redacted"] = redacted
    return payload


def with_analysis_history(rows: list[dict] | None) -> list[dict] | None:
    """Adapt older owned-message logs to the same bounded public evidence shape."""
    if not rows:
        return rows
    public_ids = {row.get("activity", {}).get("id") for row in rows if isinstance(row.get("activity"), dict)}
    restored = list(rows)
    for index, row in enumerate(rows):
        if row.get("tool") != "execute_code" or not isinstance(row.get("args"), dict):
            continue
        call_id = str(row.get("tool_call_id") or f"legacy-{index}")
        if f"analysis:{call_id}" in public_ids:
            continue
        result = row.get("result")
        restored.append({"activity": analysis_activity(call_id, row["args"],
                         result=result if isinstance(result, str) else None)})
    return restored
