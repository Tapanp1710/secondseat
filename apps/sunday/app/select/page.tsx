'use client';
import Link from 'next/link';
import { Orb } from '@/components/Orb';
import { useRequireAuth } from '@/components/AuthProvider';
import { ErrorBox, SkeletonList, useAsync, Empty } from '@/components/ui';
import { api } from '@/lib/api';

export default function SelectPage() {
  const { user, loading: authLoading, signOut } = useRequireAuth();
  const biz = useAsync(() => api.businesses(), [user?.id]);
  if (authLoading || !user) return <main className="flex min-h-screen items-center justify-center"><Orb state="processing" size={120} /></main>;
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col items-center justify-center px-4 py-10">
      <Orb state="idle" size={120} />
      <h1 className="mt-4 text-sm font-normal tracking-[0.3em] text-fog-300">Choose a business</h1>
      <div className="mt-8 w-full space-y-3">
        {biz.loading && <SkeletonList rows={2} />}
        {biz.error && <ErrorBox message={biz.message} onRetry={() => void biz.reload()} />}
        {biz.data && biz.data.items.length === 0 && <Empty title="No businesses yet" hint="This account is not a member of any business." />}
        {biz.data?.items.map((b) => (
          <Link key={b.id} href={`/b/${b.id}/dashboard`} className="block rounded-xl border border-ink-700 px-5 py-4 transition-colors hover:border-glow/60 hover:bg-ink-850">
            <span className="block text-lg text-fog-100">{b.name}</span>
            <span className="mt-0.5 block text-sm text-fog-500">{b.tagline}</span>
          </Link>
        ))}
      </div>
      <button onClick={() => void signOut()} className="mt-10 text-xs text-fog-600 hover:text-fog-300">Sign out</button>
    </main>
  );
}
