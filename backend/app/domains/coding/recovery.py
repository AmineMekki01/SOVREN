"""Current-turn retry barriers derived from actual workspace call results.

This recognizes unchanged observations, not semantic progress or arbitrary
shell equivalence. It never grants permission or replays an operation.
"""
import hashlib
import json
from dataclasses import dataclass, field

from app.domains.coding.activity import public_text
from app.domains.coding.paths import command_cwd


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _path(value):
    return '/'.join(piece for piece in str(value or '').replace('\\', '/').split('/') if piece and piece != '.')


def action_identity(args: dict, *, replay=False) -> str:
    operation = args.get('operation')
    value = {'operation': 'command' if replay and operation in {'command_start', 'server_start'} else operation}
    if operation in {'command', 'command_start', 'server_start', 'tooling'}:
        try:
            value['cwd'] = command_cwd(args.get('cwd', '.'), args.get('path', ''))
        except ValueError:
            value.update(cwd=args.get('cwd'), path=args.get('path'))
        if operation in {'command', 'command_start', 'server_start'}:
            value['command'] = args.get('command', '')  # preserve shell whitespace/quoting
            if not replay:
                value['timeout_seconds'] = args.get('timeout_seconds', 60)
    elif operation in {'read', 'create', 'patch', 'write', 'delete'}:
        value['path'] = _path(args.get('path'))
        if operation == 'read':
            value.update(start_line=args.get('start_line', 1), line_count=args.get('line_count', 200))
        if operation in {'patch', 'write', 'delete'}:
            value['expected_sha256'] = args.get('expected_sha256', '')
        if operation in {'create', 'write'}:
            value['content'] = args.get('content', '')
        if operation == 'patch':
            value.update(old_text=args.get('old_text', ''), new_text=args.get('new_text', ''))
    elif operation in {'list', 'search'}:
        value.update(path=_path(args.get('path')), query=args.get('query', '') if operation == 'search' else '',
                     glob=args.get('glob', ''), cursor=args.get('cursor', ''), page_size=args.get('page_size', 100))
    elif operation != 'review':
        value.update({key: item for key, item in args.items() if key not in {'task', 'reason'}})
    return _digest(value)


def result_object(raw) -> dict:
    try:
        result = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError):
        result = None
    return result if isinstance(result, dict) else {'error': 'Workspace returned an invalid result.'}


