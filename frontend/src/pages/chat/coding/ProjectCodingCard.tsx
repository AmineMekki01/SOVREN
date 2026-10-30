import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import PersonalRepositoryDialog from "./PersonalRepositoryDialog";
import { codingApi, type CodingAgent, type CodingRepository } from "./api";
import {getFreshToken} from '@/lib/api-client';

export default function ProjectCodingCard({ projectId }: { projectId: string }) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<CodingRepository[]>([]);
  const [available, setAvailable] = useState<CodingRepository[]>([]);
  const [agents, setAgents] = useState<CodingAgent[]>([]);
  const [choice, setChoice] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [adding, setAdding] = useState(false);
  const [revoking, setRevoking] = useState<CodingRepository | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setRows([]);
    setAvailable([]);
    setAgents([]);
    setChoice("");
    setError("");
    setAdding(false);
    setRevoking(null);
    Promise.all([codingApi.projectRepositories(projectId), codingApi.repositories(), codingApi.agents()])
      .then(([items, all, codingAgents]) => {
        if (!active) return;
        setRows(items);
        setAvailable(all);
        setAgents(codingAgents);
        setChoice(all[0] ? `${all[0].agent_slug}:${all[0].id}` : "");
      })
      .catch((e: Error) => { if (active) setError(e.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [projectId]);

  return (
    <section aria-labelledby={`project-code-${projectId}`} className="min-w-0 rounded-xl border border-line bg-card p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={`project-code-${projectId}`} className="text-sm font-semibold">{t("coding.projectTitle")}</h2>
        <Button size="sm" disabled={loading || !agents.length || busy} onClick={() => setAdding(true)}>{t("coding.addPersonal")}</Button>
      </div>
      <p className="mt-2 text-xs text-secondary">{t("coding.projectHint")}</p>
      {error && <p role="alert" className="mt-2 text-xs text-danger">{error}</p>}
      {loading ? (
        <p role="status" className="mt-3 text-xs text-secondary">{t("coding.loadingRepositories")}</p>
      ) : !agents.length && !error ? (
        <p className="mt-3 text-xs text-secondary">{t("coding.noCodingAgent")}</p>
      ) : !available.length && !error ? (
        <p className="mt-3 text-xs text-secondary">{t("coding.noRepositories")}</p>
      ) : available.length > 0 ? (
        <form className="mt-3 flex flex-wrap gap-2" onSubmit={async (e) => {
          e.preventDefault();
          const row = available.find((r) => `${r.agent_slug}:${r.id}` === choice);
          if (!row) return;
          setBusy(true);
          setError("");
          try {
            await codingApi.connectProject(projectId, row);
            setRows(await codingApi.projectRepositories(projectId));
          } catch (e) { setError((e as Error).message); }
          finally { setBusy(false); }
        }}>
          <label className="sr-only" htmlFor={`project-repo-${projectId}`}>{t("coding.repository")}</label>
          <select id={`project-repo-${projectId}`} disabled={busy} className="min-w-0 max-w-full flex-1 rounded-lg border border-line bg-canvas p-2 text-xs" value={choice} onChange={(e) => setChoice(e.target.value)}>
            {available.map((row) => <option key={`${row.agent_slug}:${row.id}`} value={`${row.agent_slug}:${row.id}`}>{row.name} · {row.agent_name}</option>)}
          </select>
          <Button type="submit" disabled={busy || !choice}>{t("coding.connect")}</Button>
        </form>
      ) : null}
      {rows.length > 0 && <ul className="mt-3 space-y-2">{rows.map((row) => (
        <li key={`${row.agent_slug}:${row.id}`} className="rounded-lg border border-line">
          <Link className="block min-h-10 p-2 text-sm text-brand hover:bg-hover" to={`/?project=${encodeURIComponent(projectId)}&chat=1&coding=${encodeURIComponent(row.agent_slug)}&repository=${encodeURIComponent(row.id)}`}>
            <span className="block break-all">{row.repository}</span>
            <span className="text-xs text-secondary">{row.agent_name} · {row.default_branch || t('coding.localProjectFolder')}</span>
          </Link>
          {(row.connection_type === "personal" || row.connection_type === "local") && <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-2 py-1">
            <span className="text-xs text-secondary">{t(row.connection_type === "local" ? "coding.localConnection" : "coding.privateConnection")}</span>
            {row.connection_type==='local'&&<Button size="sm" variant="secondary" disabled={busy} onClick={async()=>{
             setBusy(true);setError('');
             try{
              const bridge=window.electronAPI?.localCoding;
              if(!bridge?.connect)throw new Error(t('coding.localDesktopRequired'));
              const token=await getFreshToken(420);if(!token)throw new Error(t('coding.localSessionUnavailable'));
              const info=await bridge.info({token});if(!info.worktree_support)throw new Error(t('coding.localRestartRequired'));
              const fork=await bridge.connect({token,project_id:projectId,agent_slug:row.agent_slug,worktree_from:row.id});
              if(fork){setRows(current=>[...current,fork]);setAvailable(current=>[...current,fork]);}
             }catch(e){setError((e as Error).message);}finally{setBusy(false);}
            }}>{t('coding.ownership.worktree')}</Button>}
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setRevoking(row)}>{t("coding.disconnect")}</Button>
          </div>}
        </li>
      ))}</ul>}
      <p className="mt-3 border-t border-line pt-3 text-xs text-secondary">{t("coding.localUnavailable")}</p>
      {adding && <PersonalRepositoryDialog key={projectId} projectId={projectId} agents={agents} onClose={() => setAdding(false)} onConnected={async row => {
        setRows(current => [...current, row]);
        setAvailable(current => [...current, row]);
        setChoice(`${row.agent_slug}:${row.id}`);
        setError("");
      }} />}
      <Modal open={!!revoking} title={t("coding.disconnect")} onClose={() => { if (!busy) setRevoking(null); }}>
        <div className="space-y-4 p-5">
          <p className="break-all text-sm">{revoking?.repository}</p>
          <p className="text-sm text-secondary">{t("coding.disconnectHint")}</p>
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" disabled={busy} onClick={() => setRevoking(null)}>{t("coding.cancel")}</Button>
            <Button variant="danger" disabled={busy} onClick={async () => {
              if (!revoking) return;
              const id = revoking.id;
              setBusy(true);
              setError("");
              try {
                await codingApi.revokePersonalRepository(id);
                setRows(current => current.filter(row => row.id !== id));
                setAvailable(current => current.filter(row => row.id !== id));
                setChoice("");
                setRevoking(null);
              } catch (e) { setError((e as Error).message); }
              finally { setBusy(false); }
            }}>{t("coding.confirmDisconnect")}</Button>
          </div>
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        </div>
      </Modal>
    </section>
  );
}
