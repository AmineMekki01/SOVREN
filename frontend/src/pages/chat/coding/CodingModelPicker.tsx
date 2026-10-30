import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { codingApi, type CodingModel } from './api';

/** User-selected model and provider-native reasoning level for a coding session. */
export default function CodingModelPicker({ agentModel, model, reasoningLevel, onChange }: {
  agentModel?: string; model: string; reasoningLevel: string;
  onChange: (model: string, reasoningLevel: string) => void;
}) {
  const { t } = useTranslation();
  const [models, setModels] = useState<CodingModel[]>([]);
  const [error, setError] = useState('');
  const changeRef = useRef(onChange);
  useEffect(() => { changeRef.current = onChange; }, [onChange]);
  useEffect(() => {
    let active = true;
    codingApi.models().then(rows => { if (active) setModels(rows); })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [agentModel]);
  useEffect(() => {
    if (!models.length) return;
    const selected = models.find(row => row.id === model)
      || models.find(row => row.id === agentModel) || models[0];
    if (!selected) return;
    const levels = selected.reasoning_efforts || [];
    const level = levels.includes(reasoningLevel) ? reasoningLevel
      : levels.includes(selected.default_reasoning_effort) ? selected.default_reasoning_effort
      : levels[0] || '';
    if (selected.id !== model || level !== reasoningLevel) changeRef.current(selected.id, level);
  }, [models, model, reasoningLevel, agentModel]);
  const selected = models.find(row => row.id === model);
  const levels = selected?.reasoning_efforts || [];
  return <div className="flex flex-wrap items-center gap-2 text-xs">
    <label className="flex items-center gap-1">{t('coding.model')}
      <select className="max-w-full rounded-lg border border-line bg-canvas p-1.5" value={model} onChange={event => {
        const next = models.find(row => row.id === event.target.value);
        const nextLevels = next?.reasoning_efforts || [];
        const level = nextLevels.includes(reasoningLevel) ? reasoningLevel
          : nextLevels.includes(next?.default_reasoning_effort || '') ? (next?.default_reasoning_effort || '')
          : nextLevels[0] || '';
        onChange(event.target.value, level);
      }}>
        {!models.length && <option value={model}>{model || t('coding.modelDefault')}</option>}
        {models.map(row => <option key={row.id} value={row.id}>{row.label} · {row.provider}</option>)}
      </select>
    </label>
    {!!levels.length && <label className="flex items-center gap-1">{t('coding.reasoningLevel')}
      <select className="rounded-lg border border-line bg-canvas p-1.5" value={reasoningLevel} onChange={event => onChange(model, event.target.value)}>
        {levels.map(level => <option key={level} value={level}>{level}</option>)}
      </select>
    </label>}
    {error && <span role="alert" className="text-danger">{error}</span>}
  </div>;
}
