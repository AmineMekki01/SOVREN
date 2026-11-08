import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { ApiError } from '@/lib/api-client';
import { codingApi } from '../coding/api';
import WorkspaceChanges from './WorkspaceChanges';

describe('workspace review availability',()=>{
  beforeEach(()=>vi.restoreAllMocks());
  it('explains a disconnected desktop and retries the diff only on user request',async()=>{
    const user=userEvent.setup();
    const review=vi.spyOn(codingApi,'review').mockRejectedValueOnce(new ApiError(503,'safe backend detail',undefined,'coding_desktop_unavailable',true)).mockResolvedValueOnce({revision:'now',files:[],diff:'',truncated:false});
    render(<WorkspaceChanges conversationId="conversation" onClose={vi.fn()}/>);
    expect(await screen.findByRole('alert')).toHaveTextContent('chat.evidence.reviewDesktopUnavailable');
    expect(screen.getByRole('link',{name:'coding.openInDesktop'})).toHaveAttribute('href','sovren://conversation/conversation');
    expect(review).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole('button',{name:'coding.refresh'}));
    expect(await screen.findByText('coding.noChanges')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(review).toHaveBeenCalledTimes(2);
  });
  it.each([
    ['coding_executor_unavailable','chat.evidence.reviewExecutorUnavailable'],
    ['coding_desktop_timed_out','chat.evidence.reviewTimedOut'],
  ])('explains %s without a desktop link',async(code,key)=>{
    vi.spyOn(codingApi,'review').mockRejectedValueOnce(new ApiError(503,'safe',undefined,code,true));
    render(<WorkspaceChanges conversationId="conversation" onClose={vi.fn()}/>);
    expect(await screen.findByRole('alert')).toHaveTextContent(key);
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.getByRole('button',{name:'coding.refresh'})).toBeInTheDocument();
  });
  it('shows server guidance and no retry for non-retryable failures',async()=>{
    vi.spyOn(codingApi,'review').mockRejectedValueOnce(new ApiError(503,'Coding workspaces are not configured. Contact your administrator.',undefined,'coding_executor_unavailable',false));
    render(<WorkspaceChanges conversationId="conversation" onClose={vi.fn()}/>);
    expect(await screen.findByRole('alert')).toHaveTextContent('Contact your administrator.');
    expect(screen.queryByRole('button',{name:'coding.refresh'})).not.toBeInTheDocument();
  });
});
