import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, Loader2, Pause, Play, RefreshCw, Trash2 } from "lucide-react";

import { api, type PlatformAttachmentRetention, type PlatformUsageSummary, type PlatformUsageTimeseriesPoint, type TenantCreditPreview, type TenantOut } from "@/lib/api";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import UsageBarChart from "@/pages/platform/usage/UsageBarChart";

const tabs = ["Overview", "Billing", "Usage", "Storage & Retention", "Tenant settings"];
const eur = (value: number) => new Intl.NumberFormat(undefined, { style: "currency", currency: "EUR", maximumFractionDigits: 2 }).format(value);
const usd = (value: number) => new Intl.NumberFormat(undefined, { style: "currency", currency: "USD", maximumFractionDigits: value < 0.01 ? 4 : 2 }).format(value);
const compact = (value: number) => new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(value);

function periodStartISO(days: number): string {
  const date = new Date();
  date.setUTCHours(0, 0, 0, 0);
  date.setUTCDate(date.getUTCDate() - days);
  return date.toISOString();
}

function TenantUsagePanel({ tenant }: { tenant: TenantOut }) {
  const [days, setDays] = useState(30);
  const [metric, setMetric] = useState<"tokens" | "cost">("tokens");
  const [summary, setSummary] = useState<PlatformUsageSummary | null>(null);
  const [timeseries, setTimeseries] = useState<PlatformUsageTimeseriesPoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function loadUsage() {
    setLoading(true);
    setError("");
    try {
      const [nextSummary, nextTimeseries] = await Promise.all([
        api.getPlatformUsageSummary({ tenant_id: tenant.id, start_date: periodStartISO(days) }),
        api.getPlatformUsageTimeseries({ tenant_id: tenant.id, days }),
      ]);
      setSummary(nextSummary);
      setTimeseries(nextTimeseries);
    } catch (e) {
      setError((e as Error).message || "Could not load tenant usage");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void loadUsage(); }, [tenant.id, days]);

  return <div className="space-y-5">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="font-semibold text-primary">Usage and provider cost</h2>
        <p className="mt-1 text-sm text-secondary">Aggregate tenant usage only. Customer messages, documents, memories, and user email addresses remain outside the platform console.</p>
      </div>
      <div className="flex items-center gap-2">
        <select aria-label="Usage period" value={days} onChange={(event) => setDays(Number(event.target.value))} className="rounded-lg border border-line bg-card px-2 py-1.5 text-xs text-secondary">
          <option value={7}>Last 7 days</option><option value={30}>Last 30 days</option><option value={90}>Last 90 days</option>
        </select>
        <Button size="sm" variant="secondary" onClick={loadUsage} disabled={loading}><RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />Refresh</Button>
      </div>
    </div>

    {error && <div className="rounded-lg border border-danger/30 bg-danger-soft p-3 text-sm text-danger">{error}</div>}
    {loading && !summary ? <div className="flex justify-center py-16"><Loader2 className="h-5 w-5 animate-spin text-tertiary" /></div> : summary && <>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Card label="Total tokens" value={compact(summary.total_tokens)} />
        <Card label="Estimated provider cost" value={usd(summary.total_cost_usd)} />
        <Card label="Billed credits" value={`${summary.credits_used.toLocaleString()} (${eur(summary.credits_value_eur)})`} />
        <Card label="Requests" value={summary.total_requests.toLocaleString()} />
      </div>
      <section className="rounded-xl border border-line bg-card p-5" data-testid="tenant-usage-chart">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div><h3 className="font-semibold text-primary">Daily usage</h3><p className="mt-1 text-xs text-tertiary">{compact(summary.input_tokens)} input · {compact(summary.output_tokens)} output tokens</p></div>
          <div className="flex overflow-hidden rounded-lg border border-line text-xs">
            <button onClick={() => setMetric("tokens")} className={`px-3 py-1.5 ${metric === "tokens" ? "bg-action text-white" : "text-secondary hover:bg-hover"}`}>Tokens</button>
            <button onClick={() => setMetric("cost")} className={`px-3 py-1.5 ${metric === "cost" ? "bg-action text-white" : "text-secondary hover:bg-hover"}`}>Cost</button>
          </div>
        </div>
        {timeseries.length === 0 ? <p className="py-12 text-center text-sm text-tertiary">No usage for this period.</p> : <UsageBarChart data={timeseries} metric={metric} />}
      </section>
    </>}
  </div>;
}

