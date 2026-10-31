import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError, getFreshToken } from '@/lib/api-client';
import CodingWorkspacePanel from './CodingWorkspacePanel';
import { codingApi, type CodingWorkspace } from './api';
vi.mock('./api', () => ({ codingApi: { repositories: vi.fn(), workspace: vi.fn(), start: vi.fn(), review: vi.fn(), publish: vi.fn(), close: vi.fn(), handoff:vi.fn(), jobs:vi.fn(), usage:vi.fn(), models:vi.fn().mockResolvedValue([]) } }));
vi.mock('@/lib/api-client', async importOriginal => ({
  ...await importOriginal<typeof import('@/lib/api-client')>(), getFreshToken: vi.fn(),
}));
afterEach(() => { delete window.electronAPI; });
const repository = { id: 'repo', name: 'Portal', repository: 'team/portal', default_branch: 'main', provider: 'gitlab', agent_slug: 'coder', agent_name: 'Coding Agent' };
const workspace: CodingWorkspace = { id: 'ws', conversation_id: 'conversation', repository: 'team/portal', base_branch: 'main', base_commit: 'a'.repeat(40), working_branch: 'sovren/task', agent_slug: 'coder', status: 'ready', operations: [{ id: 'op', operation: 'command', detail: 'pytest -q', status: 'failed', result: {exit_code: 1, stdout: '1 failed'}, created_at: '' }] };
beforeEach(() => { vi.clearAllMocks(); vi.mocked(codingApi.repositories).mockResolvedValue([repository]); vi.mocked(codingApi.workspace).mockResolvedValue(workspace); vi.mocked(codingApi.review).mockResolvedValue({revision: 'reviewed-revision', files: [{path: 'auth.py', status: 'modified', binary: false}], diff: '-old\n+new', truncated: false}); });
describe('coding workspace controls', () => {
  it('shows cache reuse in the bar without exposing provider pricing', async () => {
    const user=userEvent.setup();
    vi.mocked(codingApi.usage).mockResolvedValue({summary:{calls:4,input_tokens:1000,output_tokens:200,cache_read_tokens:800,cache_write_tokens:100,reasoning_tokens:0,reported_calls:4,unreported_calls:0,cache_share_pct:80},by_model:[],recent_calls:[]});
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0}/>);
    await waitFor(()=>expect(codingApi.usage).toHaveBeenCalled());
    const chip=await screen.findByRole('button',{name:'coding.cachePercent'});
    await user.click(chip);
    expect(screen.getByRole('tab',{name:'coding.settingsTab.usage'})).toHaveAttribute('aria-selected','true');
    expect(screen.queryByText(/provider cost|credits|unpriced/i)).not.toBeInTheDocument();
  });
  it('keeps environment controls and local artifacts inside workspace settings', async () => {
    const user=userEvent.setup();
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, execution_kind:'local'});
    const runtime=vi.fn().mockResolvedValue({browser:{enabled:true,installed:true,running:false,origins:['http://127.0.0.1:8081'],share_images:false},jobs:[],artifacts:[]});
    window.electronAPI={localCoding:{runtime}} as unknown as typeof window.electronAPI;
    vi.mocked(getFreshToken).mockResolvedValue('fresh-session-token');
    vi.mocked(codingApi.usage).mockResolvedValue({summary:{calls:0,input_tokens:0,output_tokens:0,cache_read_tokens:null,cache_write_tokens:null,reasoning_tokens:null,reported_calls:0,unreported_calls:0,cache_share_pct:null,unpriced_calls:0,billed_cost_eur:null,credits:null},by_model:[],recent_calls:[]});
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0} onModelChange={vi.fn()} model="model" reasoningLevel="" agentModel="model"/>);
    await user.click(await screen.findByRole('button',{name:'coding.workspaceSettings'}));
    expect(await screen.findByRole('dialog',{name:'coding.workspaceSettings'})).toBeInTheDocument();
    expect(screen.getByText(/coding.runtime.detected/)).toBeInTheDocument();
    await user.click(screen.getByRole('tab',{name:'coding.settingsTab.approvals'}));
    expect(screen.getByText('coding.commandApprovals')).toBeInTheDocument();
  });

  it('hands off only after explicit confirmation and opens the returned conversation',async()=>{
    const user=userEvent.setup(),onOpen=vi.fn();
    vi.mocked(codingApi.handoff).mockResolvedValue({conversation_id:'continued',workspace_id:workspace.id,ownership_generation:2});
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0} onOpenConversation={onOpen}/>);
    await user.click(await screen.findByRole('button',{name:'coding.ownership.continue'}));
    expect(codingApi.handoff).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button',{name:'coding.ownership.confirm'}));
    await waitFor(()=>expect(onOpen).toHaveBeenCalledWith('continued'));
    expect(codingApi.handoff).toHaveBeenCalledWith('conversation',workspace);
  });
  it('links to the current checkout owner instead of allowing a conflicting start',async()=>{
    vi.mocked(codingApi.repositories).mockResolvedValue([{...repository,connection_type:'local',active_conversation_id:'owner-chat'}]);
    render(<CodingWorkspacePanel conversationId={null} agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0}/>);
    expect(await screen.findByRole('link',{name:'coding.ownership.openOwner'})).toHaveAttribute('href','/owner-chat');
    expect(screen.getByRole('button',{name:'coding.start'})).toBeDisabled();
  });
  it('offers an isolated worktree when a local checkout is owned by another chat',async()=>{
    vi.mocked(codingApi.repositories).mockResolvedValue([{...repository,connection_type:'local',active_conversation_id:'owner-chat'}]);
    vi.mocked(getFreshToken).mockResolvedValue('fresh-session-token');
    const fork={...repository,id:'fork',connection_type:'local' as const};
    window.electronAPI={localCoding:{info:vi.fn(),process:vi.fn(),connect:vi.fn().mockResolvedValue(fork)}} as unknown as typeof window.electronAPI;
    vi.mocked(codingApi.start).mockResolvedValue({...workspace,id:'fork-ws',conversation_id:'new-conv'});
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace,id:'fork-ws',conversation_id:'new-conv'});
    const user=userEvent.setup();
    render(<CodingWorkspacePanel conversationId={null} projectId="project" agentSlug="coder" ensureConversation={async()=> 'new-conv'} busy={false} activityVersion={0}/>);
    await user.click(await screen.findByRole('button',{name:'coding.ownership.worktree'}));
    await waitFor(()=>expect(codingApi.start).toHaveBeenCalledWith('new-conv','coder','fork','local'));
    expect(window.electronAPI?.localCoding?.connect).toHaveBeenCalledWith({token:'fresh-session-token',project_id:'project',agent_slug:'coder',worktree_from:'repo'});
  });
  it('requires an updated native handoff capability before transferring a local workspace',async()=>{
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace,execution_kind:'local'});
    vi.mocked(getFreshToken).mockResolvedValue('fresh-session-token');
    window.electronAPI={localCoding:{info:vi.fn().mockResolvedValue({device_id:'device'}),process:vi.fn()}} as unknown as typeof window.electronAPI;
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0}/>);
    await userEvent.click(await screen.findByRole('button',{name:'coding.ownership.continue'}));
    await userEvent.click(screen.getByRole('button',{name:'coding.ownership.confirm'}));
    expect(await screen.findByRole('alert')).toHaveTextContent('coding.localRestartRequired');
    expect(codingApi.handoff).not.toHaveBeenCalled();
  });
  it.each(['none', 'unborn'] as const)('does not show a starting commit as the current commit after Git becomes %s', async git_status => {
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, execution_kind: 'local', git_status,
      git_branch: git_status === 'unborn' ? 'new-branch' : '', git_commit: ''});
    const user = userEvent.setup();
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0} />);
    await user.click(await screen.findByRole('button', {name: 'coding.review'}));
    await screen.findByRole('dialog');
    expect(screen.queryByText(new RegExp(workspace.base_commit.slice(0, 12)))).not.toBeInTheDocument();
    expect(screen.queryByText(/sovren\/task/)).not.toBeInTheDocument();
  });
  it('reports unavailable Git metadata without presenting the old branch or commit as current', async () => {
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, execution_kind: 'local',
      git_status: 'unknown', git_branch: '', git_commit: '',
      git_metadata_error: 'Git status could not be refreshed.'});
    const user = userEvent.setup();
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0} />);
    expect(await screen.findByText('coding.gitStatusUnknown')).toBeInTheDocument();
    expect(screen.getByText('coding.gitStatusUnknownHint')).toBeInTheDocument();
    await user.click(screen.getByRole('button', {name: 'coding.review'}));
    await screen.findByRole('dialog');
    expect(screen.queryByText(new RegExp(workspace.base_commit.slice(0, 12)))).not.toBeInTheDocument();
    expect(screen.queryByText(/sovren\/task/)).not.toBeInTheDocument();
  });
  it('allows reviewing a folder without Git and makes initialization optional rather than blocking coding', async () => {
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, execution_kind: 'local', git_status: 'none', git_branch: '', git_commit: '', base_branch: '', base_commit: '', working_branch: ''});
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0} />);
    expect(await screen.findByText('coding.gitNotInitialized')).toBeInTheDocument();
    expect(screen.getByText('coding.gitOptionalHint')).toBeInTheDocument();
    expect(screen.getByRole('button', {name: 'coding.review'})).toBeEnabled();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(codingApi.start).not.toHaveBeenCalled();
    expect(codingApi.publish).not.toHaveBeenCalled();
  });
  it('updates Git status after an explicitly approved initialization without inventing a first commit', async () => {
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, execution_kind: 'local', git_status: 'none', base_commit: '', working_branch: ''});
    const props = {conversationId: 'conversation', agentSlug: 'coder', ensureConversation: vi.fn(), busy: false, activityVersion: 0};
    const {rerender} = render(<CodingWorkspacePanel {...props} />);
    await screen.findByText('coding.gitNotInitialized');
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, execution_kind: 'local', git_status: 'unborn', git_branch: 'main', git_commit: '', base_commit: '', working_branch: ''});
    rerender(<CodingWorkspacePanel {...props} activityVersion={1} />);
    expect(await screen.findByText('main · coding.gitNoCommits')).toBeInTheDocument();
    expect(screen.queryByText('coding.gitOptionalHint')).not.toBeInTheDocument();
  });
  it('provisions only after a deliberate setup action', async () => {
    const user = userEvent.setup();
    const ensure = vi.fn().mockResolvedValue('conversation');
    vi.mocked(codingApi.start).mockResolvedValue(workspace);
    render(<CodingWorkspacePanel conversationId={null} agentSlug="coder" ensureConversation={ensure} busy={false} activityVersion={0} />);
    await screen.findByRole('option', {name: 'Portal · main'});
    expect(codingApi.start).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', {name: 'coding.start'}));
    await waitFor(() => expect(codingApi.start).toHaveBeenCalledWith('conversation', 'coder', 'repo'));
    expect(ensure).toHaveBeenCalledOnce();
  });
  it('shows actual failed checks and requires an explicit publication confirmation', async () => {
    const user = userEvent.setup();
    vi.mocked(codingApi.publish).mockResolvedValue({url: 'https://gitlab.com/team/portal/-/merge_requests/1'});
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={1} />);
    await user.click(await screen.findByRole('button', {name: 'coding.review'}));
    expect(await screen.findByText('pytest -q · failed · exit 1')).toBeInTheDocument();
    expect(screen.getByLabelText('coding.diff')).toHaveTextContent('-old +new');
    await user.click(screen.getByRole('button', {name: 'coding.publish'}));
    expect(codingApi.publish).not.toHaveBeenCalled();
    await user.type(screen.getByLabelText('coding.title'), 'Fix login');
    await user.click(screen.getByRole('button', {name: 'coding.confirmPublish'}));
    await waitFor(() => expect(codingApi.publish).toHaveBeenCalledWith('conversation', 'reviewed-revision', 'Fix login', ''));
    expect(await screen.findByRole('link', {name: 'coding.openReview'})).toHaveAttribute('rel', 'noopener noreferrer');
  });
  it('surfaces revoked access instead of treating it as an empty workspace', async () => {
    vi.mocked(codingApi.workspace).mockRejectedValue(new ApiError(403, 'Repository access revoked'));
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Repository access revoked');
  });
  it('keeps local edits when closing and does not offer remote publication', async () => {
    const user = userEvent.setup();
    vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, execution_kind: 'local'});
    vi.mocked(codingApi.close).mockResolvedValue(undefined);
    render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0} />);
    await user.click(await screen.findByRole('button', {name: 'coding.review'}));
    expect(await screen.findByText('coding.localReviewHint')).toBeInTheDocument();
    expect(screen.queryByRole('button', {name: 'coding.publish'})).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', {name: 'coding.close'}));
    expect(screen.getByText('coding.localCloseHint')).toBeInTheDocument();
    expect(codingApi.close).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', {name: 'coding.localConfirmClose'}));
    await waitFor(() => expect(codingApi.close).toHaveBeenCalledWith('conversation'));
  });
});


