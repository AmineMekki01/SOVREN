import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { Loader2, Trash2 } from "lucide-react";
import type { AgentSetting, DbUser } from "@/lib/api";
import { formatDateTime, hasDraftChanges } from "@/pages/admin/agents/agentUtils";
import Input from "@/components/ui/Input";
import Select from "@/components/ui/Select";
import Tag from "@/components/ui/Tag";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

const formatUserLabel = (u: DbUser) =>
  [u.first_name, u.last_name].filter(Boolean).join(" ") || u.email;

type StatusFilter = "all" | "published" | "draft" | "unpublished";

interface AgentListTableProps {
  agents: AgentSetting[];
  users: DbUser[];
  loading: boolean;
  selectedSlug: string | null;
  onSelect: (slug: string) => void;
  onDelete: (slug: string) => void;
}

export default function AgentListTable({
  agents,
  users,
  loading,
  selectedSlug,
  onSelect,
  onDelete,
}: AgentListTableProps) {
  const { t } = useTranslation("adminAgents");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [owner, setOwner] = useState("all");

  const formatOwnerLabel = (email: string | null | undefined) => {
    if (!email) return t("listTable.unassigned");
    const found = users.find((u) => u.email === email);
    return found ? formatUserLabel(found) : email;
  };

  const owners = useMemo(
    () => Array.from(new Set(agents.map((a) => a.created_by).filter((v): v is string => !!v))),
    [agents]
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return agents.filter((a) => {
      if (status === "published" && !a.is_published) return false;
      if (status === "draft" && !hasDraftChanges(a)) return false;
      if (status === "unpublished" && a.is_published) return false;
      if (owner !== "all" && a.created_by !== owner) return false;
      if (!q) return true;
      return (
        (a.name ?? "").toLowerCase().includes(q) ||
        a.slug.toLowerCase().includes(q) ||
        formatOwnerLabel(a.created_by).toLowerCase().includes(q)
      );
    });
  }, [agents, query, status, owner]);

  return (
    <div className="overflow-hidden rounded-xl border border-line bg-card shadow-sm">
      {/* add media query for small screens */}
      <div className="flex flex-col items-center gap-2 border-b border-line bg-soft px-3 py-2.5 md:flex-row">
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("listTable.filterPlaceholder")}
          className="h-7 w-64"
        />
        <Select value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)} className="h-7 w-auto text-xs">
          <option value="all">{t("listTable.filterAllStatuses")}</option>
          <option value="published">{t("listTable.filterPublished")}</option>
          <option value="draft">{t("listTable.filterDraft")}</option>
          <option value="unpublished">{t("listTable.filterUnpublished")}</option>
        </Select>
        {owners.length > 0 && (
          <Select value={owner} onChange={(e) => setOwner(e.target.value)} className="h-7 w-auto text-xs">
            <option value="all">{t("listTable.filterAllOwners")}</option>
            {owners.map((email) => (
              <option key={email} value={email}>
                {formatOwnerLabel(email)}
              </option>
            ))}
          </Select>
        )}
        {loading && <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-tertiary" />}
      </div>

      <div className="overflow-x-auto">
        <Table>
          <THead>
            <TH>{t("listTable.colAgent")}</TH>
            <TH>{t("listTable.colOwner")}</TH>
            <TH>{t("listTable.colModel")}</TH>
            <TH>{t("listTable.colKnowledge")}</TH>
            <TH>{t("listTable.colTools")}</TH>
            <TH>{t("listTable.colCreated")}</TH>
            <TH>{t("listTable.colModified")}</TH>
            <TH>{t("listTable.colPublished")}</TH>
            <TH></TH>
          </THead>
          <tbody>
            {filtered.map((a) => {
              const active = selectedSlug === a.slug;
              const sourceCount = a.connected_sources?.length ?? 0;
              const draft = hasDraftChanges(a);
              return (
                <TRow
                  key={a.slug}
                  onClick={() => onSelect(a.slug)}
                  className={`group cursor-pointer transition ${active ? "bg-brand-soft" : "hover:bg-hover"}`}
                >
                  <TCell>
                    <span className="font-medium text-primary">{a.name || a.slug}</span>{" "}
                    <span className="font-mono text-[11px] text-tertiary">@{a.slug}</span>
                  </TCell>
                  <TCell className="text-secondary">{formatOwnerLabel(a.created_by)}</TCell>
                  <TCell className="text-secondary">
                    <span className="flex items-center gap-1.5">
                      {a.llm_model || "—"}
                      {a.sovereignty_status === "frontier_only" && (
                        <span title={t("sovereignty.frontierOnlyBody")}>
                          <Tag variant="danger" dot>{t("listTable.sovereigntyFrontierOnlyTag")}</Tag>
                        </span>
                      )}
                      {a.sovereignty_status === "sovereign_only" && (
                        <span title={t("sovereignty.sovereignOnlyBody")}>
                          <Tag variant="accent">{t("listTable.sovereigntySovereignOnlyTag")}</Tag>
                        </span>
                      )}
                    </span>
                  </TCell>
                  <TCell className="text-secondary">
                    {sourceCount > 0 ? t("listTable.sourceCount", { count: sourceCount }) : "—"}
                  </TCell>
                  <TCell className="text-secondary">{a.tools && a.tools.length > 0 ? a.tools.join(", ") : "—"}</TCell>
                  <TCell className="whitespace-nowrap text-secondary">{formatDateTime(a.created_at)}</TCell>
                  <TCell className="whitespace-nowrap text-secondary">
                    <span className="block">{formatDateTime(a.updated_at)}</span>
                    {a.updated_by && (
                      <span className="block text-[11px] text-tertiary">
                        {t("listTable.modifiedBy", { name: formatOwnerLabel(a.updated_by) })}
                      </span>
                    )}
                  </TCell>
                  <TCell>
                    {a.is_published ? (
                      draft ? (
                        <Tag variant="warning" dot>{t("listTable.draftAheadOfPublished")}</Tag>
                      ) : (
                        <Tag variant="success" dot>{t("listTable.published")}</Tag>
                      )
                    ) : (
                      <Tag variant="neutral">{t("listTable.notPublished")}</Tag>
                    )}
                  </TCell>
                  <TCell align="right">
                    <button aria-label={t("listTable.deleteAgent")}
                      onClick={(e) => {
                        e.stopPropagation();
                        onDelete(a.slug);
                      }}
                      className="p-1.5 text-secondary transition hover:bg-danger-soft hover:text-danger"
                      title={t("listTable.deleteAgent")}
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </TCell>
                </TRow>
              );
            })}
            {!loading && agents.length === 0 && (
              <tr>
                <td colSpan={9} className="px-5 py-14 text-center">
                  <p className="text-sm font-medium text-secondary">{t("listTable.noAgentsConfigured")}</p>
                  <p className="mt-0.5 text-xs text-tertiary">{t("listTable.createAgentHint")}</p>
                </td>
              </tr>
            )}
            {!loading && agents.length > 0 && filtered.length === 0 && (
              <tr>
                <td colSpan={9} className="px-5 py-14 text-center">
                  <p className="text-sm text-tertiary">{t("listTable.noMatches")}</p>
                </td>
              </tr>
            )}
          </tbody>
        </Table>
      </div>
    </div>
  );
}
