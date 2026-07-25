import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";
import { Users as UsersIcon, RefreshCw, UserPlus } from "lucide-react";
import { api, type DbUser } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

export default function AdminUsers() {
  const { t } = useTranslation("admin");
  const auth = useAuth();
  const currentUser = auth.user;

  const [users, setUsers] = useState<DbUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"user" | "admin" | "ai_admin">("user");
  const [inviting, setInviting] = useState(false);
  const [inviteError, setInviteError] = useState("");
  const [inviteSuccess, setInviteSuccess] = useState("");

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

  async function handleRoleChange(u: DbUser, role: "user" | "admin" | "ai_admin") {
    try {
      const updated = await api.updateUser(u.id, { role });
      setUsers((rows) => rows.map((r) => (r.id === u.id ? updated : r)));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("users.updateFailed"));
    }
  }

  async function handleToggleActive(u: DbUser) {
    try {
      const updated = await api.updateUser(u.id, { is_active: !u.is_active });
      setUsers((rows) => rows.map((r) => (r.id === u.id ? updated : r)));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("users.updateFailed"));
    }
  }

  async function handleResendInvite(u: DbUser) {
    try {
      const updated = await api.resendInvite(u.id);
      setUsers((rows) => rows.map((r) => (r.id === u.id ? updated : r)));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("users.updateFailed"));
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
        <button
          onClick={refresh}
          className="flex items-center gap-2 rounded-xl border border-line/60 bg-card px-3 py-2 text-sm text-secondary transition hover:bg-hover hover:text-primary"
        >
          <RefreshCw className="h-4 w-4" />
          {t("users.refresh")}
        </button>
      </AdminPageHeader>

      <div className="mb-6 rounded-2xl border border-line/60 bg-card p-5 shadow-sm">
        <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-tertiary">
          {t("users.inviteTitle")}
        </h2>
        {inviteError && (
          <div className="mb-3 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
            {inviteError}
          </div>
        )}
        {inviteSuccess && (
          <div className="mb-3 rounded-lg border border-success/30 bg-success-soft px-4 py-3 text-sm text-success">
            {inviteSuccess}
          </div>
        )}
        <form onSubmit={handleInvite} className="flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[220px]">
            <label className="mb-1.5 block text-xs font-medium text-secondary">
              {t("users.emailLabel")}
            </label>
            <input
              type="email"
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              placeholder="teammate@company.com"
              required
              className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary placeholder:text-tertiary focus:outline-none focus:ring-2 focus:ring-brand/30"
            />
          </div>
          <div>
            <label className="mb-1.5 block text-xs font-medium text-secondary">
              {t("users.roleLabel")}
            </label>
            <select
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value as "user" | "admin" | "ai_admin")}
              className="rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-secondary focus:outline-none focus:ring-2 focus:ring-brand/30"
            >
              <option value="user">{t("users.roleUser")}</option>
              <option value="admin">{t("users.roleAdmin")}</option>
              <option value="ai_admin">{t("users.roleAiAdmin")}</option>
            </select>
          </div>
          <button
            type="submit"
            disabled={inviting || !inviteEmail.trim()}
            className="flex items-center gap-1.5 rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white transition hover:bg-brand/90 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <UserPlus className="h-3.5 w-3.5" />
            {t("users.invite")}
          </button>
        </form>
      </div>

      {error && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      {loading ? (
        <div className="flex items-center justify-center py-8 text-secondary">
          <RefreshCw className="mr-2 h-4 w-4 animate-spin" />
          {t("users.loading")}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-2xl border border-line/60 bg-card shadow-sm">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line/60 text-left text-[10px] font-semibold uppercase tracking-wide text-tertiary">
                <th className="px-4 py-2.5">{t("users.columnEmail")}</th>
                <th className="px-4 py-2.5">{t("users.columnRole")}</th>
                <th className="px-4 py-2.5">{t("users.columnStatus")}</th>
                <th className="px-4 py-2.5" />
              </tr>
            </thead>
            <tbody>
              {users.map((u) => {
                const isSelf = u.id === currentUser?.id;
                const isPendingInvite = u.invite_status === "pending" || u.invite_status === "expired";
                const statusLabel = isPendingInvite
                  ? u.invite_status === "pending"
                    ? t("users.statusInvitePending")
                    : t("users.statusInviteExpired")
                  : u.is_active === false
                  ? t("users.statusDeactivated")
                  : t("users.statusActive");
                const statusClass = isPendingInvite
                  ? u.invite_status === "pending"
                    ? "border-brand/20 bg-brand/10 text-brand"
                    : "border-danger/20 bg-danger-soft text-danger"
                  : u.is_active === false
                  ? "border-line bg-hover text-tertiary"
                  : "border-success/20 bg-success-soft text-success";
                return (
                  <tr key={u.id} className="border-b border-line/40 last:border-0">
                    <td className="px-4 py-2.5 text-secondary">{u.email}</td>
                    <td className="px-4 py-2.5">
                      <select
                        value={u.role}
                        disabled={isSelf}
                        onChange={(e) => handleRoleChange(u, e.target.value as "user" | "admin" | "ai_admin")}
                        className="rounded-lg border border-line/60 bg-canvas px-2 py-1 text-xs text-secondary disabled:cursor-not-allowed disabled:opacity-50 focus:outline-none focus:ring-2 focus:ring-brand/30"
                      >
                        <option value="user">{t("users.roleUser")}</option>
                        <option value="admin">{t("users.roleAdmin")}</option>
                        <option value="ai_admin">{t("users.roleAiAdmin")}</option>
                      </select>
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`rounded-md border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${statusClass}`}
                      >
                        {statusLabel}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {isPendingInvite ? (
                        <div className="flex justify-end gap-2">
                          <button
                            onClick={() => handleResendInvite(u)}
                            className="rounded-lg border border-line/60 bg-card px-3 py-1 text-xs text-secondary transition hover:bg-hover hover:text-primary"
                          >
                            {t("users.resendInvite")}
                          </button>
                          <button
                            onClick={() => handleCancelInvite(u)}
                            className="rounded-lg border border-danger/30 bg-card px-3 py-1 text-xs text-danger transition hover:bg-danger-soft"
                          >
                            {t("users.cancelInvite")}
                          </button>
                        </div>
                      ) : (
                        <button
                          onClick={() => handleToggleActive(u)}
                          disabled={isSelf}
                          className="rounded-lg border border-line/60 bg-card px-3 py-1 text-xs text-secondary transition hover:bg-hover hover:text-primary disabled:cursor-not-allowed disabled:opacity-50"
                        >
                          {u.is_active === false ? t("users.activate") : t("users.deactivate")}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
