'use client';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { api, setUnauthorizedHandler, type Meta, type Role, type User } from '@/lib/api';

type AuthCtx = {
  user: User | null;
  meta: Meta | null;
  loading: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  can: (min: Role) => boolean;
};

const rank: Record<Role, number> = { viewer: 0, analyst: 1, manager: 2, executive: 3 };
const Ctx = createContext<AuthCtx | null>(null);

export function useAuth(): AuthCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error('useAuth outside AuthProvider');
  return c;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [meta, setMeta] = useState<Meta | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();
  // Bumped on every sign-in and sign-out. A page-load /api/auth/me answer is applied only if no sign-in or sign-out
  // happened while it was in flight: a slow 401 sent before signing in must never sign the user back out.
  const gen = useRef(0);

  const loadMeta = useCallback(async () => {
    try { setMeta(await api.meta()); } catch { /* banner falls back to a static notice */ }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const started = gen.current;
    const stale = () => cancelled || gen.current !== started;
    api.me()
      .then(async (r) => { if (!stale()) { setUser(r.user); await loadMeta(); } })
      .catch(() => { if (!stale()) setUser(null); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [loadMeta]);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
      if (pathname !== '/login') router.replace('/login');
    });
    return () => setUnauthorizedHandler(null);
  }, [pathname, router]);

  const signIn = useCallback(async (email: string, password: string) => {
    const r = await api.login(email, password);
    gen.current++;
    setUser(r.user);
    await loadMeta();
  }, [loadMeta]);

  const signOut = useCallback(async () => {
    try { await api.logout(); } catch { /* cookie may already be gone */ }
    gen.current++;
    setUser(null);
    router.replace('/login');
  }, [router]);

  const value = useMemo<AuthCtx>(() => ({
    user, meta, loading, signIn, signOut,
    can: (min) => !!user && rank[user.role] >= rank[min],
  }), [user, meta, loading, signIn, signOut]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
