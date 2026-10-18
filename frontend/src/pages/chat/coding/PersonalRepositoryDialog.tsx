import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import { getToken, tryRefresh } from "@/lib/api-client";
import { codingApi, type CodingAgent, type CodingRepository } from "./api";
import { desktopErrorMessage } from "./desktopBridge";

export default function PersonalRepositoryDialog({ projectId, agents, onClose, onConnected }: {
  projectId: string;
  agents: CodingAgent[];
  onClose: () => void;
  onConnected: (row: CodingRepository) => Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const [agent, setAgent] = useState(agents[0]?.slug || "");
  const bridge = window.electronAPI?.localCoding;
  const [localReady, setLocalReady] = useState(false);
  const [checkingLocal, setCheckingLocal] = useState(!!bridge);
  const [localError, setLocalError] = useState("");
  const [provider, setProvider] = useState<"github" | "gitlab" | "local">(bridge ? "local" : "github");
  const [host, setHost] = useState("https://gitlab.com");
  const [repository, setRepository] = useState("");
  const [branch, setBranch] = useState("main");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!bridge) return;
    let active = true;
    setCheckingLocal(true);
    setLocalReady(false);
    setLocalError("");
    bridge.info().then(info => {
      if (!info || typeof info.device_id !== "string") throw new Error(t("coding.localRestartRequired"));
      if (active) setLocalReady(true);
    }).catch(e => {
      if (active) setLocalError(desktopErrorMessage(e, t));
    }).finally(() => {
      if (active) setCheckingLocal(false);
    });
    return () => { active = false; };
  }, [bridge, i18n.language]);
  return (
    <Modal open title={t(provider === 'local' ? 'coding.connectLocalFolder' : 'coding.addPersonal')} onClose={() => { if (!busy) onClose(); }}>
      <form className="space-y-4 p-5" onSubmit={async e => {
        e.preventDefault();
        if (busy) return;
        setBusy(true);
        setError("");
        const credentials = token;
        setToken("");
        try {
          if (provider === "local") {
            if (!getToken()) await tryRefresh();
            const accessToken = getToken();
            if (!localReady || !accessToken || !window.electronAPI?.localCoding) throw new Error(t("coding.localDesktopRequired"));
            const row = await window.electronAPI.localCoding.connect({token: accessToken, project_id: projectId, agent_slug: agent});
            if (row) { await onConnected(row); onClose(); }
            return;
          }
          const row = await codingApi.addPersonalRepository(projectId, {
            agent_slug: agent, provider, repository: repository.trim(),
            default_branch: branch.trim(), token: credentials,
            ...(provider === "gitlab" ? {base_url: host.trim()} : {}),
          });
          // A refresh failure must not cause a duplicate connection on retry.
          await onConnected(row);
          onClose();
        } catch (e) { setError(desktopErrorMessage(e, t)); }
        finally { setBusy(false); }
      }}>
        <p className="text-sm text-secondary">{t(provider === "local" ? "coding.localHint" : "coding.personalHint")}</p>
        <fieldset disabled={busy} className="space-y-4">
          <label className="block space-y-1 text-sm">
            <span>{t("coding.codingAgent")}</span>
            <select className="min-h-10 w-full rounded-lg border border-line bg-hover px-3" value={agent} onChange={e => setAgent(e.target.value)} required>
              {agents.map(row => <option key={row.slug} value={row.slug}>{row.name}</option>)}
            </select>
          </label>
          <label className="block space-y-1 text-sm">
            <span>{t("coding.provider")}</span>
            <select className="min-h-10 w-full rounded-lg border border-line bg-hover px-3" value={provider} onChange={e => setProvider(e.target.value as "github" | "gitlab" | "local")}>
              <option value="local" disabled={!localReady}>{t("coding.localFolder")}</option>
              <option value="github">GitHub</option>
              <option value="gitlab">GitLab</option>
            </select>
          </label>
          {!bridge && <p className="text-xs text-secondary">{t("coding.localDesktopRequired")}</p>}
          {provider === "local" && checkingLocal && <p role="status" className="text-xs text-secondary">{t("coding.checkingDesktop")}</p>}
          {provider === "local" && localError && <p role="alert" className="text-sm text-danger">{localError}</p>}
          {provider !== "local" && <>
          {provider === "gitlab" && <label className="block space-y-1 text-sm">
            <span>{t("coding.gitHost")}</span>
            <Input type="url" value={host} maxLength={300} required onChange={e => setHost(e.target.value)} />
          </label>}
          <label className="block space-y-1 text-sm">
            <span>{t("coding.repositoryPath")}</span>
            <Input value={repository} placeholder="team/my-app" maxLength={300} required onChange={e => setRepository(e.target.value)} />
          </label>
          <label className="block space-y-1 text-sm">
            <span>{t("coding.baseBranch")}</span>
            <Input value={branch} maxLength={200} required onChange={e => setBranch(e.target.value)} />
          </label>
          <label className="block space-y-1 text-sm">
            <span>{t("coding.accessToken")}</span>
            <Input type="password" autoComplete="off" value={token} maxLength={4000} onChange={e => setToken(e.target.value)} />
          </label>
          <p className="text-xs text-secondary">{t("coding.tokenHint")}</p>
          </>}
        </fieldset>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <Button type="button" variant="secondary" disabled={busy} onClick={onClose}>{t("coding.cancel")}</Button>
          <Button type="submit" disabled={busy || !agent || (provider === "local" ? !localReady || checkingLocal : !repository.trim() || !branch.trim())}>
            {busy ? t(provider === "local" ? "coding.working" : "coding.verifyingRepository") : t(provider === "local" ? "coding.chooseLocalFolder" : "coding.connect")}
          </Button>
        </div>
        {busy && <p role="status" className="text-xs text-secondary">{t(provider === "local" ? "coding.working" : "coding.verifyingRepository")}</p>}
      </form>
    </Modal>
  );
}
