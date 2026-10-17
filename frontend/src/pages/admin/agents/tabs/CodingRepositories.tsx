import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, type AgentSetting, type Connector } from '@/lib/api';

export default function CodingRepositories({ selected, setSelected }: { selected: AgentSetting; setSelected: (agent: AgentSetting) => void }) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<Connector[]>([]);
  const [error, setError] = useState('');
  useEffect(() => { let active = true; api.listConnectors().then(items => { if (active) setRows(items.filter(c => c.connector_type === 'git')); }).catch(e => { if (active) setError(e.message); }); return () => { active = false; }; }, []);
  return <fieldset className="space-y-3 rounded-xl border border-line bg-card p-4"><legend className="px-1 text-sm font-semibold">{t('coding.allowedRepositories')}</legend>
    <p className="text-xs text-secondary">{t('coding.assignmentHint')}</p>
    {error && <p role="alert" className="text-sm text-danger">{error}</p>}
    {!rows.length && <p className="text-sm text-secondary">{t('coding.noRepositories')}</p>}
    {rows.map(row => <label key={row.id} className="flex min-h-10 items-center gap-2 text-sm"><input type="checkbox" checked={(selected.connected_connectors || []).includes(row.slug)} onChange={e => setSelected({...selected, connected_connectors: e.target.checked ? [...new Set([...(selected.connected_connectors || []), row.slug])] : (selected.connected_connectors || []).filter(slug => slug !== row.slug)})} />{row.name}</label>)}
  </fieldset>;
}