@dataclass
class CodingRecovery:
    epoch: int = 0
    sequence: int = 0
    review_sequence: int = -1
    observations: dict = field(default_factory=dict)
    failures: dict = field(default_factory=dict)
    denied: dict = field(default_factory=dict)
    uncertain: dict = field(default_factory=dict)
    blocked_key: tuple | None = None
    blocked_count: int = 0
    last_block: dict = field(default_factory=dict)
    commands: list = field(default_factory=list)

    @classmethod
    def from_messages(cls, messages, tool_names=None):
        current, calls = cls(), {}
        names = tool_names or {'coding_workspace'}
        start = next((index + 1 for index in range(len(messages) - 1, -1, -1)
                      if getattr(messages[index], 'type', None) == 'human'), 0)
        for message in messages[start:]:
            if getattr(message, 'type', None) == 'human':
                current, calls = cls(), {}
            for call in getattr(message, 'tool_calls', None) or []:
                if call.get('name') in names:
                    calls[call['id']] = call.get('args', {})
            if getattr(message, 'type', None) != 'tool':
                continue
            args = calls.pop(getattr(message, 'tool_call_id', None), None)
            if args is None:
                continue
            result = result_object(message.content)
            if getattr(message, 'status', None) == 'error':
                result = {**result, 'error': result.get('error') or 'Tool execution failed.'}
            current.observe(message.tool_call_id, args, result,
                            dispatched=(getattr(message, 'additional_kwargs', {}) or {}).get('coding_dispatched') is not False)
        return current

    def check(self, args: dict) -> dict | None:
        key, replay = action_identity(args), action_identity(args, replay=True)
        if replay in self.denied:
            code, previous, note = 'approval_not_granted', self.denied[replay], 'Approval was not granted for this command. Do not retry it without a new user request; inspect with read-only tools or explain the blocker.'
        elif replay in self.uncertain and self.review_sequence <= self.uncertain[replay]['sequence']:
            code, previous, note = 'reconcile_required', self.uncertain[replay], 'This command was interrupted or may have made partial changes. Review the actual workspace before considering a retry. Never assume it did not execute.'
        else:
            failure = self.failures.get(key)
            if not failure or failure['epoch'] != self.epoch or failure['count'] < 2:
                return None
            code, previous, note = 'repeated_failure', failure, 'This same action already failed twice without new evidence. Inspect the cause, change the action or obtain new evidence before retrying. Repeating a description or an unchanged read/review is not recovery.'
        return {'error': note, 'error_code': code, 'executed': False,
                'previous_call_id': previous['call_id'], 'next_step': 'inspect_or_explain_blocker'}

    def observe(self, call_id: str, args: dict, raw, *, dispatched=True):
        self.sequence += 1
        result = result_object(raw)
        key, replay = action_identity(args), action_identity(args, replay=True)
        if not dispatched:
            blocked = (self.epoch,)
            self.blocked_count = self.blocked_count + 1 if blocked == self.blocked_key else 1
            self.blocked_key, self.last_block = blocked, {'args': args, 'result': result}
            return
        operation = args.get('operation')
        instructions = result.get('repository_instructions')
        if isinstance(instructions, dict) and isinstance(instructions.get('digest'), str):
            resource = ('instructions', instructions.get('scope'))
            if self.observations.get(resource) != instructions['digest']:
                self.observations[resource] = instructions['digest']
                self.epoch += 1
                self.blocked_count, self.blocked_key = 0, None
        failed = 'error' in result or result.get('exit_code', 0) != 0
        if operation == 'command' and type(result.get('exit_code')) is not int:
            failed = True
        if operation in {'command', 'command_start', 'server_start'}:
            self.commands = [*self.commands[-4:], (call_id, args, result)]
            info = {'call_id': call_id, 'sequence': self.sequence}
            if result.get('approval_source') == 'denied' or (result.get('exit_code') == 126 and 'not approved' in str(result.get('error', '')).lower()):
                self.denied[replay] = info
            error = str(result.get('error', '')).lower()
            partial = bool(result.get('revision_before') and result.get('revision_after') and result['revision_before'] != result['revision_after'])
            if failed and (result.get('execution_unknown') or result.get('exit_code') == 130 or partial or any(
                word in error for word in ('timed out', 'timeout', 'stopped', 'partial', 'unknown', 'did not return a verified result', 'executor is unavailable')
            )):
                self.uncertain[replay] = info
            elif not failed:
                self.uncertain.pop(replay, None)
        if failed:
            previous = self.failures.get(key, {})
            self.failures[key] = {'epoch': self.epoch, 'count': previous.get('count', 0) + 1 if previous.get('epoch') == self.epoch else 1,
                                  'call_id': call_id, 'args': args, 'error': public_text(result.get('error') or f"Exit {result.get('exit_code')}", 300)}
            return
        if operation == 'review':
            if not (isinstance(result.get('revision'), str) and result['revision'] and isinstance(result.get('files'), list) and isinstance(result.get('diff'), str)):
                return
            self.review_sequence = self.sequence
        if operation in {'list', 'search', 'tooling'} and not isinstance(result.get({'list': 'files', 'search': 'matches', 'tooling': 'manifests'}[operation]), list):
            return
        if operation in {'create', 'write', 'patch', 'delete'}:
            resource = ('file', _path(args.get('path')))
            value = result.get('sha256') if operation != 'delete' else 'deleted'
            if not value:
                return  # A malformed success cannot manufacture recovery evidence.
        elif operation == 'read' and isinstance(result.get('sha256'), str) and isinstance(result.get('content'), str):
            # New slices are information; changing range arguments while
            # receiving the same slice is not. Remember already seen slices.
            file_key = ('file', _path(args.get('path')))
            slice_key = ('read', file_key[1], result['sha256'], _digest(result['content']))
            if self.observations.get(file_key) != result['sha256'] or slice_key not in self.observations:
                self.observations[file_key] = result['sha256']
                self.observations[slice_key] = True
                self.epoch += 1
                self.blocked_count, self.blocked_key = 0, None
            self.failures.pop(key, None)
            return
        elif operation in {'review', 'list', 'search', 'tooling', 'command', 'command_start', 'command_status', 'command_cancel', 'server_start', 'server_status', 'server_stop'} or str(operation).startswith('browser_'):
            # Exclude host IDs and timing: new references are not new findings.
            resource = (operation, key)
            value = _digest({name: item for name, item in result.items() if name not in {'verification_call_id', 'evidence_call_id', 'duration_ms', 'approval_source'}})
        else:
            return
        if self.observations.get(resource) != value:
            self.observations[resource] = value
            self.epoch += 1
            self.blocked_count, self.blocked_key = 0, None
        self.failures.pop(key, None)

    @property
    def stalled(self):
        return self.blocked_count >= 3

    def context(self) -> str:
        active = [failure for failure in self.failures.values() if failure['epoch'] == self.epoch][-5:]
        if not active and not self.denied and not self.uncertain:
            return ''
        rows = [{'previous_call_id': failure['call_id'], 'operation': failure['args'].get('operation'),
                 'path': public_text(failure['args'].get('path'), 200), 'failures_without_new_evidence': failure['count'],
                 'last_error': failure['error']} for failure in active]
        return ('\n\n## Coding recovery state\n'
                'Use new findings or a changed action to recover. Do not re-announce the initial plan. '
                'Exact repeated failures are blocked after one retry. Denied commands need a new user request; '
                'interrupted or partially applied commands need a workspace review before replay. '
                'Three repeated blocked requests without new evidence end the run as incomplete.\n'
                + json.dumps({'failures': rows, 'ungranted_commands': len(self.denied),
                              'commands_needing_reconciliation': sum(self.review_sequence <= item['sequence'] for item in self.uncertain.values())}))

    def incomplete_report(self) -> str:
        block = self.last_block
        args, result = block.get('args', {}), block.get('result', {})
        label = public_text(args.get('command') or args.get('path') or args.get('operation'), 300).replace('`', '\\`')
        lines = ['**Incomplete — repeated actions could not recover.**',
                 'Repeated retries were blocked without new evidence. The blocked actions were not executed. Existing workspace changes are retained.',
                 f'Last blocked action: `{label}`.', public_text(result.get('error'), 600),
                 '**Remaining work:** Inspect the workspace and the original failure, resolve the blocker, then resume. Final changes and checks are not verified.']
        if self.commands:
            lines.append('**Recorded command outcomes (not verification of the final code):**')
            for _, command, outcome in self.commands[-3:]:
                text = public_text(command.get('command'), 160).replace('`', '\\`')
                lines.append(f"- `{text}` — exit {outcome.get('exit_code', 'unknown')}." + (' Execution reported an error.' if outcome.get('error') else ''))
        return '\n\n'.join(lines)
