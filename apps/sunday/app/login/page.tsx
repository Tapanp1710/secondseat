'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { Orb } from '@/components/Orb';
import { KairaMark } from '@/components/KairaMark';
import { useAuth } from '@/components/AuthProvider';
import { Button, Field, inputCls } from '@/components/ui';
import { errorText } from '@/lib/api';
import { requestOrbState } from '@/lib/orbState';
import { DEMO_ACCOUNTS } from '@/lib/demoAccounts';
import { Eye, EyeOff } from 'lucide-react';

// Set only for a local / hackathon demo build (docker-compose.kaira.yml) whose database holds synthetic demo accounts.
// Never set these for a deployment with real users: they are compiled into the browser bundle.
const DEMO_EMAIL = process.env.NEXT_PUBLIC_DEMO_EMAIL ?? '';
const DEMO_PASSWORD = process.env.NEXT_PUBLIC_DEMO_PASSWORD ?? '';

export default function LoginPage() {
  const { user, loading, signIn, signOutError, retrySignOut } = useAuth();
  const [retrying, setRetrying] = useState(false);
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => { if (!loading && user) router.replace('/select'); }, [loading, user, router]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setError('');
    try { await signIn(email.trim(), password); router.replace('/select'); }
    catch (err) { setError(errorText(err, 'Sign-in failed.')); setBusy(false); }
  }

  return (
    <main className="mx-auto grid min-h-screen max-w-[1000px] items-center gap-10 px-5 py-10 md:grid-cols-2 md:gap-16">
      <div className="hidden flex-col items-center text-center md:flex">
        <Orb state={requestOrbState({ inFlight: busy, error: !!error })} size={210} />
        <p className="mt-6 text-sm text-fog-300">Your business speaks. Kaira understands.</p>
        <p className="mt-1 text-xs text-fog-600">Synthetic demo workspace. Nothing here is real customer data.</p>
      </div>
      <div className="w-full">
        <div className="mb-6 flex justify-center md:hidden"><Orb state={requestOrbState({ inFlight: busy, error: !!error })} size={120} /></div>
        <form onSubmit={submit} className="k-panel mx-auto w-full max-w-sm space-y-4 p-6 sm:p-7" aria-label="Sign in">
          <div className="mb-2 flex items-center gap-2.5"><KairaMark size={18} /><span className="text-xs font-semibold tracking-[0.28em] text-fog-300">KAIRA</span></div>
          <h1 className="text-xl font-semibold tracking-tight text-fog-100">Sign in</h1>
          <Field label="Email"><input className={inputCls} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Field label="Password">
            <div className="relative">
              <input className={`${inputCls} pr-11`} type={show ? 'text' : 'password'} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
              <button type="button" onClick={() => setShow((v) => !v)} aria-label={show ? 'Hide password' : 'Show password'} aria-pressed={show}
                className="k-trans absolute inset-y-0 right-0 flex w-11 items-center justify-center text-fog-500 hover:text-fog-100">
                {show ? <EyeOff size={16} aria-hidden /> : <Eye size={16} aria-hidden />}
              </button>
            </div>
          </Field>
          {signOutError && (
            <div role="alert" className="space-y-2 rounded-k-sm border border-amberx/30 bg-amberx/[0.08] p-3 text-sm text-amberx">
              <p>{signOutError}</p>
              <Button disabled={retrying} onClick={async () => { setRetrying(true); try { await retrySignOut(); } finally { setRetrying(false); } }}>{retrying ? 'Signing out…' : 'Sign out again'}</Button>
            </div>
          )}
          {error && <p role="alert" className="text-sm text-redx">{error}</p>}
          <Button type="submit" variant="primary" className="min-h-[44px] w-full" disabled={busy}>{busy ? 'Signing in…' : 'Continue'}</Button>
          {DEMO_EMAIL && DEMO_PASSWORD ? (
            <button type="button" data-testid="fill-demo" onClick={() => { setEmail(DEMO_EMAIL); setPassword(DEMO_PASSWORD); }}
              className="k-trans w-full rounded-k-sm border border-amberx/25 bg-amberx/[0.06] px-3 py-2.5 text-xs text-amberx hover:bg-amberx/[0.12]">
              Fill the demo shop owner account (synthetic demo data)
            </button>
          ) : null}
        </form>
        {DEMO_ACCOUNTS.length > 0 && (
          <section aria-label="Demo accounts" data-testid="demo-accounts" className="k-panel mx-auto mt-4 w-full max-w-sm space-y-2 p-5">
            <h2 className="text-sm font-semibold text-fog-100">Demo accounts</h2>
            <p className="text-xs text-fog-500">Synthetic shops for judges and visitors. Each account has its own shop. Tap “Use” to fill the form.</p>
            <ul className="space-y-2">
              {DEMO_ACCOUNTS.map((a) => (
                <li key={a.email} className="rounded-k-sm border border-white/[0.08] bg-white/[0.02] p-2.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-fog-200">{a.label}</span>
                    <button type="button" onClick={() => { setEmail(a.email); setPassword(a.password); setShow(true); }}
                      className="k-trans rounded-k-sm border border-glow/30 px-2.5 py-1 text-glow-soft hover:bg-glow/10">Use</button>
                  </div>
                  <p className="mt-1 break-all text-fog-300"><span className="text-fog-500">Email </span><span className="select-all font-mono">{a.email}</span></p>
                  <p className="break-all text-fog-300"><span className="text-fog-500">Password </span><span className="select-all font-mono">{a.password}</span></p>
                </li>
              ))}
            </ul>
          </section>
        )}
        <p className="mt-6 text-center"><Link href="/" className="text-xs text-fog-600 hover:text-fog-300">Back</Link></p>
      </div>
    </main>
  );
}
