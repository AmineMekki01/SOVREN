import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
  AlertTriangle, BookOpen, ChevronRight, Clock, FileText, Layers, Loader2, Pencil, Plus, RefreshCw, Save, Trash2,
} from "lucide-react";
import {
  api,
  type Connector,
  type KnowledgeSource,
  type KnowledgeSourceCreate,
  type NotionResource,
  type S3Bucket,
  type GDriveResource,
  type SyncStatusOut,
} from "@/lib/api";
import ServiceIcon from "@/pages/admin/shared/ServiceIcon";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Modal from "@/components/ui/Modal";
import Select from "@/components/ui/Select";
import Tag from "@/components/ui/Tag";

const KS_STATUS_VARIANT: Record<string, "success" | "warning" | "neutral" | "danger"> = {
  ready: "success",
  syncing: "warning",
  pending: "neutral",
  error: "danger",
  partial: "warning",
};

function StatusBadge({ status, t }: { status: string; t: TFunction }) {
  const labels: Record<string, string> = {
    ready: t("knowledgeSources.statusReady"),
    syncing: t("knowledgeSources.statusSyncing"),
    pending: t("knowledgeSources.statusPending"),
    error: t("knowledgeSources.statusError"),
    partial: t("knowledgeSources.statusPartial"),
  };
  return <Tag variant={KS_STATUS_VARIANT[status] || "neutral"} dot>{labels[status] || status}</Tag>;
}

function SourceBadge({ type }: { type: string }) {
  return <Tag variant={type === "notion" || type === "gdrive" ? "accent" : "neutral"}>{type}</Tag>;
}

function configSummary(s: KnowledgeSource, t: TFunction): string | null {
  const cfg = s.config as Record<string, string> | null;
  if (s.source_type === "notion") {
    if (cfg?.database_id) return t("knowledgeSources.databaseLabel", { id: `${cfg.database_id.slice(0, 8)}…` });
    if (cfg?.page_id) return t("knowledgeSources.pageLabel", { id: `${cfg.page_id.slice(0, 8)}…` });
  }
  if (s.source_type === "gdrive") {
    if (cfg?.folder_name) return t("knowledgeSources.folderLabel", { name: cfg.folder_name });
    if (cfg?.folder_id) return t("knowledgeSources.folderLabel", { name: `${cfg.folder_id.slice(0, 8)}…` });
  }
  if (s.source_type === "s3" && cfg?.bucket) return `s3://${cfg.bucket}/${cfg.prefix || ""}`;
  return null;
}

const EMPTY_FORM: KnowledgeSourceCreate = { slug: "", name: "", source_type: "notion", config: {}, connector_id: null };

