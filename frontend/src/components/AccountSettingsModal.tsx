import Modal from "@/components/ui/Modal";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Download, Trash2, X } from "lucide-react";
import { api } from "@/lib/api";

interface AccountSettingsModalProps {
  onClose: () => void;
  onDataCleared: () => void;
}

export default function AccountSettingsModal({ onClose, onDataCleared }: AccountSettingsModalProps) {
  const { t } = useTranslation();
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState("");
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [password, setPassword] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [deleted, setDeleted] = useState(false);

  async function handleExport() {
    setExporting(true);
    setExportError("");
    try {
      const data = await api.exportMyData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "sovren-my-data-export.json";
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : t("accountSettings.exportFailed"));
    } finally {
      setExporting(false);
    }
  }

  function handleRequestDelete() {
    if (!confirm(t("accountSettings.clearDataConfirm"))) return;
    setConfirmingDelete(true);
  }

  async function handleConfirmDelete() {
    if (!password.trim()) return;
    setDeleting(true);
    setDeleteError("");
    try {
      await api.clearMyData(password);
      setDeleted(true);
      onDataCleared();
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : t("accountSettings.clearDataFailed"));
    } finally {
      setDeleting(false);
    }
  }

  return (
    <Modal open onClose={onClose} ariaLabel={t("accountSettings.title")} className="w-full max-w-md rounded-2xl border border-line/60 bg-card p-5 shadow-xl viewport-dialog min-w-0 overflow-y-auto">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-primary">{t("accountSettings.title")}</h2>
          <button aria-label={t("common:actions.close")} onClick={onClose} className="rounded-lg p-1 text-tertiary hover:bg-hover hover:text-primary">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4">
          <div>
            <button
              onClick={handleExport}
              disabled={exporting}
              className="flex w-full items-center gap-2 rounded-xl border border-line/60 bg-canvas px-3 py-2.5 text-sm text-secondary transition hover:bg-hover hover:text-primary disabled:opacity-50"
            >
              <Download className="h-4 w-4" />
              {exporting ? t("accountSettings.exporting") : t("accountSettings.exportButton")}
            </button>
            {exportError && <p role="alert" className="mt-1.5 text-xs text-danger">{exportError}</p>}
          </div>

          <div className="border-t border-line/40 pt-4">
            {deleted ? (
              <p className="text-sm text-success">{t("accountSettings.clearDataSuccess")}</p>
            ) : !confirmingDelete ? (
              <button
                onClick={handleRequestDelete}
                className="flex w-full items-center gap-2 rounded-xl border border-danger/30 bg-canvas px-3 py-2.5 text-sm text-danger transition hover:bg-danger-soft"
              >
                <Trash2 className="h-4 w-4" />
                {t("accountSettings.clearDataButton")}
              </button>
            ) : (
              <div className="space-y-2">
                <label className="block text-xs font-medium text-secondary">
                  {t("accountSettings.passwordLabel")}
                </label>
                <input
                  type="password"
                  aria-label={t("accountSettings.passwordLabel")}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none focus:border-danger/50"
                  autoFocus
                />
                {deleteError && <p role="alert" className="text-xs text-danger">{deleteError}</p>}
                <button
                  onClick={handleConfirmDelete}
                  disabled={deleting || !password.trim()}
                  className="w-full rounded-lg bg-danger-action px-3 py-2 text-xs font-medium text-white transition hover:bg-danger-action disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {deleting ? t("accountSettings.clearing") : t("accountSettings.confirmClearDataButton")}
                </button>
              </div>
            )}
          </div>
        </div>
      </Modal>
  );
}
