import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import CodingResults from './CodingResults';
import ActivityInspector from './ActivityInspector';
import { EvidenceProvider } from './EvidenceContext';
import { codingApi } from '../coding/api';
import type { DisplayMessage } from '../components/MessageList';
vi.mock('react-plotly.js',()=>({default:()=>null}));

describe('recorded result cards',()=>{
  beforeEach(()=>{vi.restoreAllMocks();});
  it('opens all current workspace changes separately from the agent’s earlier recorded review',async()=>{
    const user=userEvent.setup();
    const review = vi.spyOn(codingApi,'review').mockResolvedValue({revision:'current',files:[{path:'App.tsx',status:'M',binary:false},{path:'Later.ts',status:'M',binary:false}],diff:'diff --git a/App.tsx b/App.tsx\n--- a/App.tsx\n+++ b/App.tsx\n@@ -1 +1 @@\n-old\n+current combined changes\n',truncated:false});
    const message: DisplayMessage={id:'message',role:'assistant',content:'Done',agent_id:'coding',agent_type:'coding',stepsHistory:[
      {step:'coding_activity',id:'edit',operation:'patch',status:'completed',path:'App.tsx'},
      {step:'coding_activity',id:'review',operation:'review',status:'running'},
      {step:'coding_activity',id:'review',operation:'review',status:'completed',files:[{path:'App.tsx',status:'M'}],output:JSON.stringify({diff:'diff --git a/App.tsx b/App.tsx\n--- a/App.tsx\n+++ b/App.tsx\n@@ -1 +1 @@\n-before\n+after\n'})},
      {step:'coding_activity',id:'image',operation:'browser_screenshot',status:'completed',output:'{"screenshot_local_only":true,"artifact_shared":false}'},
    ]};
    render(<EvidenceProvider><CodingResults message={message}/><ActivityInspector messages={[message]} agents={[]} conversationId="conversation"/></EvidenceProvider>);
    await user.click(screen.getByRole('button',{name:/chat.evidence.reviewAllChanges/}));
    expect(screen.getByRole('dialog')).toHaveClass('max-w-[1600px]');
    expect(screen.getByRole('dialog')).not.toHaveClass('max-w-lg');
    expect(await screen.findByLabelText('coding.diff')).toHaveTextContent('+current combined changes');
    expect(screen.getByLabelText('coding.diff')).not.toHaveTextContent('+after');
    expect(review).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('button',{name:'Later.ts'})).toBeInTheDocument();
    expect(screen.getByText('chat.evidence.workspaceScope')).toBeInTheDocument();
    await user.click(screen.getByRole('button',{name:'actions.close'}));
    await user.click(screen.getByRole('button',{name:/chat.evidence.localOnly/}));
    expect(screen.getByText('chat.evidence.localImage')).toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });
  it('loads the aggregate view even when the agent did not run a review tool',async()=>{
    const user=userEvent.setup();
    const review=vi.spyOn(codingApi,'review').mockResolvedValue({revision:'current',files:[],diff:'',truncated:false});
    const message: DisplayMessage={id:'message',role:'assistant',agent_id:'coding',content:'Done',stepsHistory:[
      {step:'coding_activity',id:'a',operation:'patch',status:'completed',path:'A.ts'},
      {step:'coding_activity',id:'b',operation:'patch',status:'completed',path:'B.ts'},
    ]};
    render(<EvidenceProvider><CodingResults message={message}/><ActivityInspector messages={[message]} agents={[]} conversationId="conversation"/></EvidenceProvider>);
    await user.click(screen.getByRole('button',{name:/chat.evidence.reviewAllChanges/}));
    expect(await screen.findByText('coding.noChanges')).toBeInTheDocument();
    expect(review).toHaveBeenCalledWith('conversation');
  });
});
