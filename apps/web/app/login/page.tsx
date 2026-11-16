'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { LogIn } from 'lucide-react';
import { api } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { useAuth } from '@/components/AuthProvider';
import { Async, Badge } from '@/components/ui';

export default function LoginPage() {
  const { user, loading, signIn, signOutError, retrySignOut } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const accounts = useAsync(() => api.demoAccounts(), []);
  const hint = process.env.NEXT_PUBLIC_DEMO_PASSWORD_HINT;

  useEffect(() => { if (!loading && user) router.replace('/'); }, [loading, user, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(email.trim(), password);
      router.replace('/');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign in failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col">
      <div className="bg-amber-100 px-4 py-1.5 text-center text-xs font-semibold tracking-wide text-amber-900">
        SIMULATED DEMO ORGANISATION — ALL BUSINESS DATA IS SYNTHETIC.
      </div>
      <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-4 py-10">
        <h1 className="text-2xl font-semibold tracking-tight">Second<span className="text-indigo-600">Seat</span></h1>
        <p className="mt-1 text-sm text-slate-500">Earns its seat at the table one verified prediction at a time.</p>

        {signOutError && (
          <div role="alert" className="mt-6 rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900" data-testid="signout-error">
            <p>{signOutError}</p>
            <button type="button" className="btn-secondary mt-2 !py-1" disabled={retrying}
              onClick={async () => { setRetrying(true); try { await retrySignOut(); } finally { setRetrying(false); } }}>
              {retrying ? 'Signing out…' : 'Sign out again'}
            </button>
          </div>
        )}

        <form onSubmit={submit} className="card mt-6 space-y-4 p-5" aria-label="Sign in">
          <div>
            <label htmlFor="email" className="label">Email</label>
            <input id="email" name="email" type="email" required autoComplete="username" className="input" value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div>
            <label htmlFor="password" className="label">Password</label>
            <input id="password" name="password" type="password" required autoComplete="current-password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} />
            {hint && <p className="mt-1 text-xs text-slate-500" data-testid="password-hint">Demo password: {hint}</p>}
          </div>
          {error && <p role="alert" className="rounded-md bg-red-50 p-2 text-sm text-red-700">{error}</p>}
          <button type="submit" className="btn-primary w-full" disabled={busy}><LogIn className="h-4 w-4" aria-hidden /> {busy ? 'Signing in…' : 'Sign in'}</button>
        </form>

        <section className="mt-6" aria-label="Demo accounts">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Demo accounts</h2>
          <Async state={accounts} isEmpty={(d) => d.length === 0}>
            {(list) => (
              <ul className="space-y-1.5">
                {list.map((a) => (
                  <li key={a.email}>
                    <button type="button" onClick={() => setEmail(a.email)} className="card flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm hover:bg-slate-50">
                      <span className="min-w-0"><span className="block truncate font-medium">{a.display_name}</span><span className="block truncate text-xs text-slate-500">{a.email}</span></span>
                      <Badge tone="indigo">{a.role}</Badge>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Async>
        </section>
      </div>
    </div>
  );
}
