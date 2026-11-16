'use client';
import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { Orb } from '@/components/Orb';
import { useAuth } from '@/components/AuthProvider';
import { Button, Field, inputCls } from '@/components/ui';
import { errorText } from '@/lib/api';
import { requestOrbState } from '@/lib/orbState';

export default function LoginPage() {
  const { user, loading, signIn, signOutError, retrySignOut } = useAuth();
  const [retrying, setRetrying] = useState(false);
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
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
    <main className="flex min-h-screen flex-col items-center justify-center px-4 py-10">
      <Orb state={requestOrbState({ inFlight: busy, error: !!error })} size={140} />
      <form onSubmit={submit} className="mt-6 w-full max-w-xs space-y-4" aria-label="Sign in">
        <h1 className="text-center text-sm font-normal tracking-[0.3em] text-fog-300">Sign in</h1>
        <Field label="Email"><input className={inputCls} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Password"><input className={inputCls} type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {signOutError && (
          <div role="alert" className="space-y-2 rounded-lg border border-amberx/40 bg-amberx/10 p-3 text-sm text-amberx">
            <p>{signOutError}</p>
            <Button disabled={retrying} onClick={async () => { setRetrying(true); try { await retrySignOut(); } finally { setRetrying(false); } }}>{retrying ? 'Signing out…' : 'Sign out again'}</Button>
          </div>
        )}
        {error && <p role="alert" className="text-sm text-redx">{error}</p>}
        <Button type="submit" variant="primary" className="w-full" disabled={busy}>{busy ? 'Signing in…' : 'Continue'}</Button>
        <p className="text-center text-xs text-fog-600">Demo accounts: see docs/DEMO_GUIDE.md</p>
      </form>
      <Link href="/" className="mt-8 text-xs text-fog-600 hover:text-fog-300">Back</Link>
    </main>
  );
}