it('shows preparation as status and ignores an older failed refresh after ready metadata arrives', async () => {
  const pending: { resolve: (value: CodingWorkspace) => void; reject: (reason: Error) => void }[] = [];
  vi.mocked(codingApi.workspace).mockImplementation(() => new Promise((resolve, reject) => pending.push({resolve, reject})));
  const props = { conversationId: 'conversation', agentSlug: 'coder', ensureConversation: vi.fn(), busy: false, activityVersion: 0 };
  const { rerender } = render(<CodingWorkspacePanel {...props} />);
  await waitFor(() => expect(pending.length).toBeGreaterThan(0));
  await act(async () => pending.at(-1)!.resolve({...workspace, status: 'provisioning'}));
  expect(screen.getByRole('status')).toHaveTextContent('coding.preparing');
  expect(screen.getByRole('button', {name: 'coding.review'})).toBeDisabled();
  rerender(<CodingWorkspacePanel {...props} activityVersion={1} />);
  await act(async () => pending.at(-1)!.resolve(workspace));
  expect(screen.getByRole('button', {name: 'coding.review'})).toBeEnabled();
  await act(async () => pending[0].reject(new ApiError(409, 'Workspace is provisioning.')));
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  expect(screen.queryByText('coding.preparing')).not.toBeInTheDocument();
});

