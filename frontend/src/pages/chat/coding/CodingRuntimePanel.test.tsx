import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { getFreshToken } from '@/lib/api-client';
import { expectAccessible } from '@/test/axe';
import CodingRuntimePanel, { type RuntimeInfo } from './CodingRuntimePanel';
import type { CodingWorkspace } from './api';
import { codingApi } from './api';

vi.mock('@/lib/api-client', () => ({getFreshToken: vi.fn().mockResolvedValue('fresh-token')}));
vi.mock('./api', () => ({codingApi:{jobs:vi.fn(),cancelJob:vi.fn()}}));
vi.mock('react-i18next',()=>{const t=(key:string)=>key;return{useTranslation:()=>({t})};});
const workspace = {id:'workspace',conversation_id:'conversation',status:'ready',execution_kind:'local'} as CodingWorkspace;
const initial:RuntimeInfo = {browser:{enabled:false,installed:false,running:false},jobs:[]};
afterEach(()=>{delete window.electronAPI;vi.clearAllMocks();});
function bridge(info=initial) {
 const runtime=vi.fn().mockResolvedValue(info);
 window.electronAPI={localCoding:{runtime}} as unknown as typeof window.electronAPI;
 return runtime;
}
describe('local browser and command-job controls',()=>{
 it('also exposes server job output and cancellation without a desktop bridge',async()=>{
  vi.mocked(codingApi.jobs).mockResolvedValue({jobs:[{job_id:'server-job',job_kind:'command',state:'queued',command:'pytest',cwd:'.',stdout:'Queued'}]});
  vi.mocked(codingApi.cancelJob).mockResolvedValue({});
  const user=userEvent.setup();const {container}=render(<CodingRuntimePanel workspace={{...workspace,execution_kind:'server'}}/>);
  await screen.findByText(/pytest/);container.querySelectorAll('details').forEach(detail=>detail.open=true);
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:'coding.runtime.stopJob'}));
  expect(codingApi.cancelJob).toHaveBeenCalledWith('conversation','server-job');
 });
 it('keeps screenshots private by default and applies sharing without a URL',async()=>{
  const runtime=bridge();const user=userEvent.setup();const {container}=render(<CodingRuntimePanel workspace={workspace}/>);
  await waitFor(()=>expect(runtime).toHaveBeenCalledWith(expect.objectContaining({action:'status',token:'fresh-token',workspace_id:'workspace',conversation_id:'conversation'})));
  expect(runtime.mock.calls.every(([args])=>args.action==='status')).toBe(true);
  container.querySelector('details')!.open=true;
  const checkbox=screen.getByRole('checkbox',{name:'coding.runtime.shareImages'});expect(checkbox).not.toBeChecked();
  await user.click(checkbox);
  await waitFor(()=>expect(runtime).toHaveBeenCalledWith(expect.objectContaining({action:'configure',origins:[],share_images:true})));
  expect(getFreshToken).toHaveBeenCalledWith(420);
  await expectAccessible(container);
 });
 it('reflects the active grant after reopening the panel',async()=>{
  bridge({browser:{enabled:true,installed:true,running:true,origins:['http://127.0.0.1:8081','http://localhost:8081'],share_images:true},jobs:[],detected_origins:['http://127.0.0.1:8081','http://localhost:8081']});
  const {container}=render(<CodingRuntimePanel workspace={workspace}/>);
  container.querySelector('details')!.open=true;
  await waitFor(()=>expect(screen.getByRole('checkbox',{name:'coding.runtime.shareImages'})).toBeChecked());
  expect(screen.getAllByText(/localhost:8081/).length).toBeGreaterThan(0);
 });
 it('uses detected workspace origins without manual input',async()=>{
  const runtime=bridge({...initial,detected_origins:['http://127.0.0.1:8081','http://localhost:8081']});
  const user=userEvent.setup();const {container}=render(<CodingRuntimePanel workspace={workspace}/>);
  await waitFor(()=>expect(runtime).toHaveBeenCalled());
  container.querySelector('details')!.open=true;
  expect(screen.getAllByText(/localhost:8081/).length).toBeGreaterThan(0);
  expect(screen.queryByLabelText('coding.runtime.origins')).not.toBeInTheDocument();
  await user.click(screen.getByRole('checkbox',{name:'coding.runtime.shareImages'}));
  await waitFor(()=>expect(runtime).toHaveBeenCalledWith(expect.objectContaining({action:'configure',origins:['http://127.0.0.1:8081','http://localhost:8081'],share_images:true})));
 });
 it('lists local artifacts and opens the selected capture',async()=>{
  const artifact={artifact_id:'2026-10-30T23-40-12Z-cb296484.jpg',kind:'screenshot',mime:'image/jpeg',bytes:6,sha256:'cb29648403326be764b1e7faf7d22f5f2ecc3e2fef33cd0c00952896eff0261e',created_at:'2026-10-30T23:40:12Z',url:'http://127.0.0.1:8081/',title:'Morrow',width:320,height:800,shared:false};
  const runtime=vi.fn().mockImplementation(async args=>args.action==='status'
    ? {browser:{enabled:true,installed:true,running:false,origins:['http://127.0.0.1:8081'],share_images:false},jobs:[],artifacts:[artifact]}
    : {artifact,image_data:'data:image/jpeg;base64,/9j/4AAB'});
  window.electronAPI={localCoding:{runtime}} as unknown as typeof window.electronAPI;
  const user=userEvent.setup();const {container}=render(<CodingRuntimePanel workspace={workspace}/>);
  container.querySelector('details')!.open=true;
  await screen.findByText(/coding.artifacts/);
  await user.click(screen.getByRole('button',{name:'coding.viewArtifact'}));
  expect(await screen.findByRole('img',{name:'coding.runtime.screenshotAlt'})).toHaveAttribute('src','data:image/jpeg;base64,/9j/4AAB');
  expect(runtime).toHaveBeenCalledWith(expect.objectContaining({action:'artifact',artifact_id:artifact.artifact_id}));
  await user.click(screen.getByRole('button',{name:'coding.runtime.reveal'}));
  expect(runtime).toHaveBeenCalledWith(expect.objectContaining({action:'reveal_artifact',artifact_id:artifact.artifact_id}));
 });
 it('shows actual job logs and permits stopping a job while the agent is busy',async()=>{
  const runtime=bridge({...initial,jobs:[{job_id:'owned-job',job_kind:'command',state:'running',command:'npm run build',cwd:'ui',stdout:'Compiling UI…'}]});
  const user=userEvent.setup();const {container}=render(<CodingRuntimePanel workspace={workspace}/>);
  await screen.findByText(/npm run build/);container.querySelectorAll('details').forEach(detail=>detail.open=true);
  expect(screen.getByLabelText('coding.activityOutput')).toHaveTextContent('Compiling UI…');
  expect(screen.getByRole('checkbox',{name:'coding.runtime.shareImages'})).toBeInTheDocument();
  await user.click(screen.getByRole('button',{name:'coding.runtime.stopJob'}));
  expect(runtime).toHaveBeenCalledWith(expect.objectContaining({action:'cancel_job',job_id:'owned-job'}));
 });
 it('requires an explicit browser download action and reports failures',async()=>{
  const runtime=bridge();const user=userEvent.setup();const {container}=render(<CodingRuntimePanel workspace={workspace}/>);
  await waitFor(()=>expect(runtime).toHaveBeenCalled());container.querySelector('details')!.open=true;
  expect(runtime.mock.calls.some(([args])=>args.action==='install')).toBe(false);
  runtime.mockRejectedValueOnce(new Error('Download blocked by host policy'));
  await user.click(screen.getByRole('button',{name:'coding.runtime.install'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('Download blocked by host policy');
 });
});
