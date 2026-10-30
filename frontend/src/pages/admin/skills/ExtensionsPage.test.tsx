import {render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach,expect,it,vi} from 'vitest';
import ExtensionsPage from './ExtensionsPage';
import {request} from '@/lib/api-client';
vi.mock('@/lib/api-client',()=>({request:vi.fn()}));
const extension={slug:'workspace-tools',version:'1.0.0',name:'Workspace tools',description:'Repository tools',digest:'a'.repeat(64),enabled:true,manifest:{handlers:['coding_workspace'],deny_handlers:[],audit_tools:true}};
beforeEach(()=>{
 vi.clearAllMocks();
 vi.mocked(request).mockImplementation(async(path)=>{
  if(path==='/admin/extensions')return {catalogue:[extension],agents:[{slug:'coder',name:'Coding agent',published:true,assignments:[]}]};
  if(path==='/admin/tool-definitions')return [{slug:'coding_workspace',name:'Repository access',handler_key:'coding_workspace',read_only:false}];
  if(path==='/platform/extensions')return [extension];
  return {};
 });
});
it('requires reviewing exact version and tenant tool bindings before assigning an extension',async()=>{
 const user=userEvent.setup();render(<ExtensionsPage/>);
 await user.selectOptions(await screen.findByLabelText('extensions.version'),'workspace-tools@1.0.0');
 await user.click(screen.getByRole('checkbox'));
 await user.click(screen.getByRole('button',{name:'extensions.reviewAction'}));
 expect(screen.getByText('extensions.draft')).toBeInTheDocument();
 expect(vi.mocked(request).mock.calls.filter(([path])=>path==='/admin/agents/coder/extensions')).toHaveLength(0);
 await user.click(screen.getByRole('button',{name:'extensions.install'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/admin/agents/coder/extensions',{method:'PUT',body:JSON.stringify({slug:'workspace-tools',version:'1.0.0',digest:extension.digest,tool_slugs:['coding_workspace']})}));
});
it('staff can revoke a specific immutable version',async()=>{
 const user=userEvent.setup();render(<ExtensionsPage staff/>);
 await user.click(await screen.findByRole('button',{name:'extensions.revoke'}));
 await waitFor(()=>expect(request).toHaveBeenCalledWith('/platform/extensions/workspace-tools/1.0.0',{method:'PUT',body:JSON.stringify({enabled:false})}));
});
