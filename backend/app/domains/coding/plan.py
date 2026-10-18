"""Checkpointed acceptance ledger. Status alone is never completion evidence.

This enforces declared task coverage, not semantic correctness or completeness
of a model's decomposition. Keep the original requests alongside the tasks.
"""
import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.domains.coding.activity import public_text
from app.domains.coding.evidence import command_verification_issue, turn_evidence


class CodingPlanTask(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=60, pattern=r'^[a-zA-Z0-9_-]+$')
    title: str = Field(min_length=1, max_length=200)
    requirement: str = Field(min_length=1, max_length=1000, description='Exact quote from the user request this task covers.')
    acceptance: str = Field(min_length=1, max_length=1000, description='Observable behavior or deliverable needed to accept this task.')
    kind: Literal['change', 'inspect'] = 'change'
    verification: Literal['command', 'inspection', 'manual'] = 'command'
    status: Literal['pending', 'in_progress', 'completed', 'blocked'] = 'pending'
    evidence_call_ids: list[str] = Field(default_factory=list, max_length=20)
    verification_call_ids: list[str] = Field(default_factory=list, max_length=20)
    note: str = Field(default='', max_length=1000)
    paths: list[str] = Field(default_factory=list, max_length=20, description='Repository-relative implementation targets; discover these before completing the task.')
    depends_on: list[str] = Field(default_factory=list, max_length=12)
    blocker: Literal['', 'manual_verification', 'approval', 'environment', 'user_input'] = ''
    blocker_call_ids: list[str] = Field(default_factory=list, max_length=10)


def current_request(state):
    message = next((m for m in reversed(state.get('messages') or []) if getattr(m, 'type', None) == 'human'), None)
    text = str(state.get('user_request') or (message.content if message else '') or '')
    identity = str(getattr(message, 'id', '') or '') + '\n' + text
    return {'id': hashlib.sha256(identity.encode()).hexdigest(), 'text': text}


def plan_evidence(state):
    # Unlike finish's current-turn receipt, plans survive a "continue" message.
    # The graph retains actual tool results; no model-supplied receipt is trusted.
    return turn_evidence([m for m in state.get('messages') or [] if getattr(m, 'type', None) != 'human'])


def task_issue(task, evidence):
    if task['status'] != 'completed':
        return task['status']
    selected = [evidence.operations.get(ref) for ref in task['evidence_call_ids']]
    if not selected or any(item is None for item in selected):
        return 'implementation_evidence_missing'
    if task['kind'] == 'change' and not any(
        args.get('operation') in {'create', 'patch', 'write', 'delete'}
        or (args.get('operation') in {'command', 'command_status'} and result.get('revision_before')
            and result.get('revision_after') and result['revision_before'] != result['revision_after'])
        for args, result in selected
    ):
        return 'implementation_evidence_missing'
    if task['kind'] == 'change':
        changed = {row.get('path') for row in (evidence.review or {}).get('files', [])}
        edited = {args.get('path') or result.get('path') for args, result in selected
                  if args.get('operation') in {'create', 'patch', 'write', 'delete'}}
        if any(args.get('operation') in {'command', 'command_status'} and result.get('revision_before') != result.get('revision_after')
               for args, result in selected):
            edited |= changed
        if not task['paths'] or any(path not in changed or path not in edited for path in task['paths']):
            return 'implementation_targets_not_evidenced'
    if any(args.get('operation') in {'command', 'command_status'} and (type(result.get('exit_code')) is not int or result['exit_code'] != 0)
           for args, result in selected):
        return 'implementation_evidence_failed'
    if task['verification'] == 'manual':
        return 'manual_verification_pending'
    if task['verification'] == 'inspection':
        if task['kind'] != 'inspect' or not task['note'] or not evidence.review:
            return 'verification_evidence_missing'
    else:
        checks = [evidence.commands.get(ref) for ref in task['verification_call_ids']]
        revision = evidence.review and evidence.review['revision']
        if not checks or any(item is None or command_verification_issue(item[1], revision) for item in checks):
            return 'verification_evidence_missing_or_stale'
    return None


def recorded_task_issue(task, evidence, plan):
    issue = task_issue(task, evidence)
    if not issue and task['verification'] == 'inspection' and (plan.get('verified_revisions') or {}).get(task['id']) != evidence.review['revision']:
        return 'inspection_evidence_stale'
    return issue


