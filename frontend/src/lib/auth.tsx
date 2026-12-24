import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { ApiError, fetchCurrentUser, loginUser, signupUser } from "./api";
import type { AuthUser } from "../types/engagement";

const STORAGE_KEY = "krikbuzz_auth_token";

export interface AuthContextValue {
  token: string | null;
  user: AuthUser | null;
  initializing: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (email: string, password: string, name: string) => Promise<void>;
  logout: () => void;
  handleUnauthorized: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function readStoredToken(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

function writeStoredToken(token: string | null): void {
  try {
    if (token) {
      window.localStorage.setItem(STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    // Ignore storage quota/privacy mode failures.
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() =>
    typeof window !== "undefined" ? readStoredToken() : null,
  );
  const [user, setUser] = useState<AuthUser | null>(null);
  const [initializing, setInitializing] = useState<boolean>(() => token !== null);

  const clearSession = useCallback(() => {
    writeStoredToken(null);
    setToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    if (!token) {
      setUser(null);
      setInitializing(false);
      return;
    }

    const controller = new AbortController();
    setInitializing(true);

    void fetchCurrentUser(token, controller.signal)
      .then((me) => {
        if (!controller.signal.aborted) {
          setUser(me);
        }
      })
      .catch((err) => {
        if ((err as Error).name === "AbortError") return;
        if (err instanceof ApiError && err.status === 401) {
          clearSession();
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setInitializing(false);
        }
      });

    return () => controller.abort();
  }, [token, clearSession]);

  const login = useCallback(async (email: string, password: string) => {
    const res = await loginUser(email, password);
    writeStoredToken(res.token);
    setToken(res.token);
    setUser(res.user);
  }, []);

  const signup = useCallback(async (email: string, password: string, name: string) => {
    const res = await signupUser(email, password, name);
    writeStoredToken(res.token);
    setToken(res.token);
    setUser(res.user);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        initializing,
        login,
        signup,
        logout: clearSession,
        handleUnauthorized: clearSession,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
