import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import CodingModelPicker from './CodingModelPicker';
import { codingApi } from './api';

vi.mock('./api', () => ({codingApi: {models: vi.fn()}}));
vi.mock('react-i18next', () => ({useTranslation: () => ({t: (key: string) => key})}));

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(codingApi.models).mockResolvedValue([
    {id: 'strong', label: 'Strong', provider: 'openai', context_window: 1000000,
     reasoning_efforts: ['low', 'high', 'max'], default_reasoning_effort: 'high'},
    {id: 'other', label: 'Other', provider: 'mistral', context_window: 100000,
     reasoning_efforts: [], default_reasoning_effort: 'omit'},
  ]);
});

describe('coding model picker', () => {
  it('selects the agent model and its declared default reasoning level', async () => {
    const onChange = vi.fn();
    render(<CodingModelPicker agentModel="strong" model="" reasoningLevel="" onChange={onChange} />);
    await waitFor(() => expect(onChange).toHaveBeenCalledWith('strong', 'high'));
  });

  it('changes model and reasoning level within the declared capabilities', async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<CodingModelPicker agentModel="strong" model="strong" reasoningLevel="high" onChange={onChange} />);
    await screen.findByDisplayValue(/Strong/);
    await user.selectOptions(screen.getByLabelText('coding.model'), 'other');
    expect(onChange).toHaveBeenCalledWith('other', '');
    await user.selectOptions(screen.getByLabelText('coding.reasoningLevel'), 'max');
    expect(onChange).toHaveBeenCalledWith('strong', 'max');
  });
});