def blocker_issue(task, evidence):
    """A label or a failing application test is not an external blocker."""
    reason = task.get('blocker', '')
    if not reason or not task.get('note', '').strip():
        return 'Blocked tasks need a specific blocker and an explanation in note.'
    if reason == 'manual_verification':
        if task['kind'] != 'inspect' or task['verification'] != 'manual':
            return 'Manual verification can block only a separate inspection/manual-check task, not implementation or command verification.'
        return None
    if reason == 'user_input':
        return None  # Only a needs_input finish can wait on this reason.
    refs = task.get('blocker_call_ids') or []
    results = [evidence.results.get(ref) for ref in refs]
    if not refs or any(result is None for result in results):
        return 'Approval/environment blockers need actual blocker_call_ids from workspace results.'
    if reason == 'approval':
        if not any(result.get('approval_source') == 'denied' or result.get('error_code') == 'approval_not_granted'
                   or (result.get('exit_code') == 126 and 'not approved' in str(result.get('error', '')).lower()) for _, result in results):
            return 'An approval blocker needs recorded denial; do not invent an approval requirement.'
    elif reason == 'environment':
        if not any(
            result.get('execution_unknown') is True
            or result.get('error_code') in {'executor_unavailable', 'workspace_unavailable', 'desktop_disconnected', 'transport_error', 'instructions_unavailable', 'browser_unavailable', 'local_runtime_required'}
            or (result.get('error') and any(phrase in str(result['error']).lower() for phrase in (
                'executor is unavailable', 'desktop is not connected', 'desktop disconnected', 'transport failed',
                'desktop is busy, offline or disconnected', 'execution outcome is unknown',
            ))) for _, result in results
        ):
            return 'An environment blocker needs recorded infrastructure/access failure. A failed application test, missing browser walkthrough or invalid tool arguments do not block independent implementation.'
    return None


def validate_dependencies(tasks):
    by_id = {task['id']: task for task in tasks}
    cached = {}
    def ancestors(id, visiting):
        if id in visiting:
            raise ValueError('Task dependencies must not contain cycles.')
        if id in cached:
            return cached[id]
        parents = by_id[id].get('depends_on', [])
        if len(parents) != len(set(parents)) or any(parent not in by_id for parent in parents):
            raise ValueError('Task dependencies must be distinct existing task IDs.')
        result = set(parents)
        for parent in parents:
            result |= ancestors(parent, visiting | {id})
        cached[id] = result
        return result
    for task in tasks:
        parents = ancestors(task['id'], set())
        if task['kind'] == 'change' and any(by_id[parent]['verification'] == 'manual' for parent in parents):
            raise ValueError('Manual verification must remain separate; it cannot be a dependency used to stop implementation.')


