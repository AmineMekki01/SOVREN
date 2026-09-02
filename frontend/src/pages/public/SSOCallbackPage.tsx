import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Loader2 } from "lucide-react";

import { useLang } from "@/lib/i18n";
import { useAuth } from "@/stores/auth";

export default function SSOCallbackPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { ssoExchange } = useAuth();
  const { t } = useLang();
  const [error, setError] = useState<string | null>(null);
  // The code is single-use, so StrictMode's second mount would redeem an
  // already-spent one and show a login failure over a session that worked.
  const redeemed = useRef(false);

  useEffect(() => {
    if (redeemed.current) return;
    redeemed.current = true;
    const code = searchParams.get("code");
    if (!code) {
      setError(t({ fr: "Lien de connexion invalide.", en: "Invalid login link." }));
      return;
    }
    ssoExchange(code)
      .then(() => navigate("/", { replace: true }))
      .catch(() => setError(t({ fr: "Échec de la connexion.", en: "Login failed." })));
  }, []);

  return (
    <div className="flex min-h-screen items-center justify-center">
      {error ? (
        <p className="text-sm text-danger">{error}</p>
      ) : (
        <Loader2 className="h-6 w-6 animate-spin text-tertiary" />
      )}
    </div>
  );
}
