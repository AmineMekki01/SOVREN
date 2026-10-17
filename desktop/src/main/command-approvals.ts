/** One-use approval requests. No shell execution or renderer-supplied commands. */
import { createHash, randomUUID } from 'node:crypto';
export type CommandRule = { grant_id: string; user_id: string; directory?: string; kind: 'prefix' | 'exact'; value: string[] | string; label: string };
export type CommandApproval = { id: string; user_id: string; grant_id: string; workspace_id: string; conversation_id: string; operation_id: string; command: string; directory: string; task: string; reason: string; rule_label: string; rule_kind: 'prefix' | 'exact'; expires_at: number };
export type CommandDecision = 'once' | 'always' | 'deny';
export type ApprovalResult = { approved: boolean; source: 'once' | 'saved_rule' | 'denied' };
const digest = (text: string) => createHash('sha256').update(text).digest('hex');

/** Deliberately narrow grammar. Scripts, redirects, substitutions and compound
 * commands are exact-only; they never become a blanket python/shell grant. */
export function commandPolicy(command: string): Omit<CommandRule, 'grant_id' | 'user_id' | 'directory'> {
  if (/^[a-zA-Z0-9_./:@%+,= -]+$/.test(command) && !/(?:--(?:prefix|cwd|directory|work-tree|git-dir|exec|pre|ext-diff|textconv)(?:=|\s|$)|(?:^|\s)-C(?:\s|$)|(?:^|[\s=])(?:\/|\.\.(?:\/|$)))/.test(command)) {
    const words = command.trim().split(/\s+/);
    const [program, second, third] = words;
    let prefix: string[] | undefined;
    if (['npm', 'pnpm', 'yarn'].includes(program) && second === 'run' && third && !third.startsWith('-')) prefix = words.slice(0, 3);
    else if (['npm', 'pnpm', 'yarn'].includes(program) && ['test', 'build', 'lint', 'typecheck'].includes(second)) prefix = words.slice(0, 2);
    else if (program === 'git' && ['status', 'diff', 'log', 'show', 'ls-files'].includes(second)) prefix = words.slice(0, 2);
    else if (['pytest', 'rg'].includes(program)) prefix = words.slice(0, 1);
    else if (['python', 'python3'].includes(program) && second === '-m' && third === 'pytest') prefix = words.slice(0, 3);
    if (prefix) return {kind: 'prefix', value: prefix, label: prefix.join(' ')};
  }
  return {kind: 'exact', value: digest(command), label: 'exact command'};
}
export function ruleMatches(rule: CommandRule, command: string): boolean {
  const policy = commandPolicy(command);
  if (rule.kind === 'exact') return rule.value === digest(command);
  return policy.kind === 'prefix' && Array.isArray(rule.value) && JSON.stringify(rule.value) === JSON.stringify(policy.value);
}

export class CommandApprovals {
  private pending = new Map<string, {request: CommandApproval; deciding?: boolean; finish: (result: ApprovalResult) => void}>();
  constructor(private rules: () => CommandRule[], private saveRule: (rule: CommandRule) => Promise<void>, private changed: () => void) {}
  list(userId: string) { return [...this.pending.values()].filter(row => row.request.user_id === userId).map(row => row.request); }
  get(id: string, userId: string) {
    const row = this.pending.get(id);
    if (!row || row.request.user_id !== userId) throw new Error('Command approval expired or belongs to another account.');
    return row.request;
  }
  async decide(id: string, userId: string, decision: CommandDecision) {
    const request = this.get(id, userId);
    if (!['once', 'always', 'deny'].includes(decision)) throw new Error('Invalid command decision.');
    const claimed = this.pending.get(id)!;
    if (claimed.deciding) throw new Error('This command approval is already being decided.');
    claimed.deciding = true;
    try {
      if (decision === 'always') await this.saveRule({...commandPolicy(request.command), grant_id: request.grant_id, user_id: userId, directory: request.directory});
    } catch (error) { claimed.deciding = false; throw error; }
    const row = this.pending.get(id);
    if (!row) throw new Error('Command approval expired; no command was run.');
    row.finish({approved: decision !== 'deny', source: decision === 'always' ? 'saved_rule' : decision === 'once' ? 'once' : 'denied'});
  }
  async request(input: Omit<CommandApproval, 'id' | 'rule_label' | 'rule_kind' | 'expires_at'>, signal: AbortSignal): Promise<ApprovalResult> {
    if (signal.aborted) return {approved: false, source: 'denied'};
    if (this.rules().some(rule => rule.grant_id === input.grant_id && rule.user_id === input.user_id && rule.directory === input.directory && ruleMatches(rule, input.command))) return {approved: true, source: 'saved_rule'};
    const policy = commandPolicy(input.command);
    const request: CommandApproval = {...input, id: randomUUID(), rule_label: policy.label, rule_kind: policy.kind, expires_at: Date.now() + 180_000};
    return new Promise(resolve => {
      const finish = (result: ApprovalResult) => {
        clearTimeout(timer); signal.removeEventListener('abort', cancel);
        this.pending.delete(request.id); this.changed(); resolve(result);
      };
      const cancel = () => finish({approved: false, source: 'denied'});
      const timer = setTimeout(cancel, 180_000);
      this.pending.set(request.id, {request, finish});
      signal.addEventListener('abort', cancel, {once: true});
      this.changed();
    });
  }
}
