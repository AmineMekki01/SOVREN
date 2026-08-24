import { create } from "zustand";

import { api, type AuthResponse, type User } from "@/lib/api";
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
  loginWithToken: (token: string) => Promise<void>;
  logout: () => Promise<void>;
  restore: () => Promise<void>;
  updatePreferredLanguage: (lang: "fr" | "en") => Promise<void>;
}

function applySession(set: (partial: Partial<AuthState>) => void, res: AuthResponse) {
  localStorage.setItem("token", res.access_token);
  set({ token: res.access_token, user: res.user });
  if (res.user.preferred_language) {
    void i18n.changeLanguage(res.user.preferred_language);
  }
}

export const useAuth = create<AuthState>((set, get) => ({
  user: null,
  token: localStorage.getItem("token"),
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

  loginWithToken: async (token) => {
    localStorage.setItem("token", token);
    set({ token });
    const user = await api.me();
    set({ user });
    if (user.preferred_language) {
      void i18n.changeLanguage(user.preferred_language);
    }
  },

  logout: async () => {
    try {
      await api.logout();
    } catch {
 
    }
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

    }
  },
}));