export default function AdminKnowledgeSources() {
  const { t } = useTranslation("admin");
  const [sources, setSources] = useState<KnowledgeSource[]>([]);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState<KnowledgeSourceCreate>(EMPTY_FORM);
  const [searchQuery, setSearchQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");

  // Notion browse state
  const [browseMode, setBrowseMode] = useState<"database" | "page">("database");
  const [browseItems, setBrowseItems] = useState<NotionResource[]>([]);
  const [browseLoading, setBrowseLoading] = useState(false);
  const [browseAttempted, setBrowseAttempted] = useState(false);
  const [selectedItem, setSelectedItem] = useState<NotionResource | null>(null);

  // S3 browse state
  const [s3Buckets, setS3Buckets] = useState<S3Bucket[]>([]);
  const [s3BrowseLoading, setS3BrowseLoading] = useState(false);
  const [s3BrowseAttempted, setS3BrowseAttempted] = useState(false);

  // Google Drive browse state
  const [gdriveItems, setGdriveItems] = useState<GDriveResource[]>([]);
  const [gdriveBrowseLoading, setGdriveBrowseLoading] = useState(false);
  const [gdriveBrowseAttempted, setGdriveBrowseAttempted] = useState(false);
  const [gdriveFolderPath, setGdriveFolderPath] = useState<GDriveResource[]>([]);

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      const [sourceData, connData] = await Promise.all([
        api.listKnowledgeSources(),
        api.listConnectors(),
      ]);
      setSources(sourceData);
      setConnectors(connData);
    } catch (e: any) {
      setError(e.message || t("knowledgeSources.loadFailed"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  const closeForm = () => {
    setShowForm(false);
    setFormError(null);
    setForm(EMPTY_FORM);
    setBrowseItems([]);
    setSelectedItem(null);
    setBrowseAttempted(false);
    setS3Buckets([]);
    setS3BrowseAttempted(false);
    setGdriveItems([]);
    setGdriveBrowseAttempted(false);
    setGdriveFolderPath([]);
  };

  const create = async () => {
    if (!form.slug.trim() || !form.name.trim()) return;
    setCreating(true);
    setFormError(null);
    try {
      await api.createKnowledgeSource(form);
    } catch (e: any) {
      setFormError(t("knowledgeSources.createFailed", { message: e.message }));
      setCreating(false);
      return;
    }
    setCreating(false);
    closeForm();
    refresh();
  };

  const [deleteTarget, setDeleteTarget] = useState<KnowledgeSource | null>(null);
  const [deleting, setDeleting] = useState(false);

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError(null);
    try {
      await api.deleteKnowledgeSource(deleteTarget.slug);
      setDeleteTarget(null);
      await refresh();
    } catch (e: any) {
      setError(t("knowledgeSources.deleteFailed", { message: e.message }));
    } finally {
      setDeleting(false);
    }
  };

  const [syncingSlugs, setSyncingSlugs] = useState<Set<string>>(new Set());
  const [syncTarget, setSyncTarget] = useState<KnowledgeSource | null>(null);
  const [syncStatusData, setSyncStatusData] = useState<Record<string, SyncStatusOut>>({});
  const [syncStatusLoading, setSyncStatusLoading] = useState<string | null>(null);
  const [editingSlug, setEditingSlug] = useState<string | null>(null);
  const [editName, setEditName] = useState("");

  const startEdit = (s: KnowledgeSource) => {
    setEditingSlug(s.slug);
    setEditName(s.name);
  };

  const saveEdit = async (slug: string) => {
    try {
      await api.updateKnowledgeSource(slug, { name: editName.trim() });
      setEditingSlug(null);
      refresh();
    } catch (e: any) {
      setError(t("knowledgeSources.updateFailed", { message: e.message }));
    }
  };

  const fetchSyncStatus = async (slug: string) => {
    setSyncStatusLoading(slug);
    try {
      const data = await api.getSyncStatus(slug);
      setSyncStatusData((prev) => ({ ...prev, [slug]: data }));
    } finally {
      setSyncStatusLoading(null);
    }
  };

  const openSyncDetails = (s: KnowledgeSource) => {
    setSyncTarget(s);
    if (!syncStatusData[s.slug]) fetchSyncStatus(s.slug);
  };

  const triggerSync = async (slug: string) => {
    setSyncingSlugs((prev) => new Set(prev).add(slug));
    try {
      await api.syncKnowledgeSource(slug);
      // Poll for completion
      let settled = false;
      const poll = setInterval(async () => {
        const sources = await api.listKnowledgeSources();
        const s = sources.find((x) => x.slug === slug);
        if (s && s.status !== "syncing" && s.status !== "pending") {
          settled = true;
          clearInterval(poll);
          setSyncingSlugs((prev) => {
            const next = new Set(prev);
            next.delete(slug);
            return next;
          });
          setSources(sources);
          if (syncTarget?.slug === slug) fetchSyncStatus(slug);
        }
      }, 3000);
      // Safety: stop polling after 2 minutes. Also clear syncingSlugs here --
      // otherwise a sync that legitimately runs past 2 minutes leaves the
      // button stuck spinning/disabled forever with no way to retry short of
      // a full page reload, even though we've stopped watching it.
      setTimeout(() => {
        clearInterval(poll);
        if (settled) return;
        setSyncingSlugs((prev) => {
          const next = new Set(prev);
          next.delete(slug);
          return next;
        });
        setError(t("knowledgeSources.syncStillRunning"));
      }, 120_000);
    } catch (e: any) {
      setError(t("knowledgeSources.syncFailed", { message: e.message }));
      setSyncingSlugs((prev) => {
        const next = new Set(prev);
        next.delete(slug);
        return next;
      });
    }
  };

  const browseNotion = async () => {
    if (!form.connector_id) return;
    const conn = connectors.find((c) => c.id === form.connector_id);
    if (!conn) return;
    setBrowseLoading(true);
    setBrowseAttempted(true);
    try {
      const items =
        browseMode === "database"
          ? await api.listNotionDatabases(conn.slug)
          : await api.listNotionPages(conn.slug);
      setBrowseItems(items);
    } catch (e: any) {
      setFormError(t("knowledgeSources.browseFailed", { message: e.message }));
    } finally {
      setBrowseLoading(false);
    }
  };

  const selectItem = (item: NotionResource) => {
    setSelectedItem(item);
    if (browseMode === "database") {
      setForm({
        ...form,
        name: item.name,
        config: { ...form.config, database_id: item.id },
      });
    } else {
      setForm({
        ...form,
        name: item.name,
        config: { ...form.config, page_id: item.id, page_title: item.name },
      });
    }
  };

  const browseS3 = async () => {
    if (!form.connector_id) return;
    const conn = connectors.find((c) => c.id === form.connector_id);
    if (!conn) return;
    setS3BrowseLoading(true);
    setS3BrowseAttempted(true);
    try {
      const buckets = await api.listS3Buckets(conn.slug);
      setS3Buckets(buckets);
    } catch (e: any) {
      setFormError(t("knowledgeSources.browseFailed", { message: e.message }));
    } finally {
      setS3BrowseLoading(false);
    }
  };

  const browseGdrive = async (folderId?: string) => {
    if (!form.connector_id) return;
    const conn = connectors.find((c) => c.id === form.connector_id);
    if (!conn) return;
    setGdriveBrowseLoading(true);
    setGdriveBrowseAttempted(true);
    try {
      const items = folderId
        ? await api.listGDriveChildren(conn.slug, folderId)
        : await api.listGDriveRoot(conn.slug);
      setGdriveItems(items);
    } catch (e: any) {
      setFormError(t("knowledgeSources.browseFailed", { message: e.message }));
    } finally {
      setGdriveBrowseLoading(false);
    }
  };

  const selectGdriveFolder = (item: GDriveResource) => {
    if (item.type === "folder") {
      setGdriveFolderPath([...gdriveFolderPath, item]);
      browseGdrive(item.id);
    } else {
      // Selecting a file is not the use case; we sync folders
    }
  };

  const navigateGdriveTo = (index: number) => {
    if (index < 0) {
      setGdriveFolderPath([]);
      browseGdrive();
    } else {
      const target = gdriveFolderPath[index];
      setGdriveFolderPath(gdriveFolderPath.slice(0, index + 1));
      browseGdrive(target.id);
    }
  };

  const selectGdriveRoot = () => {
    const currentFolderId = gdriveFolderPath.length > 0 ? gdriveFolderPath[gdriveFolderPath.length - 1].id : "root";
    const currentFolderName = gdriveFolderPath.length > 0 ? gdriveFolderPath[gdriveFolderPath.length - 1].name : t("knowledgeSources.googleDriveRoot");
    setForm({
      ...form,
      name: form.name || currentFolderName,
      config: { ...form.config, folder_id: currentFolderId, folder_name: currentFolderName },
    });
  };

  const pickGdriveFolder = (item: GDriveResource) => {
    setForm({
      ...form,
      name: form.name || item.name,
      config: { ...form.config, folder_id: item.id, folder_name: item.name },
    });
  };

  const connectorOptions = connectors.filter((c) => {
    if (form.source_type === "notion") return c.connector_type === "notion";
    if (form.source_type === "s3") return c.connector_type === "s3";
    if (form.source_type === "gdrive") return c.connector_type === "gdrive";
    return true;
  });

  const filteredSources = sources.filter((s) => {
    if (typeFilter !== "all" && s.source_type !== typeFilter) return false;
    if (statusFilter !== "all" && s.status !== statusFilter) return false;
    const query = searchQuery.trim().toLowerCase();
    if (!query) return true;
    const conn = connectors.find((c) => c.id === s.connector_id);
    return [s.name, s.slug, conn?.name ?? ""].some((v) => v.toLowerCase().includes(query));
  });

  return (
    <div>
      <AdminPageHeader
        title={t("knowledgeSources.title")}
        description={t("knowledgeSources.description")}
        icon={BookOpen}
        iconColor="text-warning"
        iconBg="bg-warning-soft"
      >
        <Button variant="primary" onClick={() => (showForm ? closeForm() : setShowForm(true))}>
          <Plus className="h-3.5 w-3.5" />
          {t("knowledgeSources.addSource")}
        </Button>
        <Button variant="secondary" onClick={refresh}>
          <RefreshCw className="h-3.5 w-3.5" />
          {t("knowledgeSources.refresh")}
        </Button>
      </AdminPageHeader>

      {error && (
        <div className="mb-4 flex items-center gap-3 border border-danger/30 bg-danger-soft px-4 py-2.5 text-sm text-danger">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-danger" />
          <span className="flex-1">{error}</span>
          <Button variant="secondary" size="sm" onClick={refresh}>
            {t("knowledgeSources.retry")}
          </Button>
        </div>
      )}

      <Modal open={showForm} onClose={closeForm} title={t("knowledgeSources.newSource")} className="max-w-lg">
        <div className="space-y-3 p-5">
          {formError && (
            <p className="border border-danger/30 bg-danger-soft px-3 py-2 text-xs text-danger">{formError}</p>
          )}
          <Input
            value={form.slug}
            onChange={(e) => setForm({ ...form, slug: e.target.value })}
            placeholder={t("knowledgeSources.slugPlaceholder")}
          />
          <Input
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder={t("knowledgeSources.namePlaceholder")}
          />
          <Select
            value={form.source_type}
            onChange={(e) => {
              const type = e.target.value;
              setForm({
                slug: form.slug,
                name: form.name,
                source_type: type,
                config: {},
                connector_id: null,
              });
              setBrowseItems([]);
              setSelectedItem(null);
              setBrowseAttempted(false);
              setS3Buckets([]);
              setS3BrowseAttempted(false);
              setGdriveItems([]);
              setGdriveBrowseAttempted(false);
              setGdriveFolderPath([]);
            }}
          >
            <option value="notion">Notion</option>
            <option value="s3">S3 Bucket</option>
            <option value="gdrive">Google Drive</option>
          </Select>

          {/* Connector selector */}
          <Select
            value={form.connector_id || ""}
            onChange={(e) => {
              setForm({ ...form, connector_id: e.target.value || null });
              setS3Buckets([]);
              setS3BrowseAttempted(false);
              setGdriveItems([]);
              setGdriveBrowseAttempted(false);
              setGdriveFolderPath([]);
            }}
          >
            <option value="">{t("knowledgeSources.selectConnector")}</option>
            {connectorOptions.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name} ({c.slug})
              </option>
            ))}
          </Select>

          {/* Notion browse */}
          {form.source_type === "notion" && form.connector_id && (
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <Select
                  value={browseMode}
                  onChange={(e) => {
                    setBrowseMode(e.target.value as "database" | "page");
                    setBrowseItems([]);
                    setSelectedItem(null);
                  }}
                  className="w-auto"
                >
                  <option value="database">{t("knowledgeSources.browseDatabases")}</option>
                  <option value="page">{t("knowledgeSources.browsePages")}</option>
                </Select>
                <Button variant="secondary" size="sm" onClick={browseNotion} disabled={browseLoading}>
                  {browseLoading ? t("knowledgeSources.browsing") : t("knowledgeSources.browseNotion")}
                </Button>
              </div>

              {browseItems.length > 0 && (
                <div className="max-h-40 space-y-1 overflow-y-auto border border-line bg-canvas p-2">
                  <div className="mb-1 text-xs text-tertiary">
                    {browseMode === "database" ? t("knowledgeSources.selectDatabaseLabel") : t("knowledgeSources.selectPageLabel")}
                  </div>
                  {browseItems.map((item) => (
                    <button
                      key={item.id}
                      onClick={() => selectItem(item)}
                      className={`w-full rounded-md px-2 py-1 text-left text-sm transition ${
                        selectedItem?.id === item.id
                          ? "border border-brand/20 bg-brand/10 text-brand"
                          : "text-secondary hover:bg-hover"
                      }`}
                    >
                      {item.name}{" "}
                      <span className="text-xs text-tertiary">({item.id})</span>
                    </button>
                  ))}
                </div>
              )}

              {!browseLoading && browseAttempted && browseItems.length === 0 && (
                <p className="text-xs text-warning">
                  {browseMode === "database" ? t("knowledgeSources.noDatabasesFound") : t("knowledgeSources.noPagesFound")}
                </p>
              )}

              {selectedItem && (
                <div className="text-xs text-success">
                  {t("knowledgeSources.selected", { name: selectedItem.name, id: selectedItem.id })}
                </div>
              )}

              <Input
                value={
                  (form.config?.database_id as string) ||
                  (form.config?.page_id as string) ||
                  ""
                }
                onChange={(e) => {
                  const val = e.target.value;
                  if (browseMode === "database") {
                    setForm({ ...form, config: { ...form.config, database_id: val, page_id: undefined } });
                  } else {
                    setForm({ ...form, config: { ...form.config, page_id: val, database_id: undefined } });
                  }
                }}
                placeholder={browseMode === "database" ? t("knowledgeSources.notionDatabaseIdPlaceholder") : t("knowledgeSources.notionPageIdPlaceholder")}
              />
            </div>
          )}

          {/* S3 bucket + prefix */}
          {form.source_type === "s3" && form.connector_id && (
            <div className="space-y-2">
              <Button variant="secondary" size="sm" onClick={browseS3} disabled={s3BrowseLoading}>
                {s3BrowseLoading ? t("knowledgeSources.loadingShort") : t("knowledgeSources.listBuckets")}
              </Button>

              {s3Buckets.length > 0 && (
                <Select
                  value={(form.config?.bucket as string) || ""}
                  onChange={(e) =>
                    setForm({ ...form, config: { ...form.config, bucket: e.target.value } })
                  }
                >
                  <option value="">{t("knowledgeSources.selectBucket")}</option>
                  {s3Buckets.map((b) => (
                    <option key={b.name} value={b.name}>
                      {b.name}
                    </option>
                  ))}
                </Select>
              )}

              {!s3BrowseLoading && s3BrowseAttempted && s3Buckets.length === 0 && (
                <p className="text-xs text-warning">
                  {t("knowledgeSources.noBucketsFound")}
                </p>
              )}

              <Input
                value={(form.config?.bucket as string) || ""}
                onChange={(e) =>
                  setForm({ ...form, config: { ...form.config, bucket: e.target.value } })
                }
                placeholder={t("knowledgeSources.bucketManualPlaceholder")}
              />
              <Input
                value={(form.config?.prefix as string) || ""}
                onChange={(e) =>
                  setForm({ ...form, config: { ...form.config, prefix: e.target.value } })
                }
                placeholder={t("knowledgeSources.folderPrefixPlaceholder")}
              />
            </div>
          )}

          {/* Google Drive folder browser */}
          {form.source_type === "gdrive" && form.connector_id && (
            <div className="space-y-2">
              <Button variant="secondary" size="sm" onClick={() => browseGdrive()} disabled={gdriveBrowseLoading}>
                {gdriveBrowseLoading ? t("knowledgeSources.loadingShort") : t("knowledgeSources.browseDrive")}
              </Button>

              {/* Breadcrumb navigation */}
              {gdriveFolderPath.length > 0 && (
                <div className="flex flex-wrap items-center gap-1 text-xs text-secondary">
                  <button onClick={() => navigateGdriveTo(-1)} className="transition hover:text-brand">
                    {t("knowledgeSources.root")}
                  </button>
                  {gdriveFolderPath.map((folder, i) => (
                    <span key={folder.id} className="flex items-center gap-1">
                      <span className="text-tertiary">/</span>
                      <button onClick={() => navigateGdriveTo(i)} className="transition hover:text-brand">
                        {folder.name}
                      </button>
                    </span>
                  ))}
                </div>
              )}

              {/* Folder/file listing */}
              {gdriveItems.length > 0 && (
                <div className="max-h-48 space-y-1 overflow-y-auto border border-line bg-canvas p-2">
                  {gdriveItems.map((item) => {
                    const selected = (form.config?.folder_id as string) === item.id;
                    return (
                      <div
                        key={item.id}
                        className={`flex items-center justify-between rounded-md px-2 py-1 text-sm transition ${
                          selected ? "border border-success/20 bg-success-soft" : ""
                        }`}
                      >
                        <button
                          onClick={() => item.type === "folder" ? selectGdriveFolder(item) : undefined}
                          className={`flex-1 text-left ${
                            item.type === "folder" ? "text-primary hover:text-brand" : "cursor-default text-tertiary"
                          }`}
                        >
                          {item.type === "folder" ? "📁" : "📄"} {item.name}
                        </button>
                        {item.type === "folder" && (
                          <button
                            onClick={() => pickGdriveFolder(item)}
                            className={`rounded px-2 py-0.5 text-xs transition ${
                              selected
                                ? "bg-success/20 text-success"
                                : "bg-hover text-secondary hover:bg-hover"
                            }`}
                          >
                            {selected ? t("knowledgeSources.selectedWord") : t("knowledgeSources.selectWord")}
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}

              {!gdriveBrowseLoading && gdriveBrowseAttempted && gdriveItems.length === 0 && (
                <p className="text-xs text-warning">
                  {t("knowledgeSources.noItemsFoundGdrive")}
                </p>
              )}

              {/* Select current folder button */}
              {gdriveBrowseAttempted && (
                <Button variant="secondary" size="sm" onClick={selectGdriveRoot}>
                  {t("knowledgeSources.useThisFolder")}
                </Button>
              )}

              <Input
                value={(form.config?.folder_id as string) || ""}
                onChange={(e) =>
                  setForm({ ...form, config: { ...form.config, folder_id: e.target.value } })
                }
                placeholder={t("knowledgeSources.folderIdManualPlaceholder")}
              />
            </div>
          )}

          {form.source_type === "notion" && !form.connector_id && (
            <p className="text-xs text-warning">{t("knowledgeSources.selectNotionPrompt")}</p>
          )}
          {form.source_type === "s3" && !form.connector_id && (
            <p className="text-xs text-warning">{t("knowledgeSources.selectS3Prompt")}</p>
          )}
          {form.source_type === "gdrive" && !form.connector_id && (
            <p className="text-xs text-warning">{t("knowledgeSources.selectGdrivePrompt")}</p>
          )}

          <div className="flex justify-end gap-2 border-t border-line pt-3">
            <Button variant="secondary" onClick={closeForm}>
              {t("knowledgeSources.cancel")}
            </Button>
            <Button variant="primary" onClick={create} disabled={creating || !form.slug.trim() || !form.name.trim()}>
              {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
              {t("knowledgeSources.createSource")}
            </Button>
          </div>
        </div>
      </Modal>

      {loading && (
        <div className="flex items-center gap-2 py-2 text-sm text-tertiary">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t("knowledgeSources.loadingSources")}
        </div>
      )}

      {sources.length > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <Input
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={t("knowledgeSources.searchPlaceholder")}
            className="w-full sm:max-w-xs"
          />
          <div className="w-full sm:w-40">
            <Select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
              <option value="all">{t("knowledgeSources.allTypes")}</option>
              <option value="notion">Notion</option>
              <option value="s3">S3 Bucket</option>
              <option value="gdrive">Google Drive</option>
            </Select>
          </div>
          <div className="w-full sm:w-40">
            <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="all">{t("knowledgeSources.allStatuses")}</option>
              <option value="ready">{t("knowledgeSources.statusReady")}</option>
              <option value="syncing">{t("knowledgeSources.statusSyncing")}</option>
              <option value="pending">{t("knowledgeSources.statusPending")}</option>
              <option value="error">{t("knowledgeSources.statusError")}</option>
              <option value="partial">{t("knowledgeSources.statusPartial")}</option>
            </Select>
          </div>
        </div>
      )}

      <div className="space-y-3">
        {filteredSources.map((s) => {
          const conn = connectors.find((c) => c.id === s.connector_id);
          return (
            <div
              key={s.id}
              className="group flex min-w-0 flex-col items-stretch gap-3 rounded-[14px] border border-line bg-card p-4 shadow-sm transition hover:border-secondary/40 xl:flex-row xl:items-center xl:justify-between"
            >
              <div className="flex min-w-0 items-center gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-line bg-soft">
                  <ServiceIcon type={s.source_type} size={22} />
                </div>
                <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                  {editingSlug === s.slug ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <Input
                        value={editName}
                        onChange={(e) => setEditName(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") saveEdit(s.slug);
                          if (e.key === "Escape") setEditingSlug(null);
                        }}
                        autoFocus
                        className="h-7 min-w-0 w-full sm:w-48"
                      />
                      <Button variant="primary" size="sm" onClick={() => saveEdit(s.slug)}>
                        <Save className="h-3.5 w-3.5" />
                        {t("knowledgeSources.save")}
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => setEditingSlug(null)}>
                        {t("knowledgeSources.cancel")}
                      </Button>
                    </div>
                  ) : (
                    <div className="flex flex-wrap items-center gap-2 font-medium text-primary">
                      <span className="min-w-0">{s.name}</span>
                      <SourceBadge type={s.source_type} />
                      <StatusBadge status={s.status} t={t} />
                    </div>
                  )}
                  <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-tertiary">
                    <span>{s.slug}</span>
                    <span className="flex items-center gap-1">
                      <FileText className="h-3 w-3" />
                      {s.chunk_count} {t("knowledgeSources.chunksWord")}
                    </span>
                    {s.error_count > 0 && (
                      <span className="text-warning">{t("knowledgeSources.failedCount", { count: s.error_count })}</span>
                    )}
                    {s.last_sync_at && (
                      <span className="flex items-center gap-1">
                        <Clock className="h-3 w-3" />
                        {new Date(s.last_sync_at).toLocaleString()}
                      </span>
                    )}
                    {conn && <span>{t("knowledgeSources.connectorLabel", { name: conn.name })}</span>}
                    {configSummary(s, t) && <span>{configSummary(s, t)}</span>}
                  </div>
                </div>
              </div>
              <div className="flex shrink-0 flex-wrap items-center gap-1 border-t border-line pt-3 opacity-100 transition focus-within:opacity-100 xl:border-0 xl:pt-0">
                {editingSlug !== s.slug && (
                  <button aria-label={t("knowledgeSources.rename")}
                    onClick={() => startEdit(s)}
                    className="p-2 text-tertiary transition hover:bg-hover hover:text-primary"
                    title={t("knowledgeSources.rename")}
                  >
                    <Pencil className="h-3.5 w-3.5" />
                  </button>
                )}
                <Button variant="secondary" size="sm" onClick={() => openSyncDetails(s)}>
                  <ChevronRight className="h-3.5 w-3.5" />
                  {t("knowledgeSources.details")}
                </Button>
                <Button variant="primary" size="sm" onClick={() => triggerSync(s.slug)} disabled={syncingSlugs.has(s.slug)}>
                  <RefreshCw className={`h-3.5 w-3.5 ${syncingSlugs.has(s.slug) ? "animate-spin" : ""}`} />
                  {syncingSlugs.has(s.slug) ? t("knowledgeSources.syncingLabel") : t("knowledgeSources.sync")}
                </Button>
                <button aria-label={t("knowledgeSources.delete")}
                  onClick={() => setDeleteTarget(s)}
                  className="p-2 text-tertiary transition hover:bg-danger-soft hover:text-danger"
                  title={t("knowledgeSources.delete")}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          );
        })}
        {!loading && !error && sources.length === 0 && (
          <div className="flex flex-col items-center justify-center py-12 text-tertiary">
            <BookOpen className="mb-3 h-10 w-10 text-tertiary" />
            <p className="text-sm">{t("knowledgeSources.noSourcesConfigured")}</p>
          </div>
        )}
        {!loading && !error && sources.length > 0 && filteredSources.length === 0 && (
          <div className="flex flex-col items-center justify-center py-12 text-tertiary">
            <BookOpen className="mb-3 h-10 w-10 text-tertiary" />
            <p className="text-sm">{t("knowledgeSources.noMatchingSources")}</p>
          </div>
        )}
      </div>

      {syncTarget && (
        <Modal open onClose={() => setSyncTarget(null)} title={syncTarget.name} className="max-w-2xl">
          <div className="space-y-3 p-5">
            {syncStatusLoading === syncTarget.slug ? (
              <div className="flex items-center gap-2 py-4 text-sm text-tertiary">
                <Loader2 className="h-4 w-4 animate-spin" />
                {t("knowledgeSources.loadingSyncStatus")}
              </div>
            ) : syncStatusData[syncTarget.slug] ? (
              (() => {
                const status = syncStatusData[syncTarget.slug];
                const cleanTitle = (title: string) => {
                  const parts = title.split(" - ");
                  return parts.length > 1 ? parts.slice(1).join(" - ") : title;
                };
                return (
                  <>
                    <div className="flex flex-wrap items-center gap-4 text-xs">
                      <span className="flex items-center gap-1.5 text-secondary">
                        <Layers className="h-3.5 w-3.5 text-tertiary" />
                        <span className="font-medium text-primary">{status.document_count}</span> {t("knowledgeSources.docsWord")}
                      </span>
                      <span className="flex items-center gap-1.5 text-secondary">
                        <FileText className="h-3.5 w-3.5 text-tertiary" />
                        <span className="font-medium text-primary">{status.chunk_count}</span> {t("knowledgeSources.chunksWord")}
                      </span>
                      {status.last_sync_at && (
                        <span className="flex items-center gap-1.5 text-secondary">
                          <Clock className="h-3.5 w-3.5 text-tertiary" />
                          {new Date(status.last_sync_at).toLocaleDateString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}
                        </span>
                      )}
                      <StatusBadge status={status.status} t={t} />
                    </div>

                    {status.documents.length > 0 ? (
                      <div className="max-h-80 overflow-y-auto border border-line">
                        <table className="w-full table-fixed text-xs">
                          <thead className="sticky top-0">
                            <tr className="bg-hover text-tertiary">
                              <th className="px-3 py-2 text-left font-medium">{t("knowledgeSources.colDocument")}</th>
                              <th className="w-16 px-3 py-2 text-right font-medium">{t("knowledgeSources.colChunks")}</th>
                              <th className="w-36 px-3 py-2 text-left font-medium">{t("knowledgeSources.colModified")}</th>
                            </tr>
                          </thead>
                          <tbody>
                            {status.documents.map((doc) => (
                              <tr key={doc.source_id} className="border-t border-line/40 hover:bg-hover/50">
                                <td className="px-3 py-2 text-secondary">
                                  <div className="flex min-w-0 items-center gap-2">
                                    <FileText className="h-3 w-3 shrink-0 text-tertiary" />
                                    <span className="truncate" title={doc.title}>{cleanTitle(doc.title)}</span>
                                  </div>
                                </td>
                                <td className="px-3 py-2 text-right tabular-nums text-tertiary">{doc.chunk_count}</td>
                                <td className="whitespace-nowrap px-3 py-2 text-tertiary">
                                  {doc.source_modified_at
                                    ? new Date(doc.source_modified_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })
                                    : "—"}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <div className="flex flex-col items-center justify-center py-6 text-tertiary">
                        <FileText className="mb-2 h-6 w-6 opacity-50" />
                        <p className="text-xs">{t("knowledgeSources.noDocumentsYet")}</p>
                      </div>
                    )}

                    <Button variant="ghost" size="sm" onClick={() => fetchSyncStatus(syncTarget.slug)}>
                      <RefreshCw className="h-3 w-3" />
                      {t("knowledgeSources.refreshStatus")}
                    </Button>
                  </>
                );
              })()
            ) : (
              <p className="py-2 text-xs text-tertiary">{t("knowledgeSources.failedToLoadSyncStatus")}</p>
            )}
          </div>
        </Modal>
      )}

      {deleteTarget && (
        <Modal open onClose={() => setDeleteTarget(null)} ariaLabel={t("knowledgeSources.deleteSourceTitle")} className="max-w-sm">
          <div className="space-y-4 p-6">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-full bg-danger-soft">
                <Trash2 className="h-5 w-5 text-danger" />
              </div>
              <h2 className="text-lg font-semibold">{t("knowledgeSources.deleteSourceTitle")}</h2>
            </div>
            <p className="text-sm text-secondary">
              {t("knowledgeSources.deleteSourceConfirmPrefix")} <strong className="text-primary">{deleteTarget.name}</strong>
              {t("knowledgeSources.deleteSourceConfirmSuffix")}
            </p>
            <div className="flex items-start gap-2 border border-warning/30 bg-warning-soft px-3 py-2 text-xs text-warning">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {t("knowledgeSources.deleteSourceWarning")}
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" onClick={() => setDeleteTarget(null)}>
                {t("knowledgeSources.cancel")}
              </Button>
              <Button variant="danger" onClick={confirmDelete} disabled={deleting}>
                {deleting && <Loader2 className="h-4 w-4 animate-spin" />}
                {deleting ? t("knowledgeSources.deleting") : t("knowledgeSources.delete")}
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