def update_plan(state, tasks):
    """Append/refine progress, never silently remove or weaken required items."""
    try:
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= 32 or len(json.dumps(tasks)) > 48000:
            raise ValueError('Provide 1–32 tasks within 48 KB.')
        parsed = [CodingPlanTask.model_validate(task).model_dump() for task in tasks]
        if len({t['id'] for t in parsed}) != len(parsed):
            raise ValueError('Task IDs must be unique.')
        if sum(t['status'] == 'in_progress' for t in parsed) > 1:
            raise ValueError('Keep at most one task in_progress.')
        validate_dependencies(parsed)
        old = state.get('_coding_plan') or {}
        previous = {t['id']: t for t in old.get('tasks', [])}
        proposed = {t['id']: t for t in parsed}
        if previous.keys() - proposed.keys():
            raise ValueError('Keep every existing task. Report unfinished items as pending or blocked, never silently drop them.')
        request = current_request(state)
        if not request['text']:
            raise ValueError('A plan needs an actual user request.')
        if len(request['text']) > 16000:
            raise ValueError('The request exceeds the plan context limit. Ask the user to split the scope; do not silently truncate requirements.')
        for task in parsed:
            before = previous.get(task['id'])
            if before:
                split_manual = (before['kind'] == 'change' and before['verification'] == 'manual' and task['verification'] == 'command'
                                and any(other['id'] != task['id'] and other['kind'] == 'inspect' and other['verification'] == 'manual'
                                        and other['requirement'] == task['requirement'] for other in parsed))
                if (any(task[key] != before[key] for key in ('title', 'requirement', 'acceptance', 'kind'))
                        or (task['verification'] != before['verification'] and not split_manual)):
                    raise ValueError('Existing requirements and acceptance criteria are retained. Add a task for additional scope; reopen existing work when necessary.')
                if set(before.get('paths', [])) - set(task['paths']):
                    raise ValueError('Keep existing implementation targets; add newly discovered paths without removing required targets.')
            elif not any(task['requirement'] in text for text in [request['text'], *(row['text'] for row in old.get('requests', []))]):
                raise ValueError('Each new task requirement must quote a retained user request exactly.')
            if task['verification'] == 'inspection' and task['kind'] != 'inspect':
                raise ValueError('Implementation tasks require command verification; inspection is for read-only work.')
            if any(not isinstance(path, str) or not path or len(path) > 1000 or path.startswith('/') or '..' in path.split('/') for path in task['paths']):
                raise ValueError('Implementation targets must be repository-relative file paths.')
        evidence = plan_evidence(state)
        blockers = turn_evidence(state.get('messages') or [])
        for task in parsed:
            if task['status'] == 'blocked':
                issue = blocker_issue(task, blockers)
                if issue:
                    raise ValueError(f"Task {task['id']}: {issue}")
            issue = task_issue(task, evidence)
            if task['status'] == 'completed' and issue:
                raise ValueError(f"Task {task['id']} cannot be completed: {issue}. Reference actual workspace tool-call IDs, run relevant checks and review afterward, or leave it unresolved.")
            before = previous.get(task['id'])
            if (task['status'] == 'completed' and task['verification'] == 'inspection'
                    and before and before['status'] == 'completed'
                    and (old.get('verified_revisions') or {}).get(task['id']) != evidence.review['revision']
                    and not set(task['evidence_call_ids']) - set(before['evidence_call_ids'])):
                raise ValueError(f"Task {task['id']} needs fresh inspection evidence after the workspace changed; reopen it or reference the new inspection.")
        requests = list(old.get('requests', []))
        if not any(row['id'] == request['id'] for row in requests):
            if len(requests) >= 32:
                raise ValueError('This plan has reached its request limit. Finish or report remaining work and start a separate chat for new scope.')
            requests.append(request)
        if sum(len(row['text']) for row in requests) > 32000:
            raise ValueError('Accumulated requirements exceed the plan context limit. Report remaining work and ask for a separate chat rather than dropping requirements.')
        revisions = {task['id']: evidence.review['revision'] for task in parsed if task['status'] == 'completed'}
        return {'request_id': request['id'], 'requests': requests, 'tasks': parsed, 'verified_revisions': revisions}, None
    except (ValueError, TypeError, ValidationError) as exc:
        return None, str(exc)[:2000]


def plan_snapshot(state):
    plan = state.get('_coding_plan')
    if not plan:
        return None
    evidence = plan_evidence(state)
    tasks = []
    for task in plan['tasks']:
        issue = recorded_task_issue(task, evidence, plan)
        tasks.append({**task, 'status': 'needs_verification' if task['status'] == 'completed' and issue else task['status'],
                      'issue': issue})
    # Public text is bounded/redacted like other coding activity. Never include
    # tool result bodies or private reasoning in this visible work checklist.
    for task in tasks:
        for key in ('title', 'requirement', 'acceptance', 'note'):
            task[key] = public_text(task[key], 1000)
    return {'step': 'coding_plan', 'id': 'coding-plan', 'tasks': tasks}


def plan_context(state):
    snapshot = plan_snapshot(state)
    operations = [
        {'evidence_call_id': ref, 'operation': args.get('operation'),
         'path': public_text(args.get('path') or result.get('path'), 1000)}
        for ref, (args, result) in list(plan_evidence(state).operations.items())[-60:]
    ]
    return ('\n\n## Required task coverage\n'
            'Use update_coding_plan ALONE before editing. Decompose every requested deliverable into observable acceptance tasks, including relevant verification. '
            'Quote the user requirement for each new task; preserve platform, behavior and constraints. Keep the plan updated as work progresses. '
            'All tasks are required; never drop or weaken them to finish. Completed tasks need real implementation/inspection tool-call IDs and relevant current-revision command verification. '
            'A build is not a behavioral regression test. Separate such requirements into separate tasks with their own evidence. Manual checks remain unresolved. '
            'Continue pending tasks instead of ending at a progress announcement. Full completion is rejected without a plan for the current request and evidence for every task. '
            'Partial/blocked is not an early-exit option while executable tasks remain. Finish independent implementation and automated checks before waiting on user visual/device checks. '
            'Keep manual verification in a separate inspect/manual task; missing browser access does not prevent source-based UI work or command verification. '
            'If an older change/manual task mixes implementation with visual testing, retain its requirement/acceptance, add a separate inspect/manual task quoting the same requirement, and change the original verification to command. Do not drop the manual check. '
            'Mark a genuine external blocker on its affected task with blocker, note and actual blocker_call_ids for approval/environment failures. '
            'Use depends_on only for real task dependencies; unrelated tasks remain runnable. User-input blockers require a needs_input finish with the actual necessary question. '
            'Reuse existing passing check IDs; do not rerun only to update a checkbox. Partial/blocked is honest when something remains. '
            'Capture edit/inspection evidence_call_id values in pending/in-progress tasks as you work so they survive context trimming. The recent operation index is bounded to 60 results and does not duplicate file bodies. '
            'Reopen stale tasks as pending until their evidence is refreshed. Implementation targets may be discovered and added; they cannot be removed to bypass missing work. '
            'The original requests below are authoritative; a checklist is not permission to omit requirements.\n'
            + json.dumps({'requests': (state.get('_coding_plan') or {}).get('requests', []) or [current_request(state)],
                          'plan': snapshot, 'recent_operations': operations}, ensure_ascii=False))


