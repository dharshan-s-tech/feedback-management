import React, { createContext, useContext, useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { apiFetch, RoleSummary, setPreviewing, setSessionEndHandler, UserProfile } from '../lib/api';
import { RoleRow } from '../lib/people';

export interface ProfileUpdatePayload {
  name?: string;
  username?: string;
  email?: string;
  current_password?: string;
  shift?: string;
  availability?: UserProfile['availability'];
  backup_assignee_id?: string;
  job_title?: string;
  phone?: string;
  timezone?: string;
  status_note?: string;
  theme?: 'dark' | 'light';
  notify_on_assign?: boolean;
  notify_on_status_change?: boolean;
}

type LoginResult = { user: UserProfile; challengeToken?: undefined } | { user?: undefined; challengeToken: string };

interface AuthContextValue {
  user: UserProfile | null;
  loading: boolean;
  theme: 'dark' | 'light';
  /** Resolves with the user, or with a token when the server also wants a two-factor code. */
  login: (identifier: string, password: string) => Promise<LoginResult>;
  confirmLogin: (challengeToken: string, code: string) => Promise<UserProfile>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  toggleTheme: () => Promise<void>;
  setAvailability: (availability: UserProfile['availability']) => Promise<void>;
  updateProfile: (payload: ProfileUpdatePayload) => Promise<UserProfile & { email_pending?: string | null }>;
  hasPermission: (key: string) => boolean;
  /** Name of the role a Super Admin currently looks at the site as. */
  previewRole: string | null;
  startPreview: (role: RoleRow) => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const queryClient = useQueryClient();
  const [account, setUser] = useState<UserProfile | null>(null);
  const [preview, setPreview] = useState<RoleRow | null>(null);
  // Only the screens change: the server still answers for the real account, and saving is switched off
  const user: UserProfile | null =
    account && preview
      ? { ...account, role: preview as RoleRow & RoleSummary, permissions: preview.permissions, has_all_permissions: false }
      : account;
  const [loading, setLoading] = useState(true);
  const [theme, setTheme] = useState<'dark' | 'light'>(() => {
    const saved = localStorage.getItem('opsdesk_theme');
    return saved === 'dark' ? 'dark' : 'light';
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('opsdesk_theme', theme);
  }, [theme]);

  const refreshUser = async () => {
    try {
      const res = await apiFetch<{ user: UserProfile }>('/auth/me');
      setUser(res.user);
      if (res.user.preferences?.theme === 'dark' || res.user.preferences?.theme === 'light') {
        setTheme(res.user.preferences.theme);
      }
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    setSessionEndHandler(() => {
      setPreviewing(false);
      setPreview(null);
      setUser(null);
      queryClient.clear();
    });
  }, [queryClient]);

  useEffect(() => {
    refreshUser();
  }, []);

  const applyUser = (next: UserProfile) => {
    setUser(next);
    const preferred = next.preferences?.theme;
    if (preferred === 'dark' || preferred === 'light') setTheme(preferred);
    return next;
  };

  const login = async (identifier: string, password: string): Promise<LoginResult> => {
    const res = await apiFetch<{ user?: UserProfile; challenge_token?: string }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ identifier, password }),
    });
    if (res.user) queryClient.clear(); // nothing loaded for a previous user may stay on screen
    return res.user ? { user: applyUser(res.user) } : { challengeToken: res.challenge_token ?? '' };
  };

  const confirmLogin = async (challengeToken: string, code: string) => {
    const res = await apiFetch<{ user: UserProfile }>('/auth/login/2fa', {
      method: 'POST',
      body: JSON.stringify({ challenge_token: challengeToken, code }),
    });
    queryClient.clear();
    return applyUser(res.user);
  };

  const startPreview = (role: RoleRow) => {
    setPreviewing(true);
    setPreview(role);
  };

  const logout = async () => {
    setPreviewing(false);
    setPreview(null);
    await apiFetch('/auth/logout', { method: 'POST' }).catch(() => {});
    setUser(null);
    queryClient.clear();
  };

  const toggleTheme = async () => {
    const next = theme === 'dark' ? 'light' : 'dark';
    setTheme(next);
    if (user && !preview) {
      await apiFetch('/auth/preferences', {
        method: 'PATCH',
        body: JSON.stringify({ theme: next }),
      }).catch(() => {});
    }
  };

  const setAvailability = async (availability: UserProfile['availability']) => {
    await apiFetch('/auth/preferences', {
      method: 'PATCH',
      body: JSON.stringify({ availability }),
    });
    await refreshUser();
  };

  const updateProfile = async (payload: ProfileUpdatePayload) => {
    const res = await apiFetch<{ user: UserProfile; email_pending?: string | null }>('/auth/profile', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
    applyUser(res.user);
    return { ...res.user, email_pending: res.email_pending };
  };

  const hasPermission = (key: string) => {
    if (!user) return false;
    return user.has_all_permissions || user.permissions.includes(key);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        theme,
        login,
        confirmLogin,
        logout,
        refreshUser,
        toggleTheme,
        setAvailability,
        updateProfile,
        hasPermission,
        previewRole: preview?.name ?? null,
        startPreview,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextValue => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
};
