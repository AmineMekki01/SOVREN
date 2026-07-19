import { create } from "zustand";

import { api, type User } from "@/lib/api";
import i18n from "@/lib/i18n";

interface AuthState {
  user: User | null;
  token: string | null;
  loading: boolean;
  isAdmin: () => boolean;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
  restore: () => Promise<void>;
  updatePreferredLanguage: (lang: "fr" | "en") => Promise<void>;
}

export const useAuth = create<AuthState>((set, get) => ({
  user: null,
  token: localStorage.getItem("token"),
  loading: true,
  isAdmin: () => get().user?.role === "admin",

  login: async (email, password) => {
    const res = await api.login(email, password);
    localStorage.setItem("token", res.access_token);
    set({ token: res.access_token, user: res.user });
    if (res.user.preferred_language) {
      void i18n.changeLanguage(res.user.preferred_language);
    }
  },

  logout: () => {
    localStorage.removeItem("token");
    set({ token: null, user: null });
  },

  restore: async () => {
    const token = localStorage.getItem("token");
    if (!token) {
      set({ loading: false });
      return;
    }
    try {
      const user = await api.me();
      set({ user, token, loading: false });
      if (user.preferred_language) {
        void i18n.changeLanguage(user.preferred_language);
      }
    } catch {
      localStorage.removeItem("token");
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
      // i18next and the local user object already reflect the change;
      // the account-level setting just didn't persist this time. Not worth
      // surfacing an error for a preference toggle.
    }
  },
}));
