import { Component, useState, type ErrorInfo, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";

interface FallbackProps {
  error: Error;
  isAuthenticated: boolean;
}

function ErrorFallback({ error, isAuthenticated }: FallbackProps) {
  const { t } = useTranslation();
  const [reportState, setReportState] = useState<"idle" | "sending" | "sent" | "error">("idle");

  const handleReport = async () => {
    setReportState("sending");
    try {
      await api.createIssueReport({
        subject: "Unexpected error",
        description: `${error.message}\n\n${error.stack ?? ""}`.slice(0, 5000),
      });
      setReportState("sent");
    } catch {
      setReportState("error");
    }
  };

  return (
    <div className="flex min-h-[50vh] items-center justify-center p-8">
      <div className="max-w-md rounded-2xl border border-danger/30 bg-danger-soft p-6 text-center">
        <p className="text-sm font-medium text-danger">{t("errorBoundary.title")}</p>
        <p className="mt-1 text-xs text-danger/80">{error.message}</p>
        <div className="mt-4 flex justify-center gap-2">
          <button
            onClick={() => window.location.reload()}
            className="rounded-lg border border-line bg-card px-3 py-1.5 text-sm text-primary transition hover:bg-hover"
          >
            {t("errorBoundary.reload")}
          </button>
          {isAuthenticated && (
            <button
              onClick={handleReport}
              disabled={reportState === "sending" || reportState === "sent"}
              className="rounded-lg bg-brand/90 px-3 py-1.5 text-sm text-white transition hover:bg-brand-hover disabled:opacity-50"
            >
              {reportState === "sent"
                ? t("errorBoundary.reported")
                : reportState === "sending"
                  ? t("errorBoundary.reporting")
                  : t("errorBoundary.reportIssue")}
            </button>
          )}
        </div>
        {reportState === "error" && (
          <p className="mt-2 text-xs text-danger">{t("errorBoundary.reportFailed")}</p>
        )}
      </div>
    </div>
  );
}

interface BoundaryProps {
  children: ReactNode;
  resetKey?: string;
  isAuthenticated: boolean;
}

interface BoundaryState {
  error: Error | null;
}

class ErrorBoundaryClass extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): BoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("ErrorBoundary caught an error:", error, info.componentStack);
  }

  componentDidUpdate(prevProps: BoundaryProps) {
    if (this.state.error && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ error: null });
    }
  }

  render() {
    if (this.state.error) {
      return <ErrorFallback error={this.state.error} isAuthenticated={this.props.isAuthenticated} />;
    }
    return this.props.children;
  }
}

export default function ErrorBoundary({ children, resetKey }: { children: ReactNode; resetKey?: string }) {
  const { user } = useAuth();
  return (
    <ErrorBoundaryClass resetKey={resetKey} isAuthenticated={!!user}>
      {children}
    </ErrorBoundaryClass>
  );
}
