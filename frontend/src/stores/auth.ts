import { create } from "zustand";

import { api, getToken, setToken, tryRefresh, type AuthResponse, type User } from "@/lib/api";
import { setSessionExpiredHandler } from "@/lib/api-client";
import i18n from "@/lib/i18n";

interface AuthState {
  user: User | null;
  token: string | null;
  loading: boolean;
  isAdmin: () => boolean;
  isAIAdmin: () => boolean;
  isAnalyst: () => boolean;
  login: (email: string, password: string) => Promise<void>;
  acceptInvite: (token: string, password: string) => Promise<void>;
  ssoExchange: (code: string) => Promise<void>;
  logout: () => Promise<void>;
  restore: () => Promise<void>;
  updatePreferredLanguage: (lang: "fr" | "en") => Promise<void>;
}

setSessionExpiredHandler(() => {
  setToken(null);
  useAuth.setState({ token: null, user: null });
});

function applySession(set: (partial: Partial<AuthState>) => void, res: AuthResponse) {
  setToken(res.access_token);
  set({ token: res.access_token, user: res.user });
  if (res.user.preferred_language) {
    void i18n.changeLanguage(res.user.preferred_language);
  }
}

export const useAuth = create<AuthState>((set, get) => ({
  user: null,
  token: null,
  loading: true,
  isAdmin: () => get().user?.role === "admin",
  isAIAdmin: () => get().user?.role === "ai_admin",
  isAnalyst: () => get().user?.role === "analyst",

  login: async (email, password) => {
    applySession(set, await api.login(email, password));
  },

  acceptInvite: async (token, password) => {
    applySession(set, await api.acceptInvite(token, password));
  },

  ssoExchange: async (code) => {
    applySession(set, await api.exchangeSsoCode(code));
  },

  logout: async () => {
    try {
      await api.logout();
    } catch {
 
    }
    setToken(null);
    set({ token: null, user: null });
  },

  restore: async () => {
    if (!(await tryRefresh())) {
      setToken(null);
      set({ user: null, token: null, loading: false });
      return;
    }
    const access_token = getToken();
    try {
      const user = await api.me();
      set({ user, token: access_token, loading: false });
      if (user.preferred_language) {
        void i18n.changeLanguage(user.preferred_language);
      }
    } catch {
      setToken(null);
      set({ user: null, token: null, loading: false });
    }
  },

  updatePreferredLanguage: async (lang) => {
    const { user } = get();
    if (!user) return;
    set({ user: { ...user, preferred_language: lang } });
    try {
      await api.updatePreferredLanguage(lang);
    } catch {

    }
  },
}));
