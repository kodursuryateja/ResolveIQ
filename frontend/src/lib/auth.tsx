import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, cacheSession, cachedSession, setToken, getToken } from "./api";
import type { AuthSession, RegisterPayload, User } from "./types";

interface AuthContextValue {
  session: AuthSession | null;
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<AuthSession>;
  register: (payload: RegisterPayload) => Promise<AuthSession>;
  logout: () => Promise<void>;
  has: (permission: string) => boolean;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<AuthSession | null>(() => cachedSession<AuthSession>());
  const [loading, setLoading] = useState<boolean>(Boolean(getToken()));

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setLoading(false);
      return;
    }
    try {
      const next = await api<AuthSession>("/auth/me");
      setSession(next);
      setToken(next.access_token);
      cacheSession(next);
    } catch {
      setSession(null);
      cacheSession(null);
      setToken(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const login = useCallback(async (email: string, password: string) => {
    const next = await api<AuthSession>("/auth/login", {
      method: "POST",
      body: { email, password },
    });
    setToken(next.access_token);
    cacheSession(next);
    setSession(next);
    return next;
  }, []);

  const register = useCallback(async (payload: RegisterPayload) => {
    const next = await api<AuthSession>("/auth/register", {
      method: "POST",
      body: payload,
    });
    setToken(next.access_token);
    cacheSession(next);
    setSession(next);
    return next;
  }, []);

  const logout = useCallback(async () => {
    try {
      if (getToken()) await api("/auth/logout", { method: "POST" });
    } catch {
      /* the local session is cleared regardless so a stale token cannot linger */
    }
    setToken(null);
    cacheSession(null);
    setSession(null);
  }, []);

  const has = useCallback(
    (permission: string) => Boolean(session?.permissions.includes(permission)),
    [session],
  );

  const value = useMemo<AuthContextValue>(
    () => ({ session, user: session?.user ?? null, loading, login, register, logout, has, refresh }),
    [session, loading, login, register, logout, has, refresh],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
