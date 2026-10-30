import {act,render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach,expect,it,vi} from 'vitest';
import CodingUsagePanel from './CodingUsagePanel';
import {codingApi,type CodingUsage} from './api';
vi.mock('./api',()=>({codingApi:{usage:vi.fn()}}));
const data:CodingUsage={summary:{calls:2,input_tokens:12000,output_tokens:100,cache_read_tokens:9000,cache_write_tokens:null,reasoning_tokens:null,reported_calls:1,unreported_calls:1,cache_share_pct:90,unpriced_calls:1,billed_cost_eur:null,credits:null},by_model:[],recent_calls:[]};
beforeEach(()=>vi.clearAllMocks());
it('loads session diagnostics on demand and surfaces incomplete pricing',async()=>{
 vi.mocked(codingApi.usage).mockResolvedValue({...data,by_model:[{...data.summary,model:'configured-model'}]});
 render(<CodingUsagePanel conversationId="session" version={1}/>);
 expect(codingApi.usage).not.toHaveBeenCalled();
 await userEvent.click(screen.getByText('coding.usage.title'));
 expect(await screen.findByText('configured-model')).toBeInTheDocument();
 expect(screen.getByText('coding.usage.unpriced')).toBeInTheDocument();
 expect(codingApi.usage).toHaveBeenCalledWith('session');
});
it('does not show a previous conversation response after navigating to another session',async()=>{
 let complete!:(value:CodingUsage)=>void;
 vi.mocked(codingApi.usage).mockImplementationOnce(()=>new Promise(resolve=>{complete=resolve;})).mockResolvedValue(data);
 const {rerender}=render(<CodingUsagePanel conversationId="old" version={1}/>);
 await userEvent.click(screen.getByText('coding.usage.title'));
 await waitFor(()=>expect(codingApi.usage).toHaveBeenCalledWith('old'));
 rerender(<CodingUsagePanel conversationId="new" version={1}/>);
 await waitFor(()=>expect(codingApi.usage).toHaveBeenCalledWith('new'));
 await act(async()=>complete({...data,by_model:[{...data.summary,model:'old-private-model'}]}));
 expect(screen.queryByText('old-private-model')).not.toBeInTheDocument();
});
