'use client';
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import { api, serverSignOut, setUnauthorizedHandler, type User } from '@/lib/api';

type AuthCtx = {
  user: User | null;
  loading: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  /** Set when the server did not confirm the last sign-out (the session may still be valid there). */
  signOutError: string | null;
  retrySignOut: () => Promise<void>;
};
const Ctx = createContext<AuthCtx | null>(null);

export function useAuth(): AuthCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error('useAuth outside AuthProvider');
  return c;
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [signOutError, setSignOutError] = useState<string | null>(null);
  const router = useRouter();
  const pathname = usePathname();
  // Bumped on every sign-in and sign-out. A page-load /api/auth/me answer is applied only if no sign-in or sign-out
  // happened while it was in flight: a slow 401 sent before signing in must never sign the user back out.
  const gen = useRef(0);

  useEffect(() => {
    let cancelled = false;
    const started = gen.current;
    const stale = () => cancelled || gen.current !== started;
    api.me()
      .then((r) => { if (!stale()) setUser(r.user); })
      .catch(() => { if (!stale()) setUser(null); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null);
      if (pathname !== '/login' && pathname !== '/') router.replace('/login');
    });
    return () => setUnauthorizedHandler(null);
  }, [pathname, router]);

  const signIn = useCallback(async (email: string, password: string) => {
    const r = await api.login(email, password);
    gen.current++;
    setSignOutError(null);
    setUser(r.user);
    setLoading(false);
  }, []);

  const signOut = useCallback(async () => {
    const r = await serverSignOut(api.logout);
    // local state is cleared either way; a sign-out the server did not confirm is reported on the sign-in page, not hidden
    setSignOutError(r.ok ? null : r.message);
    gen.current++;
    setUser(null);
    router.replace('/login');
  }, [router]);

  const retrySignOut = useCallback(async () => {
    const r = await serverSignOut(api.logout);
    setSignOutError(r.ok ? null : r.message);
  }, []);

  const value = useMemo<AuthCtx>(() => ({ user, loading, signIn, signOut, signOutError, retrySignOut }), [user, loading, signIn, signOut, signOutError, retrySignOut]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Redirects to /login once auth has resolved and nobody is signed in. */
export function useRequireAuth() {
  const a = useAuth();
  const router = useRouter();
  useEffect(() => { if (!a.loading && !a.user) router.replace('/login'); }, [a.loading, a.user, router]);
  return a;
}
