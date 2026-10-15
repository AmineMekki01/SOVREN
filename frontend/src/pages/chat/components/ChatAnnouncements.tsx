import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

/** Announce state changes, never the stream's individual tokens or hidden reasoning. */
export default function ChatAnnouncements({ busy, conversationId, stopped, error }: {
  busy: boolean; conversationId: string | null; stopped?: boolean; error?: string;
}) {
  const { t } = useTranslation();
  const previous = useRef({ busy: false, conversationId });
  const [message, setMessage] = useState("");
  const [alert, setAlert] = useState("");
  useEffect(() => {
    const old = previous.current;
    previous.current = { busy, conversationId };
    if (old.conversationId !== conversationId && !busy) { setMessage(""); setAlert(""); return; }
    if (busy && !old.busy) { setMessage(t("a11y.responseStarted")); setAlert(""); }
    else if (!busy && old.busy) {
      setMessage(error ? "" : t(stopped ? "a11y.responseStopped" : "a11y.responseComplete"));
      setAlert(error ?? "");
    }
  }, [busy, conversationId, stopped, error, t]);
  return <>
    <p className="sr-only" role="status" aria-live="polite" aria-atomic="true">{message}</p>
    <p className="sr-only" role="alert" aria-atomic="true">{alert}</p>
  </>;
}