it('offers an explicit retry for failed setup in the same conversation', async () => {
  const user = userEvent.setup();
  vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, status: 'failed', personal_repository_id: 'local-repo'});
  render(<CodingWorkspacePanel conversationId="conversation" agentSlug="coder" ensureConversation={vi.fn()} busy={false} activityVersion={0} />);
  await user.click(await screen.findByRole('button', {name: 'coding.retrySetup'}));
  await waitFor(() => expect(codingApi.start).toHaveBeenCalledWith('conversation', 'coder', 'local-repo', 'personal'));
});

it.each([false, true])('does not submit local setup without a desktop bridge (retry=%s)', async retry => {
  const user = userEvent.setup();
  const ensure = vi.fn().mockResolvedValue('conversation');
  vi.mocked(codingApi.repositories).mockResolvedValue([{...repository, connection_type: 'local', provider: 'local'}]);
  vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, status: 'failed', execution_kind: 'local', personal_repository_id: 'repo'});
  render(<CodingWorkspacePanel conversationId={retry ? 'conversation' : null} agentSlug="coder" ensureConversation={ensure} busy={false} activityVersion={0} />);
  if (!retry) await screen.findByRole('option', {name: 'Portal · main'});
  await user.click(await screen.findByRole('button', {name: retry ? 'coding.retrySetup' : 'coding.start'}));
  await waitFor(() => expect(screen.getAllByRole('alert').some(row => row.textContent?.includes('coding.localDesktopRequired'))).toBe(true));
  expect(ensure).not.toHaveBeenCalled();
  expect(codingApi.start).not.toHaveBeenCalled();
});