def coverage_issue(state, task_kind=None):
    plan = state.get('_coding_plan')
    if not plan or plan.get('request_id') != current_request(state)['id']:
        return 'Full completion requires update_coding_plan for this user request. Retain its requirements and track implementation and relevant verification for each.'
    if not plan.get('tasks'):
        return 'Full completion requires at least one acceptance task.'
    if task_kind == 'change' and not any(task['kind'] == 'change' for task in plan['tasks']):
        return 'Implementation completion requires implementation tasks, not an inspection-only plan.'
    evidence = plan_evidence(state)
    if any(job.get('job_kind') != 'server' and job.get('state') in {'queued', 'running'} for job in evidence.jobs.values()):
        return 'A managed command job is still running. Poll its job_id and review after the final result before completing.'
    unresolved = [(task['id'], recorded_task_issue(task, evidence, plan)) for task in plan['tasks']]
    unresolved = [(name, issue) for name, issue in unresolved if issue]
    if unresolved:
        return 'Required tasks remain unresolved: ' + ', '.join(f'{name}: {issue}' for name, issue in unresolved) + '. Continue the work or report a partial/blocked outcome.'
    return None


def stop_issue(state, outcome):
    """Refuse early partial delivery while declared work can still proceed."""
    plan = state.get('_coding_plan') or {}
    if plan.get('request_id') != current_request(state)['id'] or not plan.get('tasks'):
        return 'Before stopping, call update_coding_plan for this request and retain every required task, including the remaining implementation.'
    evidence = plan_evidence(state)
    blockers = turn_evidence(state.get('messages') or [])
    tasks = {task['id']: task for task in plan['tasks']}
    if any(job.get('job_kind') != 'server' and job.get('state') in {'queued', 'running'} for job in evidence.jobs.values()):
        return 'A managed command job is still running. Poll its job_id; do not stop early or restart the command.'
    waiting = {}
    def cannot_proceed(id):
        if id in waiting:
            return waiting[id]
        task = tasks[id]
        if recorded_task_issue(task, evidence, plan) is None:
            waiting[id] = False
        elif task['status'] == 'blocked' and blocker_issue(task, blockers) is None:
            waiting[id] = task.get('blocker') != 'user_input' or outcome == 'needs_input'
        else:
            waiting[id] = any(cannot_proceed(parent) for parent in task.get('depends_on', []))
        return waiting[id]
    runnable = [task['title'] for task in tasks.values()
                if recorded_task_issue(task, evidence, plan) is not None and not cannot_proceed(task['id'])]
    if runnable:
        return ('Do not stop yet. Required tasks can still proceed: ' + '; '.join(runnable)
                + '. Continue with workspace tools and update their evidence. Missing browser/device testing only blocks separate manual checks, not UI implementation or a runnable build. '
                'If a task has a genuine external blocker, record it and its actual evidence on that task; continue independent tasks.')
    if not any(recorded_task_issue(task, evidence, plan) for task in tasks.values()):
        return 'All declared tasks are resolved. Review the current workspace and report completed with the recorded verification evidence.'
    return None


def remaining_tasks(state):
    snapshot = plan_snapshot(state)
    if not snapshot:
        return ''
    tasks = [task for task in snapshot['tasks'] if task['status'] != 'completed']
    return ('\n\n**Remaining required tasks**\n' + '\n'.join('- ' + task['title'] + ' (' + task['status'].replace('_', ' ') + ').' for task in tasks)) if tasks else ''
