"""Deterministic checks for evaluation outputs and execution traces."""

import re
from typing import Any

import regex

from app.domains.agents.citations import unmatched_citation_ranks

_CITATION_PATTERN = re.compile(r"\[(\d+)\]")


def _add_group(
    metrics: dict[str, float],
    details: dict[str, list[dict[str, Any]]],
    name: str,
    checks: list[dict[str, Any]],
) -> None:
    if checks:
        key = f"assert_{name}"
        metrics[key] = float(all(check["passed"] for check in checks))
        details[key] = checks


def evaluate_deterministic_assertions(
    assertions: dict[str, Any] | None,
    *,
    answer: str,
    tool_calls: list[dict[str, Any]],
    sources: list[dict[str, Any]],
) -> tuple[dict[str, float], dict[str, list[dict[str, Any]]]]:
    """Return binary metric results and safe, per-check diagnostics."""
    assertions = assertions or {}
    metrics: dict[str, float] = {}
    details: dict[str, list[dict[str, Any]]] = {}

    output = assertions.get("output") or {}
    answer_checks: list[dict[str, Any]] = []
    folded_answer = answer.casefold()
    exact = output.get("exact")
    if exact is not None:
        passed = answer == exact
        answer_checks.append({
            "code": "check_passed" if passed else "exact_answer_mismatch",
            "expected": exact,
            "passed": passed,
        })
    for index, text in enumerate(output.get("must_contain") or [], start=1):
        passed = isinstance(text, str) and text.casefold() in folded_answer
        answer_checks.append({
            "code": "check_passed" if passed else "required_text_missing",
            "index": index,
            "expected": text,
            "passed": passed,
        })
    for index, text in enumerate(output.get("must_not_contain") or [], start=1):
        passed = isinstance(text, str) and text.casefold() not in folded_answer
        answer_checks.append({
            "code": "forbidden_text_absent" if passed else "forbidden_text_found",
            "index": index,
            "expected": text,
            "passed": passed,
        })
    for index, pattern in enumerate(output.get("regex") or [], start=1):
        try:
            passed = regex.search(pattern, answer, timeout=0.05) is not None
            code = "check_passed" if passed else "regex_no_match"
        except TimeoutError:
            passed = False
            code = "regex_timeout"
        except regex.error:
            passed = False
            code = "regex_invalid"
        answer_checks.append({
            "code": code,
            "index": index,
            "expected": pattern,
            "passed": passed,
        })
    _add_group(metrics, details, "output", answer_checks)

    calls_by_name: dict[str, list[dict[str, Any]]] = {}
    for call in tool_calls:
        name = call.get("name")
        if isinstance(name, str):
            calls_by_name.setdefault(name, []).append(call)
    tool_assertions = assertions.get("tools") or {}
    tool_checks: list[dict[str, Any]] = []
    for name in tool_assertions.get("required") or []:
        passed = bool(calls_by_name.get(name))
        tool_checks.append({
            "code": "check_passed" if passed else "required_tool_missing",
            "tool": name,
            "passed": passed,
        })
    for name in tool_assertions.get("forbidden") or []:
        passed = not calls_by_name.get(name)
        tool_checks.append({
            "code": "check_passed" if passed else "forbidden_tool_called",
            "tool": name,
            "passed": passed,
        })
    for name, expected in (tool_assertions.get("arguments") or {}).items():
        required_keys = expected.get("required_keys") or []
        equals = expected.get("equals") or {}
        passed = any(
            isinstance(call.get("args"), dict)
            and all(key in call["args"] for key in required_keys)
            and all(call["args"].get(key) == value for key, value in equals.items())
            for call in calls_by_name.get(name, [])
        )
        tool_checks.append({
            "code": "check_passed" if passed else "tool_arguments_mismatch",
            "tool": name,
            "argument_keys": sorted(set(required_keys) | set(equals)),
            "passed": passed,
        })
    _add_group(metrics, details, "tools", tool_checks)

    source_ids = {
        str(source["id"])
        for source in sources
        if isinstance(source.get("id"), str) and source["id"]
    }
    source_assertions = assertions.get("sources") or {}
    source_checks: list[dict[str, Any]] = []
    cited_ranks = {int(rank) for rank in _CITATION_PATTERN.findall(answer)}
    cited_source_ids = {
        str(source["id"])
        for source in sources
        if isinstance(source.get("id"), str)
        and source["id"]
        and source.get("rank") in cited_ranks
    }
    for source_id in source_assertions.get("required_document_ids", source_assertions.get("required_ids")) or []:
        retrieved = source_id in source_ids
        cited = source_id in cited_source_ids
        if not retrieved:
            code = "required_source_missing"
        elif not cited:
            code = "required_source_not_cited"
        else:
            code = "check_passed"
        source_checks.append({"code": code, "document_id": source_id, "passed": retrieved and cited})
    for source_id in source_assertions.get("forbidden_document_ids", source_assertions.get("forbidden_ids")) or []:
        passed = source_id not in source_ids
        source_checks.append({
            "code": "check_passed" if passed else "forbidden_source_used",
            "document_id": source_id,
            "passed": passed,
        })
    if source_assertions.get("require_citations"):
        passed = bool(cited_ranks)
        source_checks.append({
            "code": "check_passed" if passed else "citations_required",
            "passed": passed,
        })
    _add_group(metrics, details, "sources", source_checks)

    if cited_ranks:
        unmatched = unmatched_citation_ranks(answer, sources)
        _add_group(metrics, details, "citations", [{
            "code": "unresolved_citation" if unmatched else "check_passed",
            "passed": not unmatched,
        }])

    allowed_document_ids = set(
        source_assertions.get("allowed_document_ids", source_assertions.get("allowed_ids")) or []
    )
    if allowed_document_ids:
        acl_checks = [
            {
                "code": "check_passed" if source_id in allowed_document_ids else "document_not_allowed",
                "document_id": source_id,
                "passed": source_id in allowed_document_ids,
            }
            for source_id in sorted(source_ids)
        ]
        if not acl_checks:
            acl_checks.append({"code": "check_passed", "passed": True})
        _add_group(metrics, details, "source_acl", acl_checks)
    return metrics, details
