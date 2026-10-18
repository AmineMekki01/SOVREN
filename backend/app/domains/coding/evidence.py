"""Completion evidence derived from this turn's actual repository tool results.

This validates observable operations, not the semantic correctness of a patch
or whether a model-selected command is a sufficient test for the user's task.
"""
import json
import re
from dataclasses import dataclass, field

from app.domains.coding.activity import public_text


@dataclass
class CodingEvidence:
    review: dict | None = None
    commands: dict[str, tuple[dict, dict]] = field(default_factory=dict)
    operations: dict[str, tuple[dict, dict]] = field(default_factory=dict)
    results: dict[str, tuple[dict, dict]] = field(default_factory=dict)
    jobs: dict[str, dict] = field(default_factory=dict)
    mutated: bool = False
    actions: int = 0


def turn_evidence(messages) -> CodingEvidence:
    evidence = CodingEvidence()
    calls = {}
    for message in messages:
        if getattr(message, 'type', None) == 'human':
            evidence, calls = CodingEvidence(), {}
        for call in getattr(message, 'tool_calls', None) or []:
            if call.get('name') != 'coding_workspace':
                continue
            calls[call['id']] = call.get('args', {})
            evidence.actions += 1
            if calls[call['id']].get('operation') in {'create', 'patch', 'write', 'delete', 'command', 'command_start', 'command_status', 'command_cancel', 'browser_assert', 'review'}:
                evidence.review = None
        if getattr(message, 'type', None) != 'tool':
            continue
        args = calls.pop(getattr(message, 'tool_call_id', None), None)
        if args is None:
            continue
        operation = args.get('operation')
        try:
            result = json.loads(message.content)
        except (ValueError, TypeError):
            result = None
        success = (isinstance(result, dict) and not result.get('error')
                   and getattr(message, 'status', None) != 'error')
        if operation in {'create', 'patch', 'write', 'delete', 'command', 'command_start', 'command_status', 'command_cancel', 'browser_assert', 'review'}:
            # Also invalidate on result: calls in one model batch can be
            # interleaved, and failed commands may have partially edited files.
            evidence.review = None
        if not isinstance(result, dict):
            continue
        evidence.results[message.tool_call_id] = (args, result)
        if success:
            evidence.operations[message.tool_call_id] = (args, result)
        if isinstance(result.get('job_id'), str):
            evidence.jobs[result['job_id']] = result
        if operation in {'command', 'browser_assert'} or (operation == 'command_status' and result.get('state') in {'completed', 'failed', 'cancelled', 'unknown'}):
            args = {**args, 'command': args.get('command') or result.get('command') or ('Browser assert ' + str(args.get('assertion', '')) + ' at ' + str(args.get('selector', ''))), 'cwd': result.get('cwd') or args.get('cwd', '.')}
            if getattr(message, 'status', None) == 'error':
                result = {**result, 'error': result.get('error') or 'Tool execution failed.'}
            evidence.commands[message.tool_call_id] = (args, result)
            before, after = result.get('revision_before'), result.get('revision_after')
            evidence.mutated |= bool(before and after and before != after)
        elif operation in {'create', 'patch', 'write', 'delete'}:
            evidence.mutated |= success
        elif (operation == 'review' and success and isinstance(result.get('files'), list)
              and isinstance(result.get('diff'), str) and isinstance(result.get('revision'), str)
              and 0 < len(result['revision']) <= 128):
            evidence.review = result
    return evidence


def command_result_reference(call_id: str, raw_result: str) -> str:
    """Put a host-owned ID inside content providers actually show the model.

    Some provider adapters omit ToolMessage metadata from visible content.
    Never rely on the model discovering an ID from that metadata, and never
    accept an executor-supplied reference instead of the actual tool-call ID.
    """
    try:
        result = json.loads(raw_result)
    except (ValueError, TypeError):
        result = None
    if not isinstance(result, dict):
        result = {'error': 'Command returned an invalid result. Inspect the workspace before retrying.'}
    return json.dumps({**result, 'verification_call_id': call_id}, ensure_ascii=False)


def command_verification_issue(result: dict, revision: str | None) -> str | None:
    """Explain why one command cannot verify the latest reviewed revision."""
    if result.get('job_kind') == 'server' or result.get('state') in {'running', 'queued'}:
        return 'execution_failed'
    if result.get('error') or type(result.get('exit_code')) is not int or result['exit_code'] != 0:
        return 'execution_failed'
    before, after = result.get('revision_before'), result.get('revision_after')
    if any(not isinstance(value, str) or not 0 < len(value) <= 128 for value in (before, after)):
        return 'revision_unavailable'
    if before != after:
        return 'command_changed_workspace'
    if not revision:
        return 'review_required'
    if after != revision:
        return 'stale_revision'
    return None


