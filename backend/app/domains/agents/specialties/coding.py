"""Coding-specific context over the shared Sovren model/tool loop."""
import re
import uuid
from fastapi import HTTPException
from app.db.session import tenant_scoped_session
from app.domains.coding.service import describe, workspace_access
from app.models import User
from sqlalchemy import select
import json


class CodingSetupRequired(Exception):
    """Stop before a provider call when the host workspace is unavailable."""


async def coding_context(state, slug):
    try:
        async with tenant_scoped_session() as db:
            user = await db.scalar(select(User).where(User.id == uuid.UUID(state['user_id'])))
            if user is None:
                raise HTTPException(403, 'User unavailable.')
            workspace, _ = await workspace_access(db, user, uuid.UUID(state['conversation_id']), slug)
            metadata = describe(workspace)
        execution = (
            'This workspace edits a selected local checkout directly, including its existing uncommitted files. '
            'Local terminal commands require approval in chat or a matching user-saved command permission and are not sandboxed. '
            'Never retry a declined command without a new user request. The desktop must remain connected. '
            if metadata.get('execution_kind') == 'local' else
            'Commands run in isolated server containers with no network or provider credentials. '
        )
        return ('\n\n## Authorized coding workspace\n' + json.dumps(metadata) +
                '\nUse coding_workspace to inspect, edit and verify this repository. Read AGENTS.md and applicable repository instructions first. '
                'Do not claim changes or tests without actual tool evidence. ' + execution +
                'Keep the user informed in public assistant text: briefly state your initial approach before tools, '
                'then give concise progress updates after meaningful discoveries, edits or checks, and before lengthy commands. '
                'Include a short task description with each tool call. For commands, also supply reason: why this exact command is needed. State the effect and purpose plainly before approval. These are user-facing work summaries, never private reasoning. '
                'After an error, inspect the cause and change your approach; do not repeat the same failing operation unchanged. ' +
                'Read files before overwriting them and use their returned SHA256. Preserve unrelated work. '
                'Keep working until the requested outcome is achieved or a concrete blocker requires the user. '
                'Public progress text does not finish the run. Use finish_coding_task ALONE to finish, with the final answer in summary. '
                'For completed work, call review first and report changed files, actual checks/exit codes and limitations. '
                'For partial, blocked or needs_input outcomes, state concrete remaining work or a necessary question. '
                'Never publish, push, merge or deploy through commands. Remote publication is a separate user review action.\n')
    except (HTTPException, ValueError, KeyError) as exc:
        detail = str(getattr(exc, 'detail', exc))
        raise CodingSetupRequired('Coding workspace unavailable: ' + detail + ' Use the coding workspace panel to check or retry setup before continuing.') from exc


def coding_progress_only(text: str) -> bool:
    """Catch a future-tense work announcement accidentally used as delivery.

    This is a bounded recovery guard, not a claim of semantic task grading.
    Concrete questions/blockers and substantive reports stay valid responses.
    """
    value = re.sub(r"^(?:\d+[.)]|[-*])\s+", "", text.strip())
    if len(value) > 3000 or '?' in value or re.search(r"\b(cannot|can't|unable|blocked|please upload|please provide)\b", value, re.I):
        return False
    return bool(re.match(
        r"(?:I(?:['’]ll| will|(?:['’]m| am) going to)|Let me|Je vais)\s+"
        r"(?:first\s+)?(?:inspect|check|review|look|examine|explore|read|search|trace|investigate|"
        r"fix|update|implement|make|work|run|test|verify|start|continue|analy[sz]e|finish|focus|locate|"
        r"vérifier|examiner|analyser|corriger|modifier)\b", value, re.I,
    ))


def finish_result(state: dict, args: dict) -> tuple[str | None, str | None]:
    """Validate an explicit finish against evidence from this user turn."""
    outcome = args.get('outcome')
    summary = str(args.get('summary') or '').strip()
    remaining = str(args.get('remaining_work') or '').strip()
    if outcome not in {'completed', 'partial', 'blocked', 'needs_input'} or not summary or len(summary) > 16000 or len(remaining) > 4000:
        return None, 'Supply a valid outcome and a final summary of up to 16000 characters.'
    if outcome != 'completed' and not remaining:
        return None, 'An unfinished outcome requires concrete remaining_work or the necessary user question.'
    if coding_progress_only(summary):
        return None, 'This is a progress announcement. Continue the work; finish needs actual results, a blocker or a user question.'
    if outcome == 'completed':
        calls = {}
        reviewed = False
        for message in state.get('messages') or []:
            if getattr(message, 'type', None) == 'human':
                calls, reviewed = {}, False
            for call in getattr(message, 'tool_calls', None) or []:
                calls[call['id']] = call
            if getattr(message, 'type', None) == 'tool':
                call = calls.get(message.tool_call_id, {})
                if call.get('name') == 'coding_workspace' and call.get('args', {}).get('operation') == 'review':
                    try:
                        result = json.loads(message.content)
                        reviewed = isinstance(result, dict) and not result.get('error') and isinstance(result.get('files'), list) and isinstance(result.get('diff'), str)
                    except (ValueError, TypeError):
                        pass
        if not reviewed:
            return None, 'Before reporting completed work, call coding_workspace review in this turn and inspect the actual diff. Then finish with the changes, checks and limitations.'
    final = summary if outcome == 'completed' else '**' + outcome.replace('_', ' ').capitalize() + '.**\n\n' + summary + '\n\n' + remaining
    return final, None
