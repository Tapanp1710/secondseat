'use client';
import Link from 'next/link';
import { ChevronRight } from 'lucide-react';
import { Orb } from '@/components/Orb';
import { useRequireAuth } from '@/components/AuthProvider';
import { ErrorBox, SkeletonList, useAsync, Empty } from '@/components/ui';
import { api } from '@/lib/api';

export default function SelectPage() {
  const { user, loading: authLoading, signOut } = useRequireAuth();
  const biz = useAsync(() => api.businesses(), [user?.id]);
  if (authLoading || !user) return <main className="flex min-h-screen items-center justify-center"><Orb state="processing" size={120} /></main>;
  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col justify-center px-5 py-10">
      <div className="flex items-center gap-4">
        <Orb state="idle" size={64} />
        <div>
          <p className="k-label">Kaira</p>
          <h1 className="mt-0.5 text-xl font-semibold tracking-tight text-fog-100">Choose a business</h1>
        </div>
      </div>
      <div className="k-panel mt-7 overflow-hidden p-0">
        {biz.loading && <div className="p-4"><SkeletonList rows={2} /></div>}
        {biz.error && <div className="p-4"><ErrorBox message={biz.message} onRetry={() => void biz.reload()} /></div>}
        {biz.data && biz.data.items.length === 0 && <div className="p-4"><Empty title="No businesses yet" hint="This account is not a member of any business." /></div>}
        <ul className="k-rows">
          {biz.data?.items.map((b) => (
            <li key={b.id}>
              <Link href={`/b/${b.id}/dashboard`} className="k-trans group flex items-center justify-between gap-4 px-5 py-4 hover:bg-white/[0.04]">
                <span className="min-w-0">
                  <span className="block text-base font-medium text-fog-100">{b.name}</span>
                  <span className="mt-0.5 block truncate text-sm text-fog-500">{b.tagline}</span>
                </span>
                <ChevronRight size={18} aria-hidden className="shrink-0 text-fog-600 transition-transform group-hover:translate-x-0.5 group-hover:text-glow" />
              </Link>
            </li>
          ))}
        </ul>
      </div>
      <button onClick={() => void signOut()} className="mt-8 self-start text-xs text-fog-600 hover:text-fog-300">Sign out</button>
    </main>
  );
}
