import {
  createContext,
  useCallback,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import client from '../api/client';

// ── Types ─────────────────────────────────────────────────────────────────────

export interface User {
  id: number;
  email: string;
  is_admin: boolean;
}

export interface AuthContextValue {
  user: User | null;
  isLoading: boolean;
  isAdmin: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

// ── Context ───────────────────────────────────────────────────────────────────

export const AuthContext = createContext<AuthContextValue | null>(null);

// ── Provider ──────────────────────────────────────────────────────────────────

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser]         = useState<User | null>(null);
  const [isLoading, setLoading] = useState(true);

  // On mount: attempt a silent refresh to restore a persisted session.
  // The backend reads the httpOnly cookie and re-issues it (or returns 401).
  useEffect(() => {
    client
      .post<User>('/api/auth/refresh')
      .then((res) => setUser(res.data))
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const { data } = await client.post<User>('/api/auth/signin', { email, password });
    setUser(data);
  }, []);

  const signUp = useCallback(async (email: string, password: string) => {
    const { data } = await client.post<User>('/api/auth/signup', { email, password });
    setUser(data);
  }, []);

  const signOut = useCallback(async () => {
    await client.post('/api/auth/signout');
    setUser(null);
  }, []);

  const isAdmin = user?.is_admin ?? false;

  return (
    <AuthContext.Provider value={{ user, isLoading, isAdmin, signIn, signUp, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}
