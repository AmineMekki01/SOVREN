const {test} = require('node:test');
const assert = require('node:assert/strict');
const {CommandApprovals, commandPolicy, ruleMatches} = require('../.test-build/command-approvals.js');
const input = {user_id: 'owner', grant_id: 'repo-grant', workspace_id: 'workspace', conversation_id: 'chat', operation_id: 'operation', directory: '/selected-repository', command: 'npm run build', task: 'Build the frontend', reason: 'Check that the changed component compiles'};

function fixture() {
  const rules = [];
  const approvals = new CommandApprovals(() => rules, async rule => {rules.push(rule);}, () => {});
  return {rules, approvals};
}

test('commands wait for an explicit one-use decision and enforce account identity', async () => {
  const {approvals, rules} = fixture();
  let finished = false;
  const run = approvals.request(input, new AbortController().signal).then(result => {finished = true; return result;});
  await Promise.resolve();
  assert.equal(finished, false);
  const request = approvals.list('owner')[0];
  assert.equal(request.command, input.command);
  assert.equal(approvals.list('other-user').length, 0);
  await assert.rejects(approvals.decide(request.id, 'other-user', 'once'), /another account/);
  await approvals.decide(request.id, 'owner', 'once');
  assert.deepEqual(await run, {approved: true, source: 'once'});
  assert.equal(rules.length, 0);
  await assert.rejects(approvals.decide(request.id, 'owner', 'once'), /expired/);
});

test('always allows the reviewed command type only for this repository and account', async () => {
  const {approvals, rules} = fixture();
  const first = approvals.request(input, new AbortController().signal);
  await approvals.decide(approvals.list('owner')[0].id, 'owner', 'always');
  assert.equal((await first).approved, true);
  assert.equal(rules.length, 1);
  assert.deepEqual(await approvals.request({...input, command: 'npm run build -- --mode production'}, new AbortController().signal), {approved: true, source: 'saved_rule'});
  const different = approvals.request({...input, grant_id: 'another-repo'}, new AbortController().signal);
  await approvals.decide(approvals.list('owner')[0].id, 'owner', 'deny');
  assert.equal((await different).approved, false);
  rules.length = 0; // equivalent of resetting saved approvals
  const reset = approvals.request(input, new AbortController().signal);
  assert.equal(approvals.list('owner').length, 1);
  await approvals.decide(approvals.list('owner')[0].id, 'owner', 'deny');
  await reset;
});

test('saved command permissions do not cross working directories', async () => {
  const {approvals, rules} = fixture();
  const first = approvals.request(input, new AbortController().signal);
  await approvals.decide(approvals.list('owner')[0].id, 'owner', 'always');
  await first;
  assert.equal(rules[0].directory, input.directory);
  const otherFolder = approvals.request({...input, directory: input.directory + '/frontend'}, new AbortController().signal);
  const pending = approvals.list('owner')[0];
  assert.equal(pending.directory, input.directory + '/frontend');
  await approvals.decide(pending.id, 'owner', 'deny');
  assert.equal((await otherFolder).approved, false);
});

test('scripts and compound commands never inherit a blanket shell or python permission', () => {
  const script = "python3 - <<'PY'\nprint('one')\nPY";
  const rule = {...commandPolicy(script), user_id: 'owner', grant_id: 'repo-grant'};
  assert.equal(rule.kind, 'exact');
  assert.equal(ruleMatches(rule, script), true);
  assert.equal(ruleMatches(rule, script.replace('one', 'another')), false);
  const build = {...commandPolicy('npm run build'), user_id: 'owner', grant_id: 'repo-grant'};
  for (const command of ['npm run build && rm -rf unrelated', 'npm run build\ntouch file', 'npm run build > output', 'npm run build $(touch file)', 'npm run build --prefix /another-repo', 'npm run build -- --config=../../other']) {
    assert.equal(commandPolicy(command).kind, 'exact', command);
    assert.equal(ruleMatches(build, command), false, command);
  }
});

test('stop denies pending approval and a stale request cannot be approved or saved', async () => {
  const {approvals, rules} = fixture();
  const stop = new AbortController();
  const run = approvals.request(input, stop.signal);
  const request = approvals.list('owner')[0];
  stop.abort();
  assert.equal((await run).approved, false);
  await assert.rejects(approvals.decide(request.id, 'owner', 'always'), /expired/);
  assert.equal(rules.length, 0);
});