it.each([false, true])('checks native authentication before local setup (retry=%s)', async retry => {
  const user = userEvent.setup();
  const ensure = vi.fn().mockResolvedValue('conversation');
  const info = vi.fn().mockRejectedValue(new Error('Desktop connection request failed (HTTP 401).'));
  window.electronAPI = {localCoding: {info, process: vi.fn()}} as unknown as typeof window.electronAPI;
  vi.mocked(getFreshToken).mockResolvedValue('fresh-token');
  vi.mocked(codingApi.repositories).mockResolvedValue([{...repository, connection_type: 'local', provider: 'local'}]);
  vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, status: 'failed', execution_kind: 'local', personal_repository_id: 'repo'});
  render(<CodingWorkspacePanel conversationId={retry ? 'conversation' : null} agentSlug="coder" ensureConversation={ensure} busy={false} activityVersion={0} />);
  if (!retry) await screen.findByRole('option', {name: 'Portal · main'});
  await user.click(await screen.findByRole('button', {name: retry ? 'coding.retrySetup' : 'coding.start'}));
  await waitFor(() => expect(screen.getAllByRole('alert').some(row => row.textContent?.includes('HTTP 401'))).toBe(true));
  expect(info).toHaveBeenCalledWith({token: 'fresh-token'});
  expect(ensure).not.toHaveBeenCalled();
  expect(codingApi.start).not.toHaveBeenCalled();
});

it.each([false, true])('starts local setup after a successful desktop preflight (retry=%s)', async retry => {
  const user = userEvent.setup();
  const ensure = vi.fn().mockResolvedValue('conversation');
  const info = vi.fn().mockResolvedValue({device_id: 'device'});
  window.electronAPI = {localCoding: {info, process: vi.fn()}} as unknown as typeof window.electronAPI;
  vi.mocked(getFreshToken).mockResolvedValue('fresh-token');
  vi.mocked(codingApi.repositories).mockResolvedValue([{...repository, connection_type: 'local', provider: 'local'}]);
  vi.mocked(codingApi.workspace).mockResolvedValue({...workspace, status: 'failed', execution_kind: 'local', personal_repository_id: 'repo'});
  render(<CodingWorkspacePanel conversationId={retry ? 'conversation' : null} agentSlug="coder" ensureConversation={ensure} busy={false} activityVersion={0} />);
  if (!retry) await screen.findByRole('option', {name: 'Portal · main'});
  await user.click(await screen.findByRole('button', {name: retry ? 'coding.retrySetup' : 'coding.start'}));
  await waitFor(() => expect(codingApi.start).toHaveBeenCalledWith('conversation', 'coder', 'repo', 'local'));
  expect(info).toHaveBeenCalledOnce();
  expect(getFreshToken).toHaveBeenCalledWith(420);
});
