import { useEffect, useState } from "react";
import { AlertTriangle, Loader2, ShieldCheck } from "lucide-react";
import { api, type PlatformAttachmentRetention } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

export default function PlatformAttachmentRetentionPage() {
  const [rows, setRows] = useState<PlatformAttachmentRetention[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = () => api.listPlatformAttachmentRetention().then(setRows).catch((e) => setError(e.message)).finally(() => setLoading(false));
  useEffect(() => { load(); }, []);
  if (loading) return <div className="flex justify-center py-20"><Loader2 className="h-5 w-5 animate-spin" /></div>;
  return <div className="space-y-6"><AdminPageHeader title="Attachment retention health" description="Tenant admins control their own metadata retention policy. Sovren staff can monitor cleanup only." />
    {error && <div className="flex gap-2 rounded-lg border border-danger/30 bg-danger-soft p-3 text-danger"><AlertTriangle className="h-4 w-4" />{error}</div>}
    <div className="rounded-xl border border-line bg-card"><div className="flex items-center gap-2 border-b border-line p-4 text-sm text-secondary"><ShieldCheck className="h-4 w-4" />Purge runs hourly. Storage and retry controls are platform-managed.</div>
      {rows.map((row) => <div key={row.tenant_id} className="flex items-center gap-4 border-b border-line p-4 last:border-0"><div className="min-w-0 flex-1"><p className="font-medium">{row.tenant_name}</p><p className="text-xs text-tertiary">{row.overdue_attachments} overdue metadata records</p></div><span className="text-sm text-secondary">{row.retention_days} days</span></div>)}
    </div></div>;
}