def command_evidence_context(evidence: CodingEvidence) -> str:
    """Bounded index of actual current-turn results, without duplicating logs."""
    if not evidence.commands and not evidence.jobs:
        return ''
    revision = evidence.review and evidence.review['revision']
    rows = []
    for call_id, (args, result) in list(evidence.commands.items())[-20:]:
        issue = command_verification_issue(result, revision)
        rows.append({
            'verification_call_id': call_id,
            'command': public_text(args.get('command'), 160),
            'cwd': public_text(result.get('cwd') or args.get('cwd') or args.get('path') or '.', 160),
            'exit_code': result.get('exit_code') if type(result.get('exit_code')) is int else None,
            'execution_error': bool(result.get('error')),
            'revision_before': public_text(result.get('revision_before'), 128) or None,
            'revision_after': public_text(result.get('revision_after'), 128) or None,
            'verification_issue': issue,
            'matches_latest_review': issue is None,
        })
    return ('\n\n## Recorded command evidence for this user turn\n'
            'Copy verification_call_id values from these records (or the command result JSON) into '
            'finish_coding_task.verification_call_ids. These IDs are supplied by the host; '
            'do not guess them or report them unavailable. Do not rerun commands only to obtain an ID. '
            'Setup/install commands that changed the workspace are not passing verification checks; '
            'exclude those IDs and select relevant successful checks that match the review. '
            'Review after the final command so matches_latest_review can be true. '
            'This index lists the most recent 20 commands; it does not certify that a selected command tests the behavior.\n'
            'Long jobs are not complete until a final command_status result exists. Poll active job IDs with wait_seconds=20; never restart a running job. Development servers are not passing checks.\n'
            + json.dumps({'latest_review_revision': revision, 'commands': rows,
                          'jobs': [{key: public_text(job.get(key), 180) for key in ('job_id', 'job_kind', 'state', 'command', 'cwd')}
                                   for job in list(evidence.jobs.values())[-12:]]}, ensure_ascii=False))


_CHECK_SUCCESS = re.compile(
    r'\b(?:tests?|checks?|build|lint|typecheck|verification)\b[^\n.!?]{0,60}'
    r'\b(?:passed|passing|succeeded|successful|green)\b'
    r'|\b\d+\s+(?:tests?\s+)?passed\b', re.I,
)


def verification_receipt(evidence: CodingEvidence, args: dict) -> tuple[str | None, str | None]:
    """Render check outcomes from tool evidence; reject unsupported references.

    The prose check is a bounded English-language backstop. The authoritative
    receipt is structured and never infers success from the model's summary.
    """
    status = args.get('verification_status', 'not_run')
    ids = args.get('verification_call_ids', [])
    if ids is None:  # nullable default in the advertised tool schema
        ids = []
    note = args.get('verification_note', '')
    if not isinstance(status, str) or status not in {'passed', 'failed', 'blocked', 'not_run', 'not_applicable'}:
        return None, 'Use a valid verification_status: passed, failed, blocked, not_run or not_applicable.'
    if (not isinstance(ids, list) or len(ids) > 20
            or any(not isinstance(value, str) or not 0 < len(value) <= 200 for value in ids)
            or len(set(ids)) != len(ids) or not isinstance(note, str) or len(note) > 2000):
        return None, 'Supply up to 20 distinct command tool-call IDs and a verification_note up to 2000 characters.'
    if status in {'blocked', 'not_applicable'} and not note.strip():
        return None, 'Explain why verification is blocked or not applicable in verification_note.'
    selected = []
    for call_id in ids:
        command = evidence.commands.get(call_id)
        if command is None:
            return None, 'verification_call_ids must refer to actual coding command results from this user turn.'
        selected.append(command)
    if status in {'passed', 'failed'} and not selected:
        return None, ('A passed or failed verification_status requires actual command tool-call IDs.'
                      + command_evidence_context(evidence))
    if status in {'not_run', 'not_applicable'} and selected:
        return None, 'Do not attach command results to a not_run or not_applicable verification_status.'
    if status == 'passed':
        revision = evidence.review and evidence.review['revision']
        if not revision:
            return None, 'Review the current diff after checks before reporting verification passed.'
        for call_id, (_, result) in zip(ids, selected):
            issue = command_verification_issue(result, revision)
            if issue:
                reason = {
                    'execution_failed': 'It failed, was interrupted, or has no confirmed successful exit.',
                    'revision_unavailable': 'It lacks before/after revision evidence. Inspect the command revision_error and executor compatibility before recording a new check.',
                    'command_changed_workspace': 'It changed the workspace, so its exit zero does not verify the resulting code.',
                    'stale_revision': 'It checked an older revision than the latest review.',
                }[issue]
                return None, (f'Command {public_text(call_id, 200)} cannot support passed verification. {reason} '
                              'Remove this ID from passed verification and select relevant current successful checks. '
                              'Do not rerun checks that already have matching evidence; correct the selected IDs instead. '
                              'Run a new check only when relevant current evidence is absent.'
                              + command_evidence_context(evidence))
    if status == 'failed' and not any(
        result.get('error') or (type(result.get('exit_code')) is int and result['exit_code'] != 0)
        for _, result in selected
    ):
        return None, 'Failed verification needs a command that actually failed or was interrupted.'
    if status != 'passed' and _CHECK_SUCCESS.search(str(args.get('summary', ''))):
        return None, ('The summary claims passing checks without current successful verification evidence. '
                      'Report the actual limitation, or provide the successful command tool-call IDs.')
    labels = {
        'passed': 'Selected checks succeeded', 'failed': 'Checks failed or were interrupted',
        'blocked': 'Checks blocked', 'not_run': 'Checks not run', 'not_applicable': 'Checks not applicable',
    }
    lines = ['**Verification: ' + labels[status] + '.**']
    for command, result in selected:
        label = public_text(command.get('command'), 500).replace('`', '\\`').replace('\n', ' ')
        code = result.get('exit_code', 'unknown')
        cwd = public_text(result.get('cwd') or command.get('cwd') or command.get('path') or '.', 200).replace('`', '\\`').replace('\n', ' ')
        lines.append(f'- `{label}` — exit {code}. Directory: `{cwd}`.' + (' Execution reported an error.' if result.get('error') else ''))
    if note.strip():
        lines.append(public_text(note.strip(), 2000))
    return '\n'.join(lines), None