export default function PlatformTenantWorkspacePage() {
  const { tenantId } = useParams();
  const [tenant, setTenant] = useState<TenantOut | null>(null);
  const [retention, setRetention] = useState<PlatformAttachmentRetention | null>(null);
  const [tab, setTab] = useState(tabs[0]);
  const [error, setError] = useState("");
  const [billingDraft, setBillingDraft] = useState(0);
  const [billingPreview, setBillingPreview] = useState<TenantCreditPreview | null>(null);
  const [billingBusy, setBillingBusy] = useState(false);
  const [workflowTimeoutDraft, setWorkflowTimeoutDraft] = useState("120");
  const [workflowTimeoutBusy, setWorkflowTimeoutBusy] = useState(false);
  const [suspendOpen, setSuspendOpen] = useState(false);
  const [purgeOpen, setPurgeOpen] = useState(false);
  const [purgeSlug, setPurgeSlug] = useState("");
  const [actionBusy, setActionBusy] = useState(false);

  async function load() {
    setError("");
    try {
      const [tenants, retentionRows] = await Promise.all([api.listTenants(), api.listPlatformAttachmentRetention()]);
      const row = tenants.find((item) => item.id === tenantId) ?? null;
      setTenant(row);
      setRetention(retentionRows.find((item) => item.tenant_id === tenantId) ?? null);
      if (!row) setError("Tenant not found");
      else {
        setBillingDraft(row.billing.contract_price_eur);
        setWorkflowTimeoutDraft(String(row.workflow_http_timeout_max_seconds ?? 120));
      }
    } catch (e) {
      setError((e as Error).message || "Could not load tenant workspace");
    }
  }

  useEffect(() => { void load(); }, [tenantId]);

  async function reviewBilling() {
    if (!tenant) return;
    setBillingBusy(true);
    setError("");
    try {
      setBillingPreview(await api.getTenantCreditPreview(tenant.id, billingDraft));
    } catch (e) {
      setError((e as Error).message || "Could not preview the billing change");
    } finally {
      setBillingBusy(false);
    }
  }

  async function saveBilling() {
    if (!tenant) return;
    setBillingBusy(true);
    setError("");
    try {
      const updated = await api.updateTenantBilling(tenant.id, { contract_price_eur: billingDraft });
      setTenant(updated);
      setBillingPreview(null);
    } catch (e) {
      setError((e as Error).message || "Could not save the billing change");
    } finally {
      setBillingBusy(false);
    }
  }

  async function updateStatus(status: "active" | "suspended") {
    if (!tenant) return;
    setActionBusy(true);
    setError("");
    try {
      setTenant(await api.updateTenantStatus(tenant.id, status));
      setSuspendOpen(false);
    } catch (e) {
      setError((e as Error).message || "Could not update tenant status");
    } finally {
      setActionBusy(false);
    }
  }

  async function saveWorkflowTimeoutLimit() {
    if (!tenant) return;
    const maxTimeoutSeconds = Number(workflowTimeoutDraft);
    if (!Number.isFinite(maxTimeoutSeconds) || maxTimeoutSeconds < 120 || maxTimeoutSeconds > 600) return;
    setWorkflowTimeoutBusy(true);
    setError("");
    try {
      setTenant(await api.updateTenantWorkflowHttpSettings(tenant.id, maxTimeoutSeconds));
    } catch (e) {
      setError((e as Error).message || "Could not update the workflow HTTP timeout limit");
    } finally {
      setWorkflowTimeoutBusy(false);
    }
  }

  async function purgeTenant() {
    if (!tenant || purgeSlug !== tenant.slug) return;
    setActionBusy(true);
    setError("");
    try {
      await api.purgeTenant(tenant.id, purgeSlug);
      setPurgeOpen(false);
      await load();
    } catch (e) {
      setError((e as Error).message || "Could not queue tenant deletion");
    } finally {
      setActionBusy(false);
    }
  }

  if (!tenant && !error) return <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin" /></div>;
  if (error && !tenant) return <div className="rounded-lg border border-danger/30 bg-danger-soft p-4 text-danger"><AlertTriangle className="mr-2 inline h-4 w-4" />{error}</div>;
  if (!tenant) return null;

  return (
    <div className="space-y-5">
      <Link to="/platform/tenants" className="text-sm text-brand hover:underline">← All tenants</Link>
      <AdminPageHeader title={tenant.name} description={`Tenant workspace · ${tenant.slug}`} />
      {error && <div className="rounded-lg border border-danger/30 bg-danger-soft p-3 text-sm text-danger">{error}</div>}
      <div className="flex flex-wrap gap-2 border-b border-line pb-3">
        {tabs.map((item) => <button key={item} onClick={() => setTab(item)} className={`rounded-md px-3 py-1.5 text-sm ${tab === item ? "bg-action text-white" : "text-secondary hover:bg-hover"}`}>{item}</button>)}
      </div>

      {tab === "Overview" && <div className="grid gap-3 sm:grid-cols-3">
        <Card label="Status" value={tenant.status} />
        <Card label="Users" value={String(tenant.metrics.users)} />
        <Card label="Conversations" value={String(tenant.metrics.conversations)} />
        <Card label="Knowledge sources" value={String(tenant.metrics.documents)} />
        <Card label="30-day tokens" value={tenant.metrics.tokens_30d.toLocaleString()} />
        <Card label="Created" value={new Date(tenant.created_at).toLocaleDateString()} />
      </div>}

      {tab === "Billing" && <div className="space-y-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <Card label="Contract / month" value={eur(tenant.billing.contract_price_eur)} />
          <Card label="30-day estimated AI contribution margin" value={eur(tenant.billing.margin_eur)} />
        </div>
        <section className="rounded-xl border border-line bg-card p-5">
          <h2 className="font-semibold text-primary">Contract pricing</h2>
          <p className="mt-1 text-sm text-secondary">Review the credit impact before applying a new monthly contract price.</p>
          <div className="mt-4 flex flex-wrap items-end gap-3">
            <label><span className="text-xs text-tertiary">Monthly price (EUR)</span><Input aria-label="Monthly price (EUR)" type="number" min={0} step={10} value={billingDraft} onChange={(event) => setBillingDraft(Number(event.target.value))} className="mt-1 w-40" /></label>
            <Button variant="primary" onClick={reviewBilling} disabled={billingBusy || billingDraft === tenant.billing.contract_price_eur}>{billingBusy ? "Loading…" : "Review change"}</Button>
          </div>
        </section>
      </div>}

      {tab === "Usage" && <TenantUsagePanel tenant={tenant} />}

      {tab === "Storage & Retention" && <div className="rounded-xl border border-line bg-card p-5 text-sm">
        <p className="font-medium">Customer-controlled metadata retention</p>
        <p className="mt-2 text-secondary">{retention?.retention_days ?? "—"} days · {retention?.overdue_attachments ?? 0} overdue Sovren metadata records</p>
        <p className="mt-2 text-xs text-tertiary">Customer S3 objects are never deleted by Sovren. This status covers Sovren database metadata only.</p>
      </div>}

      {tab === "Tenant settings" && <div className="space-y-5">
        <section className="rounded-xl border border-line bg-card p-5">
          <h2 className="font-semibold text-primary">Service status</h2>
          <p className="mt-1 text-sm text-secondary">Suspending blocks the tenant from using Sovren until it is reactivated.</p>
          {tenant.status === "suspended" ? <Button className="mt-4" variant="secondary" onClick={() => updateStatus("active")} disabled={actionBusy}><Play className="h-3.5 w-3.5" />{actionBusy ? "Reactivating…" : "Reactivate tenant"}</Button> : <Button className="mt-4" variant="secondary" onClick={() => setSuspendOpen(true)} disabled={actionBusy}><Pause className="h-3.5 w-3.5" />Suspend tenant</Button>}
        </section>
        <section className="rounded-xl border border-line bg-card p-5">
          <h2 className="font-semibold text-primary">Workflow HTTP timeout</h2>
          <p className="mt-1 text-sm text-secondary">Tenant admins can request more time from the workflow editor. Approve only a justified cap for this tenant; every HTTP step remains limited to a maximum of 10 minutes.</p>
          <div className="mt-4 flex flex-wrap items-end gap-3">
            <label><span className="text-xs text-tertiary">Approved maximum (seconds)</span><Input aria-label="Approved workflow HTTP timeout" type="number" min={120} max={600} step={1} value={workflowTimeoutDraft} onChange={(event) => setWorkflowTimeoutDraft(event.target.value)} className="mt-1 w-48" /></label>
            <Button variant="primary" onClick={saveWorkflowTimeoutLimit} disabled={workflowTimeoutBusy || Number(workflowTimeoutDraft) === (tenant.workflow_http_timeout_max_seconds ?? 120) || Number(workflowTimeoutDraft) < 120 || Number(workflowTimeoutDraft) > 600}>{workflowTimeoutBusy ? "Saving…" : "Save limit"}</Button>
          </div>
        </section>
        <section className="rounded-xl border border-danger/30 bg-danger-soft/30 p-5">
          <h2 className="font-semibold text-danger">Danger zone</h2>
          <p className="mt-1 text-sm text-secondary">Queues deletion of the tenant’s Sovren-held data. Customer-operated S3 objects are never touched.</p>
          <Button className="mt-4" variant="danger" onClick={() => { setPurgeSlug(""); setPurgeOpen(true); }}><Trash2 className="h-3.5 w-3.5" />Delete tenant</Button>
        </section>
      </div>}

      <Modal open={!!billingPreview} onClose={() => setBillingPreview(null)} title="Review pricing change" className="max-w-md">
        {billingPreview && <div className="space-y-4 p-5 text-sm">
          <p className="text-secondary">New monthly cap: <strong className="text-primary">{eur(billingPreview.new_cap_eur)}</strong> ({billingPreview.new_monthly_credits.toLocaleString()} credits)</p>
          {billingPreview.would_exceed_cap && <p className="rounded border border-warning/30 bg-warning-soft p-3 text-warning">Current usage would exceed this cap{billingPreview.overage_enabled ? "; overage is enabled." : "; requests may be stopped."}</p>}
          <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setBillingPreview(null)}>Cancel</Button><Button variant="primary" onClick={saveBilling} disabled={billingBusy}>{billingBusy ? "Saving…" : "Confirm price"}</Button></div>
        </div>}
      </Modal>

      <Modal open={suspendOpen} onClose={() => setSuspendOpen(false)} title={`Suspend ${tenant.name}?`} className="max-w-md">
        <div className="space-y-4 p-5 text-sm"><p className="text-secondary">Users will not be able to use this tenant until it is reactivated.</p><div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setSuspendOpen(false)}>Cancel</Button><Button variant="danger" onClick={() => updateStatus("suspended")} disabled={actionBusy}>{actionBusy ? "Suspending…" : "Suspend tenant"}</Button></div></div>
      </Modal>

      <Modal open={purgeOpen} onClose={() => setPurgeOpen(false)} title={`Delete ${tenant.name}?`} className="max-w-md">
        <div className="space-y-4 p-5 text-sm"><p className="text-secondary">Type <code className="bg-soft px-1">{tenant.slug}</code> to queue deletion of Sovren-held tenant data.</p><Input aria-label="Tenant slug confirmation" value={purgeSlug} onChange={(event) => setPurgeSlug(event.target.value)} /><div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setPurgeOpen(false)}>Cancel</Button><Button variant="danger" onClick={purgeTenant} disabled={actionBusy || purgeSlug !== tenant.slug}>{actionBusy ? "Queuing…" : "Queue deletion"}</Button></div></div>
      </Modal>
    </div>
  );
}

function Card({ label, value }: { label: string; value: string }) {
  return <div className="rounded-xl border border-line bg-card p-4"><p className="text-xs text-tertiary">{label}</p><p className="mt-1 text-lg font-semibold">{value}</p></div>;
}
