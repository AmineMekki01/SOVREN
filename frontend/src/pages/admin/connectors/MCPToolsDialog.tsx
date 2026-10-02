import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { CheckCircle2, ExternalLink, Loader2 } from "lucide-react";
import { api, type Connector, type McpDiscoveredTool, type McpImportResult } from "@/lib/api";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import Tag from "@/components/ui/Tag";

interface MCPToolsDialogProps {
  connector: Connector;
  onClose: () => void;
}

/** Remote tool discovery and selective import for one MCP connector.
 * Everything shown here is untrusted server data: names and descriptions are
 * rendered as plain text and the read-only hint is labeled informational. */
const MAX_IMPORT_SELECTION = 50;

export default function MCPToolsDialog({ connector, onClose }: MCPToolsDialogProps) {
  const { t } = useTranslation("admin");
  const [tools, setTools] = useState<McpDiscoveredTool[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [acknowledged, setAcknowledged] = useState(false);
  const [importing, setImporting] = useState(false);
  const [result, setResult] = useState<McpImportResult | null>(null);
  const [limitWarning, setLimitWarning] = useState(false);
  const requestId = useRef(0);

  const load = async () => {
    const id = ++requestId.current;
    setError(null);
    setTools(null);
    // A refreshed catalog invalidates any earlier selection/acknowledgement:
    // the admin must re-review what the server currently offers.
    setSelected(new Set());
    setAcknowledged(false);
    setResult(null);
    setLimitWarning(false);
    try {
      const discovered = await api.listMcpTools(connector.slug);
      if (requestId.current !== id) return;
      setTools(discovered);
    } catch (e: any) {
      if (requestId.current !== id) return;
      setError(e?.message || t("connectors.mcp.loadFailed"));
    }
  };

  useEffect(() => {
    setImporting(false);
    load();
    // Invalidate any in-flight request when the connector changes or the
    // dialog unmounts, so a late response cannot write stale state.
    return () => {
      requestId.current += 1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [connector.slug]);

  const toggle = (name: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(name)) {
        next.delete(name);
        setLimitWarning(false);
      } else if (next.size >= MAX_IMPORT_SELECTION) {
        setLimitWarning(true);
        return prev;
      } else {
        next.add(name);
      }
      return next;
    });
  };

  const importSelected = async () => {
    if (selected.size === 0 || !acknowledged || importing || tools === null) return;
    // Only names still selectable in the current catalog may be sent.
    const importable = new Set(tools.filter(selectable).map((tool) => tool.name));
    const names = [...selected].filter((name) => importable.has(name));
    if (names.length === 0) return;
    // The server re-discovers and compares these reviewed hashes; a drifted
    // schema makes the import fail instead of silently importing what the
    // admin never reviewed. The frozen discovery hash is used as returned,
    // never re-derived from the rendered schema.
    const byName = new Map(tools.map((tool) => [tool.name, tool]));
    const schemaHashes: Record<string, string> = {};
    for (const name of names) {
      const hash = byName.get(name)?.schema_hash;
      if (!hash) return;
      schemaHashes[name] = hash;
    }
    const id = requestId.current;
    setImporting(true);
    try {
      const imported = await api.importMcpTools(connector.slug, {
        tool_names: names,
        acknowledge_risks: true,
        schema_hashes: schemaHashes,
      });
      if (requestId.current !== id) return;
      setResult(imported);
      setSelected(new Set());
      setAcknowledged(false);
      const accepted = new Map(
        [...imported.imported, ...imported.already_imported].map((item) => [item.tool_name, item.slug]),
      );
      setTools((prev) =>
        prev?.map((tool) =>
          accepted.has(tool.name) ? { ...tool, imported_slug: accepted.get(tool.name)! } : tool,
        ) ?? prev,
      );
    } catch (e: any) {
      if (requestId.current !== id) return;
      setError(e?.message || t("connectors.mcp.importFailed"));
    } finally {
      if (requestId.current === id) setImporting(false);
    }
  };

  const selectable = (tool: McpDiscoveredTool) => tool.supported && !tool.imported_slug;
  const currentSelectionValid =
    tools !== null && [...selected].every((name) => tools.some((tool) => tool.name === name && selectable(tool)));
  const canImport = tools !== null && selected.size > 0 && currentSelectionValid && acknowledged && !importing;

  return (
    <Modal open onClose={onClose} ariaLabel={t("connectors.mcp.dialogTitle")} className="max-w-2xl">
      <div className="space-y-4 p-6">
        <div>
          <h2 className="text-lg font-semibold">{t("connectors.mcp.dialogTitle")}</h2>
          <p className="break-all text-xs text-tertiary">{connector.name} · {String(connector.config?.url || "")}</p>
        </div>

        {error && (
          <div className="flex items-center gap-3 border border-danger/30 bg-danger-soft px-4 py-2.5 text-sm text-danger">
            <span className="flex-1 break-words">{error}</span>
            <Button variant="secondary" size="sm" onClick={load} disabled={importing}>
              {t("connectors.retry")}
            </Button>
          </div>
        )}

        {result && (
          <div className="flex items-start gap-2 border border-success/30 bg-success-soft px-4 py-2.5 text-sm text-success">
            <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
            <span className="flex-1">
              {t("connectors.mcp.importedResult", {
                imported: result.imported.length,
                existing: result.already_imported.length,
              })}{" "}
              <Link to="/admin/tools" className="inline-flex items-center gap-1 underline">
                {t("connectors.mcp.viewTools")} <ExternalLink className="h-3 w-3" />
              </Link>
            </span>
          </div>
        )}

        {tools === null && !error && (
          <div className="flex items-center gap-2 py-6 text-sm text-tertiary">
            <Loader2 className="h-4 w-4 animate-spin" />
            {t("connectors.mcp.loading")}
          </div>
        )}

        {tools !== null && tools.length === 0 && (
          <p className="py-6 text-sm text-tertiary">{t("connectors.mcp.empty")}</p>
        )}

        {tools !== null && tools.length > 0 && (
          <ul className="max-h-80 space-y-2 overflow-y-auto">
            {tools.map((tool) => (
              <li key={tool.name} className="rounded-lg border border-line bg-soft px-3 py-2.5">
                <div className="flex items-start gap-3">
                  <input
                    type="checkbox"
                    className="mt-1"
                    disabled={!selectable(tool) || importing}
                    checked={selected.has(tool.name)}
                    onChange={() => toggle(tool.name)}
                    aria-label={tool.name}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="break-all text-sm font-medium text-primary">{tool.name}</span>
                      {tool.read_only_hint && (
                        <Tag variant="neutral">{t("connectors.mcp.readOnlyHint")}</Tag>
                      )}
                      {!tool.supported && (
                        <Tag variant="warning">{t("connectors.mcp.unsupportedBadge")}</Tag>
                      )}
                      {tool.imported_slug && (
                        <Tag variant="success">
                          {t("connectors.mcp.importedBadge", { slug: tool.imported_slug })}
                        </Tag>
                      )}
                    </div>
                    {tool.description && (
                      <p className="mt-0.5 break-words text-xs text-secondary">{tool.description}</p>
                    )}
                    {tool.reason && (
                      <p className="mt-0.5 text-xs text-warning">{tool.reason}</p>
                    )}
                    <details className="mt-1">
                      <summary className="cursor-pointer text-xs text-tertiary">
                        {t("connectors.mcp.schemaDetails")}
                      </summary>
                      <pre className="mt-1 max-h-40 overflow-auto rounded bg-card p-2 text-xs text-secondary">
                        {JSON.stringify(tool.input_schema, null, 2)}
                      </pre>
                    </details>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}

        {limitWarning && (
          <p className="text-xs text-warning">{t("connectors.mcp.selectionLimit")}</p>
        )}

        <label className="flex items-start gap-2 text-xs text-secondary">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={acknowledged}
            disabled={importing}
            onChange={(e) => setAcknowledged(e.target.checked)}
          />
          {t("connectors.mcp.acknowledgeLabel")}
        </label>

        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={onClose}>
            {t("connectors.cancel")}
          </Button>
          <Button
            variant="primary"
            onClick={importSelected}
            disabled={!canImport}
          >
            {importing && <Loader2 className="h-4 w-4 animate-spin" />}
            {importing ? t("connectors.mcp.importing") : t("connectors.mcp.importSelected")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
