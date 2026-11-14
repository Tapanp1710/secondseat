'use client';
import { Suspense, useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { Building2, LogIn } from 'lucide-react';
import { api } from '@/lib/api';
import { useAsync } from '@/lib/hooks';
import { useAuth } from '@/components/AuthProvider';
import { Async, Badge, Loading } from '@/components/ui';

function LoginInner() {
  const { user, loading, signIn } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Organisations: the picker only appears when the deployment serves more than one.
  const orgs = useAsync(() => api.orgs(), []);
  const [org, setOrg] = useState<string | null>(null);
  const multiOrg = (orgs.data?.orgs.length ?? 0) > 1;
  useEffect(() => {
    if (!orgs.data || org) return;
    let wanted = params.get('org');
    if (!wanted) { try { wanted = sessionStorage.getItem('ss_login_org'); } catch { /* storage unavailable */ } }
    const keys = orgs.data.orgs.map((o) => o.key);
    setOrg(wanted && keys.includes(wanted) ? wanted : orgs.data.default);
  }, [orgs.data, org, params]);
  // While /api/auth/orgs is unknown or lists one org, demo accounts are fetched exactly as before (no org param).
  const accountsOrg = multiOrg ? org ?? undefined : undefined;
  const accounts = useAsync(() => api.demoAccounts(accountsOrg), [accountsOrg], !multiOrg || !!org);
  const hint = process.env.NEXT_PUBLIC_DEMO_PASSWORD_HINT;
  const orgName = orgs.data?.orgs.find((o) => o.key === org)?.name;

  useEffect(() => { if (!loading && user) router.replace('/'); }, [loading, user, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await signIn(email.trim(), password, multiOrg && org ? org : undefined);
      try { sessionStorage.removeItem('ss_login_org'); } catch { /* storage unavailable */ }
      router.replace('/');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Sign in failed');
    } finally {
      setBusy(false);
    }
  }

  function pickOrg(k: string) {
    if (k === org) return;
    setOrg(k);
    setEmail('');
    setError(null);
  }

  return (
    <div className="flex min-h-screen flex-col">
      <div className="bg-amber-100 px-4 py-1.5 text-center text-xs font-semibold tracking-wide text-amber-900">
        SIMULATED DEMO ORGANISATION — ALL BUSINESS DATA IS SYNTHETIC.
      </div>
      <div className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-4 py-10">
        <h1 className="text-2xl font-semibold tracking-tight">Second<span className="text-indigo-600">Seat</span></h1>
        <p className="mt-1 text-sm text-slate-500">Earns its seat at the table one verified prediction at a time.</p>

        <form onSubmit={submit} className="card mt-6 space-y-4 p-5" aria-label="Sign in">
          {multiOrg && orgs.data && (
            <fieldset data-testid="org-picker">
              <legend className="label flex items-center gap-1.5"><Building2 className="h-3.5 w-3.5" aria-hidden /> Organisation</legend>
              <div className="mt-1 grid gap-1.5 sm:grid-cols-2">
                {orgs.data.orgs.map((o) => (
                  <label key={o.key}
                    className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm ${org === o.key ? 'border-indigo-500 bg-indigo-50 text-indigo-900' : 'border-slate-200 hover:bg-slate-50'}`}>
                    <input type="radio" name="org" value={o.key} checked={org === o.key} onChange={() => pickOrg(o.key)} className="accent-indigo-600" />
                    <span className="min-w-0 break-words font-medium leading-snug">{o.name}</span>
                  </label>
                ))}
              </div>
              <p className="mt-1 text-xs text-slate-500">Each organisation is a separate database; a session belongs to one organisation.</p>
            </fieldset>
          )}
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
          <button type="submit" className="btn-primary w-full" disabled={busy || (multiOrg && !org)}><LogIn className="h-4 w-4" aria-hidden /> {busy ? 'Signing in…' : 'Sign in'}</button>
        </form>

        <section className="mt-6" aria-label="Demo accounts">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Demo accounts{multiOrg && orgName ? ` — ${orgName}` : ''}
          </h2>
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

export default function LoginPage() {
  return <Suspense fallback={<div className="mx-auto max-w-md p-8"><Loading /></div>}><LoginInner /></Suspense>;
}
