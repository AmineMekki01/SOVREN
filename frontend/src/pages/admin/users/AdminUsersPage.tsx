import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";
import { Users as UsersIcon, RefreshCw, UserPlus } from "lucide-react";
import { api, type DbUser } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Card from "@/components/ui/Card";
import Field from "@/components/ui/Field";
import Input from "@/components/ui/Input";
import Select from "@/components/ui/Select";
import Button from "@/components/ui/Button";
import Tag from "@/components/ui/Tag";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

export default function AdminUsers() {
  const { t } = useTranslation("admin");
  const auth = useAuth();
  const currentUser = auth.user;

  const [users, setUsers] = useState<DbUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"user" | "admin" | "ai_admin" | "analyst">("user");
  const [inviting, setInviting] = useState(false);
  const [inviteError, setInviteError] = useState("");
  const [inviteSuccess, setInviteSuccess] = useState("");
  const [savingUserId, setSavingUserId] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      setUsers(await api.listUsers());
      setError("");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("users.loadFailed"));
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    if (!inviteEmail.trim()) return;
    setInviting(true);
    setInviteError("");
    setInviteSuccess("");
    try {
      const created = await api.inviteUser({ email: inviteEmail.trim(), role: inviteRole });
      setUsers((rows) => [...rows, created]);
      setInviteSuccess(t("users.inviteSent", { email: created.email }));
      setInviteEmail("");
      setInviteRole("user");
    } catch (err: unknown) {
      setInviteError(err instanceof Error ? err.message : t("users.inviteFailed"));
    } finally {
      setInviting(false);
    }
  }

  async function handleRoleChange(u: DbUser, role: "user" | "admin" | "ai_admin" | "analyst") {
    setSavingUserId(u.id);
    try {
      const updated = await api.updateUser(u.id, { role });
      setUsers((rows) => rows.map((r) => (r.id === u.id ? updated : r)));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("users.updateFailed"));
    } finally {
      setSavingUserId(null);
    }
  }

  async function handleToggleActive(u: DbUser) {
    setSavingUserId(u.id);
    try {
      const updated = await api.updateUser(u.id, { is_active: !u.is_active });
      setUsers((rows) => rows.map((r) => (r.id === u.id ? updated : r)));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("users.updateFailed"));
    } finally {
      setSavingUserId(null);
    }
  }

  async function handleResendInvite(u: DbUser) {
    setSavingUserId(u.id);
    try {
      const updated = await api.resendInvite(u.id);
      setUsers((rows) => rows.map((r) => (r.id === u.id ? updated : r)));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("users.updateFailed"));
    } finally {
      setSavingUserId(null);
    }
  }

  async function handleCancelInvite(u: DbUser) {
    if (!confirm(t("users.cancelInviteConfirm", { email: u.email }))) return;
    try {
      await api.cancelInvite(u.id);
      setUsers((rows) => rows.filter((r) => r.id !== u.id));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("users.updateFailed"));
    }
  }

  if (!auth.isAdmin()) {
    return <Navigate to="/admin" replace />;
  }

  return (
    <div>
      <AdminPageHeader
        title={t("users.title")}
        description={t("users.description")}
        icon={UsersIcon}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      >
        <Button variant="secondary" onClick={refresh}>
          <RefreshCw className="h-4 w-4" />
          {t("users.refresh")}
        </Button>
      </AdminPageHeader>

      <Card className="mb-6">
        <p className="eyebrow mb-3">{t("users.inviteTitle")}</p>
        {inviteError && (
          <div className="mb-3 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
            {inviteError}
          </div>
        )}
        {inviteSuccess && (
          <div className="mb-3 border border-success/30 bg-success-soft px-4 py-3 text-sm text-success">
            {inviteSuccess}
          </div>
        )}
        <form onSubmit={handleInvite} className="flex flex-wrap items-end gap-3">
          <div className="min-w-0 basis-full sm:basis-56 sm:flex-1">
            <Field label={t("users.emailLabel")}>
              <Input
                type="email"
                value={inviteEmail}
                onChange={(e) => setInviteEmail(e.target.value)}
                placeholder="teammate@company.com"
                required
              />
            </Field>
          </div>
          <Field label={t("users.roleLabel")}>
            <Select
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value as "user" | "admin" | "ai_admin" | "analyst")}
            >
              <option value="user">{t("users.roleUser")}</option>
              <option value="admin">{t("users.roleAdmin")}</option>
              <option value="ai_admin">{t("users.roleAiAdmin")}</option>
              <option value="analyst">{t("users.roleAnalyst")}</option>
            </Select>
          </Field>
          <Button type="submit" variant="primary" disabled={inviting || !inviteEmail.trim()}>
            <UserPlus className="h-3.5 w-3.5" />
            {t("users.invite")}
          </Button>
        </form>
      </Card>

      {error && (
        <div className="mb-4 border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-8 text-secondary">
          <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
          {t("users.loading")}
        </div>
      ) : (
        <div className="overflow-hidden overflow-x-auto rounded-[14px] border border-line bg-card shadow-sm">
          <Table>
            <THead>
              <TH>{t("users.columnEmail")}</TH>
              <TH>{t("users.columnRole")}</TH>
              <TH>{t("users.columnStatus")}</TH>
              <TH></TH>
            </THead>
            <tbody>
              {users.map((u) => {
                const isSelf = u.id === currentUser?.id;
                const isSaving = savingUserId === u.id;
                const isPendingInvite = u.invite_status === "pending" || u.invite_status === "expired";
                const statusLabel = isPendingInvite
                  ? u.invite_status === "pending"
                    ? t("users.statusInvitePending")
                    : t("users.statusInviteExpired")
                  : u.is_active === false
                  ? t("users.statusDeactivated")
                  : t("users.statusActive");
                const statusVariant = isPendingInvite
                  ? u.invite_status === "pending"
                    ? "accent"
                    : "danger"
                  : u.is_active === false
                  ? "neutral"
                  : "success";
                return (
                  <TRow key={u.id}>
                    <TCell className="whitespace-nowrap text-secondary">
                      <div className="flex items-center gap-2.5">
                        <span className="flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-full bg-avatar-soft text-[9px] font-semibold text-brand">
                          {u.email.slice(0, 2).toUpperCase()}
                        </span>
                        <span>{u.email}</span>
                      </div>
                    </TCell>
                    <TCell>
                      <Select
                        aria-label={`${t("users.roleLabel")}: ${u.email}`}
                        value={u.role}
                        disabled={isSelf || isSaving}
                        onChange={(e) => handleRoleChange(u, e.target.value as "user" | "admin" | "ai_admin" | "analyst")}
                        className="h-8 min-w-36 w-auto text-xs"
                      >
                        <option value="user">{t("users.roleUser")}</option>
                        <option value="admin">{t("users.roleAdmin")}</option>
                        <option value="ai_admin">{t("users.roleAiAdmin")}</option>
                        <option value="analyst">{t("users.roleAnalyst")}</option>
                      </Select>
                    </TCell>
                    <TCell>
                      <Tag variant={statusVariant} dot>{statusLabel}</Tag>
                    </TCell>
                    <TCell align="right">
                      {isPendingInvite ? (
                        <div className="flex justify-end gap-2">
                          <Button variant="secondary" size="sm" onClick={() => handleResendInvite(u)} disabled={isSaving}>
                            {t("users.resendInvite")}
                          </Button>
                          <Button variant="danger" size="sm" onClick={() => handleCancelInvite(u)}>
                            {t("users.cancelInvite")}
                          </Button>
                        </div>
                      ) : (
                        <Button variant="secondary" size="sm" onClick={() => handleToggleActive(u)} disabled={isSelf || isSaving}>
                          {u.is_active === false ? t("users.activate") : t("users.deactivate")}
                        </Button>
                      )}
                    </TCell>
                  </TRow>
                );
              })}
            </tbody>
          </Table>
        </div>
      )}
    </div>
  );
}
